"""Glue between blades_mcp campaigns and the lore store (round 11 merge of biglab/blades_lore).

- lore_dir(store, name): $LORE_DIR, else campaigns/<name>/lore
- link_state(lore, state): bridge.link + blades NPCs, places and leader aliases ('Old Marr' -> Rival smugglers)
- seed(lore, files, state): deterministic parse of a status.md / story-so-far.md pair (faction table, PC
  friend/rival lines, "Name, a role" introductions, one event fact per sentence that names a known entity) plus the
  FTS index; ingest --llm (Haiku) is the optional second pass.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .store import LoreStore, pronoun_for, pronoun_parts, slug

SEEDS = Path(__file__).resolve().parents[3] / "seeds"
INTRO_REV = re.compile(r"\b(?:[Hh]is|[Hh]er|[Tt]heir|[Tt]he|[Aa]n?) ((?:late |old |young )?[a-z][a-z]{2,20}(?: [a-z]{3,20})?), "
                       r"([A-Z][a-z]+(?: [A-Z][a-z]+)?),")
INTRO = re.compile(r"\b([A-Z][a-z]+(?: [A-Z][a-z]+)?), (?:a|an|the) ([a-z][a-z -]{2,40}?)(?=[,.;)]| who| whose)")
SKIP_NAMES = {"Ash", "Ilaria", "Lantern Tide", "Doskvol", "Silkshore", "Crew", "The"}
# round 12: status tables of action dots / attributes are not entities ('Study ●', 'Insight 1', '| Name |')
STAT_WORDS = {"insight", "prowess", "resolve", "hunt", "study", "survey", "tinker", "finesse", "prowl", "skirmish",
              "wreck", "attune", "command", "consort", "sway", "name", "who", "what", "item", "items", "load", "stat",
              "stats", "value", "track", "clock", "clocks", "stress", "trauma", "coin", "rep", "heat", "xp", "harm",
              "armor", "notes", "status", "playbook", "vice", "action", "actions", "attribute", "level", "tier"}


def junk_name(who: str) -> bool:
    """A table cell that is a stat, header or dot rating rather than a person/faction name."""
    w = re.sub(r"\s*\(.*?\)", "", who or "").strip()
    if not w or "●" in w or "○" in w or set(w) <= set("-: |"):
        return True
    first = re.split(r"[\s_]+", w.lower())[0]
    return first in STAT_WORDS or bool(re.fullmatch(r"[a-z]+[_ ]?\d+", w.lower()))


def purge_junk(st: LoreStore) -> int:
    """Drop entities seeded from stat tables (and their facts)."""
    bad = {eid for eid, e in st.entities.items() if junk_name(e.get("name") or eid) and e.get("type") != "clock"
           and not e.get("blades_id")}
    if not bad:
        return 0
    for eid in bad:
        st.entities.pop(eid, None)
    st.facts[:] = [f for f in st.facts if f.get("entity") not in bad and f.get("subject") not in bad]
    return len(bad)


def lore_dir(store, name: str) -> Path:
    env = os.environ.get("LORE_DIR")
    return Path(env) if env else store.dir(name) / "lore"


def open_lore(store, name: str) -> LoreStore:
    d = lore_dir(store, name)
    os.environ["LORE_DIR"] = str(d)  # the lore modules read it (hooks, CLI)
    return LoreStore(d)


def seed_files(seed: str) -> list[Path]:
    d = SEEDS / f"{seed}_lore"
    return sorted(d.glob("*.md")) if d.exists() else []  # raw-io: seed files


def link_state(st: LoreStore, state_path: Path) -> str:
    from .bridge import link

    msg = link(st, str(state_path))
    from ..engine import normalize

    from ..storage import read_path

    state = normalize(json.loads(read_path(state_path) or "{}"))
    n = 0
    for kind, table in (("npc", "npcs"), ("location", "places")):
        for bid, e in (state.get(table) or {}).items():
            eid = st.resolve(e["name"]) or st.add_entity(e["name"], kind, eid=slug(e["name"]))
            st.entities[eid]["blades_id"] = f"{table}.{bid}"
            for fct in [e.get("desc")] + list(e.get("facts") or []):
                if fct:
                    st.add_fact(eid, "note", fct, kind="event", origin="blades", source=f"blades:{table}.{bid}")
            if e.get("pronouns"):
                st.add_fact(eid, "pronouns", e["pronouns"], origin="blades", source=f"blades:{table}.{bid}", dedupe=False)
            n += 1
    for alias, ref in (state.get("aliases") or {}).items():
        f = (state.get("factions") or {}).get(ref.get("id"), {})
        target = st.resolve(ref.get("id", "")) or st.resolve(re.sub(r"\s*\(.*?\)", "", f.get("name", "")))
        if not target:
            continue
        person = st.resolve(alias)
        if person == target:
            continue
        # the leader is a person in lore: own entity, linked to the faction
        pid = person or st.add_entity(alias, "npc", eid=slug(alias))
        st.add_fact(pid, "faction", st.name(target), kind="trait", obj=target, origin="blades",
                    source="blades:aliases")
        named = [(w, pr) for w, pr in pronoun_parts(f.get("pronouns")) if w]  # only a named part is this person's
        p = pronoun_for("; ".join(f"{w} {pr}" for w, pr in named), [alias]) if named else None
        if p and not any(g["entity"] == pid and g["attr"] == "pronouns" and g.get("origin") == "blades" for g in st.facts):
            st.add_fact(pid, "pronouns", p, origin="blades", source="blades:aliases", dedupe=False)
        n += 1
    st.save_entities(); st.recompute(); st.save_facts()
    return msg + f"; {n} NPCs/places/leaders"


def _sentences(text: str) -> list[str]:
    text = re.sub(r"\*\*|__|`", "", text)
    out = []
    for line in text.splitlines():
        line = line.strip(" -*>#\t")
        if not line or line.startswith("|"):
            continue
        parts = re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])", line)
        merged: list[str] = []
        for p in parts:  # 'Tell Pell about Lt. Corve.' is one sentence
            if merged and re.search(r"\b(?:Lt|Sgt|Capt|Dr|St|Mr|Mrs|Ms|No)\.$", merged[-1]):
                merged[-1] += " " + p
            else:
                merged.append(p)
        out += [s.strip() for s in merged if len(s.strip()) > 12]
    return out


def seed(st: LoreStore, files: list[Path], state_path: Path | None = None) -> dict:
    """Deterministic seed of a campaign's lore from its status/story files."""
    from .ingest import deterministic

    stats = deterministic(st, [str(f) for f in files], base=files[0].parent if files else None)
    from ..storage import read_path

    if state_path and read_path(state_path) is not None:
        stats["link"] = link_state(st, Path(state_path))
    texts = {f.name: f.read_text(encoding="utf-8", errors="replace") for f in files}  # raw-io: seed files
    added = 0
    # 1. faction / NPC status table rows (status.md)
    for name, t in texts.items():
        for m in re.finditer(r"^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*$", t, re.M):
            who, status, notes = (x.strip() for x in m.groups())
            if who.lower() in ("who", "---") or set(who) <= set("-: ") or junk_name(who):
                continue
            eid = st.resolve(re.sub(r"\s*\(.*?\)", "", who).split(" / ")[0].split(" + ")[0]) or \
                st.add_entity(re.sub(r"\s*\(.*?\)", "", who).strip(), "npc")
            if st.add_fact(eid, "standing", status, origin="parse", source=name):
                added += 1
            for part in re.split(r";\s*", notes):
                if part and st.add_fact(eid, "note", part, kind="event", origin="parse", source=name):
                    added += 1
        # 2. PC relationships: "Friend: Roslyn Kellis (sister) · Rival: Darmot (watchman)"
        pc = None
        for line in t.splitlines():
            h = re.match(r"^\*\*([A-Z][a-z]+)\b.*?\*\*|^## ([A-Z][a-z]+)\b", line)
            if h:
                pc = (h.group(1) or h.group(2)).lower()
            for rel, who, role in re.findall(r"\b(Friend|Rival|Sister|Vice purveyor)[^:]*:\s*([A-Z][\w']+(?: [A-Z][\w']+)?)"
                                             r"(?:,? \(?([a-z][\w -]+)\)?)?", line):
                if pc not in ("ash", "ilaria") or who in SKIP_NAMES:
                    continue
                eid = st.resolve(who) or st.add_entity(who, "npc")
                if st.add_fact(eid, "relation", f"{rel.lower()} of {pc.title()}" + (f" ({role.strip()})" if role else ""),
                               kind="relation", obj=pc, origin="parse", source=name):
                    added += 1
        # 3. introductions: "Nyelle, a spirit trafficker" / "his late wife, Celene,"
        intros = [(m.group(1), m.group(2)) for m in INTRO.finditer(t)] + \
            [(m.group(2), m.group(1)) for m in INTRO_REV.finditer(t)]
        for who, role in intros:
            role = role.strip()
            if who in SKIP_NAMES:
                continue
            eid = st.resolve(who) or st.add_entity(who, "npc")
            if st.add_fact(eid, "role", role, origin="parse", source=name):
                added += 1
    st.save_entities()
    # 4. every sentence that names a known NPC/faction becomes an event fact (newest file section wins nothing:
    #    these are history, not single-valued traits)
    for name, t in texts.items():
        for s in _sentences(t):
            for eid in st.find_mentions(s, 6):
                if eid in ("ash", "ilaria", "crew") or st.entities.get(eid, {}).get("type") == "clock":
                    continue
                if st.add_fact(eid, "history", s[:300], kind="event", origin="parse", source=name, quote=s[:300]):
                    added += 1
    stats["purged"] = purge_junk(st)
    st.save_entities(); st.recompute(); st.save_facts()
    stats["seed_facts"] = added
    stats["entities"] = len(st.entities)
    return stats
