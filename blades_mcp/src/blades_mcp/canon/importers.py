"""Importers into the narration log (generalised from playtest/convert.py).

    claude-code session JSONL  ->  player prompts (verbatim), dice (🎲 lines / dice lists from tool results), and the
                                   full GM reply of each turn (all assistant text since the player prompt)
    chat export .md            ->  `## PLAYER` / `## GM` / `## DICE` / `## SYSTEM` blocks (convert.py format), or
                                   `**Player:**` / `Player:` / `User:` / `GM:` / `Assistant:` prefixed paragraphs
    plain .txt                 ->  the same prefixes; unprefixed text is one entry of --speaker (default gm)

Every utterance gets a stable dedupe key (prompt id / message uuid / tool_use id / content hash + occurrence), so a
re-import, an import of a forked session, or a sweep after hook capture adds nothing twice.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .log import NarrationLog, sha

SYSTEM_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
NOT_A_PROMPT = re.compile(r"^\s*(<task-notification>|<command-name>|<local-command-|<bash-input>|<bash-stdout>|"
                          r"\[Request interrupted|This session is being continued from a previous conversation|"
                          r"Caveat: The messages below were generated)", re.S)
DICE_LINE = re.compile(r"^\s*(?:[\w' ]{0,30}\s*)?\[\s*[1-6](?:\s*,\s*[1-6]){0,9}\s*\]\s*$")
DICE_EMOJI = "\U0001F3B2"
LOG_REF = re.compile(r"journal: log #(\d+(?:\.\d+)?)")


@dataclass
class Utt:
    speaker: str
    text: str
    ts: str = ""
    key: str = ""
    src: dict = field(default_factory=dict)
    turn: str = ""            # prompt key of the turn this belongs to (gm/dice)
    extra: dict = field(default_factory=dict)


def _blocks(content: Any) -> list[dict]:
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in content or [] if isinstance(b, dict)]


def prompt_text(ev: dict) -> str | None:
    """The player's verbatim prompt of a user event, or None when the event is not a real prompt."""
    if ev.get("type") != "user" or ev.get("isMeta") or ev.get("isCompactSummary") or ev.get("isSidechain"):
        return None
    content = (ev.get("message") or {}).get("content")
    bl = _blocks(content)
    if any(b.get("type") == "tool_result" for b in bl):
        return None
    text = "\n\n".join(b.get("text", "") for b in bl if b.get("type") == "text")
    text = SYSTEM_REMINDER.sub("", text).strip()
    if not text or NOT_A_PROMPT.match(text):
        return None
    return text


def result_text(b: dict) -> str:
    c = b.get("content")
    if isinstance(c, str):
        return c
    return "\n".join(x.get("text", "") for x in c or [] if isinstance(x, dict))


def dice_from_result(text: str) -> str | None:
    """🎲 lines of a blades command, or a bare dice list ([3, 5], 'consort [5]') from a dice-rolling command."""
    lines = [l.strip() for l in (text or "").splitlines() if l.strip()]
    em = [l for l in lines if l.lstrip("*_> ").startswith(DICE_EMOJI)]
    if em:
        return "\n".join(em)
    if lines and len(text) < 200 and all(DICE_LINE.match(l) for l in lines):
        return "\n".join(lines)
    return None


def parse_claude_session(path: str | Path, since: str | None = None, until: str | None = None,
                         lines: tuple[int, int] | None = None, dice: bool = True) -> list[Utt]:
    """Utterances of a Claude Code session JSONL, in order. since/until: ISO timestamps (prefix compare);
    lines: (first, last) 0-based line numbers, inclusive."""
    path = Path(path)
    out: list[Utt] = []
    gm: dict | None = None  # current GM turn buffer
    cur_prompt: dict | None = None
    tool_desc: dict[str, str] = {}

    def flush() -> None:
        nonlocal gm
        if gm and gm["texts"]:
            text = "\n\n".join(t.strip() for t in gm["texts"] if t.strip())
            if text:
                tk = gm["turn"]
                out.append(Utt("gm", text, gm["ts"], key=f"g:{tk}", turn=tk,
                               src={"type": "claude-code", "file": str(path), "session_id": gm["sid"],
                                    "uuid": gm["uuid"], "turn": tk}))
        gm = None

    try:
        raw = path.read_text(encoding="utf-8").splitlines()  # raw-io: import file
    except OSError:
        return out
    for i, line in enumerate(raw):
        if lines and not (lines[0] <= i <= lines[1]):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        ts = ev.get("timestamp") or ""
        if ev.get("type") not in ("user", "assistant") or ev.get("isSidechain"):
            continue
        in_range = not ((since and ts and ts < since) or (until and ts and ts > until))
        pt = prompt_text(ev)
        if pt is not None:
            flush()
            if not in_range:
                cur_prompt = None
                continue
            pkey = ev.get("promptId") or ev.get("uuid") or sha(ts + pt, 20)
            cur_prompt = {"key": pkey}
            out.append(Utt("player", pt, ts, key=f"p:{pkey}", turn=pkey,
                           src={"type": "claude-code", "file": str(path), "session_id": ev.get("sessionId"),
                                "uuid": ev.get("uuid"), "prompt_id": ev.get("promptId")}))
            continue
        if cur_prompt is None or not in_range:
            continue
        msg = ev.get("message") or {}
        if ev.get("type") == "assistant":
            for b in _blocks(msg.get("content")):
                if b.get("type") == "text" and b.get("text", "").strip():
                    if gm is None:
                        gm = {"texts": [], "ts": ts, "turn": cur_prompt["key"], "sid": ev.get("sessionId"),
                              "uuid": ev.get("uuid")}
                    gm["texts"].append(b["text"])
                elif b.get("type") == "tool_use":
                    inp = b.get("input") or {}
                    tool_desc[b.get("id", "")] = inp.get("description") or inp.get("command", "")[:80]
        elif ev.get("type") == "user" and dice:
            for b in _blocks(msg.get("content")):
                if b.get("type") != "tool_result":
                    continue
                txt = result_text(b)
                d = dice_from_result(txt)
                if not d:
                    continue
                tid = b.get("tool_use_id") or sha(ts + d, 16)
                extra = {}
                m = LOG_REF.search(txt)
                if m:
                    extra["log_ref"] = m.group(1)
                if tool_desc.get(tid) and DICE_EMOJI not in d:
                    extra["desc"] = tool_desc[tid][:120]
                out.append(Utt("dice", d, ts, key=f"d:{tid}", turn=cur_prompt["key"], extra=extra,
                               src={"type": "claude-code", "file": str(path), "session_id": ev.get("sessionId"),
                                    "tool_use_id": tid}))
    flush()
    return out


SPEAKER_WORDS = {"player": "player", "user": "player", "human": "player", "you": "player", "me": "player",
                 "gm": "gm", "assistant": "gm", "claude": "gm", "ai": "gm", "dm": "gm", "narrator": "gm",
                 "dice": "dice", "system": "system", "note": "system"}
HEADING = re.compile(r"^#{1,3}\s+(PLAYER|GM|DICE|SYSTEM|USER|ASSISTANT|HUMAN|CLAUDE)\s*$", re.I | re.M)
PREFIX = re.compile(r"^(?:\*\*)?(Player|User|Human|You|GM|DM|Assistant|Claude|AI|Narrator|Dice|System)(?:\*\*)?\s*:"
                    r"(?:\*\*)?\s?", re.I)


def parse_chat_text(text: str, default_speaker: str = "gm") -> list[tuple[str, str]]:
    """(speaker, text) pairs from a chat export (markdown headings, or Speaker: prefixes)."""
    text = text.replace("\r\n", "\n")
    if HEADING.search(text):
        parts = HEADING.split(text)
        out = []
        for j in range(1, len(parts) - 1, 2):
            sp = SPEAKER_WORDS.get(parts[j].lower(), "gm")
            body = parts[j + 1].strip()
            if body:
                out.append((sp, body))
        return out
    out: list[tuple[str, str]] = []
    cur_sp, buf = None, []
    for line in text.split("\n"):
        m = PREFIX.match(line)
        if m:
            if buf and "".join(buf).strip():
                out.append((cur_sp or default_speaker, "\n".join(buf).strip()))
            cur_sp, buf = SPEAKER_WORDS.get(m.group(1).lower(), default_speaker), [line[m.end():]]
        else:
            buf.append(line)
    if buf and "\n".join(buf).strip():
        out.append((cur_sp or default_speaker, "\n".join(buf).strip()))
    return out


def parse_chat_file(path: str | Path, default_speaker: str = "gm", turns: tuple[int, int] | None = None) -> list[Utt]:
    path = Path(path)
    pairs = parse_chat_text(path.read_text(encoding="utf-8", errors="replace"), default_speaker)  # raw-io: import file
    seen: dict[str, int] = {}
    out = []
    for n, (sp, body) in enumerate(pairs):
        h = sha(sp + "\0" + body, 20)
        k = seen.get(h, 0)
        seen[h] = k + 1
        if turns and not (turns[0] <= n + 1 <= turns[1]):
            continue
        out.append(Utt(sp, body, "", key=f"c:{h}:{k}",
                       src={"type": "chat-md" if path.suffix == ".md" else "text", "file": str(path), "pos": n + 1}))
    return out


def gm_turn_pieces(log: NarrationLog, turn_key: str) -> list[dict]:
    return [e for e in log.entries if e.get("speaker") == "gm" and (e.get("src") or {}).get("turn") == turn_key]


def add_utts(log: NarrationLog, utts: Iterable[Utt], session: int | None = None, via: str = "import") -> dict:
    """Append utterances that are not in the log yet. GM turns already captured in pieces (Stop hook) only get the
    missing remainder. Player prompts captured by the hook (prompt_id key) are matched by key."""
    added = skipped = 0
    first_id = last_id = None
    sess_map: dict[str, int] = {}
    for u in utts:
        src = {**u.src, "via": via}
        key = u.key
        if u.speaker == "gm" and u.turn:
            pieces = gm_turn_pieces(log, u.turn)
            if pieces:
                have = "\n\n".join(p["text"] for p in pieces)
                if u.text.strip() == have.strip() or have.strip().startswith(u.text.strip()):
                    skipped += 1
                    continue
                if u.text.startswith(have.rstrip()):
                    rest = u.text[len(have.rstrip()):].strip()
                    if not rest:
                        skipped += 1
                        continue
                    u = Utt("gm", rest, u.ts, turn=u.turn, src=u.src)
                    key = f"g:{u.turn}:part{len(pieces) + 1}"
                    src = {**src, "part": len(pieces) + 1}
                else:
                    skipped += 1  # captured text differs (a re-sent reply): keep what the player saw first
                    continue
        if key in log.keys:
            skipped += 1
            continue
        s = session
        if s is None:
            sid = u.src.get("session_id")
            if sid:
                s = sess_map.get(sid) or log.session_for(sid)
            if s is None:
                s = sess_map.get(sid or "_") or log.next_session()
            sess_map[sid or "_"] = s
        e = log.append(u.speaker, u.text, session=s, ts=u.ts or None, src=src, key=key, extra=u.extra or None)
        if e:
            added += 1
            first_id = first_id or e["id"]
            last_id = e["id"]
        else:
            skipped += 1
    return {"added": added, "skipped": skipped, "first": first_id, "last": last_id}


def import_file(log: NarrationLog, path: str | Path, session: int | None = None, since: str | None = None,
                until: str | None = None, lines: tuple[int, int] | None = None, speaker: str = "gm",
                turns: tuple[int, int] | None = None) -> dict:
    path = Path(path)
    if path.suffix == ".jsonl":
        utts = parse_claude_session(path, since, until, lines)
        if turns:
            # turns = player-prompt numbers (1-based) of the selected range, with their GM replies and dice
            keep, n = [], 0
            for u in utts:
                if u.speaker == "player":
                    n += 1
                if turns[0] <= n <= turns[1]:
                    keep.append(u)
            utts = keep
    else:
        utts = parse_chat_file(path, speaker, turns)
    log.init()
    res = add_utts(log, utts, session=session)
    res["file"] = str(path)
    res["utterances"] = len(utts)
    return res
