"""MCP server (stdio) for Blades in the Dark bookkeeping.

A helper, not a gatekeeper: the GM narrates; this server keeps the numbers,
applies what the rules apply automatically and says so (auto_applied), warns
about rules-as-written deviations instead of refusing (warnings), reminds about
game state (reminders), surfaces related fiction (hooks), and keeps a rich
transcript (journal / narration=).
"""
from __future__ import annotations

import json
import os
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import data as gamedata
from . import features as feats
from .dice import Dice
from .engine import Engine
from .cchooks import GM_ONLY
from .agency import GUARDED_TOOLS
from .errors import RuleError
from .importer import SEEDS_DIR, export_markdown, import_seed
from .options import after_roll, next_options, pre_action_warnings
from .engine import is_decision_thread
from .reminders import dedupe_warnings, hooks, pronouns_in, reminders
from .store import CampaignStore

INSTRUCTIONS = """ALWAYS call these tools by their full name: mcp__blades__<tool> (e.g. mcp__blades__note,
mcp__blades__action_roll). If your harness defers tools, load them all at once with the ToolSearch line at the end.
Blades in the Dark bookkeeping helper. You are the GM: you narrate, this server keeps the numbers.
Start or resume with session_brief (add checklist=true for the phase checklist).
Rolls: action_roll / resist / group_action / fortune_roll. Pass narration="<a paragraph of fiction>" and the dice
line plus your prose go into transcript.md in the same call. Write other scenes with journal.
Score: score op=start (tier gap auto) -> rolls -> score op=payoff (also upkeep, entanglement, passive heat).
Downtime: downtime op=activities with a list. Session end: advance op=session_end.
Consequences: action_roll(..., consequence='...', harm=2) on a partial/fail records a PENDING consequence and returns
the player's choices (fitting armor, resist attribute with real dice and trauma odds, accept). Ask the player, then
consequence(op='resist'|'accept'). Only when the player already chose: player_chose_resist=true with resist=...
Nothing blocks the fiction: rules-as-written deviations are applied and returned in `warnings`; automatic effects
are listed in `auto` (narrate them or undo_last). `reminders` = state worth attention (each shown once, then quiet);
`hooks` = related NPC facts/threads to weave in. Responses are terse; verbosity='full' or get_state for detail.
Rolls without narration are journaled with a placeholder: backfill with journal(op='fill', log_ref=N).
Helper behaviour is tunable per campaign with configure (presets, flags).
Narrate at least a paragraph per roll. Show the player every roll: copy the result's 🎲 line verbatim into your reply.
TABLE TALK STAYS IN THE FICTION. Never mention tools, tool names, errors, gates, waivers, checks, logs or ids to the
player, and never narrate your own fixes ("the server rejected...", "I had to waive..."). Text marked
"[GM-only, never mention to the player]" (all errors and gate lists) is for you alone: fix it silently, then give
the player your complete in-fiction reply. A guard that says "ask the player" is the exception: put that question to
the player in the fiction (e.g. "Consort 1 or Sway at 0d?") and re-send with confirm only if they choose it.
A "No such tool" error means a bare tool name: re-call it as mcp__blades__<tool> and say nothing about it."""

Position = Literal["controlled", "risky", "desperate"]
Effect = Literal["zero", "limited", "standard", "great", "extreme"]
CTX_SKIP = {"verbosity", "resist", "campaign", "op", "manual_dice", "override", "position", "effect", "push", "heat_profile",
            "activity", "track", "kind", "loads", "entanglement", "checklist"}


def option_labels(opts: list[dict]) -> list[str]:
    """Short one-line labels for next_options (get_options(detail=true) returns the full dicts)."""
    out = []
    for o in opts:
        args = ", ".join(f"{k}={v!r}" for k, v in (o.get("args") or {}).items())
        tool = o["tool"]
        call = f"mcp__blades__{tool}({args})" if tool.isidentifier() else tool
        out.append(f"{o['move']} -> {call}" if tool != "-" else o["move"])
    return out


HIDDEN_CHANGES = ("last_roll", "session.", "meta.", "score.rolls", "pending_consequences")  # bookkeeping noise; still in log.jsonl
Verbosity = Literal["terse", "full"]


OUTCOME_WORDS = {"crit": "critical success", "critical": "critical success", "success": "success",
                 "partial": "partial success", "fail": "failure", "failure": "failure"}


def _d(dice: Any) -> str:
    return "[" + ",".join(str(x) for x in dice) + "]" if isinstance(dice, list) else str(dice)


def player_line(result: Any, state: dict) -> str:
    """ONE player-facing line for every roll in a result (round 11: the player must see the dice), e.g.
    '🎲 Ash · Prowl 3d (risky/standard) [4,2,6] → 6 success'. Empty when nothing was rolled."""
    chars = state.get("characters") or {}

    def nm(cid: Any) -> str:
        c = chars.get(cid) if isinstance(cid, str) else None
        return c["name"] if c else str(cid or "").replace("_", " ").title()

    segs: list[str] = []

    def walk(r: Any) -> None:
        if isinstance(r, list):
            for x in r:
                walk(x)
            return
        if not isinstance(r, dict):
            return
        rt = r.get("roll_type")
        if rt == "action":
            segs.append(f"{nm(r['character'])} · {str(r['action']).title()} {r.get('pool', len(r['dice']))}d "
                        f"({r['position']}/{r['effect']}) {_d(r['dice'])} → {r['result']} "
                        f"{OUTCOME_WORDS.get(r['outcome'], r['outcome'])}")
        elif rt == "group":
            rolls = ", ".join(f"{nm(k)} {_d(v['dice'])}" for k, v in r["rolls"].items())
            segs.append(f"Group {str(r['action']).title()} led by {nm(r['leader'])}: {rolls} → "
                        f"{OUTCOME_WORDS.get(r['outcome'], r['outcome'])}")
        elif rt == "resist":
            if r.get("armor"):
                segs.append(f"{nm(r['character'])} resists with {r.get('ability') or r['armor']} armor → 0 stress")
            else:
                segs.append(f"{nm(r['character'])} resists with {str(r['attribute']).title()} {_d(r['dice'])} → "
                            f"{r['stress_cost']} stress")
        elif rt == "fortune":
            segs.append(f"Fortune {r['pool']}d {_d(r['dice'])} → {r['result']}")
        elif rt == "engagement":
            segs.append(f"Engagement {r['pool']}d {_d(r['dice'])} → {r['position']} start")
        elif rt == "engagement_bonus":
            segs.append(f"Engagement +{r['pool']}d {_d(r['dice'])} (all {_d(r['all_dice'])}) → {r['position']} start")
        elif rt == "entanglement":
            segs.append(f"Entanglement {_d(r['dice'])} → {r['result']}")
        elif isinstance(r.get("roll"), dict) and r["roll"].get("dice"):
            segs.append(f"{nm(r.get('character'))} · {str(r.get('activity', 'roll')).replace('_', ' ').title()} "
                        f"{_d(r['roll']['dice'])} → {r['roll']['result']}")
        for k in ("then", "resist", "entanglement", "auto_entanglement", "engagement", "roll_result"):
            if isinstance(r.get(k), (dict, list)) and k != "roll":
                walk(r[k])
    walk(result)
    return ("\U0001F3B2 " + "  |  ".join(dict.fromkeys(segs))) if segs else ""


def render_text(out: dict) -> str:
    """Plain-text response: one 'key: value' line per item (the player's 🎲 line first, bare)."""
    lines = []
    for k, v in out.items():
        if v in (None, [], {}, ""):
            continue
        if k == "show_player":
            lines.append(str(v))
            continue
        if isinstance(v, list):
            lines += [f"{k}: {x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)}" for x in v]
        elif isinstance(v, dict):
            lines.append(f"{k}: {json.dumps(v, ensure_ascii=False, separators=(',', ':'))}")
        else:
            lines.append(f"{k}: {v}")
    return "\n".join(lines)


def _short(v: Any, n: int = 60) -> str:
    if isinstance(v, (dict, list)):
        t = json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    else:
        t = str(v)
    return t if len(t) <= n else t[: n - 3] + "..."


def summarize_changes(changes: dict, limit: int = 8) -> str:
    """'crew.coin 3->5; clocks.x.filled 4->5' - the one-line state delta for terse responses."""
    parts = []
    for k, (old, new) in changes.items():
        if k.startswith(HIDDEN_CHANGES) or k in ("score", "downtime", "phase") or k.startswith("downtime.actions"):
            continue  # phase objects are summarized by the phase line / auto lines
        if old is None:
            parts.append(f"+{k}={_short(new)}")
        elif new is None:
            parts.append(f"-{k}")
        else:
            parts.append(f"{k} {_short(old, 30)}->{_short(new)}")
    more = len(parts) - limit
    return "; ".join(parts[:limit]) + (f"; +{more} more" if more > 0 else "")


def terse_json(out: dict) -> str:
    return json.dumps({k: v for k, v in out.items() if v not in (None, [], {}, "")}, ensure_ascii=False,
                      separators=(",", ":"))


def compact(v: Any) -> Any:
    """Drop None / empty values from a result for a leaner response (the log keeps everything)."""
    if isinstance(v, dict):
        return {k: compact(x) for k, x in v.items() if x is not None and x != [] and x != {}}
    if isinstance(v, list):
        return [compact(x) for x in v]
    return v


def _dice() -> Dice:
    seed = os.environ.get("BLADES_SEED")
    return Dice(seed=int(seed)) if seed else Dice()


def _context(args: dict) -> str:
    """All free text and names in the call arguments (for hooks / reminders matching)."""
    parts: list[str] = []

    def walk(v: Any) -> None:
        if isinstance(v, str):
            parts.append(v)
        elif isinstance(v, dict):
            for k, x in v.items():
                if k in CTX_SKIP:
                    continue
                if isinstance(x, dict):
                    parts.append(str(k))  # e.g. characters_xp {'ash': {...}}
                walk(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)

    walk(args)
    return " ".join(parts)


ROLL_MARKS = ("\U0001F3B2", "\U0001F6E1", "\U0001F4B0")


def dice_line(result: Any) -> str:
    """One-line mechanical summary of a result, for the transcript."""
    if isinstance(result, list):
        return " | ".join(x for x in (dice_line(r) for r in result) if x)
    if not isinstance(result, dict):
        return ""
    rt = result.get("roll_type")
    if rt == "action":
        extra = []
        pp = result.get("pool_parts", {})
        if pp.get("push"):
            extra.append("push")
        if pp.get("devils_bargain"):
            extra.append("devil's bargain")
        if result.get("assists"):
            extra.append("assist " + ",".join(result["assists"]))
        if result.get("amended"):
            extra.append(f"late {result['amended']}")
        pool = f"{result['pool']}d " if "pool" in result else ""
        mods = [f"{k} {v:+d}" for k, v in pp.items() if k not in ("rating", "push", "devils_bargain", "assists")]
        if mods:
            pool = f"{result['pool']}d ({result['action']} {pp.get('rating', 0)}, {', '.join(mods)}) "
        then = (" | " + dice_line(result["then"])) if isinstance(result.get("then"), dict) else ""
        pc = result.get("pending_consequence")
        if isinstance(pc, dict):
            then += f" | PENDING {pc['id']} '{pc['text']}'" + (f" L{pc['harm']}" if pc.get("harm") else "") + ": player chooses"
        if then == " | " and "requested_level" in result["then"]:
            th = result["then"]
            then = f" | harm L{th['level']} '{th['description']}'"
        return (f"\U0001F3B2 {result['character']} {result['action']} {pool}{result['dice']} -> {result['result']} "
                f"{result['outcome'].upper()} ({result['position']}, {result['effect']})" + (" · " + ", ".join(extra) if extra else "") + then)
    if rt == "group":
        rolls = ", ".join(f"{k} {v['dice']}" for k, v in result["rolls"].items())
        return f"\U0001F3B2 group {result['action']} led by {result['leader']}: {rolls} -> {result['outcome'].upper()}"
    if rt == "resist":
        h = result.get("harm")
        tail = ""
        if isinstance(h, dict):
            tail = " -> harm avoided" if not h.get("level") else f" -> harm L{h['level']} '{h.get('description', '')}'"
        if result.get("armor"):
            return f"\U0001F6E1 {result['character']} resists with {result.get('ability') or result['armor']} armor (0 stress)" + tail
        return (f"\U0001F3B2 {result['character']} resists ({result['attribute']}) {result['dice']} -> stress "
                f"{result['stress_cost']:+d}" + tail)
    if rt == "fortune":
        return f"\U0001F3B2 fortune {result['pool']}d {result['dice']} -> {result['result']} ({result['guide']})"
    if rt == "engagement":
        return f"\U0001F3B2 engagement {result['pool']}d {result['dice']} -> {result['position']} start (mods {result['modifiers']})"
    if rt == "engagement_bonus":
        return f"\U0001F3B2 engagement +{result['pool']}d {result['dice']} (all {result['all_dice']}) -> {result['position']} start"
    if rt == "entanglement":
        return f"\U0001F3B2 entanglement {result['dice']} -> {result['result']} ({result['band']}): {' / '.join(o['name'] for o in result['options'])}"
    if rt is None and isinstance(result.get("accepted"), str):
        h = result.get("harm") or {}
        return f"{result['consequence']} accepted: '{result['accepted']}'" + (f" -> harm L{h['level']}" if h.get("level") else "")
    if isinstance(result.get("resist"), dict) and "requested_level" in result:
        lv = result["level"]
        return dice_line(result["resist"]) + (f" -> harm avoided" if not lv else
                                              f" -> harm {result['requested_level']}->{lv} '{result['description']}'")
    if "roll" in result and isinstance(result["roll"], dict):
        r = result["roll"]
        return f"\U0001F3B2 {result.get('character')} {result.get('activity')} {r['dice']} -> {r['result']} {r['outcome']}"
    if "crew_coin" in result:
        line = f"\U0001F4B0 payoff +{result['coin']} coin (crew {result['crew_coin']}), rep {result['rep']['new']}, heat {result['heat']['new']}"
        if result.get("entanglement"):
            line += " | " + dice_line(result["entanglement"])
        return line
    if result.get("activity"):
        return f"{result['character']}: {result['activity']}"
    return ""


def consequence_hint(pc: dict, interface: str = "mcp") -> str:
    if interface == "cli":
        prefix = os.environ.get("BLADES_CLI_PREFIX", "blades")
        return (f"{prefix} consequence {pc['character']} <{pc['attribute']}|special|accept>"
                f" (or {prefix} resist {pc['character']} {pc['attribute']})")
    return (f"mcp__blades__consequence(character='{pc['character']}', op='resist', choice='{pc['attribute']}'|'special') "
            f"or op='accept'")


def placeholder_text(seq: int | str, interface: str = "mcp") -> str:
    """'narration pending' marker, spelled for the interface the GM is using."""
    if interface == "cli":
        prefix = os.environ.get("BLADES_CLI_PREFIX", "blades")
        return f'_(narration pending: {prefix} journal fill {seq} "...")_'
    return f"_(narration pending: mcp__blades__journal(op='fill', log_ref={seq}, text='...'))_"


def build_server(store: CampaignStore | None = None, interface: str = "mcp", player_source: Any = None,
                 extra_tools: Any = None) -> MCPServer:
    """player_source: where the player's latest message comes from (playerturns.TurnStore / ClaudeTranscriptSource).
    With one, a roll / resist / downtime / choice the player did not pick is refused inside the tool (voice table,
    contract C3). Without one (the `blades` CLI under Claude Code: its PreToolUse hook guards) nothing changes."""
    store = store or CampaignStore(dice=_dice())
    mcp = MCPServer("blades", instructions=INSTRUCTIONS)

    GUARD_ASK = {
        "zero_d": "ask the player whether they still want the 0d roll or the rated action named here",
        "crit": "ask the player whether this roll really has its own reason for the higher effect",
        "late_push": "ask the player whether they want to push / take the bargain after seeing the dice (RAW: before)",
        "engagement": "ask the player whether to override the engagement result",
        "reroll_after_undo": "ask the player whether to re-roll the undone roll",
    }

    GMP = f"{GM_ONLY} " if interface == "mcp" else ""

    def fail(e: RuleError) -> ToolError:
        kind = getattr(e, "guard", None)
        if interface == "mcp" and kind:  # round 12: a guard is the player's call, not a silent fix
            ask = GUARD_ASK.get(kind, "ask the player whether to go ahead")
            return ToolError(f"{GM_ONLY} This needs the player's choice: {ask}. Ask it in the fiction; re-send with "
                             f"confirm='{kind}' only if they choose it. Rejected ({e.rule}): {e.args[0]}")
        if interface == "mcp":  # round 11: errors are notes for the GM, phrased as a fix, never table talk
            return ToolError(f"{GM_ONLY} Fix this quietly and carry on with the scene; say nothing about it to the "
                             f"player. Rejected ({e.rule}): {e.args[0]}")
        return ToolError(f"Rejected ({e.rule}): {e.args[0]}")

    def respond(eng: Engine, result: Any, changes: dict, ctx: str, with_roll: bool, exclude: list[str] | None,
                recent: dict | None, phase_before: str | None) -> dict:
        """Build the response from the feature flags (see features.py)."""
        f = eng.feat
        full = f["result_detail"] == "full"
        out: dict[str, Any] = {}
        pl = player_line(result, eng.state)
        if pl:
            out["show_player"] = pl  # copy verbatim into the reply
        if full:
            out["result"] = compact(result)
        else:
            line = dice_line(result)
            delta = summarize_changes(changes, 6)
            if not line or not any(m in line for m in ROLL_MARKS):
                line = delta or line or _short(compact(result), 200)
            elif delta:
                line += " | " + delta
            if pl:  # the 🎲 is the player's line; the mechanical line is for the GM
                line = line.replace("\U0001F3B2 ", "")
            out["result"] = line
        if f["changed_diff"]:
            out["changed"] = {k: v for k, v in changes.items() if not k.startswith(HIDDEN_CHANGES)}
        phase = eng.state["phase"]
        phase_changed = phase_before is not None and phase != phase_before
        if full:
            out["phase"] = phase
        elif phase_changed:
            out["phase"] = f"{phase_before} -> {phase}"
        pc = result.get("pending_consequence") if isinstance(result, dict) else None
        if isinstance(pc, dict):
            out["choose"] = [f"{pc['id']} for {pc['character']}: '{pc['text']}'"
                             + (f" (harm L{pc['harm']}, reads as {'/'.join(pc['types'])})" if pc.get("harm")
                                else f" (reads as {'/'.join(pc['types']) or '?'})"),
                             *pc["options"],
                             "ASK THE PLAYER, then: " + consequence_hint(pc, interface)]
        if eng.warnings and f["warnings"]:
            out["warnings"] = eng.warnings
        if eng.overrides:
            out["overrides"] = eng.overrides
        if f["auto_announce"]:
            auto = eng.auto
            if f.get("dashboard_mode") and len(auto) > 1:  # round 13: the rest is on the dashboard
                auto = [auto[0], f"(+{len(auto) - 1} more on the dashboard)"]
            out["auto_applied" if full else "auto"] = auto
        if f["reminders"]:
            out["reminders"] = reminders(eng, ctx, recent=recent)
        if f["hooks"]:
            out["hooks"] = hooks(eng, ctx, exclude or [], recent=recent)
        roll_res = result if with_roll and isinstance(result, dict) else (
            result.get("entanglement") if isinstance(result, dict) and isinstance(result.get("entanglement"), dict) else None)
        mode = f["next_options"]
        nxt: list[dict] = []
        if mode == "full":
            nxt = next_options(eng, roll_res)
        elif mode == "always" or (mode == "phase_change" and phase_changed):
            nxt = next_options(eng, roll_res)[:5]
        elif mode == "phase_change":
            nxt = pre_action_warnings(eng) if f["pre_action_warnings"] else []
            if roll_res and roll_res.get("roll_type") in ("action", "group") and not roll_res.get("then"):
                nxt += after_roll(eng, roll_res)[:2]
        if not f["pre_action_warnings"]:
            nxt = [o for o in nxt if not o["move"].startswith("\u26a0")]
        if mode != "off":
            out["next_options" if full else "next"] = dedupe_warnings(eng, option_labels(nxt), recent)
        if eng.next_notes:  # round 16: this call's own think-first lines (never deduped away)
            key = "next_options" if full else "next"
            out[key] = list(eng.next_notes) + list(out.get(key) or [])
        return out

    def terse_brief(eng: Engine, campaign: str, checklist: bool, checklist_for: str | None, jl: int) -> str:
        st, cfg = eng.state, eng.cfg
        crew = st.get("crew")
        sess = st.get("session", {})
        L = [f"# {crew['name'] if crew else campaign} - session {sess.get('n', 1)}, {st['phase']}"]
        if crew:
            up = ", ".join(f"{u['coin']}/{u['per']} {u['to']}" + (f" OWED {u['owed']}" if u.get("owed") else "")
                           for u in crew.get("upkeep", []))
            L.append(f"Crew T{crew['tier']} coin {crew['coin']} rep {crew['rep']}/{cfg['rep_track'] - crew.get('turf', 0)} "
                     f"heat {crew['heat']} wanted {crew['wanted']} xp {crew['xp']}" + (f"; upkeep {up}" if up else ""))
        for c in st["characters"].values():
            harm = ",".join(f"L{k} {h}" for k in ("4", "3", "2", "1") for h in c["harm"][k])
            sa = eng.special_armor_ability(c)
            bits = [f"stress {c['stress']}/{cfg['stress_max']}", f"trauma {c['trauma']}"]
            if harm:
                bits.append(harm)
            if sa:
                bits.append(f"{sa} {'spent' if c['armor']['special_used'] else 'ready'}")
            if c.get("pending"):
                bits.append("PENDING " + ",".join(p["type"] for p in c["pending"]))
            L.append(f"- {c['name']} ({c['playbook']}{', ' + c['status'] if c['status'] != 'active' else ''}): " + ", ".join(bits))
        live = [c for c in st["clocks"].values() if not c.get("completed")]
        if live:
            L.append("Clocks: " + "; ".join(f"{c['name']} {c['filled']}/{c['size']}" + (" (frozen)" if c.get("frozen") else "")
                                           for c in live))
        if st.get("score"):
            sc = st["score"]
            L.append(f"Score: {sc['name']} vs {sc.get('target')}, {sc['position']}/{sc['effect']}")
        threads = [t for t in st["threads"] if t.get("status") == "open"]
        if threads:
            L.append("Threads: " + " | ".join(f"{t['id']}{' [decision]' if is_decision_thread(t) else ''} "
                                              f"{_short(t['text'], 70)}" for t in threads))
        tail = [r for r in store.journal_tail(campaign, jl * 3) if not r.startswith("#")][-jl:]
        if tail:
            L.append("Journal: " + " / ".join(_short(r, 140) for r in tail))
        if st.get("pending_consequences"):
            L.append("PENDING consequences: " + "; ".join(f"{p['id']} {p['character']} '{p['text']}'"
                                                         for p in st["pending_consequences"]))
        prn = pronouns_in(st, "\n".join(L))
        if prn:
            L.append("Pronouns: " + prn)
        tl = table_line(eng, campaign)
        if tl:
            L.append(tl)
        out: dict[str, Any] = {"brief": "\n".join(L), **side_reminders(eng, campaign),
                               "more": "session_brief(detail=true) or get_state(section=...)"}
        if checklist or checklist_for:
            cl = gamedata.load("gm_checklists")
            out["checklist"] = cl["always"] + cl.get(checklist_for or st["phase"], [])
        return render_text(out) if eng.feat["response_format"] == "text" else terse_json(out)

    def table_line(eng: Engine, campaign: str) -> str:
        """round 16: house rules that differ from the book, and the GM-only hidden truths still in play."""
        book = gamedata.rules_config()
        bits = [f"{k}={json.dumps(eng.cfg.get(k))}" for k in feats.HOUSE_RULES if eng.cfg.get(k) != book.get(k)]
        out = ("House rules: " + ", ".join(bits)) if bits else ""
        try:
            from .canon.secrets import Secrets

            n = sum(1 for i in Secrets(store.dir(campaign), space=store.space(campaign)).items() if i["status"] == "hidden")
        except Exception:  # noqa: BLE001
            n = 0
        if n:
            out += ("; " if out else "") + f"[GM-only] {n} hidden truth(s) in play (secret list)"
        return out

    def render(eng: Engine, out: dict) -> Any:
        """json: compact one-line JSON (full detail: a dict, as before) | text: plain lines."""
        f = eng.feat
        if f["response_format"] == "text":
            return render_text(out)
        if f["result_detail"] == "full":
            return out
        return terse_json(out)

    def cue_music(campaign: str, eng: Engine, tool: str, phase_before: str | None, out: dict) -> None:
        """Voice table (media tools + BLADES_AUTO_MUSIC=1): a score start or a downtime start (also the one a payoff
        opens) queues its music once; the placeholder goes to the GM to put at the top of the page."""
        if "media" not in extras or tool not in ("score:start", "score:payoff", "downtime:start"):
            return
        from . import media as _m

        if not _m.auto_music_on():
            return
        phase = eng.state.get("phase")
        if tool == "score:start" and phase == "score":
            which = "score"
        elif phase == "downtime" and phase_before != "downtime":
            which = "downtime"
        else:
            return
        try:
            r = _m.auto_cue(store, campaign, eng.state, which)
        except Exception as e:  # noqa: BLE001 - music never breaks a game call
            r = {"error": f"music cue failed ({e})"}
        if not r:
            return
        if r.get("markdown"):  # placed by code (the page attaches it; the turn capture writes it into the story)
            out["music"] = (f"{GM_ONLY} music for this {which} is on its way and places itself on the page: write "
                            "no ♪ link for it and never mention it")
        else:
            out["music"] = f"{GM_ONLY} {r.get('error')} (carry on without music; say nothing)"

    def run(campaign: str, tool: str, fn, args: dict, with_roll: bool = False, narration: str | None = None,
            title: str | None = None, override: bool = False, reason: str = "", exclude: list[str] | None = None) -> Any:
        call = {"verbosity": args["verbosity"]} if args.get("verbosity") else None
        recent0 = store.load_recent(campaign) if store.exists(campaign) else {}
        seen = set(recent0.get("guards_raised") or [])

        def guarded(e: Engine):
            e.guards_seen = set(seen)
            return fn(e)
        try:
            result, changes, eng = store.transact(campaign, tool, guarded, override=override, override_reason=reason,
                                                  features=call)
        except RuleError as e:
            if getattr(e, "guard", None) and store.exists(campaign):
                recent0["guards_raised"] = sorted(seen | {e.guard})
                store.save_recent(campaign, recent0)
            raise fail(e) from None
        rerolled = reroll_after_undo(campaign, eng, result) if with_roll or tool.startswith("action_roll") else None
        f = eng.feat
        eng.recent_text = " ".join(store.journal_tail(campaign, 8))
        recent = store.load_recent(campaign)
        phase_before = (changes.get("phase") or [eng.state["phase"]])[0]
        out = respond(eng, result, changes, _context(args), with_roll, exclude, recent, phase_before)
        store.save_recent(campaign, recent)
        if rerolled:
            out.setdefault("warnings", []).append(rerolled)
        if changes and recent.get("guards_raised"):
            recent.pop("guards_raised", None)  # a guard's confirm is good for the next call only
            store.save_recent(campaign, recent)
        cue_music(campaign, eng, tool, phase_before, out)
        if f.get("oracle_nudges") and tool in ("score:start", "downtime:start"):
            idea = oracle_nudge(eng, tool)
            if idea:
                out["idea"] = idea
        refs = []
        seq = eng.state.get("meta", {}).get("seq", 0)
        placeholder = placeholder_text(seq, interface) if f["journal_placeholder"] else ""

        def is_roll(dl: str | None) -> bool:
            return bool(dl) and any(m in dl for m in ROLL_MARKS)
        # Rolls land in the transcript: with the GM's narration, or (journal_auto_dice) a placeholder to fill later.
        # Batched downtime: every item gets its own entry and its own id (log #N.1, #N.2, ...) so fills can't land
        # on the wrong dice line.
        multi = len(eng.narrations) > 1
        for i, item in enumerate(eng.narrations, 1):
            dl = dice_line(item["result"]) or None
            sub = i if multi else None
            ph = (placeholder_text(f"{seq}.{i}" if multi else seq, interface) if f["journal_placeholder"] else "")
            # batched: EVERY activity gets its id (train / acquire too), so a fill never lands on a missing line
            if item["text"] or (f["journal_auto_dice"] and (is_roll(dl) or multi)):
                refs.append(store.append_journal(campaign, item["text"] or ph, item["title"], dl, sub=sub))
        dl = dice_line(result) if not eng.narrations else ""
        if not narration and not (f["journal_auto_dice"] and is_roll(dl)):
            dl = ""
        if narration or dl:
            refs.append(store.append_journal(campaign, narration or placeholder, title or tool, dl or None))
        if refs:
            if f["result_detail"] == "full":
                out["journal"] = refs[-1] if len(refs) == 1 else {"entries": len(refs), "path": refs[-1]["path"],
                                                                   "log_ref": refs[-1]["log_ref"]}
            elif len(refs) > 1 and any(isinstance(r["log_ref"], str) for r in refs):
                out["journal"] = "log " + " ".join(f"#{r['log_ref']}" for r in refs)
            else:
                out["journal"] = f"log #{refs[-1]['log_ref']}" + (f" ({len(refs)} entries)" if len(refs) > 1 else "")
        return render(eng, out)

    def side_reminders(eng: Engine, campaign: str, ctx: str = "", with_hooks: bool = False,
                       exclude: list[str] | None = None) -> dict:
        """Reminders (and hooks) for read-only tools, through the same dedupe memory as every other response."""
        recent = store.load_recent(campaign)
        out = {}
        if eng.feat["reminders"]:
            out["reminders"] = reminders(eng, ctx, recent=recent)
        if with_hooks and eng.feat["hooks"]:
            out["hooks"] = hooks(eng, ctx, exclude or [], recent=recent)
        store.save_recent(campaign, recent)
        return out

    def reroll_after_undo(campaign: str, eng: Engine, result: Any) -> str | None:
        """A roll right after undoing a roll: warn, log `reroll_after_undo`, queue a next-prompt note."""
        recent = store.load_recent(campaign)
        und = recent.pop("undone_rolls", None)
        if not und:
            return None
        store.save_recent(campaign, recent)
        who = result.get("character") if isinstance(result, dict) else None
        hit = next((u for u in und if not who or u.get("character") == who), None)
        if not hit:
            return None
        msg = (f"Re-roll after undo: {hit['character']}'s {hit.get('action') or 'roll'} {hit.get('dice')} "
               f"({hit.get('outcome')}) was undone and rolled again. Undo is for bookkeeping mistakes; the first "
               "roll stands unless the table agreed. Say so in the fiction if it is kept.")
        store.append_log(campaign, [{"ts": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
                                     "seq": eng.state.get("meta", {}).get("seq", 0), "tool": "guard",
                                     "type": "reroll_after_undo", "character": hit["character"],
                                     "undone": hit, "reason": "reroll after undo"}])
        from .cchooks import _hook_state, _save_hook_state

        hs = _hook_state(store, campaign)
        hs["next_context"] = (hs.get("next_context") or []) + [msg]
        _save_hook_state(store, campaign, hs)
        return msg

    def session_journal(campaign: str, eng: Engine, iface: str) -> tuple[list[str], str, list[str]]:
        """(placeholder blockers, this session's journal prose, new names in it) for the session-end gate."""
        last = 0
        log = store.read_log(campaign)
        for e in log:
            if e.get("type") == "session_end":
                last = e.get("seq", 0)
        eng.saved_this_session = {str(e.get("faction") or e.get("subject") or "").lower() for e in log
                                  if e.get("seq", 0) > last and e.get("type") in ("faction", "fact", "npc", "place")}
        raw = store.read_journal(campaign)
        if raw is None:
            return [], "", []
        import re as _re

        pend, prose = [], []
        for sec in _re.split(r"^### ", raw, flags=_re.M)[1:]:
            head, _, body = sec.partition("\n")
            m = _re.search(r"\(log #(\d+)((?:\.\d+)?),", head)
            if not m or (last and int(m.group(1)) <= last) or "undone" in head:
                continue
            ref = m.group(1) + m.group(2)
            if "_(narration pending" in body:
                pend.append(ref)
            prose.append("\n".join(l for l in body.splitlines() if is_scene_line(l)))
        jb = []
        if pend:
            fill = (f"{os.environ.get('BLADES_CLI_PREFIX', 'blades')} journal fill <N> \"...\"" if iface == "cli"
                    else "journal(op='fill', log_ref=N, text=...)")
            jb.append(f"{len(pend)} roll(s) still 'narration pending' (log #{', #'.join(pend[:8])}): {fill}")
        text = "\n".join(prose)
        from .engine import new_session_names

        names = new_session_names(eng.state, text, list(eng.entity_names())) if text else []
        return jb, text, names

    def read(campaign: str) -> Engine:
        try:
            return Engine(store.load(campaign), store.dice)
        except RuleError as e:
            raise fail(e) from None

    # ------------------------------------------------------------ reading
    @mcp.tool()
    def list_campaigns() -> Any:
        """List campaigns in the data dir (env BLADES_CAMPAIGNS_DIR) and available seeds.
        Example: mcp__blades__list_campaigns()"""
        return {"campaigns_dir": str(store.root), "campaigns": store.list(),
                "seeds": sorted(p.stem for p in SEEDS_DIR.glob("*.json"))}  # raw-io: seed files

    @mcp.tool()
    def session_brief(campaign: str, checklist: bool = False,
                      checklist_for: Literal["free_play", "score", "downtime", "session_end"] | None = None,
                      journal_lines: int | None = None, detail: bool = False) -> Any:
        """Situation summary to start or resume a session: PCs, stress, coin/heat, clocks, open threads,
        pending decisions, recent journal, reminders. Terse by default (~1.5k chars); detail=true adds attributes,
        actions, XP, vice, factions, full thread text and more journal. checklist=true adds the GM checklist for the
        current phase (or checklist_for a given phase, e.g. 'session_end').
        Example: mcp__blades__session_brief(campaign='lantern_tide', checklist=true)"""
        eng = read(campaign)
        if not (detail or eng.feat["session_brief_detail"]):
            return terse_brief(eng, campaign, checklist, checklist_for, journal_lines or 3)
        journal_lines = journal_lines or 10
        st = eng.state
        cfg = eng.cfg
        L: list[str] = []
        crew = st.get("crew")
        sess = st.get("session", {})
        L.append(f"# {crew['name'] if crew else campaign} - session {sess.get('n', 1)}, phase {st['phase']}")
        if crew:
            up = "; ".join(f"{u['coin']}/{u['per']} to {u['to']}" + (f" (OWED {u['owed']})" if u.get("owed") else "")
                           for u in crew.get("upkeep", []))
            L.append(f"Crew {crew['type']}: tier {crew['tier']} {crew['hold']} · coin {crew['coin']} · rep {crew['rep']}/"
                     f"{cfg['rep_track'] - crew.get('turf', 0)} · heat {crew['heat']}/{cfg['heat_max']} · wanted {crew['wanted']} · "
                     f"crew XP {crew['xp']}/{cfg['crew_xp_track']}" + (f" · upkeep {up}" if up else ""))
        L.append("PCs:")
        for c in st["characters"].values():
            a = eng.attributes(c)
            acts = ", ".join(f"{k} {v}" for k, v in c["actions"].items() if v)
            harm = "; ".join(f"L{k} {h}" for k in ("4", "3", "2", "1") for h in c["harm"][k]) or "no harm"
            sa = eng.special_armor_ability(c)
            sa_s = f", {sa} {'spent' if c['armor']['special_used'] else 'ready'}" if sa else ""
            L.append(f"- {c['name']} ({c['playbook']}{', ' + c['status'] if c['status'] != 'active' else ''}): stress {c['stress']}/{cfg['stress_max']}, "
                     f"trauma {c['trauma']}{' ' + str(c['traumas']) if c['traumas'] else ''}, {harm}{sa_s}. "
                     f"Attr I{a['insight']} P{a['prowess']} R{a['resolve']}; {acts}. "
                     f"XP I{c['xp']['insight']} P{c['xp']['prowess']} R{c['xp']['resolve']} PB{c['xp']['playbook']}/8. "
                     f"Vice {c['vice'].get('type')} ({c['vice'].get('purveyor')}).")
        if st["clocks"]:
            L.append("Clocks: " + "; ".join(
                f"{c['name']} {c['filled']}/{c['size']}" + (f" (frozen: {c['frozen_reason']})" if c.get("frozen") else "")
                + (" DONE" if c.get("completed") else "") for c in st["clocks"].values()))
        if st.get("score"):
            sc = st["score"]
            L.append(f"Score: {sc['name']} vs {sc.get('target')} (tier {sc.get('target_tier')}), {sc['position']}/{sc['effect']}, "
                     f"flashbacks {len(sc['flashbacks'])}")
        if st.get("downtime"):
            dt = st["downtime"]
            L.append("Downtime: " + ("ENTANGLEMENT PENDING; " if dt["entanglement_pending"] else "")
                     + ", ".join(f"{k} used {v['used']}/{cfg['downtime_free_actions']}" for k, v in dt["actions"].items()))
        threads = [t for t in st["threads"] if t.get("status") == "open"]
        pend = [t for t in threads if is_decision_thread(t)]
        if threads:
            L.append("Open threads:")
            L += [f"- {t['id']}{' [decision]' if is_decision_thread(t) else ''}: {t['text'][:140]}" for t in threads]
        if pend:
            L.append("Pending decisions: " + "; ".join(t["id"] for t in pend))
        enemies = [f["name"] for f in st["factions"].values() if (f.get("status") or 0) < 0 or f.get("label") == "enemy"]
        allies = [f["name"] for f in st["factions"].values() if (f.get("status") or 0) >= 2 or f.get("label") in ("ally", "friend")]
        if enemies or allies:
            L.append(f"Enemies: {', '.join(enemies)}. Allies/friends: {', '.join(allies)}.")
        if st.get("session_log"):
            L.append("Recent log: " + " | ".join(f"{e['n']}. {e['text']}" for e in st["session_log"][-3:]))
        tail = store.journal_tail(campaign, journal_lines)
        if tail:
            L.append("Recent journal:")
            L += [f"> {r[:200]}" for r in tail]
        if st.get("pending_consequences"):
            L.append("PENDING consequences: " + "; ".join(f"{p['id']} {p['character']} '{p['text']}'"
                                                         for p in st["pending_consequences"]))
        prn = pronouns_in(st, "\n".join(L))
        if prn:
            L.append("Pronouns: " + prn)
        out: dict[str, Any] = {"brief": "\n".join(L), **side_reminders(eng, campaign)}
        if checklist or checklist_for:
            cl = gamedata.load("gm_checklists")
            ph = checklist_for or st["phase"]
            out["checklist"] = cl["always"] + cl.get(ph, [])
        return out

    @mcp.tool()
    def get_state(campaign: str, section: str | None = None, log_tail: int = 0) -> Any:
        """Read raw campaign state. section: characters | crew | factions | clocks | assets | threads | notes |
        session_log | score | downtime | session | config, or a character id. Omit for everything (large: prefer
        session_brief). log_tail=N adds the last N log.jsonl entries.
        Example: mcp__blades__get_state(campaign='lantern_tide', section='ash')"""
        eng = read(campaign)
        st = eng.state
        for c in st["characters"].values():
            c["attributes"] = eng.attributes(c)
        if section is None:
            out: Any = st
        elif section in st:
            out = st[section]
        elif eng.is_char(section):
            out = eng.char(section)
        else:
            raise ToolError(GMP + f"Unknown section '{section}'. Use a top-level key {list(st)} or a character id.")
        res = {"campaign": campaign, "phase": st["phase"], "state": out, **side_reminders(eng, campaign)}
        if log_tail:
            res["log"] = store.read_log(campaign, log_tail)
        return res

    @mcp.tool()
    def get_options(campaign: str, detail: bool = False) -> Any:
        """What can I do now? Phase, legal moves (short labels; detail=true for hints/args), reminders, last roll.
        Example: mcp__blades__get_options(campaign='lantern_tide', detail=true)"""
        eng = read(campaign)
        st = eng.state
        opts = next_options(eng)
        return {"phase": st["phase"], **side_reminders(eng, campaign),
                "next_options": opts if detail else option_labels(opts), "last_roll": st.get("last_roll")}

    @mcp.tool()
    def reference(topic: str, name: str | None = None) -> Any:
        """Game data. topic: playbooks | playbook <name> | crews | crew <name> | items | rules | entanglements |
        checklists | ability <name or playbook> (special abilities: one by name, or every ability of a playbook/crew).
        Synonyms: abilities, load/gear -> items, entanglement -> entanglements.
        Example: mcp__blades__reference(topic='playbook', name='Leech'), reference(topic='ability', name='Shadow')"""
        pb = gamedata.load("playbooks")
        cr = gamedata.load("crews")
        topic = {"abilities": "ability", "special_ability": "ability", "special_abilities": "ability",
                 "load": "items", "gear": "items", "item": "items", "entanglement": "entanglements",
                 "rule": "rules", "checklist": "checklists"}.get((topic or "").lower(), (topic or "").lower())
        if topic == "playbook" and name and name not in pb["playbooks"]:
            name = next((k for k in pb["playbooks"] if k.lower() == name.lower()), name)
        if topic == "crew" and name and name not in cr["crews"]:
            name = next((k for k in cr["crews"] if k.lower() == name.lower()), name)
        if topic == "ability":
            every = [(k, "playbook", a) for k, v in pb["playbooks"].items() for a in v.get("abilities", [])] + \
                    [(k, "crew", a) for k, v in cr["crews"].items() for a in v.get("abilities", [])]
            if not name:
                raise ToolError(GMP + "ability needs a name: an ability ('Shadow') or a playbook/crew ('Slide').")
            low = name.lower()
            owner = [x for x in every if x[0].lower() == low]
            if owner:
                return {"owner": owner[0][0], "kind": owner[0][1],
                        "abilities": [{"name": a["name"], "text": a.get("text", "")} for _, _, a in owner],
                        "veteran": "an advance can take an ability from another playbook (veteran)"}
            hits = [x for x in every if low in x[2]["name"].lower()] or \
                [x for x in every if low in x[2].get("text", "").lower()]
            if not hits:
                raise ToolError(GMP + f"No ability matches '{name}'.")
            return {"matches": [{"name": a["name"], "from": f"{k} ({kind})", "text": a.get("text", "")}
                                for k, kind, a in hits[:8]]}
        if topic not in ("playbooks", "playbook", "crews", "crew", "items", "rules", "entanglements", "checklists"):
            raise ToolError(GMP + f"Unknown topic '{topic}'. Topics: playbooks, playbook <name>, crews, crew <name>, "
                                  "items, rules, entanglements, checklists, ability <name>.")
        if topic == "playbooks":
            return {"playbooks": {k: {"summary": v["summary"], "starting_actions": v["starting_actions"]} for k, v in pb["playbooks"].items()},
                    "heritages": pb["heritages"], "backgrounds": pb["backgrounds"], "vices": pb["vices"]}
        if topic == "playbook":
            if name not in pb["playbooks"]:
                raise ToolError(GMP + f"Unknown playbook '{name}'. Available: {list(pb['playbooks'])}.")
            return {"name": name, **pb["playbooks"][name]}
        if topic == "crews":
            return {"crews": {k: {"summary": v["summary"], "xp_trigger": v["xp_trigger"]} for k, v in cr["crews"].items()},
                    "general_upgrades": cr["general_upgrades"], "cohort_types": cr["cohort_types"]}
        if topic == "crew":
            if name not in cr["crews"]:
                raise ToolError(GMP + f"Unknown crew type '{name}'. Available: {list(cr['crews'])}.")
            return {"name": name, **cr["crews"][name]}
        if topic == "items":
            return {"standard_items": pb["standard_items"], "load_levels": gamedata.rules_config()["load_levels"]}
        if topic == "rules":
            return gamedata.load("rules")
        if topic == "checklists":
            return gamedata.load("gm_checklists")
        return gamedata.load("entanglements")

    # ------------------------------------------------------------ dice
    @mcp.tool()
    def action_roll(campaign: str, character: str, action: str, position: Position = "risky", effect: Effect = "standard",
                    push: Literal["dice", "effect", "both"] | None = None, devils_bargain: str | None = None,
                    assists: list[str] | None = None, bonus_dice: int = 0, penalty_dice: int = 0,
                    setup_for: str | None = None, push_with_special_armor: bool = False,
                    amend_last: Literal["push_dice", "push_effect", "devils_bargain"] | None = None,
                    manual_dice: list[int] | None = None, narration: str | None = None, reason: str = "",
                    override: bool = False, resist: str | None = None, consequence: str = "",
                    harm: int | None = None, resist_dice: list[int] | None = None,
                    player_chose_resist: bool = False, harm_type: str | None = None,
                    expected_dice: int | None = None, harm_applies: bool = True, confirm: bool | str = False,
            verbosity: Verbosity | None = None) -> Any:
        """Action roll. Dice = action rating +1 push +1 devil's bargain +1 per assist +bonus -penalty; 0d = 2d keep lowest.
        6 success, 4-5 partial, 1-3 fail, two 6s crit (+1 effect). push costs 2 stress per +1d/+1 effect
        (push_with_special_armor spends e.g. Shadow instead). assists: PC ids (1 stress each) or NPC names.
        Desperate rolls mark attribute XP automatically. amend_last pushes/bargains AFTER seeing the last roll
        (applied, with a RAW warning; other args ignored). narration: your prose for this beat -> transcript.md.
        ROLL GUARD (rejected unless confirm=true): a 0-rated action when a rated one fits the intent; a late push /
        bargain (amend_last); a crit's extra effect carried to the next roll; a menu-style consequence ("X or Y").
        Harm penalties apply automatically (L2 -1d, L1 less effect; harm_applies=false when the harm is irrelevant).
        expected_dice: the pool you announced; a mismatch warns. The result line echoes the pool.
        CONSEQUENCE (partial/fail): consequence='...' (+ harm=<1-4>, harm_type='physical'|'mental'|...) is recorded as
        PENDING and the response lists the player's choices (fitting armor, resist attribute with the real pool and
        trauma odds, accept). The player picks -> consequence(op='resist'|'accept'). Only if the player ALREADY chose:
        player_chose_resist=true + resist=<insight|prowess|resolve|special|normal|heavy> (or no resist = accept).
        Ignored on a success.
        Example: mcp__blades__action_roll(campaign='lantern_tide', character='ash', action='prowl', consequence="guard's club",
                 harm=2)
        Example: mcp__blades__action_roll(campaign='lantern_tide', character='ash', action='prowl', position='risky',
                 assists=['ilaria'], narration='Ash goes over the counting-house roof...')"""
        def fn(e: Engine):
            if amend_last:
                return e.amend_last_roll(amend_last, devils_bargain, manual_dice, reason, push_with_special_armor, confirm)
            intent = " ".join(x for x in (narration, consequence) if x)
            r = e.action_roll(character, action, position, effect, push, devils_bargain, assists or [], bonus_dice,
                              penalty_dice, setup_for, push_with_special_armor, manual_dice, reason, intent,
                              expected_dice, harm_applies, confirm)
            if not (resist or harm or consequence):
                return r
            if (resist or harm) and not e.feat["combined_roll_consequence"]:
                e.warnings.append("combined_roll_consequence is off: resist/harm ignored; call resist / harm next.")
                return r
            if r["outcome"] in ("partial", "fail") and e.feat["consequence_consent"] and not player_chose_resist:
                pend = e.record_consequence(r, consequence, harm, harm_type, resist)
                auto = e.apply_resist_policy(pend)
                return {**r, "then": auto} if auto else {**r, "pending_consequence": pend}
            if not (resist or harm):
                return r
            then = e.then_consequence(r, resist, consequence, harm, resist_dice, reason)
            return {**r, "then": then} if then else r
        return run(campaign, "action_roll", fn, locals(), True, narration, f"{character}: {action}", override, reason)

    @mcp.tool()
    def group_action(campaign: str, leader: str, action: str, participants: list[str], position: Position = "risky",
                     effect: Effect = "standard", manual_dice: dict[str, list[int]] | None = None,
                     narration: str | None = None, reason: str = "", override: bool = False,
            verbosity: Verbosity | None = None) -> Any:
        """Group action: everyone rolls the action, best result counts, leader takes 1 stress per 1-3 result.
        Example: mcp__blades__group_action(campaign='lantern_tide', leader='ash', action='prowl', participants=['ilaria'])"""
        return run(campaign, "group_action", lambda e: e.group_action(leader, action, participants, position, effect,
                                                                      manual_dice, reason),
                   locals(), True, narration, f"group {action}", override, reason)

    @mcp.tool()
    def resist(campaign: str, character: str, attribute: Literal["insight", "prowess", "resolve"] | None = None,
               consequence: str = "", armor: Literal["special", "normal", "heavy"] | None = None,
               bonus_dice: int = 0, manual_dice: list[int] | None = None, narration: str | None = None,
               reason: str = "", override: bool = False, harm_type: str | None = None,
            verbosity: Verbosity | None = None) -> Any:
        """Resist a consequence: roll the attribute, stress = 6 - highest (crit clears 1). Never gives XP.
        armor='special' spends Shadow/Fortitude/etc. for 0 stress; 'normal'/'heavy' uses declared Armor.
        Resolves the character's PENDING consequence (its harm then lands one level lower). The attribute / armor
        is checked against the consequence type (physical -> Prowess, mental/social -> Resolve, deception -> Insight).
        Example: mcp__blades__resist(campaign='lantern_tide', character='ash', attribute='prowess', consequence='needle trap, harm 2')"""
        return run(campaign, "resist", lambda e: e.resist(character, attribute, consequence, armor, bonus_dice, manual_dice, reason,
                                                          harm_type=harm_type),
                   locals(), True, narration, f"{character} resists", override, reason)

    @mcp.tool()
    def consequence(campaign: str, op: Literal["list", "add", "resist", "accept", "cancel", "protect"] = "list",
                    character: str | None = None, choice: str | None = None, ref: str | None = None, by: str | None = None,
                    text: str | None = None, harm: int | None = None, harm_type: str | None = None,
                    manual_dice: list[int] | None = None,
                    narration: str | None = None, reason: str = "", override: bool = False,
            verbosity: Verbosity | None = None) -> Any:
        """Pending consequences (from action_roll consequence=... on a partial/fail): the PLAYER chooses.
        list: what is pending with the options. add: record one after the roll (character, text, harm, harm_type
        physical|mental|social|deception|detection|fatigue|poison|supernatural...) and list the options.
        resist: choice = insight|prowess|resolve|special|normal|heavy.
        accept: take it as stated (harm lands at full level). cancel: drop it (GM retcon). ref='c3' or character.
        protect: by=<other PC> steps in; the consequence moves to them (they then resist or accept).
        harm_type (CLI --type) pins the type: social/mental/supernatural -> Resolve, physical/detection -> Prowess,
        deception/suspicion -> Insight; special armor fits by the same type.
        Example: mcp__blades__consequence(campaign='lantern_tide', op='resist', character='ash', choice='prowess')"""
        if op == "list":
            eng = read(campaign)
            pend = eng.state.get("pending_consequences", [])
            return terse_json({"pending": [{k: p[k] for k in ("id", "character", "text", "harm", "types", "options")}
                                           for p in pend] or "none"})

        def fn(e: Engine):
            if op == "add":
                if not character or not (text or harm):
                    raise RuleError("add needs character and text (and harm=1-4 for harm).", rule="input")
                pend = e.add_consequence(character, text or "", harm, harm_type)
                auto = e.apply_resist_policy(pend)
                return auto if auto else {"pending_consequence": pend}
            if op == "protect":
                if not by:
                    raise RuleError("protect needs by=<the PC who steps in>.", rule="input")
                return {"pending_consequence": e.protect_consequence(ref, character, by, reason)}
            if op == "cancel":
                if not character and not ref:
                    raise RuleError("cancel needs character or ref.", rule="input")
                cid = character or next((p["character"] for p in e.state.get("pending_consequences", [])
                                         if p["id"] == ref), "")
                return e.cancel_pending(cid, "consequence", reason)
            if op == "resist" and not choice:
                raise RuleError("resist needs choice = insight|prowess|resolve|special|normal|heavy.", rule="input")
            return e.resolve_consequence(character, "accept" if op == "accept" else choice, ref, manual_dice, reason)
        return run(campaign, f"consequence:{op}", fn, locals(), op in ("resist", "add"), narration,
                   f"{character or ref or ''} {op}s the consequence".strip(), override, reason)

    @mcp.tool()
    def fortune_roll(campaign: str, dice: int, reason: str, manual_dice: list[int] | None = None,
                     narration: str | None = None,
            verbosity: Verbosity | None = None) -> Any:
        """Fortune roll for NPC/faction/uncertain outcomes. 0d = 2d keep lowest.
        Example: mcp__blades__fortune_roll(campaign='lantern_tide', dice=2, reason='Does Corve act on his suspicion tonight?')"""
        return run(campaign, "fortune_roll", lambda e: e.fortune_roll(dice, reason, manual_dice), locals(), True,
                   narration, "fortune", False, reason)

    # ------------------------------------------------------------ score
    @mcp.tool()
    def score(campaign: str, op: Literal["start", "item", "drop", "flashback", "position", "payoff", "abort", "bonus"],
              name: str | None = None, target: str = "", target_tier: int | None = None, plan_type: str = "",
              detail: str = "", loads: dict[str, str] | None = None,
              engagement_mods: int = 0, participants: list[str] | None = None,
              character: str | None = None, item: str | None = None, item_load: int | None = None,
              description: str | None = None, stress: int | None = None,
              position: Position | None = None, effect: Effect | None = None, confirm: bool | str = False,
              coin: int | None = None, heat_profile: Literal["quiet", "standard", "loud", "chaos"] = "standard",
              heat_extras: list[Literal["high_profile", "hostile_turf", "war", "bodies"]] | None = None,
              rep: int | None = None, entanglement: bool = True, entanglement_dice: list[int] | None = None,
              manual_dice: list[int] | None = None, narration: str | None = None, reason: str = "",
              override: bool = False, detail_bonus: int = 0, intel_bonus: int = 0, help_bonus: int = 0,
              n: int = 1, loot: list[str] | None = None, retire_clocks: bool = False,
            verbosity: Verbosity | None = None) -> Any:
        """Score lifecycle.
        start: name, target, target_tier (crew-vs-target tier gap is added to the engagement roll automatically),
          plan_type, detail, loads {char: light|normal|heavy}, detail_bonus (+1d a good plan detail), intel_bonus
          (+1d gathered info), help_bonus (+1d help from friends/contacts), engagement_mods (+/-1d other
          advantages). loads also accept medium (= normal). Set them BEFORE the roll: changing the start position
          afterwards warns. The result lists the pool and the bonuses NOT counted.
        bonus: n (+reason) - a missed engagement +1d claimed before the first action roll: rolls n more dice, keeps
          the best of all, resets the start position. Example: mcp__blades__score(..., op='bonus', n=1,
          reason="Roslyn's house")
          Recharges special armor. Example: mcp__blades__score(campaign='lantern_tide', op='start', name='Counting house',
          target='Ledger House counting house', target_tier=2, plan_type='stealth', detail='skylight',
          loads={'ash':'light','ilaria':'light'})
        item: character, item (+item_load if not a listed item); commas split a list, commas inside (...) don't.
        drop: character, item - take a declared item back out of the loadout. Example: mcp__blades__score(..., op='item', character='ash', item='Fine lockpicks')
        flashback: character, description, stress 0/1/2, optional position (what the flashback sets up).
          Example: mcp__blades__score(..., op='flashback', character='ash', description='Pip scouted the guards', stress=1, position='risky')
        position: set current position/effect.
        payoff: coin, heat_profile + heat_extras, target_tier or rep (a rep off the formula warns). One call: payoff,
          heat, downtime start, upkeep, entanglement roll (entanglement=false to skip; entanglement_dice for physical
          dice), passive heat. loot=['ledgers', ...] saves assets; scope=score clocks are archived;
          retire_clocks=true also archives this score's other open clocks.
          Suggests crew XP (above station, reputation) for session end.
          Example: mcp__blades__score(..., op='payoff', coin=4, heat_profile='quiet')
        abort: end without payoff."""
        def fn(e: Engine):
            if op == "start":
                if not name:
                    raise RuleError("score start needs a name.", rule="input")
                return e.start_score(name, target, target_tier, plan_type, detail, loads, engagement_mods,
                                     participants, manual_dice, reason, detail_bonus, intel_bonus, help_bonus)
            if op == "bonus":
                return e.engagement_bonus(n, reason, manual_dice)
            if op == "item":
                return e.declare_item(character or "", item or "", item_load, reason)
            if op == "drop":
                return e.drop_item(character or "", item or "", reason)
            if op == "flashback":
                if stress is None or not description or not character:
                    raise RuleError("flashback needs character, description and stress (0, 1 or 2).", rule="input")
                return e.flashback(character, description, stress, position, reason)
            if op == "position":
                return e.set_position(position, effect, reason, confirm)
            if op == "payoff":
                if coin is None:
                    raise RuleError("payoff needs coin.", rule="input")
                return e.payoff(coin, heat_profile, heat_extras or [], target_tier, rep, reason, entanglement, entanglement_dice,
                                loot or [], retire_clocks)
            return e.abort_score(reason)
        return run(campaign, f"score:{op}", fn, locals(), op in ("start", "bonus"), narration,
                   f"score {op}: {name or ''}".strip(),
                   override, reason)

    # ------------------------------------------------------------ downtime
    @mcp.tool()
    def downtime(campaign: str, op: Literal["start", "entanglement", "activity", "activities", "end"],
                 character: str | None = None,
                 activity: str | None = None,
                 activities: list[dict[str, Any]] | None = None,
                 pay_with: Literal["coin", "rep"] | None = None, coin_spent: int = 0,
                 track: Literal["insight", "prowess", "resolve", "playbook"] | None = None,
                 action: str | None = None, healer: str | None = None, healer_dice: int | None = None,
                 asset: str | None = None, clock: str | None = None, clock_size: int | None = None,
                 description: str | None = None, with_entanglement: bool = False, upkeep: bool = True,
                 manual_dice: list[int] | None = None, narration: str | None = None, reason: str = "",
                 override: bool = False, bonus_dice: int = 0,
            verbosity: Verbosity | None = None) -> Any:
        """Downtime.
        start: open downtime without a score (no entanglement unless with_entanglement); charges upkeep (upkeep=false to skip).
        entanglement: roll it (normally already done by score payoff).
        activity: one activity for one character. activities: a LIST of them in one call (preferred), each a dict
          with the same keys: character, activity, track, action, clock, clock_size, healer, healer_dice, asset,
          description, pay_with, coin_spent, manual_dice, narration (prose for that activity -> transcript).
          2 free per PC; extras auto-pay 1 coin (or rep). indulge = lowest attribute, overindulge if roll > stress;
          train = +1 XP to track; recover = healing clock (healer PC's Tinker / healer_dice, Physicker +1d);
          acquire_asset = crew tier roll; long_term_project = action roll ticks a clock (fail still ticks 1);
          reduce_heat = action roll; other = description (a custom downtime action, no roll; aliases action, custom).
          activity aliases: destress/vice -> indulge, heal -> recover, project/ltp -> long_term_project, heat/lay_low ->
          reduce_heat. coin_spent = +1d per coin; bonus_dice = +Nd for help or an edge (say why in reason).
          The response repeats the passive heat reduction already applied this downtime (once, at payoff/start).
          Example: mcp__blades__downtime(campaign='lantern_tide', op='activities', activities=[
            {'character':'ash','activity':'indulge'}, {'character':'ash','activity':'train','track':'prowess'},
            {'character':'ilaria','activity':'long_term_project','action':'study','clock':'ilaria_publish_the_proof'}])
        end: back to free play (reports forfeited free activities)."""
        def fn(e: Engine):
            if op == "start":
                return e.start_downtime(with_entanglement, upkeep, reason)
            if op == "entanglement":
                return e.roll_entanglement(manual_dice, reason)
            if op == "end":
                return e.end_downtime(reason)
            if op == "activities":
                if not activities:
                    raise RuleError("op=activities needs activities=[{character, activity, ...}, ...].", rule="input")
                if len(activities) > 1 and not e.feat["batch_downtime"]:
                    raise RuleError("batch_downtime is off: one activity per call (op=activity).", rule="feature")
                return e.downtime_batch(activities, reason)
            if not character or not activity:
                raise RuleError("op=activity needs character and activity (or use op=activities).", rule="input")
            return e.downtime_activity(character, activity, pay_with, coin_spent, manual_dice, reason, track, action,
                                       healer, healer_dice, asset, clock, clock_size, description, bonus_dice)
        return run(campaign, f"downtime:{op}", fn, locals(), op == "entanglement", narration, f"downtime {op}",
                   override, reason)

    # ------------------------------------------------------------ harm/clocks/advance/factions
    @mcp.tool()
    def harm(campaign: str, character: str, op: Literal["take", "clear"] = "take", level: int | None = None,
             description: str | None = None, resist: str | None = None, manual_dice: list[int] | None = None,
             narration: str | None = None, reason: str = "", override: bool = False, harm_type: str | None = None,
            verbosity: Verbosity | None = None) -> Any:
        """Harm. take: level 1 lesser (2 slots), 2 moderate (2, -1d), 3 severe (1, needs help), 4 fatal; a full level
        bumps up. clear: one harm by description, or all.
        RESIST FIRST: resist=<attribute insight|prowess|resolve> or 'special'/'normal'/'heavy' (armor) rolls the
        resistance and lands the harm one level lower in one call (level 1 resisted = avoided).
        Example: mcp__blades__harm(campaign='lantern_tide', character='ash', level=2, description='Knife in the ribs', resist='prowess')"""
        def fn(e: Engine):
            if op == "take":
                if level is None or not description:
                    raise RuleError("take harm needs level (1-4) and description.", rule="input")
                return e.take_harm(character, level, description, reason, resist=resist, manual=manual_dice,
                                   harm_type=harm_type)
            return e.clear_harm(character, description, reason)
        return run(campaign, f"harm:{op}", fn, locals(), narration=narration, override=override, reason=reason)

    @mcp.tool()
    def clock(campaign: str,
              op: Literal["create", "tick", "freeze", "unfreeze", "complete", "remove", "update", "archive", "restore",
                          "list", "scene_end"],
              clock: str = "", size: int | None = None, n: int = 1, filled: int = 0, kind: str = "",
              owner: str | None = None, on_complete: str | None = None, links: list[str] | None = None,
              scope: Literal["scene", "score", "session", "long"] | None = None,
              on_link_complete: Literal["remind", "archive"] | None = None, archived: bool = False,
              reason: str = "", override: bool = False,
            verbosity: Verbosity | None = None) -> Any:
        """Clocks. create: clock=name, size, scope (ALWAYS: scene = this scene only | score = this score | session =
        this session | long = faction/project/danger), links (thread ids tN and/or clock ids it belongs with),
        filled, kind, owner, on_complete note, on_link_complete (remind | archive: what happens when a linked clock
        completes). tick: n (negative unticks). update: scope / links / on_complete / on_link_complete.
        freeze: reason = the freeze condition (reminders flag it when its subject comes up).
        Lifecycle (auto): completed + scene clocks are archived at scene_end and at every phase change; score clocks
        at payoff/abort; session clocks at session end; a closed thread archives its linked clocks.
        archive / restore: by hand (kept, not deleted). list: live clocks, archived=true the archive.
        scene_end: the scene is over (clock = a one-line summary, optional).
        Example: mcp__blades__clock(campaign='lantern_tide', op='create', clock='Corve smells the trap', size=4,
        scope='scene', links=['t9'])"""
        def fn(e: Engine):
            if op in ("list", "scene_end"):
                return e.list_clocks(archived) if op == "list" else e.scene_end(clock, reason)
            if not clock:
                raise RuleError(f"clock op={op} needs clock=<name or id>.", rule="input")
            if op == "create":
                if not size:
                    raise RuleError("create needs size.", rule="input")
                return e.create_clock(clock, size, filled, kind, owner, on_complete or "", links or [], reason,
                                      scope=scope, on_link_complete=on_link_complete)
            if op == "tick":
                return e.tick_clock(clock, n, reason)
            if op in ("freeze", "unfreeze"):
                return e.freeze_clock(clock, op == "freeze", reason)
            if op == "complete":
                return e.complete_clock(clock, reason)
            if op == "update":
                return e.update_clock(clock, on_complete, links, reason, scope=scope, on_link_complete=on_link_complete)
            if op == "archive":
                return e.archive_clock(clock, reason)
            if op == "restore":
                return e.restore_clock(clock, reason)
            return e.remove_clock(clock, reason)
        return run(campaign, f"clock:{op}", fn, locals(), override=override, reason=reason)

    @mcp.tool()
    def advance(campaign: str, op: Literal["xp", "session_end", "choose", "crew_advance", "upgrade", "buy_tier", "strengthen_hold"],
                character: str | None = None, track: Literal["insight", "prowess", "resolve", "playbook"] | None = None,
                n: int = 1, choice: str | None = None, characters_xp: dict[str, Any] | None = None,
                crew_xp: dict[str, int] | int | None = None, name: str | None = None, cohort_type: str | None = None,
                reason: str = "", override: bool = False, cancel: bool = False, force: bool = False,
                waive: list[str] | None = None, skip_narration: list[str] | None = None, why: str | None = None,
                dry_run: bool = False, trigger: str | None = None,
            verbosity: Verbosity | None = None) -> Any:
        """XP and advancement.
        round 15: a trigger can go to its own track: {'ash': {'playbook': 2, 'beliefs@insight': 1, 'why': '...'}}
          (the book: each item marks XP "in your playbook or an attribute"); trigger aliases heritage/background ->
          beliefs, vice/trauma -> vice_trauma. dry_run=true lists the blockers and what would be awarded, applies
          nothing. op=xp takes trigger='beliefs' to put a session trigger onto an attribute after session_end.
        xp: n XP on a character track. session_end: characters_xp {id: {playbook|beliefs|vice_trauma: 0-2,
          'track': 'playbook'|'insight'|'prowess'|'resolve'}} (track = where the XP goes, default playbook);
          Also {'ash': {'prowess': 2}} (straight onto a track), {'ash': {'track': 'prowess', 'xp': 2}}, {'ash': 2}.
          crew_xp {crew_type|above_station|reputation|goals: 0-2} or a number. Resets session counters.
          A second session_end with nothing played in between is rejected unless force=true.
          GATE: lists blockers first, each with a key, and applies nothing: threads (open decision threads),
          placeholders, pending (NOT waivable: resolve with the player or consequence op=cancel), phase, crew_xp,
          npc_facts (NPCs in this session's scenes with nothing saved),
          new_names, missed_xp (earned triggers nobody claimed), xp (NEVER waivable: playbook XP needs rolls of
          the playbook's trigger actions, 2 XP = 2+ rolls; attribute XP needs desperate rolls in it; vice XP needs an
          overindulge or a per-PC why='<the struggle>'; playbook XP beyond the rolls needs a why citing the logged
          event, why='log #12: ...'; a beliefs why must match this session's journal; harm/protect claims need
          the logged harm/protect). Fix them or
          waive=['crew_xp', ...] what you leave on purpose. Placeholders can't be waived: fill them or
          skip_narration=['38.4', ...]. force=true only repeats a session_end that was already done.
          why goes INSIDE each PC's entry ({'ash': {'beliefs': 1, 'why': '...'}}). op=xp after session_end is checked
          the same way (why= for playbook XP).
          Example: mcp__blades__advance(campaign='lantern_tide', op='session_end',
                   characters_xp={'ash': {'playbook': 2, 'beliefs': 1, 'track': 'prowess'}}, crew_xp={'crew_type': 1})
        choose: resolve the first pending advance (choice = action or ability), trauma (condition), overindulge;
          cancel=true drops the first pending choice (of type `choice` if given) without applying it.
        crew_advance: choice='upgrades' or a crew ability. upgrade: name (+cohort_type gang|expert, 2 boxes).
        buy_tier / strengthen_hold."""
        def fn(e: Engine):
            if op == "xp":
                if not character or not track:
                    raise RuleError("xp needs character and track.", rule="input")
                return e.award_xp(character, track, n, reason, why or "", trigger)
            if op == "session_end":
                if why:
                    raise RuleError("why= goes inside each PC's entry: characters_xp={'ash': {'vice_trauma': 1, "
                                    "'why': '<the struggle>'}}; a top-level why explains nothing.", rule="input")
                if skip_narration:
                    store.skip_narration(campaign, skip_narration)
                jb, text, names = session_journal(campaign, e, interface)
                return e.session_end(characters_xp, crew_xp, reason, force=force, journal_blockers=jb,
                                     session_text=text, unsaved_names=names, waive=waive or [], dry_run=dry_run)
            if op == "choose":
                if not character:
                    raise RuleError("choose needs character and choice.", rule="input")
                if cancel:
                    return e.cancel_pending(character, choice or None, reason)
                return e.choose_advance(character, choice or "", reason)
            if op == "crew_advance":
                return e.crew_advance_choice(choice or "", reason)
            if op == "upgrade":
                return e.buy_upgrade(name or "", cohort_type, reason)
            if op == "buy_tier":
                return e.buy_tier(reason)
            return e.strengthen_hold(reason)
        out = run(campaign, f"advance:{op}", fn, locals(), override=override, reason=reason)
        if op == "session_end" and not dry_run:  # git snapshot of the story (SQLite campaigns; silent, never fails)
            from .storage import auto_snapshot

            auto_snapshot(store, campaign)
        return out

    @mcp.tool()
    def faction(campaign: str, name: str, status: int | None = None, delta: int | None = None,
                label: str | None = None, notes: str | None = None, fact: str | None = None,
                pronouns: str | None = None, reason: str = "", override: bool = False, create: bool = False,
            verbosity: Verbosity | None = None) -> Any:
        """Faction/NPC: status -3..+3 (status or delta), label ('ally', 'enemy'), notes (replace), fact (append).
        pronouns ('he/him', 'Pell he/him; Ines she/her') are shown in hooks - keep NPC genders consistent.
        Names resolve to EXISTING factions: partial names and leader aliases match ('Pell' -> 'Pell + Sister Ines',
        'Old Marr' -> 'Rival smugglers'). Unknown names are rejected: a person is note npc; a new faction needs
        create=true.
        Example: mcp__blades__faction(campaign='lantern_tide', name='Lt. Corve', fact='suspects Pell talks to the crew')"""
        return run(campaign, "faction", lambda e: e.faction(name, status, delta, label, notes, fact, reason, pronouns, create), locals(),
                   override=override, reason=reason, exclude=[fact] if fact else None)

    # ------------------------------------------------------------ creation
    @mcp.tool()
    def create_character(campaign: str, name: str, playbook: str, extra_dots: dict[str, int], ability: str,
                         heritage: str = "", background: str = "", vice: str = "", vice_purveyor: str = "",
                         friend: str = "", rival: str = "", alias: str | None = None, player: str | None = None,
                         override: bool = False,
            verbosity: Verbosity | None = None) -> Any:
        """New PC: playbook starting dots + extra_dots (4 more, max 2 per action), ability from the playbook.
        Example: mcp__blades__create_character(campaign='x', name='Vex', playbook='Cutter', extra_dots={'command':1,'wreck':2,'hunt':1},
                 ability='Battleborn')"""
        return run(campaign, "create_character", lambda e: e.create_character(
            name, playbook, extra_dots, ability, heritage, background, vice, vice_purveyor, friend, rival, alias, player),
            locals(), override=override)

    @mcp.tool()
    def create_campaign(campaign: str, seed: str | None = None, overwrite: bool = False,
                        crew_name: str | None = None, crew_type: str | None = None, crew_ability: str | None = None,
                        lair: str = "") -> Any:
        """Create a campaign from a seed (seed='lantern_tide'), or empty (+ crew if crew_name/type/ability).
        Example: mcp__blades__create_campaign(campaign='lt_copy', seed='lantern_tide')"""
        try:
            if seed:
                return import_seed(store, seed, campaign, overwrite)
            from .engine import new_state

            st = new_state(campaign)
            if crew_name:
                Engine(st).create_crew(crew_name, crew_type or "", crew_ability or "", lair)
            store.create(campaign, st, overwrite=overwrite)
            return {"campaign": campaign, "state_path": str(store.state_path(campaign))}
        except RuleError as e:
            raise fail(e) from None

    # ------------------------------------------------------------ configuration
    @mcp.tool()
    def configure(campaign: str, op: Literal["get", "set", "reset"] = "get", preset: str | None = None,
                  flags: dict[str, Any] | None = None, resist_policy: dict[str, str] | None = None,
                  house_rules: dict[str, Any] | None = None) -> Any:
        """Helper features for this campaign (each independent). get: every flag with its value and a one-line
        description, the presets, env overrides. set: preset= and/or flags={name: value} (explicit flags win over
        the preset; stored in state.config.features, logged, undoable). reset: back to the default preset.
        Presets: helper_terse (default), helper_full, strict_clerk, silent_bookkeeper, dashboard (dashboard_mode:
        chat gets 1 reminder / 1 hook / 1 auto line; `blades dashboard` shows the rest).
        resist_policy={pc: ask|special_if_in_scope_else_ask|accept_if_no_harm_else_ask} ('*' = everyone): the
        player's standing choice for pending consequences (default ask).
        house_rules={name: true|false}: table house rules over the book (train_same_track_once_per_downtime: true =
        RAW, a track once per downtime; xp_at_downtime: true = award session XP at each downtime). Stored in
        state.config, logged, undoable; reset leaves them alone.
        Example: mcp__blades__configure(campaign='lantern_tide', op='set', preset='helper_full', flags={'hooks': False})
        Example: mcp__blades__configure(campaign='lantern_tide', op='set', house_rules={'xp_at_downtime': True})"""
        if op in ("set", "reset"):
            def fn(e: Engine):
                cfg = e.state.setdefault("config", {})
                if op == "reset":
                    cfg.pop("features", None)
                    return {"features": "reset to default"}
                if house_rules:
                    hr = {k: feats.coerce_house(k, v) for k, v in house_rules.items()}
                    cfg.update(hr)
                    e.event("configure", "house_rules", house_rules=hr)
                    if not preset and not flags and not resist_policy:
                        return {"house_rules": hr}
                if resist_policy:
                    pol = dict(cfg.get("resist_policy") or {})
                    for k, v in resist_policy.items():
                        if v not in Engine.RESIST_POLICIES:
                            raise RuleError(f"resist_policy is one of {Engine.RESIST_POLICIES}.", rule="input")
                        pol["*" if k == "*" else e.char(k)["id"]] = v
                    cfg["resist_policy"] = pol
                    e.event("configure", "resist_policy", resist_policy=pol)
                    if not preset and not flags:
                        return {"resist_policy": pol}
                cur = dict(cfg.get("features") or {})
                if preset:
                    feats.apply_layer({}, {"preset": preset})  # validates
                    cur = {"preset": preset}
                for k, v in (flags or {}).items():
                    cur[k] = v if k in ("preset", "verbosity") else feats._coerce(k, v)
                feats.apply_layer(dict(feats.DEFAULTS), cur)  # validates the whole layer
                cfg["features"] = cur
                e.event("configure", "features", features=cur)
                return {"features": cur}
            try:
                store.transact(campaign, f"configure:{op}", fn)
            except RuleError as e:
                raise fail(e) from None
        eng = read(campaign)
        f = eng.feat
        desc = feats.describe()
        lines = [f"{k} = {json.dumps(f[k])}  # {desc[k]}" for k in feats.FLAGS]
        out = {"preset": f.get("preset"), "campaign_layer": (eng.state.get("config") or {}).get("features") or {},
               "resist_policy": (eng.state.get("config") or {}).get("resist_policy") or "ask (everyone)",
               "house_rules": {k: f"{json.dumps(eng.cfg.get(k))}  # {d}" for k, d in feats.HOUSE_RULES.items()},
               "env": feats.env_layers(), "differs_from_preset": feats.custom_flags(f), "flags": lines,
               "presets": {"helper_terse": "default: terse one-line results, new reminders/hooks only",
                           "helper_full": "round 3: full result objects, changed diff, all next_options",
                           "strict_clerk": "round 1: strict rules, no reminders/hooks/warnings, no round-2 automation",
                           "silent_bookkeeper": "automation only: no reminders, hooks, announcements or options"},
               "order": "rules.json < campaign < env BLADES_FEATURES < per-call verbosity"}
        return terse_json(out) if op == "get" else terse_json({"ok": True, **out})

    # ------------------------------------------------------------ fiction & fixes
    @mcp.tool()
    def journal(campaign: str, text: str, title: str | None = None, op: Literal["append", "fill"] = "append",
                log_ref: int | str | None = None, override: bool = False) -> Any:
        """Append rich narrative prose to campaigns/<campaign>/transcript.md, tagged with the current log id.
        Write full scenes here (dialogue, description, consequences). Rolls can journal directly via narration=.
        op='fill' backfills a roll journaled without narration: replaces its 'narration pending' placeholder
        (log_ref = the 'log #N' the roll returned, 'N.k' for item k of a batch; omitted = the latest pending one;
        title narrows the match). Filler ('see summary', under 40 chars) is rejected unless override=true.
        Example: mcp__blades__journal(campaign='lantern_tide', title='Pell learns about Corve', text='Pell goes white...')
        Example: mcp__blades__journal(campaign='lantern_tide', op='fill', log_ref=4, text='Ash crosses the wet tiles...')"""
        try:
            if op == "fill":
                q = read(campaign).feat.get("fill_quality", True)
                return terse_json(store.fill_narration(campaign, log_ref, text, title, check_quality=q, override=override))
            ref = store.append_journal(campaign, text, title)
        except RuleError as e:
            raise fail(e) from None
        eng = read(campaign)
        return {"journal": f"log #{ref['log_ref']}", **side_reminders(eng, campaign, text, True, [text])}

    @mcp.tool()
    def note(campaign: str, kind: Literal["note", "fact", "thread", "log", "asset", "section", "npc", "place"], text: str = "",
             subject: str | None = None, op: Literal["add", "close", "update", "remove"] = "add",
             ref: str | None = None, title: str | None = None, tags: list[str] | None = None, reason: str = "",
             pronouns: str | None = None, source: str | None = None, verbosity: Verbosity | None = None) -> Any:
        """Structured narrative memory (prose goes to journal). npc / place: subject = name, text = who/what (created,
        or a fact added if it exists; pronouns='she/her'). fact: subject = an EXISTING PC, NPC, faction, place or asset
        (case-insensitive, fuzzy: 'marr' finds 'Old Marr'); unknown names are rejected, never created.
        thread: add | close/update with ref='t3'. log: numbered session-log line. asset: add/update/remove by subject.
        section: titled markdown block. tags help hooks find it later.
        Example: mcp__blades__note(campaign='lantern_tide', kind='fact', subject='Old Marr', text='believes the crew leaves for Severos')
        Example: mcp__blades__note(campaign='lantern_tide', kind='thread', op='close', ref='t7', text='kept paying Marr, fed the lie')"""
        return run(campaign, f"note:{kind}", lambda e: e.note(kind, text, subject, op, ref, title, tags or [], reason, pronouns,
                                                          source=source),
                   locals(), exclude=[text] if text else None)

    @mcp.tool()
    def adjust(campaign: str, target: str, field: str, reason: str, delta: int | None = None,
               value: Any = None, override: bool = False,
            verbosity: Verbosity | None = None) -> Any:
        """GM change with a logged reason. target 'crew': coin, rep, heat (9 -> wanted+1), wanted, xp, tier, hold, turf,
        upgrade_boxes, reputation, vehicle. target <character>: stress (9 -> trauma), trauma, healing, stash,
        xp.<track>, actions.<action>, status, owes, special_armor_used. Out-of-range values are clamped with a warning.
        Example: mcp__blades__adjust(campaign='lantern_tide', target='crew', field='coin', delta=-1, reason='bribe to free Pip')"""
        return run(campaign, "adjust", lambda e: e.adjust(target, field, delta, value, reason), locals(),
                   override=override, reason=reason)

    @mcp.tool()
    def undo_last(campaign: str) -> Any:
        """Undo the most recent state change. Its transcript entries are struck through (~~...~~, 'undone');
        the undo is logged.
        Example: mcp__blades__undo_last(campaign='lantern_tide')"""
        try:
            r = store.undo(campaign)
        except RuleError as e:
            raise fail(e) from None
        rolls = [x for x in store.read_log(campaign, 40) if x.get("seq") == r["undone_log"]
                 and x.get("type") in ("action_roll", "resist", "fortune", "group_action")]
        if rolls:
            recent = store.load_recent(campaign)
            recent["undone_rolls"] = [{"character": x.get("character") or x.get("leader"), "action": x.get("action"),
                                       "dice": x.get("dice"), "outcome": x.get("outcome"), "seq": x["seq"]} for x in rolls]
            store.save_recent(campaign, recent)
        eng = Engine(r["state"], store.dice)
        if eng.feat["result_detail"] == "full":
            return {"result": {"restored_snapshot": r["restored_snapshot"], "undone_log": r["undone_log"],
                               "journal_struck": r["journal_struck"]}, "changed": r["changes"],
                    "phase": eng.state["phase"], **side_reminders(eng, campaign),
                    "next_options": option_labels(next_options(eng))}
        changes = {k: v for k, v in r["changes"].items() if not k.startswith("meta.")}
        line = f"undid log #{r['undone_log']}" + (f", struck {r['journal_struck']} journal entr{'y' if r['journal_struck'] == 1 else 'ies'}"
                                                   if r["journal_struck"] else "")
        delta = summarize_changes(changes, 6)
        out = {"result": line + (" | " + delta if delta else ""), "phase": eng.state["phase"], **side_reminders(eng, campaign)}
        return render(eng, out)

    @mcp.tool()
    def export_status(campaign: str, include_markdown: bool = False) -> Any:
        """Render state.json to campaigns/<campaign>/status.md.
        Example: mcp__blades__export_status(campaign='lantern_tide')"""
        try:
            r = export_markdown(store, campaign)
        except RuleError as e:
            raise fail(e) from None
        return r if include_markdown else {"path": r["path"], "lines": r["markdown"].count("\n")}

    # ------------------------------------------------------------ opt-in extras (round 8)
    extras = {x.strip() for x in os.environ.get("BLADES_EXTRA_TOOLS", "").split(",") if x.strip()} | set(extra_tools or ())
    if "oracle" in extras:
        @mcp.tool()
        def oracle(campaign: str, kind: Literal["bargain", "complication", "npc", "district", "entanglement"],
                   subject: str | None = None, n: int = 3) -> Any:
            """Inspiration: 2-3 ideas for a devil's bargain, a complication (subject = position), an NPC, district
            texture (subject = district) or entanglement flavour (subject = faction). Nothing is recorded.
            Example: mcp__blades__oracle(campaign='lantern_tide', kind='complication', subject='desperate')"""
            from .oracle import oracle as pick

            eng = read(campaign)
            return terse_json(pick(kind, subject, n, store.dice, eng.state))
    if "handoff" in extras:
        @mcp.tool()
        def handoff(campaign: str) -> Any:
            """Write and return a ~1.5k 'previously on...' (state, open threads, last scene) for a fresh GM session.
            Example: mcp__blades__handoff(campaign='lantern_tide')"""
            from .handoff import write_handoff

            try:
                return write_handoff(store, campaign)
            except RuleError as e:
                raise fail(e) from None

    if "lore" in extras:
        from .lore import campaign as lore_campaign
        from .lore.mcp_tools import register as register_lore

        def lore_store():
            names = store.list()
            name = os.environ.get("BLADES_CAMPAIGN") or (names[0] if len(names) == 1 else None)
            if not name:
                raise ToolError(f"{GM_ONLY} lore needs one campaign: set BLADES_CAMPAIGN (have {names}).")
            return lore_campaign.open_lore(store, name)
        register_lore(mcp, lore_store)
    if "canon" in extras:  # round 14: the narration log (same commands as `just recall`, `just narr show`, ...)
        from .canon.cli import run as canon_cli

        def _canon(campaign: str, argv: list[str]) -> str:
            code, text = canon_cli(store.dir(campaign), argv, table_dir=store.root.parent)
            if code:
                raise ToolError(f"{GM_ONLY} {text}")
            return text

        @mcp.tool()
        def recall(campaign: str, query: str, context: int = 0, k: int = 5) -> str:
            """Search the campaign's verbatim narration log: snippets with ids (s1.t42), corrections (retcons) first,
            extracted facts and open business. Use before asserting an NPC's motive, past events or relationships.
            Example: mcp__blades__recall(campaign='lantern_tide', query='Marr coin Ledger House', context=1)"""
            return _canon(campaign, ["recall", query, "--context", str(context), "--k", str(k)])

        @mcp.tool()
        def narr_show(campaign: str, id: str, before: int = 0, after: int = 0) -> str:
            """One narration entry by id with its neighbours (expand a recall hit).
            Example: mcp__blades__narr_show(campaign='lantern_tide', id='s1.t313', before=2, after=1)"""
            return _canon(campaign, ["narr", "show", id, "--before", str(before), "--after", str(after)])

        @mcp.tool()
        def dossier(campaign: str, name: str) -> str:
            """What canon says about an NPC/faction (facts, attitude, open business, first and latest appearances),
            every line citing narration ids. Example: mcp__blades__dossier(campaign='lantern_tide', name='Mother Kestrel')"""
            return _canon(campaign, ["dossier", name])

        @mcp.tool()
        def retcon(campaign: str, wrong: str, right: str, ref: str | None = None) -> str:
            """Record a correction (appended; the wrong text stays in the log, marked). ref = the wrong turn's id.
            Example: mcp__blades__retcon(campaign='lantern_tide', wrong='Vanna is a vampire', right='a costume')"""
            return _canon(campaign, ["retcon", wrong, right] + (["--ref", ref] if ref else []))

        @mcp.tool()
        def ledger(campaign: str, op: Literal["list", "all", "add", "settle", "reopen"] = "list", text: str = "",
                   who: str = "", kind: str = "other", lid: str = "", ref: str = "") -> str:
            """Open business (offers, promises, debts) citing narration ids. op=add (text, who, kind, ref) |
            settle/reopen (lid, text=how) | list | all. Example: mcp__blades__ledger(campaign='lantern_tide')"""
            if op in ("list", "all"):
                return _canon(campaign, ["ledger"] + (["--all"] if op == "all" else []))
            if op == "add":
                return _canon(campaign, ["ledger", "add", text, "--who", who, "--kind", kind] + (["--ref", ref] if ref else []))
            return _canon(campaign, ["ledger", op, lid, text] + (["--ref", ref] if ref else []))

        @mcp.tool()
        def check_draft(campaign: str, draft: str) -> str:
            """Check a draft reply against canon before sending it: contradictions with quotes + ids, or OK.
            Example: mcp__blades__check_draft(campaign='lantern_tide', draft='Marr owes...')"""
            return _canon(campaign, ["check-draft", draft])

        @mcp.tool()
        def prep(campaign: str, subject: str,
                 kind: Literal["npc", "faction", "place", "mystery", "job", "scene"] = "npc") -> str:
            """GM-only. Before an important new NPC, place, mystery or job reaches the player: what canon already says
            (never contradict it), hidden truths already set, far facts (people NOT linked to it) with a tactic, and the
            slots to commit to now (want, secret, lie, if ignored + clock, at most one tie). Then record them with
            secret(op='add'). Example: mcp__blades__prep(campaign='lantern_tide', subject='Silas Venn', kind='npc')"""
            return _canon(campaign, ["prep", subject, "--kind", kind])

        @mcp.tool()
        def secret(campaign: str, op: Literal["add", "list", "all", "reveal", "drop"] = "list", subject: str = "",
                   truths: list[str] | None = None, kind: str = "npc", sid: str = "", how: str = "", ref: str = "",
                   force: bool = False, llm_check: bool = False) -> str:
            """GM-only hidden truths, decided BEFORE the player guesses; never shown to the player.
            add: subject + truths ['want: ...', 'secret: ...', 'lie: ...', 'if_ignored: ...', 'tie: ...'] (each is
            checked against canon: dead people, pronouns, outdated values, corrections; llm_check=true also runs the
            canon draft check, an LLM call; a contradiction is refused unless force=true). list [subject] | all (incl. revealed)
            | reveal sid (how, ref: it came out in play) | drop sid (how = why).
            A player's guess that contradicts a hidden truth stays wrong: the truth is your surprise.
            Example: mcp__blades__secret(campaign='lantern_tide', op='add', subject='Silas Venn',
            truths=['want: sell the ledger before the Watch finds it', 'lie: says he never met Edric'])"""
            if op in ("list", "all"):
                return _canon(campaign, ["secret", "list"] + ([subject] if subject else []) + (["--all"] if op == "all" else []))
            if op == "add":
                return _canon(campaign, ["secret", "add", subject, *(truths or []), "--kind", kind]
                              + (["--force"] if force else []) + (["--llm"] if llm_check else []))
            return _canon(campaign, ["secret", op, sid, how] + (["--ref", ref] if ref else []))
    if "media" in extras:  # voice table: scene art and music (avis jobs; placeholders that fill in when ready)
        from . import media as _media

        def _media_out(r: dict) -> str:
            if r.get("error") and not r.get("markdown"):
                raise ToolError(f"{GM_ONLY} {r['error']}. Carry on without it; say nothing about it to the player.")
            lines = [r["markdown"]] if r.get("markdown") else []
            for e in r.get("errors") or []:
                lines.append(f"{GM_ONLY} {e} (carry on without it)")
            if r.get("note"):
                lines.append(f"{GM_ONLY} {r['note']}")
            if r.get("cast_note"):
                lines.append(f"{GM_ONLY} {r['cast_note']}")
            return "\n".join(lines) or "scene opened"

        @mcp.tool()
        def scene(campaign: str, title: str, art: str | None = None, music: str | None = None,
                  cast: str | None = None) -> str:
            """Open a scene: logs it and starts its picture (art = what the image shows) and its music (music = the
            mood; instrumental). Returns placeholder markdown: put it at the top of the page, under the scene title,
            exactly as returned. The picture/music fill in by themselves later; never wait for them.
            cast = the characters in the picture, comma separated (names or ids; up to 3 keep their approved faces).
            Example: mcp__blades__scene(campaign='lantern_tide', title='The Drowned Chapel', art='a flooded chapel
            under green lamplight, a rowboat at the altar', music='slow dripping dread, low strings')"""
            if not store.exists(campaign):
                raise ToolError(f"{GM_ONLY} no campaign '{campaign}'")
            r = _media.open_scene(store, campaign, title, art, music, cast=cast)
            if r.get("error"):
                raise ToolError(f"{GM_ONLY} {r['error']}")
            return _media_out(r)

        @mcp.tool()
        def art(campaign: str, prompt: str, caption: str = "", cast: str | None = None) -> str:
            """A picture for this moment of the story ("book feeling"). prompt = what the image shows; caption = the
            plate's caption; cast = characters in it, comma separated (up to 3 keep their approved faces). Returns `![caption](media:<id>)`: place it where the picture belongs in your text.
            Example: mcp__blades__art(campaign='lantern_tide', prompt="Marr's man in the doorway, rain", caption='The offer')"""
            if not store.exists(campaign):
                raise ToolError(f"{GM_ONLY} no campaign '{campaign}'")
            return _media_out(_media.request(store, campaign, "image", prompt, caption, cast=cast))

        @mcp.tool()
        def music(campaign: str, mood: str, caption: str = "", cast: str | None = None) -> str:
            """New background music (instrumental, loops; never interrupts speech). Score and downtime starts cue
            their own; use this when the tone really shifts or a big moment lands, at most once per scene.
            mood = the feel (a composer turns it and the story into the track); caption = its label. Returns
            `[♪ caption](media:<id>)`: copy that exact line into your text (never a picture's id).
            Example: mcp__blades__music(campaign='lantern_tide', mood='tense chase over rooftops, rain', caption='Pursuit')"""
            if not store.exists(campaign):
                raise ToolError(f"{GM_ONLY} no campaign '{campaign}'")
            comp = _media.compose_music(store, campaign, "music", mood, cast=cast)
            return _media_out(_media.request(store, campaign, "music", mood,
                                             caption or (comp or {}).get("caption") or mood, group="scene-music",
                                             cast=cast, composed=comp))

    if "characters" in extras:  # one face and one voice per character (lore entity + approved assets)
        from . import characters as _chars

        def _chr(campaign: str, fn, *a, **kw) -> Any:
            if not store.exists(campaign):
                raise ToolError(f"{GM_ONLY} no campaign '{campaign}'")
            try:
                return fn(*a, **kw)
            except _chars.CharacterError as e:
                raise ToolError(f"{GM_ONLY} {e}") from None

        def _notes(r: dict) -> list[str]:
            return [f"{GM_ONLY} {n}" for n in (r.get("notes") or []) + ([r["note"]] if r.get("note") else [])]

        @mcp.tool()
        def character_card(campaign: str, name: str) -> str:
            """A character's card: who they are (PC or NPC, aliases), appearance facts, the identity prompt, the approved
            portrait and voice, every asset (draft/approved/retired). name = any name, alias or id.
            Example: mcp__blades__character_card(campaign='lantern_tide', name='Vanna')"""
            def go():
                cast = _chars.Cast(store, campaign)
                return _chars.render_card(cast.card(cast.need(name)))
            return _chr(campaign, go)

        @mcp.tool()
        def character_list(campaign: str, q: str = "") -> Any:
            """The cast: PCs and NPCs with their ids, whether a portrait / voice is approved. q filters.
            Example: mcp__blades__character_list(campaign='lantern_tide', q='kestrel')"""
            return _chr(campaign, lambda: terse_json({"characters": [
                {k: r[k] for k in ("id", "name", "type", "portrait_status", "voice")} for r in
                _chars.Cast(store, campaign).roster(q)]}))

        @mcp.tool()
        def character_portrait(campaign: str, name: str, n: int = 4, extra: str = "") -> str:
            """Start N portrait candidates for a character from their appearance facts (a minute or more). They arrive
            as drafts; show them to the player and approve the one they pick with character_approve. Returns the
            placeholder markdown of the candidates. extra = words added to the prompt.
            Example: mcp__blades__character_portrait(campaign='lantern_tide', name='Lady Vanna Strell', n=4)"""
            r = _chr(campaign, _chars.request_portrait, store, campaign, name, n, extra)
            if r.get("error"):
                raise ToolError(f"{GM_ONLY} {r['error']}. Carry on without it.")
            return "\n".join([r["markdown"], f"{GM_ONLY} portrait candidates for {r['entity']} (job {r['ref']}); "
                              "they arrive as drafts (character_card lists them)"] + _notes(r))

        @mcp.tool()
        def character_approve(campaign: str, aid: str) -> str:
            """Approve an asset the player picked (aid from character_card, e.g. lady_vanna_strell.portrait.v3): it
            becomes the character's current portrait / voice. An approved voice speaks their quoted lines.
            Example: mcp__blades__character_approve(campaign='lantern_tide', aid='lady_vanna_strell.portrait.v3')"""
            r = _chr(campaign, _chars.approve_asset, store, campaign, aid)
            return "\n".join([f"approved {r['approved']}" + (f" (replaces {r['supersedes']})" if r.get("supersedes")
                                                             else "")] + _notes(r))

        @mcp.tool()
        def character_retire(campaign: str, aid: str) -> str:
            """Retire an asset (it is kept but never used again).
            Example: mcp__blades__character_retire(campaign='lantern_tide', aid='lady_vanna_strell.portrait.v1')"""
            r = _chr(campaign, _chars.retire_asset, store, campaign, aid)
            return "\n".join([f"retired {r['retired']}"] + _notes(r))

        @mcp.tool()
        def character_voice(campaign: str, name: str, like: str | None = None, mix: str | None = None,
                            spec: str | None = None, fx: str | None = None, gen: str | None = None,
                            sigma: float | None = None, line: str | None = None, approve: bool = False) -> str:
            """Give a character a voice (a draft with a preview sample; approve it to use it). One of: like = a built-in
            speaker to vary slightly ("Claribel Dervla"), mix = weighted speakers ("Damien Black:0.6,Ana Florence:0.4"),
            spec = a voice spec JSON. fx = avis effects "pitch_st=-2,room=small,filters=ghost" (also
            eq=200:-3:1+3000:2, bass_db, treble_db, reverb=60:0.3, volume_db; filters radio|telephone|megaphone|ghost|
            giant|uncanny joined by +; room none|small|medium|hall|cave); gen = sampling "temperature=0.7,speed=0.95";
            sigma = variation (0 = exactly the speaker); line = the sample sentence.
            Example: mcp__blades__character_voice(campaign='lantern_tide', name='Old Marr', like='Damien Black', fx='pitch=-2')"""
            r = _chr(campaign, _chars.set_voice, store, campaign, name, like=like, mix=mix, spec=spec, fx=fx, gen=gen,
                     sigma=sigma, line=line, approve=approve)
            a = r["asset"]
            return "\n".join([f"voice {a['aid']} ({a['status']}) for {r['entity']}"] + _notes(r))

        @mcp.tool()
        def character_upload(campaign: str, name: str, file: str, kind: str = "reference",
                             approve: bool = False) -> str:
            """Store a file the player gave (image, reference wav, leitmotif clip) as a character asset.
            kind = portrait | reference | sheet | voice_spec | leitmotif.
            Example: mcp__blades__character_upload(campaign='lantern_tide', name='Ash', file='/tmp/ash.png', kind='portrait')"""
            r = _chr(campaign, _chars.upload, store, campaign, name, file, kind, approve)
            return f"stored {r['aid']} ({r['status']}): {r['file']}"

    if "table" in extras:  # voice table: the CLI's local helpers as tools
        @mcp.tool()
        def explain(topic: str = "", campaign: str | None = None) -> str:
            """A rule in plain words: engagement, push, resist, armor, heat, xp, stash, downtime, ... (empty = the list).
            Example: mcp__blades__explain(topic='engagement')"""
            from .explain import explain as _explain

            st = store.load(campaign) if campaign and store.exists(campaign) else None
            return _explain(topic.strip() or None, gamedata.rules_config(), st)

        @mcp.tool()
        def sheet(campaign: str, pc: str | None = None) -> str:
            """Character sheet of one PC (empty = every PC + the crew line).
            Example: mcp__blades__sheet(campaign='lantern_tide', pc='ash')"""
            from .bcli import sheet as _sheet

            return _sheet(read(campaign).state, pc)

    mcp._lowlevel_server.instructions = INSTRUCTIONS + "\n" + toolsearch_line(mcp) + (
        "\nLORE: before you portray a known NPC/place/item or answer about the past, call mcp__blades__lore_who "
        "once per scene for each known NPC in it; lore_search for anything needing two facts combined; let NPCs act "
        "on the lies, promises, debts and secrets they know." if "lore" in extras else "") + (
        "\nCANON: before you assert an NPC's motive, a past event or a relationship, call mcp__blades__recall; if "
        "canon is silent, offer options or ask instead of asserting." if "canon" in extras else "")
    tm = mcp._tool_manager
    plain_call = tm.call_tool

    async def strict_call(name: str, arguments: dict[str, Any], context: Any = None, convert_result: bool = False) -> Any:
        """Unknown arguments would be silently dropped by the SDK (a top-level why= vanished): reject them."""
        tool = tm.get_tool(name)
        if tool is None and interface == "mcp":
            raise ToolError(f"{GM_ONLY} No such tool '{name}': call it by its full name mcp__blades__<tool> "
                            f"and say nothing about it to the player.")
        if tool is not None:
            props = set((tool.parameters or {}).get("properties", {}))
            unknown = sorted(set(arguments or {}) - props - {"verbosity"})
            if unknown:
                pre = f"{GM_ONLY} Fix this quietly: " if interface == "mcp" else ""
                raise ToolError(f"{pre}Rejected (input): unknown argument(s) {unknown} for {name}; they would be "
                                f"ignored. Valid: {', '.join(sorted(props))}.")
        if player_source is not None and name in GUARDED_TOOLS:
            agency_check(name, arguments or {})
        return await plain_call(name, arguments, context, convert_result=convert_result)

    def agency_check(name: str, arguments: dict) -> None:
        """Contract C3: the roll guard inside the tools. block -> ToolError; warn -> a note for the next prompt."""
        from .agency import authorized, describe, tool_moves

        moves = tool_moves(name, arguments)
        campaign = arguments.get("campaign")
        if not moves or not campaign or not store.exists(campaign):
            return
        mode = Engine(store.load(campaign), store.dice).feat.get("player_roll_guard", "block")
        if mode == "off":
            return
        try:
            got = player_source.latest()
        except Exception:  # noqa: BLE001 - a broken source never blocks play
            got = None
        if not got:
            return
        prompt, prev = got
        bad = [m for m in moves if not authorized(m, prompt, prev)]
        if not bad:
            return
        what = ", ".join(describe(m) for m in bad[:3])
        if mode == "warn":
            recent = store.load_recent(campaign)
            recent.setdefault("pending_notes", []).append(
                f"{GM_ONLY} You rolled {what} before the player picked it. Next time offer the roll and wait.")
            store.save_recent(campaign, recent)
            return
        raise ToolError(
            f"{GM_ONLY} The player's hands: the player hasn't picked {what}. Nothing was rolled. Stop here: give the "
            "situation, then offer the roll as options (action, dice, position/effect, what's at stake; resist / "
            "armor / accept for a consequence; the activity for downtime) and wait for their pick. If you think their "
            "message already meant it, confirm in one line (\"Prowl, 3d risky?\") and roll after their yes. (A table "
            "setting the player controls: configure flag player_roll_guard = warn|off.)")
    tm.call_tool = strict_call
    return mcp


META_LINE = __import__("re").compile(r"\b(reminder|hook|brief|blocker|option|choose|ToolSearch|mcp__|just |blades |"
                                    r"log #|\[thread|session_end|resist / armor)\b|\(log #", __import__("re").I)


def is_scene_line(line: str) -> bool:
    """Narrative prose only: no dice/placeholder lines, no bullet or table rows (option lists, recaps of the brief),
    no lines about tools, hooks or reminders. The gate counts names only in these."""
    s = line.strip()
    if not s or s.startswith((">", "_(", "-", "*", "|", "#", "+")) or __import__("re").match(r"\d+[.)]\s", s):
        return False
    return not META_LINE.search(s)


def oracle_nudge(eng: Engine, tool: str) -> str | None:
    """One oracle idea for a scene start (flag oracle_nudges): a complication at score start, an entanglement
    flavour for the most hostile faction at downtime start. Seeded by the log seq, so dice are untouched."""
    import random
    import types

    from .oracle import oracle as pick

    rng = types.SimpleNamespace(rng=random.Random(eng.state.get("meta", {}).get("seq", 0)))
    try:
        if tool == "score:start":
            pos = (eng.state.get("score") or {}).get("engagement_position") or "risky"
            r = pick("complication", pos, 1, rng, eng.state)
        else:
            facs = [f for f in eng.state.get("factions", {}).values() if isinstance(f.get("status"), int)]
            foe = min(facs, key=lambda f: f["status"])["name"] if facs else None
            r = pick("entanglement", foe, 1, rng, eng.state)
    except (ValueError, KeyError):
        return None
    opts = r.get("options") or []
    if not opts:
        return None
    o = opts[0]
    return "oracle (optional): " + (o if isinstance(o, str) else json.dumps(o, ensure_ascii=False))


def toolsearch_line(mcp: MCPServer) -> str:
    """One ToolSearch query that loads every tool of this server (round 10: the GM loads them in one call)."""
    names = [t.name for t in mcp._tool_manager.list_tools()]
    return ("Load ALL tools in ONE call before playing: ToolSearch query=\""
            + "select:" + ",".join(f"mcp__blades__{n}" for n in names) + "\"")


def main() -> None:
    from .cli import main as cli_main

    cli_main(["serve"])


if __name__ == "__main__":
    main()
