"""Claude Code hooks for the CLI variant (no MCP). Deterministic: regex + heuristics, no LLM calls.

    python -m blades_mcp.cchooks <session_start|prompt|post_write|post_bash|stop>   (hook JSON on stdin)

session_start / prompt  inject `blades brief` (+ the cheat-sheet) as additionalContext, once per session.
post_write              a hand edit of a campaign file (state.json, log.jsonl, transcript.md, status.md)
                        -> `blades lint --fix` on that campaign; fixes/errors go back as additionalContext.
post_bash               after a `blades ...` / `just ...` command: run the session reader.
stop                    run the session reader once more (prose of the last turn).

Session reader: reads the Claude Code session JSONL (`transcript_path` in the hook input) from where it stopped
last time, and
  - journals the assistant's narrative prose into campaigns/<name>/transcript.md (fills a pending roll's
    placeholder if there is one, else a '### Narration' entry tagged with the current log #);
  - flags dice-looking lists ([3, 5]) that match no logged roll ("unlogged roll");
  - suggests `blades note npc` for capitalised names used twice that the campaign does not know.
Notes are returned as additionalContext and queued for the next tool response (shown once as reminders).
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

CAMPAIGN_FILES = ("state.json", "log.jsonl", "transcript.md", "status.md", "narration.jsonl")
BLADES_CMD = re.compile(r"(^|[\s;&|(`])(blades|just)(\s|$)")
META = re.compile(r"^(let me|let's|i'll|i will|i'm going|i am going|now (i|let|we)|next,? (i|let)|first,? (i|let)|"
                   r"ok(ay)?\b|great\b|good\b|perfect\b|done\b|alright\b|the (tool|mcp|cli|command|campaign is)|"
                   r"running|calling|checking|looking at|here'?s (the|a) (summary|report))", re.I)
DICE_LIST = re.compile(r"\[(\s*[1-6](?:\s*,\s*[1-6]){0,9}\s*)\]")
NAME = re.compile(r"\b([A-Z][a-z]{2,}(?:\s+(?:of\s+)?[A-Z][a-z]{2,}){0,2})\b")
# bookkeeping chatter only: stress "5/9", arrows "7 → 5" and the word "hook" are fine inside story prose
CHATTER = re.compile(r"\blog #\d|\[blades\b|\bblades (roll|resist|note|score|advance|consequence)\b|"
                     r"\b(tool call|mcp__|placeholder|narration pending)", re.I)
LIST_LINE = re.compile(r"^\s*([-*+]\s|\d+[.)]\s|\|)")
STOP_WORDS = set("""The This That These Those There Then When Where What Which While With Without Your You They Their
Them She Her His Him He It Its And But For Not Now Once Our Out Over Under After Before Again Also Even Still Just
Yes No Let Here One Two Three Four Five Six Seven Eight Nine Ten Every Each Some Someone Something Nothing Nobody
Somewhere Across Into Above Below Behind Beyond Inside Outside Downtime Score Session Heat Rep Coin Stress Trauma Harm
Position Effect Risky Desperate Controlled Partial Success Crit Failure Fail Engagement Entanglement Payoff Flashback
Duskwall Doskvol Blades Dark Lurk Leech Cutter Hound Slide Spider Whisper Smugglers Shadow Fortitude Clock Clocks
Insight Prowess Resolve Hunt Study Survey Tinker Finesse Prowl Skirmish Wreck Attune Command Consort Sway Monday
Tuesday Wednesday Thursday Friday Saturday Sunday Chapter Scene Act Day Night Morning Evening GM PC NPC""".split())
MIN_PARA = 80


def _store():
    from .store import CampaignStore

    return CampaignStore()


def _campaign(store) -> str | None:
    name = os.environ.get("BLADES_CAMPAIGN")
    if name:
        return name if store.exists(name) else None
    names = store.list()
    return names[0] if len(names) == 1 else None


GM_ONLY = "[GM-only, never mention to the player]"


def _out(event: str, context: str) -> dict:
    if not context:
        return {}
    if not context.startswith(GM_ONLY):
        context = f"{GM_ONLY} " + context
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}}


def playing() -> bool:
    """round 15: the session was launched for play (`just play` / `just resume` set BLADES_PLAY=1). Only then is
    anything saved (narration capture, prose journaling). A plain `claude` in the table dir is a dev session."""
    return os.environ.get("BLADES_PLAY", "") not in ("", "0", "false", "no")


NOT_PLAYING = ("[GM-only] This session was NOT started with `just play` / `just resume`, so nothing in it is saved to "
               "the campaign's story (narration, journal). Fine for development. If the user wants to PLAY, tell them "
               "in one line: exit, then `just play` (fresh) or `just resume {sid}` (keep this conversation).")


def _canon(kind: str, inp: dict, turn: dict | None = None) -> str:
    """Round 14 canon hooks (narration capture, errata, injection, compaction). Inert without a narration log or
    outside a play launch; never raises."""
    if not playing():
        return NOT_PLAYING.format(sid=inp.get("session_id") or "<session-id>") if kind == "session_start" else ""
    try:
        store = _store()
        name = _campaign(store)
        if not name:
            return ""
        from .canon import hooks as ch

        if kind == "prompt":
            return ch.on_prompt(store, name, inp)
        if kind == "stop":
            ch.on_stop(store, name, inp, turn)
        elif kind == "session_start":
            return ch.on_session_start(store, name, inp)
        elif kind == "precompact":
            ch.on_precompact(store, name, inp)
    except Exception as e:  # noqa: BLE001
        return f"(canon hook {kind} failed: {e})" if os.environ.get("BLADES_HOOK_DEBUG") else ""
    return ""


def _with(out: dict, event: str, extra: str) -> dict:
    """Add canon context to a hook result."""
    if not extra:
        return out
    if not out:
        return _out(event, extra)
    hso = out.setdefault("hookSpecificOutput", {"hookEventName": event})
    hso["additionalContext"] = (hso.get("additionalContext", "") + "\n" + extra).strip()
    return out


# ------------------------------------------------------------------ brief
def brief_context(store, name: str, with_help: bool = True) -> str:
    from .bcli import HELP, run

    code, text = run(["-c", name, "brief"], store=store)
    parts = [f"[blades] campaign '{name}' (injected by hook; no need to call `blades brief`):", text]
    f = _feat(store, name)
    voice = ("ON: you may give the PCs short lines and small in-character actions to tell a whole scene; choices, "
             "rolls and spending stay the player's" if f.get("gm_voices_pcs", True) else
             "OFF: never voice or move a PC (rules 1-2 of the player's hands, strictly)")
    parts.append(f"[GM-only] Table settings: PC voice {voice}. Roll guard {f.get('player_roll_guard', 'block')} "
                 "(a roll the player didn't pick is stopped). The player changes them: just voice on|off, just guard "
                 "block|warn|off.")
    if with_help:
        parts += ["", HELP]
    return "\n".join(parts)


def on_session_start(inp: dict, event: str = "SessionStart") -> dict:
    extra = _canon("prompt" if event == "UserPromptSubmit" else "session_start", inp)
    return _with(_session_start(inp, event), event, extra)


def _session_start(inp: dict, event: str = "SessionStart") -> dict:
    store = _store()
    name = _campaign(store)
    if not name:
        return {}
    st = _hook_state(store, name)
    sid = inp.get("session_id") or ""
    if st.get("brief_session") == sid and sid and not (event == "SessionStart" and inp.get("source") == "compact"):
        pend = st.pop("next_context", []) if event == "UserPromptSubmit" else []
        if pend:
            _save_hook_state(store, name, st)
            return _out(event, "[blades] fix quietly before narrating: " + "; ".join(pend))
        return {}
    st["brief_session"] = sid
    _save_hook_state(store, name, st)
    return _out(event, brief_context(store, name, os.environ.get("BLADES_HOOK_HELP", "1") != "0"))


# ------------------------------------------------------------------ lint on hand edits
def on_post_write(inp: dict) -> dict:
    path = (inp.get("tool_input") or {}).get("file_path") or (inp.get("tool_input") or {}).get("path") or ""
    if not path:
        return {}
    p = Path(path)
    cdir = p.parent.parent if p.name == "narration.jsonl" else p.parent
    from .storage import space_for_dir

    if p.name not in CAMPAIGN_FILES or not space_for_dir(cdir).exists("state.json"):
        return {}
    from .lint import lint_campaign

    rep = lint_campaign(cdir, fix=True)
    if not rep["fixed"] and not rep["errors"]:
        return {}
    msg = f"[blades lint --fix] after your edit of {p.name}:\n{rep['text']}"
    if rep["errors"]:
        msg += "\nFix the errors (prefer `blades adjust ...` over hand edits of state.json)."
    return _out("PostToolUse", msg)


# ------------------------------------------------------------------ session reader
def _hook_state(store, name: str) -> dict:
    return store.space(name).hook_state()


def _save_hook_state(store, name: str, st: dict) -> None:
    store.space(name).save_hook_state(st)


def read_session(path: str, start: int) -> tuple[list[tuple], int]:
    """Events from line `start` on: ('text', msg_id, text) | ('tool', msg_id, tool_use_id, command) |
    ('result', tool_use_id, text). Returns (events, new line count)."""
    events: list[tuple] = []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()  # raw-io: Claude Code session JSONL
    except OSError:
        return [], start
    for line in lines[start:]:
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        msg = ev.get("message") or {}
        content = msg.get("content")
        if ev.get("type") == "assistant":
            mid = msg.get("id") or ev.get("uuid") or ""
            if isinstance(content, str):
                events.append(("text", mid, content))
                continue
            for b in content or []:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text" and b.get("text"):
                    events.append(("text", mid, b["text"]))
                elif b.get("type") == "tool_use":
                    events.append(("tool", mid, b.get("id"), (b.get("input") or {}).get("command", "")))
        elif ev.get("type") == "user" and isinstance(content, list):
            for b in content:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    c = b.get("content")
                    txt = c if isinstance(c, str) else " ".join(x.get("text", "") for x in c or [] if isinstance(x, dict))
                    events.append(("result", b.get("tool_use_id"), txt))
    return events, len(lines)


LOG_REF = re.compile(r"journal: log #(\d+)(?![\d.])(?! \()")


def log_of(output: Any) -> int | None:
    """The single journal entry a command created ('journal: log #N'); None if none or several."""
    text = output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)
    text = text.replace("\\n", "\n")
    refs = LOG_REF.findall(text)
    if "entries)" in text or len(set(refs)) != 1:
        return None
    return int(refs[0])


def attribute(events: list[tuple], hs: dict, final: bool) -> list[tuple[str | None, str]]:
    """Assign assistant text to the roll it narrates.
    - text in the same assistant message as a tool_use belongs to that tool;
    - text in a message without a tool_use (after a result) belongs to the previous tool;
    - text before any tool, or still buffered at Stop with no previous tool, belongs to nobody (Narration entry).
    Unresolved text of the newest message stays buffered in hook_state until its message is known."""
    buf = hs.setdefault("buffer", [])
    msg_tool = hs.setdefault("msg_tool", {})
    logs = hs.setdefault("tool_logs", {})
    out: list[tuple[str | None, str]] = []
    for ev in events:
        if ev[0] == "tool":
            _, mid, tid, cmd = ev
            for b in buf:
                out.append((tid if b["msg"] == mid else hs.get("last_tool"), b["text"]))
            buf.clear()
            msg_tool[mid] = tid
            hs["last_tool"] = tid
            if not BLADES_CMD.search(cmd or ""):
                logs.setdefault(tid, None)
        elif ev[0] == "text":
            _, mid, text = ev
            if mid in msg_tool:
                out.append((msg_tool[mid], text))
            else:
                buf.append({"msg": mid, "text": text})
        elif ev[0] == "result":
            _, tid, text = ev
            if logs.get(tid) is None and tid not in logs:
                logs[tid] = log_of(text)
            # text after this result (new message) belongs to this tool: flush older buffered text first
            for b in buf:
                out.append((hs.get("last_tool"), b["text"]))
            buf.clear()
    if final:
        for b in buf:
            out.append((hs.get("last_tool"), b["text"]))
        buf.clear()
    for k in list(msg_tool)[:-50]:
        msg_tool.pop(k, None)
    for k in list(logs)[:-200]:
        logs.pop(k, None)
    return out


def narrative(texts: list[str]) -> list[str]:
    """Paragraphs that read like story prose (not tool chatter, code or command lists)."""
    out = []
    for t in texts:
        t = re.sub(r"```.*?```", "", t, flags=re.S)
        for para in re.split(r"\n\s*\n", t):
            # a copied 🎲 line is the dice, not chatter: drop that line, keep the prose around it
            p = "\n".join(l for l in para.split("\n") if not l.strip().lstrip("*_> ").startswith("\U0001F3B2")).strip()
            if len(p) < MIN_PARA or META.match(p):
                continue
            if re.match(r"^(\$ |blades |just |\||- `|`)", p):
                continue
            if p.count("`") >= 2 or CHATTER.search(p):  # inline code, bookkeeping chatter
                continue
            lines = [l for l in p.split("\n") if l.strip()]
            if sum(1 for l in lines if LIST_LINE.match(l)) * 2 >= len(lines):  # stat/option lists, tables
                continue
            out.append(p)
    return out


def logged_dice(store, name: str) -> set[tuple[int, ...]]:
    seen: set[tuple[int, ...]] = set()
    for ev in store.read_log(name, 100000):
        for k in ("dice", "manual_dice"):
            d = ev.get(k)
            if isinstance(d, list) and d and all(isinstance(x, int) for x in d):
                seen.add(tuple(d))
        for r in (ev.get("rolls") or {}).values() if isinstance(ev.get("rolls"), dict) else []:
            if isinstance(r, dict) and isinstance(r.get("dice"), list):
                seen.add(tuple(r["dice"]))
    return seen


def _sub_multiset(small: tuple, big: tuple) -> bool:
    rest = list(big)
    for x in small:
        if x not in rest:
            return False
        rest.remove(x)
    return True


def unlogged_rolls(store, name: str, texts: list[str], outputs: list[str] | None = None) -> list[str]:
    """Dice lists in the GM's text that match no logged roll. Dice shown in this turn's tool outputs count as
    logged, and so does any part of them (a push die [2] out of [5, 1, 2, 2], a resist die of a consequence)."""
    seen = logged_dice(store, name)
    turn = [tuple(int(x) for x in re.findall(r"[1-6]", m.group(1)))
            for o in outputs or [] for m in DICE_LIST.finditer(o or "")]
    seen |= set(turn)
    out = []
    for t in texts:
        for m in DICE_LIST.finditer(t):
            dice = tuple(int(x) for x in re.findall(r"[1-6]", m.group(1)))
            if dice in seen or any(_sub_multiset(dice, d) for d in turn):
                continue
            out.append(m.group(0))
    return list(dict.fromkeys(out))


def unknown_names(state: dict, paras: list[str]) -> list[str]:
    known = json.dumps(state, ensure_ascii=False).lower()
    counts: dict[str, int] = {}
    for p in paras:
        for m in NAME.finditer(p):
            n = m.group(1)
            words = n.split()
            if words[0] in STOP_WORDS:
                words = words[1:]
            n = " ".join(w for w in words)
            if not n or n in STOP_WORDS or n.lower() in known or all(w.lower() in known for w in n.split()):
                continue
            counts[n] = counts.get(n, 0) + 1
    return [n for n, c in sorted(counts.items(), key=lambda x: -x[1]) if c >= 2][:3]


def _entries_for(store, name: str, log: int) -> int:
    raw = store.read_journal(name)
    if raw is None:
        return 0
    return sum(1 for l in raw.splitlines()
               if l.startswith("###") and f"(log #{log}," in l and "undone" not in l)


def pending_since_prose(store, name: str) -> list[str]:
    """Log refs of roll entries still holding a narration placeholder that come after the last entry with prose
    (the rolls this new prose most likely narrates)."""
    from .store import PLACEHOLDER_PREFIX
    raw = store.read_journal(name)
    if raw is None:
        return []
    entries: list[tuple[str | None, bool, bool]] = []  # (ref, pending, has_prose)
    ref, pend, prose = None, False, False
    for l in raw.split("\n") + ["### <end>"]:
        if l.startswith("###"):
            if ref is not None or pend or prose:
                entries.append((ref, pend, prose))
            m = re.search(r"\(log #([\d.]+),", l)
            ref = m.group(1) if m and "undone" not in l else None
            pend, prose = False, False
        elif l.startswith(PLACEHOLDER_PREFIX):
            pend = True
        elif l.strip() and not l.startswith(">") and not l.startswith("_(") and not l.startswith("# "):
            prose = True
    out: list[str] = []
    for ref, pend, prose in reversed(entries):
        if pend and ref:
            out.append(ref)
        elif prose:
            break
    return out[::-1]


def link_prose(store, name: str, prose: str) -> str | None:
    """Put prose into the pending roll entries it follows instead of a separate Narration entry.
    The newest pending entry gets the prose; older pending entries in the same run point to it."""
    refs = pending_since_prose(store, name)
    if not refs or any("." in r for r in refs):  # batch items (log #N.k) are per-PC beats: don't guess
        return None
    if not refs:
        return None
    store.fill_narration(name, refs[-1], prose)
    if len(refs) > 1:
        from .store import PLACEHOLDER_PREFIX
        lines, cur = (store.read_journal(name) or "").split("\n"), None
        for i, l in enumerate(lines):
            if l.startswith("###"):
                m = re.search(r"\(log #([\d.]+),", l)
                cur = m.group(1) if m else None
            elif cur in refs[:-1] and l.startswith(PLACEHOLDER_PREFIX):
                lines[i] = f"_(narrated with log #{refs[-1]})_"
        store.write_journal(name, "\n".join(lines))
    return refs[-1]


def session_reader(inp: dict, event: str) -> dict:
    if not playing():  # round 15: a dev session journals nothing
        return {}
    store = _store()
    name = _campaign(store)
    path = inp.get("transcript_path")
    if not name or not path:
        return {}
    hs = _hook_state(store, name)
    if hs.get("transcript") != path:
        hs = {k: v for k, v in hs.items() if k == "brief_session"}
    start = hs.get("offset", 0)
    tid = inp.get("tool_use_id")
    if tid and event == "PostToolUse":
        hs.setdefault("tool_logs", {})[tid] = log_of(inp.get("tool_response"))
    events, end = read_session(path, start)
    hs.update(transcript=path, offset=end)
    from .agency import last_exchange
    from .canon.capture import OOC_RE

    if OOC_RE.match(last_exchange(path)[0] or ""):  # round 15: an OOC / dev turn is not story: journal nothing
        _save_hook_state(store, name, hs)
        return {}
    pairs = attribute(events, hs, final=(event == "Stop"))
    texts = [e[2] for e in events if e[0] == "text"]
    notes: list[str] = []
    done: list[str] = []
    groups: dict[Any, list[str]] = {}
    order: list[Any] = []
    for t, text in pairs:
        if t not in groups:
            groups[t] = []
            order.append(t)
        groups[t].append(text)
    all_paras: list[str] = []
    for t in order:
        have = store.read_journal(name) or ""
        paras = [p for p in narrative(groups[t]) if p[:60] not in have]
        if not paras:
            continue
        all_paras += paras
        prose = "\n\n".join(paras)
        log = hs.get("tool_logs", {}).get(t) if t else None
        if log is not None and _entries_for(store, name, log) == 1:
            store.fill_narration(name, log, prose)
            done.append(f"journaled {len(paras)} paragraph(s) into the entry of log #{log}")
        elif (linked := link_prose(store, name, prose)) is not None:
            done.append(f"journaled {len(paras)} paragraph(s) into the pending entry of log #{linked}")
        else:
            ref = store.append_journal(name, prose, "Narration")
            done.append(f"journaled {len(paras)} paragraph(s) as narration (log #{ref['log_ref']})")
    bad = unlogged_rolls(store, name, texts)
    if bad:
        notes.append(f"Unlogged roll(s) in your prose: {', '.join(bad[:5])} match no logged dice. Roll through "
                     "`blades roll/resist/fortune` (or --dice for physical dice) so the numbers are tracked.")
    names = unknown_names(store.load(name), all_paras)
    if names:
        notes.append("New names not in the campaign: " + ", ".join(names)
                     + ". Record them: blades note npc \"<Name>\" \"<who they are>\".")
    _save_hook_state(store, name, hs)
    if notes:
        recent = store.load_recent(name)
        recent.setdefault("pending_notes", []).extend(f"{GM_ONLY} {n}" for n in notes)
        store.save_recent(name, recent)
    msg = "\n".join(([f"[blades hook] {d}" for d in done]) + [f"[blades hook] {n}" for n in notes])
    if event == "Stop":
        return {}  # nothing to show after the last turn; notes are queued for the next tool response
    return _out(event, msg)


def _feat(store, name: str) -> dict:
    from . import data as gamedata
    from . import features as feats

    try:
        return feats.resolve(gamedata.load("rules").get("features"),
                             (store.load(name).get("config") or {}).get("features"))
    except Exception:  # noqa: BLE001
        return feats.resolve()


def voice_block(store, name: str, inp: dict) -> dict:
    """round 15: with gm_voices_pcs off, a reply that puts quoted words in a PC's mouth is blocked once."""
    if inp.get("stop_hook_active") or _feat(store, name).get("gm_voices_pcs", True):
        return {}
    from .agency import last_exchange, pc_names, pc_speech

    prompt, _prev, cur = last_exchange(inp.get("transcript_path"))
    hits = pc_speech(cur, pc_names(store.load(name)), prompt)
    if not hits:
        return {}
    return {"decision": "block", "reason": f"{GM_ONLY} The player's hands: PC voice is OFF at this table, and you gave "
            f"a PC words the player didn't say: {'; '.join(repr(h) for h in hits[:3])}. Cut them (and any PC action "
            "the player didn't state); ask instead (\"What does Ash say?\"). Then re-send your complete reply."}


def praise_nudge(store, name: str, inp: dict) -> None:
    """round 16: a reply that praises / confirms the player's guess queues a GM-only note (praise.py)."""
    if not playing() or inp.get("stop_hook_active"):
        return
    from .agency import last_exchange
    from .canon.capture import OOC_RE
    from .praise import queue

    try:
        prompt, _prev, cur = last_exchange(inp.get("transcript_path"))
    except Exception:  # noqa: BLE001
        return
    if cur and not OOC_RE.match(prompt or ""):
        queue(store, name, "\n\n".join(cur))


def on_stop(inp: dict) -> dict:
    out = session_reader(inp, "Stop")
    _canon("stop", inp)
    store = _store()
    name = _campaign(store)
    if name:
        praise_nudge(store, name, inp)
        vb = voice_block(store, name, inp)
        if vb:
            return vb
    return out


def on_pre_bash(inp: dict) -> dict:
    """round 15 roll guard (PreToolUse Bash): a dice command the player did not pick is stopped before it runs
    (player_roll_guard=block) or let through with a quiet note (warn)."""
    cmd = (inp.get("tool_input") or {}).get("command") or ""
    if not BLADES_CMD.search(cmd):
        return {}
    store = _store()
    name = _campaign(store)
    if not name:
        return {}
    mode = _feat(store, name).get("player_roll_guard", "block")
    if mode == "off":
        return {}
    from .agency import describe, last_exchange, unpicked

    prompt, prev, _cur = last_exchange(inp.get("transcript_path"))
    if not prompt:
        return {}
    bad = unpicked(cmd, prompt, prev)
    if not bad:
        return {}
    what = ", ".join(describe(m) for m in bad[:3])
    if mode == "warn":
        recent = store.load_recent(name)
        recent.setdefault("pending_notes", []).append(
            f"{GM_ONLY} You rolled {what} before the player picked it. Next time offer the roll and wait.")
        store.save_recent(name, recent)
        return {}
    prefix = os.environ.get("BLADES_CLI_PREFIX", "just")
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse", "permissionDecision": "deny",
        "permissionDecisionReason": (
            f"{GM_ONLY} The player's hands: the player hasn't picked {what}. Nothing was rolled. Stop here: give the "
            "situation, then offer the roll as options (action, dice, position/effect, what's at stake; resist / "
            "armor / accept for a consequence; the activity for downtime) and wait for their pick. If you think their "
            "message already meant it, confirm in one line (\"Prowl, 3d risky?\") and roll after their yes. (A "
            "table setting the player controls: "
            f"`{prefix} guard warn|off`.)")}}


TABLE_HINT_MIN_GAP = 20 * 60


def on_table_guard(inp: dict) -> dict:
    """round 15: hooks of the project dir ABOVE a table. Playing from there runs with none of the table's hooks
    (no narration capture, no roll guard, no canon checks). Say so to the player, once per session, when the
    session starts and when a table command (`just ...` / `blades ...`) runs."""
    import time

    table = os.environ.get("BLADES_TABLE_DIR", "")
    if not table:
        return {}
    cwd = os.path.abspath(inp.get("cwd") or os.getcwd())
    if cwd == os.path.abspath(table) or cwd.startswith(os.path.abspath(table) + os.sep):
        return {}
    event = inp.get("hook_event_name") or "PostToolUse"
    if event == "PostToolUse":
        cmd = (inp.get("tool_input") or {}).get("command") or ""
        if not (BLADES_CMD.search(cmd) and ("table" in cmd or "BLADES" in cmd or re.search(
                r"\bjust (roll|resist|brief|downtime|score|consequence|fortune|recall|ledger|dossier)\b", cmd))):
            return {}
    marker = Path(os.environ.get("TMPDIR", "/tmp")) / f"blades_table_guard_{inp.get('session_id', 'x')}"
    try:
        last = marker.stat().st_mtime  # raw-io: tmp marker
    except OSError:
        last = 0
    if event != "SessionStart" and time.time() - last < TABLE_HINT_MIN_GAP:
        return {}
    try:
        marker.touch()  # raw-io: tmp marker
    except OSError:
        pass
    sid = inp.get("session_id") or "<session-id>"
    msg = (f"[blades table guard - tell the player in one short out-of-game line, once] This session runs in {cwd}, "
           f"not at the table ({table}), so the table's hooks are OFF here: no narration capture, no roll guard, no "
           f"canon checks. To play, exit and run `cd {table} && just play` (fresh session), or continue THIS conversation "
           f"at the table with `cd {table} && just resume {sid}`.")
    if event == "SessionStart":
        msg = ("[blades table guard] If the user wants to PLAY the Blades campaign in this session, first tell them in "
               f"one line: the table's hooks only run when Claude starts in {table}; exit and run `cd {table} && just play`"
               f" (or `cd {table} && just resume {sid}` to keep this conversation). For development work, ignore this.")
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": msg}}


def on_precompact(inp: dict) -> dict:
    """PreCompact: save the verbatim turns of this session into the narration log before the context is compacted."""
    _canon("precompact", inp)
    return {}


def on_post_bash(inp: dict) -> dict:
    cmd = (inp.get("tool_input") or {}).get("command") or ""
    if not BLADES_CMD.search(cmd):
        return {}
    return session_reader(inp, "PostToolUse")


# ------------------------------------------------------------------ round 8 (opt-in): enforcing Stop, ambient prompt
# a stated, past-tense outcome (not an offer like "the roll is Skirmish" or "push the roll for +1d | 2 stress")
ROLL_CLAIM = re.compile(r"\U0001F3B2|\brol(?:ls|led)\s+(?:a |an )?[1-6]\b|\b(?:comes?|came) up\s+(?:a )?[1-6]\b|"
                        r"\b(?:partial success|full success|critical success|clean success)\b|"
                        r"\b(?:clears?|cleared|sheds?) \d+ stress\b|\bover-?indulged\b|"
                        r"\+\d+ (?:ticks?|segments?)\b|\bheat (?:drops|fell|falls) (?:by|to) \d", re.I)
# every command that rolls or resolves dice: rolls, resists (incl. a pending consequence), payoff (entanglement),
# entanglement, fortune, push/amend, engagement, downtime activities
ROLL_CMD = re.compile(r"\b(roll|resist|fortune|group|downtime|harm|consequence|payoff|entanglement|amend|score\s+start|"
                      r"action_roll|fortune_roll|group_action|session_end)\b")
RECAP = re.compile(r"\b(recap|wrap(?:ped)?[- ]up|report\.md|final numbers|so far|previously|summary|status\.md|"
                   r"session is (?:wrapped|over|saved)|this session|last session|unsure items)\b", re.I)
LOG_NUM = re.compile(r"#(\d+(?:\.\d+)?)")
LOG_GROUP = re.compile(r"log ((?:#\d+(?:\.\d+)?[ ,]*)+)")
# outcomes stated in chat (incl. downtime) - each needs a dice line next to it
OUTCOME = re.compile(r"\b(?:partial success|full success|critical(?: success)?|clean success|"
                     r"clears? \d+ stress|cleared \d+ stress|over-?indulge[sd]?|ticks? (?:the |a )?[\w' -]{0,30}?(?:by |\+)\d|"
                     r"\+\d+ (?:ticks?|segments?)|heat (?:drops|falls) (?:by|to) \d|project (?:advances|moves))", re.I)
DICE_SHOWN = re.compile(r"\U0001F3B2|\brol(?:ls?|led) (?:a |an )?[1-6]\b|\[\s*[1-6](?:\s*,\s*[1-6])*\s*\]|\b[1-6](?:\s*,\s*[1-6])+\b")
LINT_IGNORE = ("status.md", "canonical", "blank line")


def _is_prompt(ev: dict) -> bool:
    if ev.get("type") != "user" or ev.get("isMeta"):
        return False
    c = (ev.get("message") or {}).get("content")
    if isinstance(c, str):
        return bool(c.strip())
    return isinstance(c, list) and any(isinstance(b, dict) and b.get("type") == "text" for b in c) \
        and not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c)


def current_turn(path: str) -> dict:
    """Assistant texts, tool commands (Bash command or MCP tool name) and tool outputs since the last player prompt."""
    turn: dict[str, list] = {"texts": [], "cmds": [], "outputs": []}
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()  # raw-io: Claude Code session JSONL
    except OSError:
        return turn
    for line in lines:
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if _is_prompt(ev):
            turn = {"texts": [], "cmds": [], "outputs": []}
            continue
        content = (ev.get("message") or {}).get("content")
        if ev.get("type") == "assistant":
            if isinstance(content, str):
                turn["texts"].append(content)
                continue
            for b in content or []:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "text":
                    turn["texts"].append(b.get("text", ""))
                elif b.get("type") == "tool_use":
                    inp = b.get("input") or {}
                    turn["cmds"].append(inp.get("command") or b.get("name", ""))
        elif ev.get("type") == "user" and isinstance(content, list):
            for b in content:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    c = b.get("content")
                    turn["outputs"].append(c if isinstance(c, str) else
                                           " ".join(x.get("text", "") for x in c or [] if isinstance(x, dict)))
    return turn


def is_recap(text: str) -> bool:
    return bool(RECAP.search(text or ""))


def enforce_split(store, name: str, turn: dict) -> tuple[list[str], list[str]]:
    """(blocking, context) findings for the turn. Only two things block: dice in the text that match no logged
    roll, and an outcome narrated with zero roll commands this turn (recaps excepted). Everything else (pending
    narration, dice not shown, lint) is context for the next prompt, never a block."""
    prefix = os.environ.get("BLADES_CLI_PREFIX", "just")
    block: list[str] = []
    ctx: list[str] = []
    bad = unlogged_rolls(store, name, turn["texts"], turn.get("outputs"))
    if bad:
        block.append(f"dice {', '.join(bad[:3])} in your text match no logged roll: roll it with `{prefix} roll ...` "
                     "(or --dice for physical dice), or remove the numbers")
    rolled = any(ROLL_CMD.search(c or "") for c in turn["cmds"])
    claims = [t for t in turn["texts"] if ROLL_CLAIM.search(t or "") and not is_recap(t)]
    if not rolled and not bad and claims:
        block.append(f"you narrated a roll outcome but made no roll this turn: log it with `{prefix} roll <pc> <action> ...`"
                     f" (downtime: `{prefix} downtime <pc> <activity>`)")
    elif rolled and not bad:
        said = " ".join(t for t in turn["texts"] if not is_recap(t))
        if OUTCOME.search(said) and not DICE_SHOWN.search(said):
            ctx.append("you stated outcomes but showed no dice: put the dice next to each outcome "
                       "(e.g. 'Ash indulges [4] - clears 4 stress')")
    out = ctx
    text = store.read_journal(name)
    if text is not None:
        logs = sorted({n for o in turn["outputs"] for g in LOG_GROUP.findall(o or "") for n in LOG_NUM.findall(g)},
                      key=lambda x: [int(p) for p in x.split(".")])
        pending = []
        for n in logs:
            for sec in re.split(r"^### ", text, flags=re.M)[1:]:
                head = sec.split("\n", 1)[0]
                if f"(log #{n}," in head and "undone" not in head and "_(narration pending" in sec:
                    pending.append(n)
                    break
        if pending:
            out.append("fill narration for " + ", ".join(f"log #{n}" for n in pending)
                       + f" (`{prefix} journal fill <N> \"...\"`, a full paragraph each)")
    from .lint import lint_campaign

    errs = [e for e in lint_campaign(store.dir(name))["errors"] if not any(x in e for x in LINT_IGNORE)]
    if errs:
        out.append("lint: " + "; ".join(errs[:2]) + f" (fix with `{prefix} adjust ...` or `{prefix} lint --fix`)")
    return block, ctx


def enforce_findings(store, name: str, turn: dict) -> list[str]:
    block, ctx = enforce_split(store, name, turn)
    return block + ctx


def on_stop_enforce(inp: dict) -> dict:
    """Stop hook that blocks once per turn when the bookkeeping is incomplete (journals prose like `stop` too)."""
    session_reader(inp, "Stop")
    _canon("stop", inp)
    if inp.get("stop_hook_active"):
        return {}  # already blocked once this turn: never loop
    store = _store()
    name = _campaign(store)
    path = inp.get("transcript_path")
    if not name or not path:
        return {}
    praise_nudge(store, name, inp)
    vb = voice_block(store, name, inp)
    if vb:
        return vb
    block, ctx = enforce_split(store, name, current_turn(path))
    hs = _hook_state(store, name)
    if ctx:
        # non-blocking: shown on the next player prompt and in the next tool response
        hs["next_context"] = list(dict.fromkeys(hs.get("next_context", []) + ctx))[-4:]
        recent = store.load_recent(name)
        recent.setdefault("pending_notes", []).extend(f"{GM_ONLY} {c}" for c in ctx)
        store.save_recent(name, recent)
    if not block:
        _save_hook_state(store, name, hs)
        return {}
    hs["enforce_blocks"] = hs.get("enforce_blocks", 0) + 1
    _save_hook_state(store, name, hs)
    return {"decision": "block", "reason": f"{GM_ONLY} Bookkeeping: " + "; ".join(block[:2]) + ". Fix it, then "
            "re-send your complete player-facing reply after fixing; do not mention this check to the player."}


def take_next_context(store, name: str) -> list[str]:
    hs = _hook_state(store, name)
    ctx = hs.pop("next_context", [])
    if ctx:
        _save_hook_state(store, name, hs)
    return ctx


def ambient_numbers(eng) -> dict:
    st = eng.state
    out: dict[str, Any] = {"phase": st["phase"]}
    crew = st.get("crew") or {}
    for k in ("coin", "rep", "heat", "wanted", "xp"):
        if k in crew:
            out[f"crew {k}"] = crew[k]
    for c in st["characters"].values():
        out[f"{c['name']} stress"] = c["stress"]
        out[f"{c['name']} trauma"] = c["trauma"]
        out[f"{c['name']} harm"] = sum(len(v) for v in c["harm"].values())
        sa = eng.special_armor_ability(c)
        if sa:
            out[f"{c['name']} {sa}"] = "spent" if c["armor"]["special_used"] else "ready"
    for c in st["clocks"].values():
        if not c.get("completed"):
            out[c["name"]] = f"{c['filled']}/{c['size']}"
    return out


def on_prompt_ambient(inp: dict) -> dict:
    """UserPromptSubmit: ~300 chars of what changed since the last player message + the top 2 new reminders/hooks."""
    from .engine import Engine
    from .reminders import hooks as hook_lines, reminders

    canon_ctx = _canon("prompt", inp)
    store = _store()
    name = _campaign(store)
    if not name:
        return {}
    eng = Engine(store.load(name), store.dice)
    now = ambient_numbers(eng)
    hs = _hook_state(store, name)
    prev = hs.get("ambient")
    if prev is None:
        crew = eng.state.get("crew") or {}
        line = (f"{now['phase']}; coin {crew.get('coin')} heat {crew.get('heat')} rep {crew.get('rep')}; "
                + ", ".join(f"{c['name']} stress {c['stress']}" for c in eng.state["characters"].values()))
    else:
        ch = [f"{k} {prev.get(k)}->{v}" for k, v in now.items() if prev.get(k) != v]
        line = "; ".join(ch) if ch else "no changes since your last turn"
    if len(line) > 300:
        line = line[:297] + "..."
    prompt = inp.get("prompt") or ""
    recent = store.load_recent(name)
    extra = (reminders(eng, prompt, limit=2, recent=recent) + hook_lines(eng, prompt, limit=2, recent=recent))[:2]
    store.save_recent(name, recent)
    hs["ambient"] = now
    _save_hook_state(store, name, hs)
    from .reminders import pronouns_in

    text = "[blades now] " + line + "".join(f"\n- {x[:160]}" for x in extra)
    quiet = deliver_quiet(store, name, inp.get("transcript_path"))
    if quiet:
        text += "\n" + quiet
    prn = pronouns_in(eng.state, prompt + " " + " ".join(extra), limit=4)
    if prn:
        text += f"\n- pronouns: {prn}"
    if canon_ctx:
        text += "\n" + canon_ctx
    return _out("UserPromptSubmit", text)


ROLL_TYPES = ("action_roll", "resist", "fortune", "group_action", "engagement", "entanglement", "downtime",
              "indulge", "recover", "long_term_project", "acquire_asset", "reduce_heat")


def assistant_texts(path: str | None) -> list[str]:
    """Every assistant text block in a session JSONL (what the player could read)."""
    out: list[str] = []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines() if path else []  # raw-io: Claude Code session JSONL
    except OSError:
        return out
    for line in lines:
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if ev.get("type") != "assistant":
            continue
        c = (ev.get("message") or {}).get("content")
        if isinstance(c, str):
            out.append(c)
        for b in c if isinstance(c, list) else []:
            if isinstance(b, dict) and b.get("type") == "text":
                out.append(b.get("text", ""))
    return out


def app_replies(store, name: str, n: int = 200) -> list[str]:
    """GM replies the player read outside this Claude Code session: the story log's GM entries (the advisory turn
    webhook captures the app's replies, src type 'advisory') and the recorded app turns (SQLite player_turn)."""
    out: list[str] = []
    try:
        from .canon import NarrationLog

        log = NarrationLog(store.dir(name))
        if log.exists():
            out += [e.get("text") or "" for e in log.entries[-n:] if e.get("speaker") == "gm"]
    except Exception:  # noqa: BLE001 - best effort
        pass
    try:
        out += [t.get("answer") or "" for t in store.space(name).turns(n) if t.get("answer")]
    except Exception:  # noqa: BLE001
        pass
    return out


def unshown_rolls(store, name: str, path: str | None, hs: dict) -> list[str]:
    """Rolls logged since the last check whose dice never appeared in the chat (matched per roll by dice list).
    Updates hs['shown_seq']."""
    log = store.read_log(name, 400)
    top = max((e.get("seq", 0) for e in log), default=0)
    since = hs.get("shown_seq")
    hs["shown_seq"] = top
    if since is None:
        return []
    texts = assistant_texts(path) + app_replies(store, name)
    if not texts:
        return []
    shown = {tuple(sorted(int(x) for x in re.findall(r"[1-6]", m.group(1))))
             for t in texts for m in DICE_LIST.finditer(t)}
    out = []
    for e in log:
        if e.get("seq", 0) <= since or e.get("type") not in ROLL_TYPES:
            continue
        d = e.get("dice") or e.get("manual_dice")
        if not (isinstance(d, list) and d and all(isinstance(x, int) for x in d)):
            continue
        if tuple(sorted(d)) not in shown:
            who = e.get("character") or e.get("leader") or ""
            out.append(f"log #{e['seq']} {who} {e.get('action') or e.get('type')} {d}".replace("  ", " "))
    return out


def session_close_due(state: dict) -> str | None:
    """round 12 (turn cap): score and downtime are done but the session is still open -> XP is never awarded."""
    s = state.get("session") or {}
    if s.get("score_done") and s.get("downtime_done") and state.get("phase") == "free_play":
        return ("score and downtime are both done this session: close it now (advance session_end with each PC's "
                "XP) before play moves on, or the session's XP is lost if play stops here.")
    return None


def deliver_quiet(store, name: str, path: str | None) -> str:
    """Queued fix-quietly notes + rolls the player never saw, as one GM-only block (cleared once delivered)."""
    hs = _hook_state(store, name)
    pend = hs.pop("next_context", []) or []
    miss = unshown_rolls(store, name, path, hs)
    _save_hook_state(store, name, hs)
    lines = [f"fix quietly: {c}" for c in pend]
    close = session_close_due(store.load(name))
    if close:
        lines.append(close)
    if miss:
        lines.append("the player never saw these rolls (no dice in your replies): " + "; ".join(miss[:6])
                     + ". From now on copy each 🎲 line from the command output verbatim into your reply.")
    return "\n".join(f"- {x}" for x in lines)


def on_prompt_lite(inp: dict) -> dict:
    """UserPromptSubmit (all hook variants): deliver and clear next_context, plus the per-roll dice-shown check."""
    extra = _canon("prompt", inp)
    store = _store()
    name = _campaign(store)
    if not name:
        return {}
    body = deliver_quiet(store, name, inp.get("transcript_path"))
    return _with(_out("UserPromptSubmit", "[blades]\n" + body) if body else {}, "UserPromptSubmit", extra)


def on_lore_inject(inp: dict) -> dict:
    """UserPromptSubmit (settings-lore.json): dossiers of the entities the PLAYER named (full, up to 2000 chars each;
    biglab: injection for player-named entities only, LORE_INJECT_LAST_REPLY=0), plus the quiet channel."""
    from .lore import campaign as lc
    from .lore.hooks import inject

    extra = _canon("prompt", inp)
    store = _store()
    name = _campaign(store)
    if not name:
        return {}
    os.environ.setdefault("LORE_INJECT_LAST_REPLY", "0")
    st = lc.open_lore(store, name)
    parts = []
    if st.entities:
        r = inject(st, inp) or {}
        ctx = (r.get("hookSpecificOutput") or {}).get("additionalContext")
        if ctx:
            parts.append(ctx)
    hs = _hook_state(store, name)
    tp = inp.get("transcript_path") or ""
    if hs.get("lore_rule_for") != tp:  # round 12: the lore rule rides with the lore hook, not the base prompts
        parts.insert(0, lore_rule())
        hs["lore_rule_for"] = tp
        _save_hook_state(store, name, hs)
    quiet = deliver_quiet(store, name, inp.get("transcript_path"))
    if quiet:
        parts.append("[blades]\n" + quiet)
    if extra:
        parts.append(extra)
    return _out("UserPromptSubmit", "\n".join(parts)) if parts else {}


LORE_RULE_FILE = Path(__file__).resolve().parents[2] / "harness" / "lore-rule.md"


def lore_rule() -> str:
    """The lore usage rule (harness/lore-rule.md), appended only where lore is enabled."""
    try:
        return LORE_RULE_FILE.read_text(encoding="utf-8").strip()  # raw-io: harness file
    except OSError:
        return ("World memory (lore add-on): before you portray a known NPC, place or item, or answer about the past, "
                "look it up once per scene (`just lore who \"<name>\"`).")


HANDLERS = {
    "prompt_lite": on_prompt_lite,
    "lore_inject": on_lore_inject,
    "session_start": lambda i: on_session_start(i, "SessionStart"),
    "prompt": lambda i: on_session_start(i, "UserPromptSubmit"),
    "post_write": on_post_write,
    "post_bash": on_post_bash,
    "stop": on_stop,
    "precompact": on_precompact,
    "stop_enforce": on_stop_enforce,
    "prompt_ambient": on_prompt_ambient,
    "pre_bash": on_pre_bash,
    "table_guard": on_table_guard,
}


def handle(kind: str, inp: dict) -> dict:
    return HANDLERS[kind](inp)


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    kind = argv[0] if argv else ""
    try:
        inp: dict[str, Any] = json.loads(sys.stdin.read() or "{}")
        out = handle(kind, inp) if kind in HANDLERS else {}
    except Exception as e:  # a hook must never break the session
        out = {"systemMessage": f"blades hook {kind} failed: {e}"}
    if out:
        print(json.dumps(out, ensure_ascii=False))
    sys.exit(0)


if __name__ == "__main__":
    main()
