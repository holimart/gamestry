"""Consequence helpers (round 9): classify a consequence, pick the resist attribute, exact resist odds,
special-armor scope, and intent -> action hints. Pure functions; the Engine wires them in."""
from __future__ import annotations

import itertools
import re
from functools import lru_cache

# intent words -> actions that usually fit (for the 0-rated action warning)
INTENT_ACTIONS: dict[str, list[str]] = {
    "lock": ["finesse", "tinker"], "pick": ["finesse"], "pocket": ["finesse"], "sleight": ["finesse"],
    "climb": ["prowl", "finesse"], "sneak": ["prowl"], "hide": ["prowl"], "creep": ["prowl"], "roof": ["prowl"],
    "fight": ["skirmish"], "punch": ["skirmish"], "brawl": ["skirmish"], "shoot": ["hunt"], "track": ["hunt"],
    "smash": ["wreck"], "break": ["wreck"], "door": ["wreck", "finesse", "tinker"], "trap": ["tinker", "finesse"],
    "device": ["tinker"], "repair": ["tinker"], "alchem": ["tinker"], "read": ["study"], "research": ["study"],
    "ledger": ["study"], "cipher": ["study"], "watch": ["survey"], "scout": ["survey", "prowl"], "look": ["survey"],
    "talk": ["consort", "sway"], "persuade": ["sway", "consort"], "lie": ["sway", "consort"], "bluff": ["sway"],
    "charm": ["consort", "sway"], "convince": ["sway", "consort"], "feed": ["sway", "consort"], "deceiv": ["sway"],
    "search": ["survey", "study"], "key": ["study", "survey", "finesse"], "rope": ["prowl"], "escape": ["prowl"],
    "choke": ["skirmish"], "guard": ["skirmish", "prowl"],
    "order": ["command"], "threat": ["command"], "intimidat": ["command"], "spirit": ["attune"], "ghost": ["attune"],
    "ward": ["attune", "tinker"],
}


def _kw(w: str, low: str) -> bool:
    """A keyword is a word prefix, or a regex when it starts with 're:'."""
    if w.startswith("re:"):
        return re.search(w[3:], low) is not None
    return re.search(rf"\b{re.escape(w)}", low) is not None


def classify(text: str, harm: int | None, keywords: dict[str, list[str]]) -> list[str]:
    """Consequence types found in the text (ordered as in the keyword table). Harm with no match = physical."""
    low = (text or "").lower()
    found = [t for t, words in keywords.items() if any(_kw(w, low) for w in words)]
    if harm and not found:
        found = ["physical"]
    return found


def attributes_for(types: list[str], mapping: dict[str, str]) -> list[str]:
    out: list[str] = []
    for t in types:
        v = mapping.get(t)
        out += v if isinstance(v, list) else [v] if v else []
    return list(dict.fromkeys(out))


@lru_cache(maxsize=64)
def cost_distribution(n: int) -> dict[int, float]:
    """Resist stress cost distribution for an n-die pool: cost = 6 - highest, two 6s = -1; 0d = 2d keep lowest."""
    dist: dict[int, float] = {}
    k = 2 if n <= 0 else n
    total = 6 ** k
    for dice in itertools.product(range(1, 7), repeat=k):
        if n <= 0:
            cost = 6 - min(dice)
        elif dice.count(6) >= 2:
            cost = -1
        else:
            cost = 6 - max(dice)
        dist[cost] = dist.get(cost, 0) + 1 / total
    return dist


def resist_odds(n: int, stress: int, smax: int) -> dict:
    """Exact odds for a resist roll of n dice at `stress`."""
    dist = cost_distribution(n)
    avg = sum(c * p for c, p in dist.items())
    trauma = sum(p for c, p in dist.items() if stress + c >= smax)
    free = sum(p for c, p in dist.items() if c <= 0)
    # the lowest die result that keeps stress under smax
    room = smax - 1 - stress
    need = 6 - room  # highest die must be >= need
    return {"dice": n, "avg_cost": round(avg, 1), "p_trauma": round(trauma, 2), "p_no_stress": round(free, 2),
            "need": need}


def odds_text(attr: str, n: int, stress: int, smax: int) -> str:
    o = resist_odds(n, stress, smax)
    pool = f"{n}d" if n > 0 else "0d (2d keep lowest)"
    s = f"resist {attr.capitalize()} {pool}: avg stress {o['avg_cost']}, no stress {round(o['p_no_stress'] * 100)}%"
    if o["p_trauma"] > 0:
        if o["need"] >= 6:
            s += f"; TRAUMA RISK {round(o['p_trauma'] * 100)}% (at {stress}/{smax} only a 6 avoids trauma)"
        else:
            s += f"; TRAUMA RISK {round(o['p_trauma'] * 100)}% (at {stress}/{smax} needs {o['need']}+ to stay under)"
    return s


def armor_fits(scope: list[str], types: list[str]) -> bool:
    return "any" in scope or bool(set(scope) & set(types))


def push_fits(ability: dict, action: str, intent: str) -> bool:
    if action in ability.get("push_actions", []):
        return True
    low = (intent or "").lower()
    return any(k in low for k in ability.get("push_keywords", []))


def intent_alternatives(intent: str, action: str) -> list[str]:
    """Actions the intent suggests instead of `action`. If any intent word already fits `action` (climbing with
    Prowl), the intent backs the roll: no cross-action suggestion (round 12: Prowl climb -> 'study' came from 'key')."""
    low = (intent or "").lower()
    out: list[str] = []
    for word, acts in INTENT_ACTIONS.items():
        if re.search(rf"\b{re.escape(word)}", low):
            if action in acts:
                return []
            out += acts
    return list(dict.fromkeys(out))


def intent_actions(intent: str) -> list[str]:
    low = (intent or "").lower()
    out: list[str] = []
    for word, acts in INTENT_ACTIONS.items():
        if re.search(rf"\b{re.escape(word)}", low):
            out += acts
    return list(dict.fromkeys(out))
