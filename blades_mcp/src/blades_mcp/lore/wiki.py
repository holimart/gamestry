"""Render the lore store as a per-entity markdown wiki (one file per entity + index.md)."""
from __future__ import annotations

from pathlib import Path

from .store import LoreStore
from .query import dossier


def render(st: LoreStore, out: str, min_facts: int = 1) -> int:
    o = Path(out)
    o.mkdir(parents=True, exist_ok=True)  # raw-io: wiki export
    index = {}
    n = 0
    for eid, e in sorted(st.entities.items()):
        fs = st.about(eid)
        if len(fs) < min_facts:
            continue
        typ = e.get("type", "npc")
        d = o / f"{typ}s"
        d.mkdir(exist_ok=True)  # raw-io: wiki export
        cur = {f["attr"]: f["value"] for f in fs if f["entity"] == eid and f["status"] == "current" and f["kind"] in ("trait", "status")}
        fm = ["---", f"id: {eid}", f"name: {e['name']}", f"type: {typ}"]
        for k in ("pronouns", "faction", "role", "status"):
            if k in cur:
                fm.append(f"{k}: {cur[k][:80]}")
        if e.get("aliases"):
            fm.append(f"aliases: {', '.join(e['aliases'][:5])}")
        fm.append("---")
        body = dossier(st, eid, budget=12000, events=30)
        (d / f"{eid}.md").write_text("\n".join(fm) + "\n" + body + "\n")  # raw-io: wiki export
        index.setdefault(typ, []).append((e["name"], f"{typ}s/{eid}.md", cur.get("role") or cur.get("faction") or ""))
        n += 1
    lines = ["# Campaign wiki index", "", "One page per entity. Pages list current facts first; 'outdated' lines were superseded.", ""]
    for typ, rows in sorted(index.items()):
        lines.append(f"## {typ}s ({len(rows)})")
        lines += [f"- [{nm}]({p})" + (f" — {extra[:60]}" if extra else "") for nm, p, extra in sorted(rows)]
        lines.append("")
    (o / "index.md").write_text("\n".join(lines))  # raw-io: wiki export
    return n
