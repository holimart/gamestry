"""Canon side of the Claude Code hooks (called from cchooks). Everything is a no-op unless the campaign has a
narration log (campaigns/<c>/narration/). Flags (features.py): narration_capture, capture_guard, recall_inject,
recall_inject_max, canon_check (off|errata|gated|full|ideate), errata_inject, compact_reinject.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from .ops import Canon

GM_ONLY = "[GM-only, never mention to the player]"
CHECK_WAIT = float(os.environ.get("BLADES_CHECK_WAIT", "25"))

RULES = {
    "gated": ("Canon check: before you send a reply that names a known NPC, faction or place, or states an NPC's "
              "motive or a past event, run `just check-draft \"<your draft reply>\"`, fix what it reports, then send "
              "the fixed reply. Pure action/dice turns need no check. Never mention the check."),
    "full": ("Canon check: before you send any story reply, run `just check-draft \"<your draft reply>\"`, fix what "
             "it reports, then send the fixed reply. Never mention the check."),
    "ideate": ("Canon check: before you send any story reply, run `just check-draft \"<your draft reply>\"`, fix what "
               "it reports, then send the fixed reply. When a new scene or complication starts, first run "
               "`just ideate \"<situation>\"` and build on a grounded idea. Never mention these tools."),
}


def canon_of(store, name: str) -> Canon | None:
    c = Canon(store.dir(name))
    return c if c.enabled else None


def flags(store, name: str) -> dict:
    from .. import data as gamedata
    from .. import features as feats

    try:
        st = store.load(name)
    except Exception:  # noqa: BLE001
        st = {}
    try:
        return feats.resolve(gamedata.load("rules").get("features"), (st.get("config") or {}).get("features"))
    except Exception:  # noqa: BLE001
        return feats.resolve()


def _hs(store, name: str) -> dict:
    return store.space(name).hook_state()


def _save_hs(store, name: str, hs: dict) -> None:
    store.space(name).save_hook_state(hs)


# ------------------------------------------------------------------ prompt
def on_prompt(store, name: str, inp: dict) -> str:
    """Capture the prompt (+ catch up the previous turn), then GM-only context: new errata, canon-check rule once
    per session, auto-injected canon for player-named entities."""
    try:  # D10: the Claude Code session id is a master key of the play data (SQLite backend; no-op for files)
        store.space(name).touch_session("claude", inp.get("session_id") or "", play=True)
    except Exception:  # noqa: BLE001 - never break a hook
        pass
    c = canon_of(store, name)
    if c is None:
        return ""
    f = flags(store, name)
    hs = _hs(store, name)
    hs["last_prompt_ts"] = time.time()
    hs["last_prompt_session"] = inp.get("session_id")
    _save_hs(store, name, hs)
    parts: list[str] = []
    if f.get("narration_capture", True):
        try:
            from .capture import capture_prompt, capture_transcript

            capture_transcript(c.log, inp.get("transcript_path"), n_prompts=1)  # previous turn if Stop missed it
            capture_prompt(c.log, inp)
        except Exception as e:  # noqa: BLE001
            parts.append(f"(narration capture failed: {e})")
    mode = f.get("canon_check", "off")
    if mode != "off" or f.get("errata_inject", True):
        err = take_errata(store, name, c, wait=mode != "off")
        if err:
            parts.append(err)
    rule = RULES.get(mode)
    hs = _hs(store, name)
    if rule and hs.get("canon_rule_for") != inp.get("session_id"):
        parts.append(rule)
        hs["canon_rule_for"] = inp.get("session_id")
        _save_hs(store, name, hs)
    if f.get("recall_inject"):
        inj = inject(c, inp.get("prompt") or "", int(f.get("recall_inject_max", 3)))
        if inj:
            parts.append(inj)
    return "\n".join(p for p in parts if p)


def inject(c: Canon, prompt: str, max_names: int = 3, budget: int = 3600) -> str:
    """Dossiers of the entities the PLAYER named (biglab: named-only injection), capped."""
    names = c.named_in(prompt, limit=max_names)
    if not names:
        return ""
    per = max(700, budget // len(names))
    body = "\n".join(c.dossier(n, budget=per, mentions=2) for n in names)
    return ("CANON for what the player named (verbatim-backed; still run `just recall` before asserting anything "
            "else about them):\n" + body[:budget])


def take_errata(store, name: str, c: Canon, wait: bool = False) -> str:
    """Errata appended since the last delivery (checker = last reply; auditor = between sessions)."""
    pend = c.log.dir / ".check_pending"  # raw-io: scratch marker of the background check
    if wait and pend.exists():
        t0 = time.time()
        while pend.exists() and time.time() - t0 < CHECK_WAIT:
            try:
                if time.time() - pend.stat().st_mtime > 300:  # stale marker  # raw-io: scratch marker
                    pend.unlink()  # raw-io: scratch marker
                    break
            except OSError:
                break
            time.sleep(0.5)
        c.log.reload()
    hs = _hs(store, name)
    seen = hs.get("errata_seq", 0)
    new = [e for e in c.log.errata() if e.get("seq", 0) > seen]
    if not new:
        return ""
    hs["errata_seq"] = max(e["seq"] for e in new)
    _save_hs(store, name, hs)
    checker = [e for e in new if (e.get("extra") or {}).get("by") == "checker"]
    audit = [e for e in new if e not in checker]
    out = []
    if checker:
        out.append("Canon check of your previous reply found: " + " / ".join(e["text"][len("ERRATA (checker): "):][:500]
                                                                            for e in checker[-2:])
                   + ". Verify with `just recall` if unsure. If canon really contradicts what you said, open your next "
                     "reply with ONE short in-fiction correction sentence (\"A correction from your GM: ...\"), then "
                     "continue the scene; if the check is mistaken, say nothing about it. Never mention any check.")
    if audit:
        out.append("Between-session audit (errata; canon wins over what was said): "
                   + " / ".join(f"[{e['id']}] " + e["text"][len("ERRATA (auditor): "):][:300] for e in audit[-6:])
                   + ". Correct these in the fiction when they come up (or in your recap).")
    return "\n".join(out)


# ------------------------------------------------------------------ stop
def on_stop(store, name: str, inp: dict, turn: dict | None = None) -> None:
    """Capture the finished GM turn; maybe start the post-hoc canon check (D3/D4 and the D1 fallback)."""
    c = canon_of(store, name)
    if c is None:
        return
    f = flags(store, name)
    if f.get("narration_capture", True):
        try:
            from .capture import capture_transcript

            capture_transcript(c.log, inp.get("transcript_path"), n_prompts=1)
        except Exception:  # noqa: BLE001
            pass
    mode = f.get("canon_check", "off")
    if mode == "off" or inp.get("stop_hook_active"):
        return
    path = inp.get("transcript_path")
    if turn is None:
        from ..cchooks import current_turn

        turn = current_turn(path) if path else {"texts": [], "cmds": []}
    text = "\n\n".join(t for t in turn.get("texts", []) if t.strip())
    if len(text) < 200:
        return
    checked = any("check-draft" in (cmd or "") for cmd in turn.get("cmds", []))
    if mode in ("gated", "full", "ideate") and checked:
        return
    if mode == "gated" and not c.gate(text):
        return
    gm = [e for e in c.log.canon_entries if e.get("speaker") == "gm"]
    ref = gm[-1]["id"] if gm else ""
    start_check(c, text, ref)


def start_check(c: Canon, text: str, ref: str) -> None:
    """Run the checker in the background; its errata land in the narration log for the next prompt."""
    pend = c.log.dir / ".check_pending"
    draft = c.log.dir / ".check_draft.txt"
    draft.parent.mkdir(parents=True, exist_ok=True)  # raw-io: scratch dir
    draft.write_text(text, encoding="utf-8")  # raw-io: scratch (draft handed to the background checker)
    pend.write_text(ref, encoding="utf-8")  # raw-io: scratch marker
    cmd = [sys.executable, "-m", "blades_mcp.canon.cli", "--dir", str(c.cdir), "bg-check", ref, str(draft)]
    if os.environ.get("BLADES_CHECK_SYNC"):
        subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=300)
        return
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def bg_check(cdir: str, ref: str, draft_path: str) -> dict:
    c = Canon(cdir)
    pend = c.log.dir / ".check_pending"
    try:
        text = Path(draft_path).read_text(encoding="utf-8")  # raw-io: scratch draft
        res = c.check_draft(text, exclude={ref} if ref else None)
        # only contradictions become errata: UNSUPPORTED = a new invented detail, which is the GM's job (canonlab v4:
        # errata on UNSUPPORTED made the GM open 10 of 16 replies with a correction, several about true canon)
        hard = [i for i in res["issues"] if i.get("type") == "CONTRADICTION" and i.get("canon")
                and "silent" not in i.get("canon", "").lower()]
        if hard:
            c.add_errata(hard, [ref] if ref else [], by="checker")
        c.log.space.append_jsonl("narration/checks.jsonl", [
            {"ts": time.time(), "ref": ref, "names": res.get("names"), "issues": res["issues"],
             "cost": res.get("cost", 0), "error": res.get("error")}])
        return res
    finally:
        try:
            pend.unlink()  # raw-io: scratch marker
        except OSError:
            pass


# ------------------------------------------------------------------ session start / compaction
def on_session_start(store, name: str, inp: dict) -> str:
    c = canon_of(store, name)
    if c is None:
        return ""
    f = flags(store, name)
    parts = []
    if inp.get("source") == "compact" and f.get("compact_reinject", True):
        parts.append(scene_dossiers(c))
    if f.get("errata_inject", True):
        err = take_errata(store, name, c)
        if err:
            parts.append(err)
        opens = c.ledger.open_items()
        if opens and inp.get("source") in ("startup", "resume", "compact", None):
            parts.append("Open business (cite it in recaps; settle with `just ledger settle <id> \"how\"`):\n"
                         + "\n".join("- " + c.ledger.fmt(i) for i in opens[:10]))
    return "\n".join(p for p in parts if p)


def scene_dossiers(c: Canon, n_entries: int = 6, budget: int = 4000) -> str:
    recent = " ".join(e.get("text", "") for e in c.log.tail(n_entries))
    names = c.named_in(recent, limit=4)
    tail = c.log.tail(2)
    parts = ["Context was compacted. The current scene, verbatim from the narration log:"]
    parts += [f"[{e['id']}] {e['speaker'].upper()}: {e['text'][:1200]}" for e in tail]
    if names:
        per = max(600, (budget - 2400) // len(names))
        parts.append("Dossiers of the NPCs in this scene:")
        parts += [c.dossier(n, budget=per, mentions=1) for n in names]
    return "\n".join(parts)[:budget + 2400]


def on_precompact(store, name: str, inp: dict) -> None:
    c = canon_of(store, name)
    if c is None or not flags(store, name).get("narration_capture", True):
        return
    from .capture import capture_transcript

    capture_transcript(c.log, inp.get("transcript_path"), n_prompts=10 ** 6, via="precompact")


# ------------------------------------------------------------------ guard (used by the CLI)
def guard_note(store, name: str) -> str | None:
    """Running inside Claude Code while this table's hooks are silent -> turns are not being captured."""
    if not os.environ.get("CLAUDECODE"):
        return None
    c = canon_of(store, name)
    if c is None or not flags(store, name).get("capture_guard", True):
        return None
    hs = _hs(store, name)
    nowt = time.time()
    if nowt - hs.get("last_prompt_ts", 0) < 15 * 60 or nowt - hs.get("guard_warned_ts", 0) < 30 * 60:
        return None
    hs["guard_warned_ts"] = nowt
    _save_hs(store, name, hs)
    table = c.cdir.parent.parent
    return (f"{GM_ONLY} narration capture looks inactive in this chat (the table's hooks are not running here). "
            f"Play from the table dir (`cd {table} && claude`); turns played here are recovered later by "
            f"`just capture`.")
