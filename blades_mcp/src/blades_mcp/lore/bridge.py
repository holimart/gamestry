"""Link lore entities to blades_mcp campaign state (read-only).

blades_mcp keeps NPCs and factions in state.json["factions"][id] = {id, name, status, notes, pronouns, ...}.
That state is authoritative for MECHANICS (faction status/standing, pronouns the GM set via the helper);
lore holds the NARRATIVE facts. `link` maps each blades entry to a lore entity (by id, then name) and records
blades values as facts with origin='blades', which always win supersession (see store.recompute).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .store import LoreStore, pronoun_for, pronoun_parts, slug


def link(st: LoreStore, state_path: str) -> str:
    from ..storage import read_path

    state = json.loads(read_path(state_path) or "{}")
    n_link = n_new = 0
    # drop previous blades facts (re-sync)
    st._facts = [f for f in st.facts if f.get("origin") != "blades"]
    for bid, e in (state.get("factions") or {}).items():
        raw = e.get("name") or bid
        name = re.sub(r"\s*\(.*?\)", "", raw).split(" / ")[0].strip()
        eid = st.resolve(bid) or st.resolve(name) or st.resolve(raw)
        if not eid:
            eid = st.add_entity(name, "npc" if e.get("pronouns") else "faction", eid=slug(name)); n_new += 1
        else:
            n_link += 1
        st.entities[eid]["blades_id"] = bid
        if e.get("pronouns"):
            # 'Pell he/him; Sister Ines she/her' is per person: each part goes to the entity it names
            ent = st.entities[eid]
            own = pronoun_for(e["pronouns"], [raw, name, ent.get("name")] + list(ent.get("aliases") or []))
            if own:
                st.add_fact(eid, "pronouns", own, origin="blades", source=f"blades:{bid}", dedupe=False)
            for who, p in pronoun_parts(e["pronouns"]):
                person = st.resolve(who) if who else None
                if person and person != eid and person in st.entities:
                    st.add_fact(person, "pronouns", p, origin="blades", source=f"blades:{bid}", dedupe=False)
        if e.get("status") is not None:
            st.add_fact(eid, "standing", str(e["status"]), origin="blades", source=f"blades:{bid}", dedupe=False)
        if e.get("notes"):
            st.add_fact(eid, "blades_notes", e["notes"], kind="event", origin="blades", source=f"blades:{bid}", dedupe=False)
    for c in (state.get("clocks") or {}).values() if isinstance(state.get("clocks"), dict) else (state.get("clocks") or []):
        if isinstance(c, dict) and c.get("name"):
            eid = st.resolve(c["name"]) or st.add_entity(c["name"], "clock", eid="clock_" + slug(c["name"]))
            st.add_fact(eid, "value", f"{c.get('filled', c.get('value', 0))}/{c.get('size', c.get('segments', '?'))}",
                        origin="blades", source="blades:clocks", dedupe=False)
    st.save_entities(); st.recompute(); st.save_facts()
    return f"linked {n_link} blades entries to lore entities, created {n_new}"
