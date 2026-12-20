"""MCP integration. Two ways to use it:

1) Merge into blades_mcp later:   from blades_mcp.lore.mcp_tools import register; register(mcp)   (inside build_server)
2) Standalone server:             python -m blades_mcp.lore.mcp_tools     (stdio; lore dir from $LORE_DIR)

Tools are prefixed `lore_` so they never clash with blades tools.
"""
from __future__ import annotations

from .store import LoreStore
from . import query as Q
from .far import gm_footer as far_footer


def register(mcp, store_factory=LoreStore):
    @mcp.tool()
    def lore_who(name: str) -> str:
        """Dossier of an NPC/faction/place/item/clock: current facts, marks, promises, lies, secrets, outdated values.
        Ends with a GM-only block of far facts (people and factions NOT linked to this one) and a tactic."""
        st = store_factory()
        return Q.who(st, name) + far_footer(st, name)

    @mcp.tool()
    def lore_where(place: str) -> str:
        """What is known about a place, and every fact that mentions it."""
        return Q.where(store_factory(), place)

    @mcp.tool()
    def lore_timeline(entity: str) -> str:
        """All facts about an entity by session, including superseded ones."""
        return Q.timeline(store_factory(), entity)

    @mcp.tool()
    def lore_search(text: str) -> str:
        """Search facts and raw passages (BM25). Ends with a GM-only far-facts block."""
        st = store_factory()
        return Q.search(st, text) + far_footer(st, text)

    @mcp.tool()
    def lore_related(entity: str) -> str:
        """Relationship graph around an entity. Ends with a GM-only far-facts block (what is NOT related)."""
        st = store_factory()
        return Q.related(st, entity) + far_footer(st, entity)

    @mcp.tool()
    def lore_obligations(kind: str = "promises", who: str = "") -> str:
        """Open social obligations. kind: promises | lies | debts | secrets | claims."""
        kinds = {"promises": ("promise",), "lies": ("lie",), "debts": ("debt",), "secrets": ("secret",), "claims": ("claim",)}[kind]
        return Q.by_kind(store_factory(), kinds, who or None)

    @mcp.tool()
    def lore_scene(text: str, budget: int = 3500) -> str:
        """Size-capped dossier for the entities named in a scene description. Ends with a GM-only far-facts block."""
        st = store_factory()
        return Q.scene(st, text, budget) + far_footer(st, text)

    @mcp.tool()
    def lore_check(draft: str, llm: bool = False) -> str:
        """Flag contradictions (pronouns, dead NPCs, outdated values, left/right) and unknown names in a draft reply."""
        from .check import check
        return check(store_factory(), draft, llm=llm)

    @mcp.tool()
    def lore_conflicts() -> str:
        """Open contradictions in the records for the GM to rule on."""
        return Q.conflicts(store_factory())

    @mcp.tool()
    def lore_add(entity: str, attr: str, value: str, kind: str = "trait", session: int = 0, retcon: bool = False) -> str:
        """Record a fact (kind: trait|mark|relation|event|promise|debt|lie|secret|claim)."""
        st = store_factory()
        eid = st.resolve(entity) or st.add_entity(entity)
        f = st.add_fact(eid, attr, value, kind=kind, session=session or None, retcon=retcon, origin="manual", source="mcp")
        st.save_entities(); st.recompute(); st.save_facts()
        return f"added {f['id']}" if f else "already known"

    return mcp


def main():
    from mcp.server.mcpserver import MCPServer
    mcp = MCPServer("lore", instructions="World memory for a long Blades campaign. Check lore before inventing details about known NPCs.")
    register(mcp)
    mcp.run()


if __name__ == "__main__":
    main()
