"""Far facts: a GM-only footer on lore answers with 1-2 things FAR from what was asked (graph distance >= 3 or not
connected at all), a faction acting on its own agenda, and one tactic picked at random.

Why: a GM that only ever sees the dossier it asked for ties every new face to the plot it already knows (the random
rich family's uncle becomes the antagonist's agent). The footer keeps the rest of the world in view: other people
with their own business, coincidences that are NOT connections, strangers who want something from the crew.

    footer(st, query)            the block for a lore answer ("" when off or nothing far is known)
    far_block(st, subjects, ...) the block itself (deterministic with rng=random.Random(seed))

Off: table feature flag `far_facts` (configure) or env BLADES_FAR_FACTS=0. Seed: env BLADES_FAR_SEED (tests, evals).
Graph: lore entities; edges = a fact's entity <-> its obj, <-> entities its value names, same faction. The PCs and the
crew are not hubs (every NPC knows the crew; that makes nothing close).
"""
from __future__ import annotations

import json
import os
import random
import re
from collections import deque
from pathlib import Path

GM_ONLY = "[GM-only, never mention to the player]"
HUBS = {"ash", "ilaria", "crew"}
SKIP_ATTRS = {"pronouns", "lore_edit", "portrait_extra", "voice", "eyes", "hair", "build", "attire", "age",
              "not_true"}
# what makes a far fact useful for the GM: wants and dealings first, looks last
FACT_RANK = {"wants": 0, "offer": 1, "secret": 1, "knows": 2, "promise": 2, "debt": 2, "event": 3, "relation": 4,
             "trait": 5, "status": 5, "claim": 6, "attitude": 6, "mark": 7}
TACTICS = {
    "distant": "Distant fact: let one of these touch the next scene on its own terms (seen, overheard, in passing).",
    "coincidence": "A coincidence that is NOT a connection: someone above turns up near this business for their "
                   "own unrelated reasons. Do not tie them to it.",
    "faction": "An unrelated faction acts on its own agenda this week; the crew may only see the ripples.",
    "stranger": "A stranger with no tie to this wants something from the crew (a job, a favour, a grudge).",
    "nothing": "No device this time: play the scene straight; just remember the city is bigger than this plot.",
}


def _off(v: str | None) -> bool:
    return (v or "").strip().lower() in ("0", "false", "off", "no")


def campaign_dir(st) -> Path | None:
    root = Path(getattr(st, "root", "") or "")
    return root.parent if root.name == "lore" else None


def _campaign_bits(st) -> tuple[dict, str]:
    """(state, recent narration text) of the campaign that owns this lore dir; ({}, '') when there is none."""
    cdir = campaign_dir(st)
    if cdir is None:
        return {}, ""
    try:
        from ..storage import space_for_dir

        sp = space_for_dir(cdir)
        state = json.loads(sp.read_state_text() or "{}")
    except Exception:  # noqa: BLE001 - the footer is never fatal
        return {}, ""
    recent = ""
    try:
        lines = sp.read_lines("narration/narration.jsonl", last=60) if sp.exists("narration/narration.jsonl") else []
        recent = "\n".join(json.loads(l).get("text", "") for l in lines if l.strip())
    except Exception:  # noqa: BLE001
        pass
    return state, recent


def enabled(state: dict | None) -> bool:
    if _off(os.environ.get("BLADES_FAR_FACTS")):
        return False
    try:
        from .. import data as gamedata
        from ..features import resolve

        f = resolve(gamedata.load("rules").get("features"), ((state or {}).get("config") or {}).get("features"))
        return bool(f.get("far_facts", True))
    except Exception:  # noqa: BLE001
        return True


def rng_default() -> random.Random:
    seed = os.environ.get("BLADES_FAR_SEED")
    return random.Random(seed) if seed else random.Random()


def graph(st) -> dict[str, set[str]]:
    live = {eid for eid, e in st.entities.items() if not e.get("merged_into")}
    adj: dict[str, set[str]] = {e: set() for e in live}

    def link(a, b):
        a, b = st.canonical(a) if a else a, st.canonical(b) if b else b
        if a and b and a != b and a in adj and b in adj and a not in HUBS and b not in HUBS:
            adj[a].add(b)
            adj[b].add(a)

    factions: dict[str, list[str]] = {}
    for f in st.facts:
        if f.get("status") in ("superseded", "rejected") or f.get("attr") == "lore_edit":
            continue
        ent = f.get("entity")
        if f.get("obj"):
            link(ent, f["obj"])
        for m in st.find_mentions(f.get("value") or "", 6):
            link(ent, m)
        if f.get("attr") == "faction" and f.get("status") == "current":
            factions.setdefault(re.sub(r"\W+", " ", str(f["value"]).lower()).strip(), []).append(ent)
            target = st.resolve(f["value"])
            if target:
                link(ent, target)
    for mates in factions.values():
        for a in mates:
            for b in mates:
                link(a, b)
    return adj


def distances(adj: dict[str, set[str]], sources: list[str]) -> dict[str, int]:
    dist = {s: 0 for s in sources if s in adj}
    q = deque(dist)
    while q:
        a = q.popleft()
        for b in adj.get(a, ()):
            if b not in dist:
                dist[b] = dist[a] + 1
                q.append(b)
    return dist


def best_fact(st, eid: str, rng: random.Random) -> str | None:
    fs = [f for f in st.facts if st.canonical(f.get("entity") or "") == eid
          and f.get("status") not in ("superseded", "rejected") and f.get("attr") not in SKIP_ATTRS
          and "proposed for portrait" not in (f.get("source") or "") and len(f.get("value") or "") > 8]
    if not fs:
        return None
    top = min(FACT_RANK.get(f.get("kind"), 8) for f in fs)
    pool = [f for f in fs if FACT_RANK.get(f.get("kind"), 8) <= top + 1]
    f = rng.choice(pool)
    v = re.sub(r"\s+", " ", f["value"]).strip()
    return (v[:170] + "…") if len(v) > 170 else v


def _faction_line(st, state: dict, near_names: set[str], rng: random.Random) -> str | None:
    """A campaign faction not near the subject (sometimes, or when there is none, a city faction from the oracle
    tables: the city is bigger than the campaign's cast)."""
    facs = []
    for f in (state.get("factions") or {}).values():
        name = re.sub(r"\s*\(.*?\)", "", f.get("name") or "").strip()
        eid = st.resolve(name) if name else None
        if not name or name.lower() in near_names or (eid and eid in near_names):
            continue
        if eid and st.entities.get(eid, {}).get("type") in ("npc", "pc"):  # the state's faction table holds people too
            continue
        if f.get("notes") or f.get("facts"):
            facs.append(f)
    try:
        from .. import data as gamedata

        world = gamedata.load("oracles").get("world_factions") or []
    except Exception:  # noqa: BLE001
        world = []
    if facs and (not world or rng.random() < 0.65):
        f = rng.choice(facs)
        bits = [str(b).rstrip(". ") for b in [f.get("notes")] + list(f.get("facts") or [])[:1] if b]
        st_ = f.get("status")
        tag = f" (status {st_:+d})" if isinstance(st_, int) else ""
        return f"{f.get('name')}{tag}: {'; '.join(bits)[:200]}. Its own agenda moves this week."
    return rng.choice(world) if world else None


def subjects_for(st, query: str) -> list[str]:
    """What a lore query is about: the entity it names, the entities named in it, else the owners of the facts
    it matches (a search for 'uncle hourglass' is about whoever those facts belong to)."""
    eid = st.resolve(query)
    if eid:
        return [eid]
    named = st.find_mentions(query or "", 6)
    if named:
        return named
    from .store import STOP

    words = [w for w in re.findall(r"[a-z0-9']+", (query or "").lower()) if len(w) > 2 and w not in STOP]
    score: dict[str, int] = {}
    for f in st.facts:
        if f.get("status") == "superseded" or not words:
            continue
        hay = (f.get("value") or "").lower()
        n = sum(1 for w in words if w in hay)
        if n:
            e = st.canonical(f.get("entity") or "")
            score[e] = score.get(e, 0) + n
    return [e for e, _ in sorted(score.items(), key=lambda x: -x[1])[:4] if e not in HUBS]


def far_block(st, subjects: list[str], state: dict | None = None, recent: str = "", rng: random.Random | None = None,
              n: int = 2, tactic: str | None = None) -> str:
    """The GM-only block: up to n far entities with one fact each, a faction agenda, one tactic, the hint."""
    rng = rng or rng_default()
    state = state or {}
    subj = [st.canonical(s) for s in subjects if s]
    adj = graph(st)
    dist = distances(adj, subj)
    seen_recent: dict[str, int] = {}
    if recent:
        low = recent.lower()
        for eid in st.find_mentions(recent, 60):
            seen_recent[eid] = max(1, low.count(st.name(eid).lower()))
    cands = []
    for eid, e in st.entities.items():
        if eid in HUBS or e.get("merged_into") or e.get("hidden") or e.get("type") in ("clock", "pc") or eid in subj:
            continue
        d = dist.get(eid)
        if d is not None and d < 3:
            continue
        fact = best_fact(st, eid, rng)
        if not fact:
            continue
        w = 1.0 / (1 + 2 * seen_recent.get(eid, 0))  # rarely seen lately -> more likely
        cands.append((w, eid, d, fact))
    picks = []
    pool = list(cands)
    while pool and len(picks) < n:
        tot = sum(c[0] for c in pool)
        r = rng.random() * tot
        for i, c in enumerate(pool):
            r -= c[0]
            if r <= 0:
                picks.append(pool.pop(i))
                break
        else:
            picks.append(pool.pop())
    near = {st.name(e).lower() for e, d in dist.items() if d < 3}
    near |= {e for e, d in dist.items() if d < 3}
    fac = _faction_line(st, state, near, rng)
    if not picks and not fac:
        return ""
    what = ", ".join(st.name(s) for s in subj) or "this"
    lines = [f"{GM_ONLY} The world beyond {what} (far from it; NOT linked to it):"]
    for _w, eid, d, fact in picks:
        typ = st.entities.get(eid, {}).get("type", "?")
        lines.append(f"- {st.name(eid)} ({typ}{', unconnected' if d is None else ''}): {fact.rstrip('.')}.")
    if fac:
        lines.append(f"- Faction on its own business: {fac}")
    key = tactic if tactic in TACTICS else rng.choice(list(TACTICS))
    lines.append(f"Tactic this time ({key}): {TACTICS[key]}")
    lines.append("Keep these unconnected unless the story earns the link: most people have their own business. "
                 "More of the world: lore related / lore search <name>.")
    return "\n".join(lines)


def footer(st, query: str, rng: random.Random | None = None) -> str:
    """'\\n\\n' + far block for a lore answer about `query` ('' when off, or the query names nothing known)."""
    try:
        state, recent = _campaign_bits(st)
        if not enabled(state):
            return ""
        subjects = subjects_for(st, query)
        block = far_block(st, subjects, state=state, recent=recent, rng=rng)
    except Exception:  # noqa: BLE001 - a footer never breaks a lookup
        return ""
    return ("\n\n" + block) if block else ""


def gm_footer(st, query: str, rng: random.Random | None = None, far: bool = True) -> str:
    """What a GM lookup ends with: the hidden truths already set about the subject, then the far facts."""
    out = ""
    cdir = campaign_dir(st)
    if cdir is not None:
        try:
            from ..canon.secrets import gm_block

            names = [st.name(e) for e in subjects_for(st, query)] or [query]
            out += gm_block(cdir, names + ([query] if query not in names else []))
        except Exception:  # noqa: BLE001
            pass
    return out + (footer(st, query, rng) if far else "")
