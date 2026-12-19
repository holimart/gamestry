"""Automatic capture into the narration log (hooks + sweeper). Active only when campaigns/<c>/narration/ exists
(created by `narr init` / `narr bootstrap` / `new-table`) and the `narration_capture` flag is on.

    UserPromptSubmit  the player's prompt, verbatim (key p:<prompt_id>, the same key the JSONL import uses)
    Stop / PreCompact the GM reply of the current turn (all assistant text since the prompt) + 🎲 lines from tool
                      output, read from the session JSONL; a re-sent/continued reply appends only the remainder
    sweep             `capture`: recent Claude Code sessions (~/.claude/projects/*/*.jsonl) that ran game commands for
                      THIS table (cwd = table dir, `cd <table> && just ...`, or its campaigns dir) -> missing turns
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from .importers import Utt, add_utts, parse_claude_session
from .log import NarrationLog, now

# round 15: a player message that starts with OOC / dev / meta (or "(ooc") is table talk: that turn (the prompt
# and the GM's reply) never goes into the narration log
OOC_RE = re.compile(r"^\s*[(\[]?\s*(?:ooc|out[- ]of[- ]character|dev|meta)\b", re.I)


def drop_ooc(utts: list) -> list:
    ooc_turns = {u.turn for u in utts if u.speaker == "player" and OOC_RE.match(u.text or "")}
    return [u for u in utts if u.turn not in ooc_turns] if ooc_turns else utts


GAME_CMD = re.compile(r"(?:^|[\s;&|(`])(?:just|blades)\s+(roll|resist|consequence|group|fortune|score|harm|clock|downtime|"
                      r"advance|faction|note|journal|adjust|undo|brief|recall|dossier|check-draft|handoff|oracle)\b")


def last_prompt_lines(path: str | Path, n_prompts: int = 1) -> int:
    """Line index of the n-th last real player prompt in a session JSONL (0 if fewer)."""
    from .importers import prompt_text

    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()  # raw-io: Claude Code session JSONL
    except OSError:
        return 0
    seen = 0
    for i in range(len(lines) - 1, -1, -1):
        l = lines[i]
        if '"type":"user"' not in l.replace(" ", ""):
            continue
        try:
            ev = json.loads(l)
        except json.JSONDecodeError:
            continue
        if prompt_text(ev) is not None:
            seen += 1
            if seen >= n_prompts:
                return i
    return 0


def capture_prompt(log: NarrationLog, inp: dict) -> dict | None:
    prompt = (inp.get("prompt") or "").strip()
    if not prompt:
        return None
    from .importers import NOT_A_PROMPT, SYSTEM_REMINDER

    prompt = SYSTEM_REMINDER.sub("", prompt).strip()
    if not prompt or NOT_A_PROMPT.match(prompt) or OOC_RE.match(prompt):
        return None
    pid = inp.get("prompt_id") or ""
    sid = inp.get("session_id") or ""
    key = f"p:{pid}" if pid else None
    if not key:
        # no prompt id (older Claude Code): the same text from this session within 2 minutes is the same prompt
        for e in reversed(log.entries[-20:]):
            if e.get("speaker") == "player" and e.get("text") == prompt and (e.get("src") or {}).get("session_id") == sid:
                return None
        key = f"p:{sid}:{int(time.time())}"
    u = Utt("player", prompt, now(), key=key, src={"type": "claude-code", "session_id": sid, "prompt_id": pid,
                                                   "file": inp.get("transcript_path")})
    add_utts(log, [u], via="hook")
    return log.keys.get(key)


def capture_transcript(log: NarrationLog, path: str | None, n_prompts: int = 1, via: str = "hook") -> dict:
    """Capture the last n turns of a session JSONL (prompt + dice + full GM reply)."""
    if not path or not Path(path).exists():
        return {"added": 0}
    start = last_prompt_lines(path, n_prompts)
    utts = drop_ooc(parse_claude_session(path, lines=(start, 10 ** 9)))
    if utts and all(u.speaker != "player" for u in utts):  # the reply of a turn whose prompt was OOC
        from .importers import prompt_text

        try:
            lines = Path(path).read_text(encoding="utf-8").splitlines()  # raw-io: Claude Code session JSONL
            ev = json.loads(lines[start]) if start < len(lines) else {}
            if OOC_RE.match(prompt_text(ev) or ""):
                return {"added": 0, "ooc": True}
        except (OSError, json.JSONDecodeError):
            pass
    return add_utts(log, utts, via=via)


# ------------------------------------------------------------------ sweeper
def _cmd_dir(cmd: str, cwd: str) -> str:
    m = re.search(r"\bcd\s+([^\s;&|]+)", cmd or "")
    if m:
        d = m.group(1).strip("'\"")
        return os.path.normpath(os.path.join(cwd or "/", os.path.expanduser(d)))
    return cwd or ""


def game_turns(path: str | Path, table_dir: str | Path, campaigns_dir: str | Path | None = None) -> set[str] | None:
    """Prompt keys of the turns in a session that ran game commands for this table (None = the whole session is
    played in the table dir)."""
    table_dir = os.path.normpath(str(table_dir))
    camp = os.path.normpath(str(campaigns_dir)) if campaigns_dir else os.path.join(table_dir, "campaigns")
    from .importers import prompt_text

    turns: set[str] = set()
    cur = None
    in_table = False
    try:
        fh = open(path, encoding="utf-8")  # raw-io: Claude Code session JSONL
    except OSError:
        return set()
    with fh:
        for line in fh:
            if '"tool_use"' not in line and '"type":"user"' not in line.replace(" ", ""):
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("cwd") and os.path.normpath(ev["cwd"]) == table_dir and ev.get("type") == "user":
                in_table = True
            if prompt_text(ev) is not None:
                cur = ev.get("promptId") or ev.get("uuid")
                continue
            if ev.get("type") != "assistant":
                continue
            for b in (ev.get("message") or {}).get("content") or []:
                if not isinstance(b, dict) or b.get("type") != "tool_use":
                    continue
                cmd = (b.get("input") or {}).get("command") or ""
                if not GAME_CMD.search(cmd) and camp not in cmd:
                    continue
                d = _cmd_dir(cmd, ev.get("cwd") or "")
                if os.path.normpath(d) == table_dir or d.startswith(table_dir + os.sep) or camp in cmd:
                    if cur:
                        turns.add(cur)
    return None if in_table else turns


def sweep(log: NarrationLog, table_dir: str | Path, days: float = 3.0, projects: str | Path | None = None,
          files: list[str] | None = None, dry_run: bool = False, window: int = 2) -> dict:
    """Append missing turns of recent sessions that played this table (also outside the table dir).
    A session played elsewhere contributes the turns from the first game-command turn's prompt to `window` turns
    after the last one (players talk between commands; dev chatter after the game is left out)."""
    projects = Path(projects or os.path.expanduser("~/.claude/projects"))
    cands = [Path(f) for f in files] if files else \
        [p for p in projects.glob("*/*.jsonl") if time.time() - p.stat().st_mtime < days * 86400]  # raw-io: Claude Code projects
    report = {"sessions": [], "added": 0}
    for p in sorted(cands, key=lambda x: x.stat().st_mtime):  # raw-io: Claude Code projects
        gt = game_turns(p, table_dir)
        if gt is not None and not gt:
            continue
        utts = drop_ooc(parse_claude_session(p))
        if gt:
            order = [u.turn for u in utts if u.speaker == "player"]
            idx = [i for i, t in enumerate(order) if t in gt]
            keep = set(order[idx[0]: idx[-1] + 1 + window]) if idx else set()
            utts = [u for u in utts if u.turn in keep]
        if dry_run:
            new = sum(1 for u in utts if u.key not in log.keys)
            report["sessions"].append({"file": str(p), "turns": len({u.turn for u in utts}), "new_utterances": new})
            continue
        r = add_utts(log, utts, via="sweep")
        report["sessions"].append({"file": str(p), "turns": len({u.turn for u in utts}), **r})
        report["added"] += r["added"]
    return report


# ------------------------------------------------------------------ voice table (advisory turn webhook, contract C2/C3)
def capture_turn(log: NarrationLog, turn: dict) -> dict:
    """One finished advisory turn {user, workspace, session_id, turn_id, prompt, answer, finished_at} -> the player's
    words (advisory's framing removed) + the GM reply, keyed like the Claude Code capture (p:<turn>, g:<turn>).
    An OOC / dev / meta turn is skipped; a repeated webhook adds nothing."""
    from ..agency import player_text
    from .log import sha

    prompt = player_text(turn.get("prompt") or "")
    answer = (turn.get("answer") or "").strip()
    if prompt and OOC_RE.match(prompt):
        return {"added": 0, "ooc": True}
    if answer.strip() == "[[quiet]]":
        answer = ""
    sid = str(turn.get("session_id") or "")
    tk = str(turn.get("turn_id") or sha(f"{sid}\0{prompt}\0{turn.get('finished_at', '')}", 20))
    ts = turn.get("finished_at") or now()
    if isinstance(ts, (int, float)):
        import datetime as _dt

        ts = _dt.datetime.fromtimestamp(ts / 1000 if ts > 1e11 else ts, _dt.timezone.utc).isoformat(timespec="seconds")
    src = {"type": "advisory", "session_id": sid, "turn_id": tk, "workspace": turn.get("workspace")}
    utts = []
    if prompt:
        utts.append(Utt("player", prompt, ts, key=f"p:{tk}", turn=tk, src=src))
    if answer:
        utts.append(Utt("gm", answer, ts, key=f"g:{tk}", turn=tk, src={**src, "turn": tk}))
    return add_utts(log, utts, via="webhook") if utts else {"added": 0}
