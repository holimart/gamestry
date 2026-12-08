"""Draft check: flag statements in a GM draft that contradict the lore store, before the reply is sent."""
from __future__ import annotations

import json
import re

from .store import LoreStore, norm
from .query import scene, src

PRON_SETS = {"she": {"she", "her", "hers", "herself"}, "he": {"he", "him", "his", "himself"},
             "they": {"they", "them", "their", "theirs", "themselves"}}
COMMON_CAPS = set("""The A An And But Or If When While Then You Your Ash Ilaria GM I We It He She They His Her Their
This That These Those What Who Where Why How Yes No Not Roll OOC Scene Session Partial Success Fail Doskvol Watch
Gondoliers Crew Lurk Leech Severos""".split())


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?\"])\s+|\n+", text) if s.strip()]


def pron_key(value: str) -> str | None:
    m = re.search(r"\b(she|he|they)/(her|him|them)\b", value.lower())
    return m.group(1) if m else None


def name_keys(st: LoreStore, eid: str) -> list[str]:
    e = st.entities.get(eid, {})
    n = e.get("name", eid)
    keys = [n] + e.get("aliases", [])
    parts = n.split()
    if e.get("type") == "npc" and len(parts) >= 2:
        idx = st._name_index()
        for p in (parts[0], parts[-1]):
            if idx.get(norm(p)) == eid:
                keys.append(p)
    return keys


def check(st: LoreStore, draft: str, llm: bool = False, model: str = "haiku") -> str:
    issues = []
    ents = [e for e in st.find_mentions(draft, 40) if e not in ("ash", "ilaria", "crew")]
    sents = sentences(draft)
    for eid in ents:
        fs = st.about(eid, include_superseded=True)
        cur = {f["attr"]: f for f in fs if f["entity"] == eid and f["status"] == "current" and f["kind"] in ("trait", "status")}
        keys = name_keys(st, eid)
        mine = [i for i, s in enumerate(sents) if any(re.search(rf"\b{re.escape(k)}\b", s) for k in keys)]
        # 1. pronouns
        pk = pron_key(cur["pronouns"]["value"]) if "pronouns" in cur else None
        if pk:
            for i in mine:
                window = [sents[i]] + ([sents[i + 1]] if i + 1 < len(sents) else [])
                text = " ".join(window)
                others = [o for o in st.find_mentions(text, 10) if o != eid]
                if others or re.search(r"\b(Ash|Ilaria)\b", text):
                    continue
                words = set(re.findall(r"[a-z]+", text.lower()))
                wrong = [p for p, ws in PRON_SETS.items() if p != pk and words & ws]
                if wrong and not (words & PRON_SETS[pk]):
                    issues.append(f"PRONOUN: {st.name(eid)} uses {cur['pronouns']['value'][:40]} ({src(cur['pronouns'])}); draft says '{wrong[0]}' in: \"{sents[i][:120]}\"")
                    break
        # 2. dead
        stt = cur.get("status")
        if stt and re.search(r"dead|died|killed", stt["value"], re.I):
            issues.append(f"DEAD: {st.name(eid)} is recorded dead ({src(stt)}): \"{stt['value'][:80]}\" — draft has them present?")
        # 3. outdated (superseded) values
        for f in fs:
            if f["status"] == "superseded" and f["entity"] == eid and 2 < len(f["value"]) <= 40:
                v = norm(f["value"])
                for i in mine:
                    if v and v in norm(sents[i]):
                        new = next((g for g in fs if g["id"] == f["superseded_by"]), None)
                        issues.append(f"OUTDATED: {st.name(eid)}.{f['attr']} '{f['value']}' was superseded by '{new['value'][:80] if new else '?'}' ({src(new) if new else ''})")
        # 4. side of marks (left/right)
        for f in fs:
            if f["kind"] == "mark" and re.search(r"\b(left|right)\b", f["value"], re.I):
                side = re.search(r"\b(left|right)\b", f["value"], re.I).group(1).lower()
                nouns = [w for w in ("scar", "glove", "finger", "limp", "leg", "wrist", "hand", "ear", "eye") if w in f["value"].lower()]
                opp = "right" if side == "left" else "left"
                for i in mine:
                    s = sents[i].lower()
                    if opp in s and any(n in s for n in nouns):
                        issues.append(f"SIDE: {st.name(eid)}: record says '{f['value'][:80]}' ({src(f)}); draft says {opp}.")
    # 5. unknown named entities
    known = st._name_index()
    for m in re.finditer(r"(?<![.!?]\s)(?<!^)\b([A-Z][a-z']+(?: [A-Z][a-z']+)+)\b", draft):
        name = m.group(1)
        words = name.split()
        if words[0] in COMMON_CAPS:
            words = words[1:]
        if len(words) < 2:
            continue
        nm = " ".join(words)
        if not st.resolve(nm) and not any(norm(w) in known for w in words):
            issues.append(f"UNKNOWN: '{nm}' is not in the lore. New? Record it (lore add) or use an existing name.")
    issues = list(dict.fromkeys(issues))
    out = "\n".join(issues) if issues else "OK: no contradictions found by the deterministic checks."
    if llm:
        out += "\n" + llm_check(st, draft, model)
    return out


def llm_check(st: LoreStore, draft: str, model: str = "haiku") -> str:
    from .ingest import _claude
    dos = scene(st, draft, budget=6000)
    sysm = ("You are a continuity checker for a tabletop GM. Compare the DRAFT against the RECORDS. List each statement in the "
            "draft that contradicts the records (wrong pronoun, wrong physical detail or side, dead person acting, wrong owner/place/date, "
            "an NPC forgetting a promise/lie/debt the records say they know). One line each: 'CONTRADICTION: <draft claim> vs <record> (source)'. "
            "Also list up to 3 'MISSED:' records that clearly matter to this scene but the draft ignores. If none, reply 'LLM: OK'.")
    try:
        txt, cost = _claude(f"RECORDS:\n{dos}\n\nDRAFT:\n{draft}", sysm, model, timeout=120)
        return txt.strip() + f"\n(llm check cost ${cost:.4f})"
    except Exception as e:  # noqa
        return f"(llm check failed: {e})"
