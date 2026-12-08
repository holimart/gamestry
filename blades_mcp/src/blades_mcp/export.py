"""Render state.json to a status.md-like markdown sheet."""
from __future__ import annotations

from . import data as gamedata

ACTION_ORDER = {
    "insight": ["hunt", "study", "survey", "tinker"],
    "prowess": ["finesse", "prowl", "skirmish", "wreck"],
    "resolve": ["attune", "command", "consort", "sway"],
}


def signed(n: int | None) -> str:
    if n is None:
        return ""
    if n > 0:
        return f"+{n}"
    if n < 0:
        return f"−{abs(n)}"
    return "0"


def dots(n: int) -> str:
    return "●" * n


def clock_str(c: dict) -> str:
    return "●" * c["filled"] + "◯" * (c["size"] - c["filled"])


def _abilities(ch: dict) -> str:
    out = []
    for ab in ch.get("abilities", []):
        s = f"**{ab['name']}**"
        if ab.get("note"):
            s += f" ({ab['note']})"
        out.append(s)
    return ", ".join(out)


def _action_table(ch: dict) -> list[str]:
    attrs = {a: sum(1 for x in acts if ch["actions"].get(x, 0) > 0) for a, acts in ACTION_ORDER.items()}
    cols = {a: [f"{x.capitalize()} {dots(ch['actions'][x])}" for x in acts if ch["actions"].get(x, 0) > 0]
            for a, acts in ACTION_ORDER.items()}
    rows = max(len(v) for v in cols.values()) if cols else 0
    lines = [f"| Insight {attrs['insight']} | Prowess {attrs['prowess']} | Resolve {attrs['resolve']} |", "|---|---|---|"]
    for i in range(rows):
        cells = [cols[a][i] if i < len(cols[a]) else "" for a in ACTION_ORDER]
        lines.append("| " + " | ".join(cells) + " |")
    return lines


def _harm(ch: dict) -> str:
    parts = []
    names = gamedata.rules_config()["harm_names"]
    for lvl in ("4", "3", "2", "1"):
        for h in ch["harm"].get(lvl, []):
            parts.append(f"{h} (L{lvl} {names[lvl]})")
    s = ", ".join(parts) if parts else "none"
    if parts:
        s += f" · healing {ch.get('healing', 0)}/4"
    return s


def render_character(ch: dict, cfg: dict) -> list[str]:
    title = ch["name"]
    if ch.get("alias"):
        title += f" ({ch['alias']})"
    title += f" — {ch['playbook']}"
    if ch.get("player"):
        title += f" ({ch['player']})"
    L = [f"## {title}"]
    L.append(f"- Heritage: {ch.get('heritage') or '?'} · Background: {ch.get('background') or '?'}")
    L.append(f"- Abilities: {_abilities(ch)}")
    L.append(f"- Friend: {ch.get('friend') or '?'} · Rival: {ch.get('rival') or '?'}")
    v = ch.get("vice") or {}
    L.append(f"- Vice: {v.get('type') or '?'} — {v.get('purveyor') or '?'}")
    if ch.get("joined"):
        L.append(f"- Joined: {ch['joined']}")
    L.append("")
    L += _action_table(ch)
    L.append("")
    trauma = f"Trauma: {ch['trauma']}/{cfg['trauma_max']}"
    if ch.get("traumas"):
        trauma += f" ({', '.join(ch['traumas'])})"
    armor_note = ch.get("armor_note")
    sa = None
    for ab in ch.get("abilities", []):
        if ab["name"] in cfg["special_armor_abilities"]:
            sa = ab["name"]
    L.append(f"- Stress: {ch['stress']}/{cfg['stress_max']} · {trauma}")
    harm_line = f"- Harm: {_harm(ch)}"
    if sa:
        harm_line += f" · {sa} armor " + ("(recharges next score)" if ch["armor"].get("special_used") else "(ready)")
    if armor_note:
        harm_line += f" · {armor_note}"
    L.append(harm_line)
    xp = ch["xp"]
    t = cfg["xp_track"]
    L.append(f"- XP: Insight {xp['insight']}/{t['insight']} · Prowess {xp['prowess']}/{t['prowess']} · "
             f"Resolve {xp['resolve']}/{t['resolve']} · Playbook {xp['playbook']}/{t['playbook']}")
    if ch.get("stash"):
        L.append(f"- Stash: {ch['stash']}")
    if ch.get("owes"):
        L.append(f"- Owes: {ch['owes']}")
    if ch.get("status") and ch["status"] != "active":
        L.append(f"- Status: {ch['status']}")
    for p in ch.get("pending", []):
        L.append(f"- PENDING: {p['type']}" + (f" ({p.get('track')})" if p.get("track") else ""))
    for f in ch.get("facts", []):
        L.append(f"- Fact: {f}")
    L.append("")
    return L


def render_status(state: dict) -> str:
    cfg = gamedata.rules_config(state.get("config"))
    title = state.get("meta", {}).get("title") or "Blades Playtest — Status"
    L = [f"# {title}", ""]
    L.append(f"_Phase: {state['phase']}_")
    L.append("")
    for ch in state["characters"].values():
        L += render_character(ch, cfg)

    crew = state.get("crew")
    if crew:
        L.append(f"## Crew — {crew['name']} ({crew['type']})")
        cap = cfg["rep_track"] - crew.get("turf", 0)
        L.append(f"- **Tier {crew['tier']}** · Hold {crew['hold']} · Rep {crew['rep']}/{cap} · Heat {crew['heat']} · Wanted {crew['wanted']}")
        adv = crew.get("advances", 0)
        adv_s = {0: "", 1: " (advanced once)"}.get(adv, f" (advanced {adv}x)")
        L.append(f"- Coin: {crew['coin']} · Crew XP {crew['xp']}/{cfg['crew_xp_track']}{adv_s}")
        if crew.get("upgrade_boxes"):
            L.append(f"- Unspent upgrade boxes: {crew['upgrade_boxes']}")
        L.append(f"- Ability: {', '.join(crew['abilities'])} · Reputation: {crew.get('reputation') or '?'}")
        lair = crew.get("lair") or {}
        status = f" ({lair['status']})" if lair.get("status") else ""
        L.append(f"- Lair{status}: {lair.get('description', '')} ({', '.join(crew.get('upgrades', []))})")
        if crew.get("vehicle"):
            L.append(f"- Vehicle: {crew['vehicle']}")
        for c in crew.get("cohorts", []):
            L.append(f"- Cohort: {c['name']} ({c['type']}, quality {c.get('quality')})")
        for ob in crew.get("upkeep", crew.get("obligations", [])):
            s = f"- Pays {ob['to']} {ob['coin']} coin/{ob['per']}"
            if ob.get("note"):
                s += f" — {ob['note']}"
            if ob.get("owed"):
                s += f" · OWED {ob['owed']}"
            L.append(s)
        for n in crew.get("notes", []):
            L.append(f"- {n}")
        L.append("")

    if state.get("assets"):
        L.append("## Assets")
        for a in state["assets"]:
            s = f"- {a['name']}"
            if a.get("quality") is not None:
                s += f" (quality {a['quality']})"
            if a.get("notes"):
                s += f" — {a['notes']}"
            L.append(s)
        L.append("")

    if state.get("factions"):
        L.append("## Faction / NPC status")
        L.append("| Who | Status | Notes |")
        L.append("|---|---|---|")
        for f in state["factions"].values():
            st = signed(f["status"]) if f.get("status") is not None else (f.get("label") or "")
            notes = f.get("notes") or ""
            if f.get("facts"):
                notes = (notes + " · " if notes else "") + " · ".join(f["facts"])
            L.append(f"| {f['name']} | {st} | {notes} |")
        L.append("")

    if state.get("clocks"):
        L.append("## Clocks")
        for c in state["clocks"].values():
            s = f"- {c['name']} {clock_str(c)} {c['filled']}/{c['size']}"
            if c.get("frozen"):
                s += f" (frozen{(' ' + c['frozen_reason']) if c.get('frozen_reason') else ''})"
            if c.get("completed"):
                s += " (COMPLETE)"
            if c.get("on_complete"):
                s += f" → {c['on_complete']}"
            L.append(s)
        L.append("")

    for sec in state.get("sections", []):
        L.append(f"## {sec['title']}")
        L.append(sec["body"].rstrip())
        L.append("")

    if state.get("score"):
        sc = state["score"]
        L.append(f"## Current score — {sc['name']}")
        L.append(f"- Target: {sc.get('target')} (tier {sc.get('target_tier')}) · Plan: {sc.get('plan_type')} · Detail: {sc.get('detail')}")
        L.append(f"- Position: {sc['position']} · Effect: {sc['effect']}")
        for cid, lo in sc["loadout"].items():
            used = sum(i["load"] for i in lo["items"])
            items = ", ".join(i["name"] for i in lo["items"]) or "nothing declared"
            L.append(f"- {cid}: {lo['load']} load {used}/{lo['capacity']} — {items}")
        L.append("")

    open_threads = [t for t in state.get("threads", []) if t.get("status") == "open"]
    if open_threads:
        L.append("## Open threads")
        for t in open_threads:
            L.append(f"- {t['text']}")
        L.append("")

    if state.get("notes"):
        L.append("## Notes")
        for n in state["notes"]:
            L.append(f"- {(n.get('subject') + ': ') if n.get('subject') else ''}{n['text']}")
        L.append("")

    if state.get("session_log"):
        L.append("## Log")
        for e in state["session_log"]:
            L.append(f"{e['n']}. {e['text']}")
        L.append("")
    return "\n".join(L).rstrip() + "\n"
