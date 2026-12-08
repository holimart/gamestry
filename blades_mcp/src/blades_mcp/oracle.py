"""Inspiration oracles (opt-in): devil's bargains, complications, NPCs, district texture, entanglement flavour.

    blades oracle <bargain|complication|npc|district|entanglement> [subject] [--n 3]
    MCP tool `oracle` (registered only with BLADES_EXTRA_TOOLS containing 'oracle')

Picks come from the campaign RNG (reproducible with BLADES_SEED); nothing is written to the campaign.
"""
from __future__ import annotations

import random
from typing import Any

from . import data as gamedata

KINDS = ("bargain", "complication", "npc", "district", "entanglement")


def _rng(dice: Any) -> random.Random:
    rng = getattr(dice, "rng", None)
    if isinstance(rng, random.Random):
        return rng
    return random.Random()


def _faction_kind(name: str, table: dict) -> str:
    low = name.lower()
    for kind, words in table["entanglement_keywords"].items():
        if any(w in low for w in words):
            return kind
    return "_any"


def oracle(kind: str, subject: str | None = None, n: int = 3, dice: Any = None, state: dict | None = None) -> dict:
    """Return {'kind', 'subject', 'options': [...]} with n (2-3 by default) distinct picks."""
    t = gamedata.load("oracles")
    rng = _rng(dice)
    n = max(1, min(int(n or 3), 6))
    kind = (kind or "").lower().replace("devils_bargain", "bargain").replace("devil", "bargain")
    if kind not in KINDS:
        raise ValueError(f"oracle kind is one of {', '.join(KINDS)}")
    subj = subject
    if kind == "bargain":
        pool = t["bargain"]
    elif kind == "complication":
        pos = (subject or "").lower()
        if pos not in t["complication"] and state:
            pos = ((state.get("score") or {}).get("position") or (state.get("last_roll") or {}).get("position") or "risky")
        pos = pos if pos in t["complication"] else "risky"
        subj, pool = pos, t["complication"][pos]
    elif kind == "npc":
        npc = t["npc"]
        out = []
        for _ in range(n):
            out.append(f"{rng.choice(npc['first'])} {rng.choice(npc['last'])}, {rng.choice(npc['role'])}; "
                       f"{rng.choice(npc['quirk'])}; wants {rng.choice(npc['want'])}.")
        return {"kind": kind, "subject": subj, "options": out}
    elif kind == "district":
        d = t["district"]
        key = (subject or "").lower().strip()
        key = next((k for k in d if k != "_any" and (k == key or (key and key in k))), None)
        subj = key or "any"
        pool = (d.get(key, []) if key else []) + d["_any"]
        if key:  # mostly the district's own colour, one generic at most
            own = rng.sample(d[key], min(n, len(d[key])))
            rest = [x for x in d["_any"] if x not in own]
            return {"kind": kind, "subject": subj, "options": (own + rng.sample(rest, max(0, n - len(own))))[:n]}
    else:  # entanglement flavour by faction
        e = t["entanglement"]
        fk = _faction_kind(subject or "", t) if subject else "_any"
        if subject and state:
            f = next((f for f in state.get("factions", {}).values()
                      if f.get("name", "").lower() == subject.lower() or f.get("id") == subject), None)
            if f and fk == "_any":
                fk = _faction_kind(f"{f.get('name', '')} {f.get('notes', '')}", t)
        subj = f"{subject or 'any'} ({fk.strip('_')})"
        pool = e.get(fk, []) + (e["_any"] if fk != "_any" else [])
    return {"kind": kind, "subject": subj, "options": rng.sample(pool, min(n, len(pool)))}


def render(res: dict) -> str:
    head = f"oracle {res['kind']}" + (f" ({res['subject']})" if res.get("subject") else "")
    return head + ":\n" + "\n".join(f"- {o}" for o in res["options"])
