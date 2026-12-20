"""Praise check (round 16): a GM reply that praises or confirms the player's guess ("You're right", "Good idea",
"You've read Silas right", "You've judged her well", "Exactly") gets a GM-only note on the next turn.

Why: an LLM GM takes the player's guesses as truth and says so ("Yes, you've read Silas right"); the world then
bends to whatever the player suspects (a trap appears because the player feared one). The cure is in the rules
(hidden truths decided first, confirm through the fiction, no praise); this is the cheap reminder when it slips.

    find(text)                           the praise phrases in a reply (NPC quotes and voice tags ignored)
    queue(store, campaign, reply)        count it in hook_state and queue the note for the next tool response /
                                         prompt; returns the note or None. Feature flag `praise_check` (default on).
Callers: the Claude Code Stop hooks (cchooks.on_stop / on_stop_enforce) and the voice table's turn.end webhook.
"""
from __future__ import annotations

import re

GM_ONLY = "[GM-only, never mention to the player]"

PRAISE = re.compile(
    r"\b(?:"
    r"you(?:'re| are) (?:absolutely |quite |exactly |dead |so )?(?:right|correct)\b"
    r"|you(?:'re| are) right to\b"
    r"|(?:good|great|smart|clever|sharp|nice) (?:idea|thinking|call|instinct|instincts|eye|catch|move|guess|read|plan)\b"
    r"|well (?:spotted|reasoned|read|judged|done)\b"
    r"|you(?:'ve| have) (?:read|judged|guessed|pegged|sized up|figured out|got|worked out|understood) [^.!?\n]{0,40}?"
    r"(?:right|well|correctly|exactly|perfectly)\b"
    r"|you (?:read|judged|guessed|pegged) [^.!?\n]{0,30}?(?:right|well|correctly)\b"
    r"|your (?:instinct|instincts|hunch|guess|read|suspicion|suspicions) (?:is|are|was|were) (?:right|correct|spot on|sound)\b"
    r"|spot on\b"
    r")", re.I)
# "Exactly." / "Yes, exactly" / "Correct." opening a paragraph
OPENER = re.compile(r"(?m)^\W{0,3}(?:yes[,!.]?\s+)?(?:exactly|correct|precisely|indeed)\b[.!,]", re.I)
QUOTES = re.compile(r"\[\[voice:[^\]]*\]\].*?\[\[/voice\]\]|\"[^\"\n]*\"|“[^”]*”|«[^»]*»|^>.*$", re.S | re.M)


def find(text: str) -> list[str]:
    """Praise / confirmation phrases in the GM's own voice (quoted NPC speech is the NPC's business)."""
    plain = QUOTES.sub(" ", text or "")
    hits = [m.group(0) for m in PRAISE.finditer(plain)] + [m.group(0).strip(" \t*_>") for m in OPENER.finditer(plain)]
    return list(dict.fromkeys(h.strip() for h in hits if h.strip()))


def _enabled(state: dict) -> bool:
    try:
        from . import data as gamedata
        from .features import resolve

        return bool(resolve(gamedata.load("rules").get("features"),
                            (state.get("config") or {}).get("features")).get("praise_check", True))
    except Exception:  # noqa: BLE001
        return True


def note(hits: list[str], count: int) -> str:
    return (f"{GM_ONLY} Praise check: your last reply confirmed the player's guess ({'; '.join(repr(h) for h in hits[:2])}"
            f"; {count} this session). Don't praise or confirm guesses. A guess that matches a hidden truth is shown "
            "through the fiction (what they find, what the NPC does); a harmless new idea may be adopted (record it "
            "as a hidden truth); a guess that contradicts a hidden truth stays wrong and the truth is your surprise. "
            "Decide truths before the player guesses (prep / secret add).")


def queue(store, campaign: str, reply: str) -> str | None:
    hits = find(reply)
    if not hits:
        return None
    try:
        state = store.load(campaign)
        if not _enabled(state):
            return None
        sp = store.space(campaign)
        hs = sp.hook_state()
        pc = hs.get("praise") or {}
        session = (state.get("session") or {}).get("n")
        if pc.get("session") != session:
            pc = {"session": session, "count": 0}
        pc["count"] = pc.get("count", 0) + 1
        pc["total"] = (hs.get("praise") or {}).get("total", 0) + 1
        pc["last"] = hits[:3]
        hs["praise"] = pc
        msg = note(hits, pc["count"])
        hs["next_context"] = list(dict.fromkeys((hs.get("next_context") or []) + [msg]))[-4:]
        sp.save_hook_state(hs)
        recent = store.load_recent(campaign)
        recent.setdefault("pending_notes", []).append(msg)
        store.save_recent(campaign, recent)
        return msg
    except Exception:  # noqa: BLE001 - a nudge never breaks a turn
        return None
