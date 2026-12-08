"""Claude Code hooks: ambient injection (UserPromptSubmit) and auto-capture (Stop).

Settings snippet (see hooks/settings-lore.json):
  UserPromptSubmit -> python -m blades_lore.cli hook inject
  Stop             -> python -m blades_lore.cli hook capture
Env: LORE_DIR, LORE_INJECT_BUDGET (chars, default 3000), LORE_INJECT_COOLDOWN (turns, default 2),
     LORE_INJECT_LAST_REPLY (1 = also scan the last GM reply, default 1), LORE_CAPTURE_LLM (1 = Haiku capture).
"""
from __future__ import annotations

import json
import os
import re
import sys
import time

from .store import LoreStore
from .query import dossier

CUES = re.compile(r"\b(promis\w*|owe[sd]?|swore|vow\w*|told|lie[ds]?|lying|scar\w*|tattoo\w*|eyes|dead|died|killed|secret\w*|"
                  r"married|sister|brother|daughter|son|cousin|stole|stolen|burn\w*|debt|favou?r|limp\w*|glove|works? for|informant)\b", re.I)


def last_assistant_text(transcript_path: str | None) -> str:
    if not transcript_path or not os.path.exists(transcript_path):
        return ""
    last = ""
    with open(transcript_path) as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except json.JSONDecodeError:
                continue
            if d.get("type") != "assistant":
                continue
            content = (d.get("message") or {}).get("content") or []
            texts = [c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"]
            if any(t.strip() for t in texts):
                last = "\n".join(texts)
    return last


def inject(st: LoreStore, payload: dict) -> dict | None:
    prompt = payload.get("prompt", "") or ""
    budget = int(os.environ.get("LORE_INJECT_BUDGET", "4000"))
    cooldown = int(os.environ.get("LORE_INJECT_COOLDOWN", "2"))
    named_now = [e for e in st.find_mentions(prompt, 12) if e not in ("ash", "ilaria", "crew")]
    from_reply = []
    if os.environ.get("LORE_INJECT_LAST_REPLY", "1") == "1":
        from_reply = [e for e in st.find_mentions(last_assistant_text(payload.get("transcript_path")), 20)
                      if e not in ("ash", "ilaria", "crew") and e not in named_now]
    memp = st.root / "inject_recent.json"
    mem = json.loads(memp.read_text()) if memp.exists() else {"turn": 0, "seen": {}}
    mem["turn"] += 1
    t = mem["turn"]
    # entities from the last reply: only well-documented NPCs/factions, not seen recently
    from_reply = [e for e in from_reply if t - mem["seen"].get(e, -99) > cooldown
                  and st.entities.get(e, {}).get("type") in ("npc", "faction") and len(st.about(e)) >= 4]
    if not named_now and not from_reply:
        memp.write_text(json.dumps(mem)); return None
    parts, used = [], 0
    # the player's named entities get most of the budget (full dossiers up to 2000 chars each)
    main_budget = int(budget * (0.8 if from_reply else 1.0))
    for e in named_now[:6]:
        per = min(2000, max(600, main_budget // max(1, len(named_now[:6]))))
        d = dossier(st, e, min(per, max(0, budget - used)), events=2)
        if len(d) < 80:
            break
        parts.append(d); used += len(d); mem["seen"][e] = t
    for e in from_reply[:6]:
        if budget - used < 200:
            break
        d = dossier(st, e, min(350, budget - used), events=0)
        parts.append(d); used += len(d); mem["seen"][e] = t
    chosen = named_now[:6] + from_reply[:6]
    memp.write_text(json.dumps(mem))
    ctx = ("LORE (auto-injected records for entities in this scene; records beat memory — keep NPCs consistent with them, "
           "and have NPCs act on promises/lies/secrets they know):\n" + "\n".join(parts))
    with open(st.root / "inject.log", "a") as fh:
        fh.write(json.dumps({"t": time.time(), "turn": t, "entities": chosen, "chars": len(ctx)}) + "\n")
    return {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": ctx}}


def capture(st: LoreStore, payload: dict) -> int:
    """Queue candidate new facts from the GM's last reply into pending.jsonl. Returns number queued."""
    if payload.get("stop_hook_active"):
        return 0
    text = last_assistant_text(payload.get("transcript_path"))
    if not text:
        return 0
    pend = st.pending()
    seen = {p.get("value") for p in pend}
    n0 = len(pend)
    from .check import sentences, check
    session = int(os.environ.get("LORE_SESSION", "0")) or None
    for s in sentences(text):
        if len(s) > 400 or not CUES.search(s):
            continue
        ents = [e for e in st.find_mentions(s, 4) if e not in ("ash", "ilaria", "crew")]
        if not ents or s in seen:
            continue
        # skip restatements of what the store already knows about this entity (token overlap)
        toks = set(re.findall(r"[a-z]{4,}", s.lower()))
        known = [set(re.findall(r"[a-z]{4,}", f["value"].lower())) for f in st.about(ents[0])]
        if toks and any(len(toks & k) / max(1, len(k)) >= 0.6 for k in known if len(k) >= 3):
            continue
        cue = CUES.search(s).group(1).lower()
        kind = ("promise" if cue.startswith(("promis", "vow", "swore", "favo")) else "debt" if cue.startswith(("owe", "debt"))
                else "lie" if cue.startswith(("lie", "lying", "told")) else "secret" if cue.startswith("secret")
                else "status" if cue in ("dead", "died", "killed") else "mark" if cue.startswith(("scar", "tattoo", "limp", "glove", "eyes"))
                else "event")
        pend.append(dict(pid=f"p{len(pend) + 1}", entity=ents[0], attr=kind, kind=kind if kind != "status" else "event",
                         value=s.strip(), session=session, source="gm-reply", origin="gm-capture"))
        seen.add(s)
    for line in check(st, text).splitlines():
        if line.startswith("UNKNOWN:"):
            nm = re.search(r"'([^']+)'", line).group(1)
            if nm not in seen:
                pend.append(dict(pid=f"p{len(pend) + 1}", entity=None, attr="new_entity", kind="entity", value=nm,
                                 session=session, source="gm-reply", origin="gm-capture"))
                seen.add(nm)
    if os.environ.get("LORE_CAPTURE_LLM") == "1":
        from .ingest import _claude, parse_jsonl, EXTRACT_SYS
        try:
            txt, _ = _claude(f"Extract only NEW specific facts the GM established:\n\n{text}", EXTRACT_SYS)
            for it in parse_jsonl(txt):
                eid = st.resolve(str(it.get("e", ""))) or it.get("e")
                pend.append(dict(pid=f"p{len(pend) + 1}", entity=eid, attr=it.get("a", "event"), kind=it.get("k", "event"),
                                 value=str(it.get("v", "")), session=session, source="gm-reply", origin="gm-capture-llm"))
        except Exception:  # noqa
            pass
    st.save_pending(pend)
    return len(pend) - n0


def accept(st: LoreStore, ids: list[str]) -> str:
    pend = st.pending()
    keep, n = [], 0
    for p in pend:
        if "all" in ids or p["pid"] in ids:
            if p["kind"] == "entity":
                st.add_entity(p["value"], "npc")
            elif p.get("entity"):
                st.add_fact(p["entity"], p["attr"], p["value"], kind=p["kind"] if p["kind"] != "status" else "event",
                            session=p.get("session"), source=p.get("source", "gm-reply"), origin=p.get("origin", "gm-capture"))
            n += 1
        else:
            keep.append(p)
    st.save_pending(keep); st.save_entities(); st.recompute(); st.save_facts()
    return f"accepted {n}, {len(keep)} still pending"


def reject(st: LoreStore, ids: list[str]) -> str:
    pend = st.pending()
    keep = [p for p in pend if not ("all" in ids or p["pid"] in ids)]
    st.save_pending(keep)
    return f"rejected {len(pend) - len(keep)}, {len(keep)} still pending"


def main_hook(kind: str):
    st = LoreStore()
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        payload = {}
    if kind == "inject":
        out = inject(st, payload)
        if out:
            print(json.dumps(out))
    elif kind == "capture":
        capture(st, payload)
