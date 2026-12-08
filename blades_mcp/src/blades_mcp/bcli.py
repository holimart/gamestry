"""`blades`: the helper as plain shell commands (no MCP). Same engine, store, features and responses as the MCP
server: every command is mapped onto the server's tool function in-process and printed as terse text.

    blades [-c CAMPAIGN] <command> [positionals] [--option value ...]
    blades help
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
import sys
from pathlib import Path
from typing import Any
from .engine import split_top

HELP = """blades - Blades in the Dark bookkeeping (campaign: -c NAME, $BLADES_CAMPAIGN, or the only one)
Options are --name value (dashes = underscores); lists: a,b or repeat; dicts: k=v,k2=v2; flags: --push-with-special-armor
Dice: real by default; --dice 3,5 for physical dice. Prose: --narr "..." journals it with the dice line.
START   brief [--detail] [--checklist]      state [section]      options      ref <topic> [name]
ROLLS   roll <pc> <action> [--pos risky] [--eff standard] [--assist ilaria] [--push dice|effect|both]
             [--bargain "..."] [--bonus 1] [--setup <pc>] [--push-with-special-armor] [--narr "..."] [--reason "..."]
             consequence on a partial/fail: [--cons "club blow"] [--harm 2] -> PENDING + the player's options
             (only if the player already chose: --player-resist [--resist prowess|special])   [--expect 3] (pool check)
        consequence <pc> <prowess|resolve|insight|special|accept>   (the player's pick)   consequence list
        consequence add <pc> "<what>" [--harm 2] [--type social|physical|mental|detection|supernatural|deception]
        consequence <cN> protect <other pc>   (a teammate steps in)     one consequence, never "X or Y"
        roll <pc> <action> --amend push_dice|push_effect|devils_bargain --confirm  (late push: only if the table agrees)
        0d with a rated sibling (sway->consort), a crit's effect carried over, engagement overridden: rejected
             unless --confirm <kind> (zero_d | crit | engagement | late_push); output line 1 = the player's 🎲 line
        group <leader> <action> <pc> [<pc>...]     resist <pc> <insight|prowess|resolve|special|normal|heavy> [--cons ".."]
        fortune <dice> <question...>
SCORE   score start "<name>" --target "<who>" --tier 2 [--plan stealth] [--detail ".."] [--detail-bonus 1] [--intel 1]
             [--loads ash=light,ilaria=light]     (set plan/intel BEFORE the engagement roll)
        score flashback <pc> <stress> "<what>" [--position risky]     score item <pc> "<item>"
        score position <risky> [<effect>]     score abort
        score payoff <coin> [--heat quiet|standard|loud|chaos] [--loot "ledgers,Corve's slip"] [--retire-clocks]
HARM    harm <pc> <level> "<desc>" [--resist prowess|special]       harm clear <pc> ["<desc>"]
CLOCKS  clock tick "<clock>" [n]    clock create "<name>" <size> [--owner ..]    clock freeze|unfreeze|complete|remove "<clock>"
DOWN    downtime start [--with-entanglement]    downtime entanglement    downtime end
        downtime <pc> <indulge|train|recover|acquire_asset|long_term_project|reduce_heat> [--track insight] [--clock ..]
        downtime batch '[{"character":"ash","activity":"indulge"},{"character":"ilaria","activity":"train","track":"insight"}]'
XP      advance session_end --xp ash=prowess:2 --xp ilaria=playbook:1 --crew-xp 2   (lists blockers first)
             [--waive crew_xp,npc_facts,threads,missed_xp] [--skip-narration 38.2]   (xp checks, pending and placeholders
             never waive; playbook why cites the log: "log #12: ..."; per-PC why: --characters-xp '{"ash":{"beliefs":1,"why":"..."}}')
        advance choose <pc> <trauma|ability|action|overindulge result>    advance choose <pc> --cancel [trauma]
NPCS    faction "<name>" [--delta -1] [--status 2] [--label enemy] [--notes ".."] [--fact ".."] [--pronouns she/her]
NOTES   note npc|place|asset "<Name>" "<what>"   note fact "<existing name>" "<text>"   note thread "<text>"    note thread close t3 ["resolution"]    note log "<line>"
JOURNAL journal "<prose>" [--title ".."]   journal fill <log#|N.k> "<prose>"   (a real paragraph; batch items: 12.1, 12.2)
FIX     adjust <pc|crew> <field> <+n|-n|=v> "<reason>"  (stress, coin, heat, armor.special_used =false, pending =clear, ...)
        undo   (also strikes its transcript entries)
CONFIG  configure [--preset helper_terse|helper_full|strict_clerk|silent_bookkeeper|dashboard] [--set hooks=false,reminders_max=2] [--reset]
        configure --resist-policy ash=special_if_in_scope_else_ask   (the player's standing choice; default ask)
LORE    lore who "<npc>" (once per scene)   lore search "<..>"   lore conflicts   lore seed   lore ingest <file> --llm
FILES   status (write status.md)    lint [--fix]    new <seed> (create campaign from seed)    list    char <name> <playbook> ...
ANY     call <tool> key=value ...   (any MCP tool by name, values JSON or text)    <command> --help: usage + examples
Output: result line, auto (applied for you), warnings, reminders, hooks, next (⚠ = think first). Narrate a paragraph per roll."""

# command -> (tool, positional parameter names; '*name' = rest joined (str) or list)
SIMPLE: dict[str, tuple[str, list[str]]] = {
    "brief": ("session_brief", []),
    "state": ("get_state", ["section"]),
    "options": ("get_options", []),
    "ref": ("reference", ["topic", "name"]),
    "roll": ("action_roll", ["character", "action"]),
    "group": ("group_action", ["leader", "action", "*participants"]),
    "fortune": ("fortune_roll", ["dice", "*reason"]),
    "faction": ("faction", ["name"]),
    "undo": ("undo_last", []),
    "status": ("export_status", []),
    "export": ("export_status", []),
    "char": ("create_character", ["name", "playbook"]),
    "list": ("list_campaigns", []),
}
def re_cref(x: str) -> bool:
    return bool(re.fullmatch(r"c\d+", str(x)))


ALIASES = {
    "type": "harm_type", "skip": "skip_narration",
    "pos": "position", "eff": "effect", "assist": "assists", "bargain": "devils_bargain", "bonus": "bonus_dice",
    "penalty": "penalty_dice", "setup": "setup_for", "amend": "amend_last", "dice": "manual_dice", "narr": "narration",
    "narration": "narration", "cons": "consequence", "tier": "target_tier", "plan": "plan_type", "heat": "heat_profile",
    "mods": "engagement_mods", "resist_dice": "resist_dice", "ent_dice": "entanglement_dice",
    "player_resist": "player_chose_resist", "intel": "intel_bonus", "expect": "expected_dice",
}


# command -> (usage, two examples). Printed on a parse error and by `<command> --help`.
USAGE: dict[str, tuple[str, list[str]]] = {
    "brief": ("brief [--detail] [--checklist]", ["brief", "brief --detail"]),
    "state": ("state [section|pc]", ["state ash", "state clocks"]),
    "options": ("options [--detail]", ["options", "options --detail"]),
    "ref": ("ref <playbooks|playbook|crews|crew|items|rules|entanglements|checklists> [name]", ["ref playbook Lurk", "ref entanglements"]),
    "roll": ("roll <pc> <action> [--pos P] [--eff E] [--assist pc] [--push dice|effect|both] [--push-with-special-armor] "
             "[--bargain ..] [--narr ..] [--cons .. --harm N] [--player-resist --resist attr|special] [--expect N] "
             "| roll <pc> <action> --amend push_dice",
             ['roll ash prowl --pos risky --cons "guard\'s club" --harm 2', "roll ash prowl --amend push_dice --push-with-special-armor"]),
    "consequence": ("consequence <pc> <insight|prowess|resolve|special|normal|heavy|accept|cancel> | consequence list | "
                    "consequence add <pc> <what...> [--harm N] [--type physical|social|mental|detection|supernatural|deception] | "
                    "consequence <pc|cN> protect <other pc>",
                    ["consequence ash prowess", "consequence c3 protect ilaria"]),
    "group": ("group <leader> <action> <pc> [<pc>...]", ["group ash prowl ilaria", "group ash prowl ilaria --pos desperate"]),
    "resist": ("resist <pc> <insight|prowess|resolve|special|normal|heavy> [--cons ..]", ["resist ash prowess --cons knife", "resist ash special"]),
    "fortune": ("fortune <dice> <question...>", ["fortune 2 does Corve act tonight", "fortune 1 rain --narr \"...\""]),
    "score": ("score start <name> --target .. --tier N [--detail-bonus 1] [--intel 1] [--loads pc=light] | "
              "flashback <pc> <stress> <what> | item <pc> <item> | drop <pc> <item> | position <pos> [eff] | "
              "payoff <coin> [--heat quiet] [--loot a,b] [--retire-clocks] | abort",
              ['score start "Counting house" --target "Ledger House" --tier 2 --intel 1 --loads ash=light',
               'score payoff 4 --heat quiet --loot "three ledgers"']),
    "harm": ("harm <pc> <level> <desc...> [--resist attr|special] | harm clear <pc> [desc]",
             ['harm ash 2 "knife in the ribs" --resist special', 'harm clear ash "knife in the ribs"']),
    "clock": ("clock <tick|create|freeze|unfreeze|complete|remove> <clock> [n|size|reason]",
              ['clock tick "Ledger House falls" 2', 'clock create "Watch closes in" 6 --owner bluecoats']),
    "downtime": ("downtime start|entanglement|end | downtime <pc> <activity> [--track ..|--clock ..|--action ..] | downtime batch '<json list>'",
                 ["downtime ash indulge", "downtime batch '[{\"character\":\"ash\",\"activity\":\"train\",\"track\":\"prowess\"}]'"]),
    "advance": ("advance session_end [--xp pc=track:N ...] [--crew-xp N] [--force] | advance choose <pc> <choice> | "
                "advance choose <pc> --cancel [type] | advance xp <pc> --track T --n N | advance crew_advance --choice ..",
                ["advance session_end --xp ash=prowess:2 --xp ilaria=playbook:1 --crew-xp 2", "advance choose ash Reckless"]),
    "faction": ('faction <name> [--delta N] [--status N] [--label ..] [--notes ..] [--fact ..] [--pronouns ..]',
                ['faction "Old Marr" --delta -1 --reason "skimmed"', 'faction "Lt. Corve" --fact "owes the Wardens"']),
    "note": ('note npc|place|asset <name> <what> [--pronouns she/her] | note fact <existing name> <text> | note thread <text> | note thread close <tN> [resolution] | note log <text>',
             ['note npc "Brannock Hale" "watchman, bad knee"', "note thread close t8 told Pell"]),
    "journal": ('journal <prose...> [--title ..] | journal fill <log#> <prose...>', ['journal "Rain on the canal..." --title Night', 'journal fill 12 "Ash slips past..."']),
    "adjust": ("adjust <pc|crew> <field> <+N|-N|=V> <reason...>   (fields: stress, coin, heat, armor.special_used, pending =clear, ...)",
               ["adjust crew coin +1 tip from Pip", "adjust ash pending =clear undo left a trauma behind"]),
    "undo": ("undo", ["undo", "undo"]),
    "status": ("status   (write status.md)", ["status", "status"]),
    "lint": ("lint [--fix]", ["lint", "lint --fix"]),
    "configure": ("configure [--preset P] [--set flag=v,flag2=v] [--reset]", ["configure", "configure --preset helper_full --set hooks=false"]),
    "new": ("new <seed>", ["new lantern_tide", "new lantern_tide --overwrite"]),
    "list": ("list", ["list", "list"]),
    "char": ("char <name> <playbook> --extra-dots .. --ability ..", ['char Vex Cutter --extra-dots skirmish=1 --ability Battleborn', "ref playbook Cutter"]),
    "call": ("call <tool> key=value ...   (any MCP tool, values JSON or text)", ["call advance op=session_end crew_xp=1", "call get_state section=crew"]),
}
COMMANDS = list(USAGE) + ["help"]
# opt-in extras (round 8): not in the cheat-sheet, so existing prompts and injected context are unchanged
EXTRA_USAGE: dict[str, tuple[str, list[str]]] = {
    "lore": ("lore <who|what|where|search|scene|conflicts|pending|accept|ingest|seed|link|...> ...   (world memory; "
             "lore help)", ['lore who "Old Marr"', "lore ingest campaigns/lantern_tide/transcript.md --llm"]),
    "oracle": ("oracle <bargain|complication|npc|district|entanglement> [subject] [--n 3]",
               ["oracle bargain", 'oracle entanglement "Ledger House"']),
    "dashboard": ("dashboard [--port 8777] [--host 127.0.0.1] [--open]   (live read-only browser page; blocks)",
                  ["dashboard", "dashboard --port 8800 --open"]),
    "handoff": ("handoff   (write a ~1.5k 'previously on...' to campaigns/<name>/handoff.md and print it)",
                ["handoff", "handoff -c lantern_tide"]),
}


def usage_text(cmd: str) -> str:
    u = USAGE.get(cmd) or EXTRA_USAGE.get(cmd)
    if not u:
        return ""
    prefix = os.environ.get("BLADES_CLI_PREFIX", "blades")
    return f"usage: {prefix} {u[0]}\n" + "\n".join(f"  e.g. {prefix} {ex}" for ex in u[1])


class CliError(Exception):
    pass


def _schema_types(prop: dict) -> set[str]:
    if "type" in prop:
        return {prop["type"]} if isinstance(prop["type"], str) else set(prop["type"])
    out: set[str] = set()
    for alt in prop.get("anyOf", []) + prop.get("oneOf", []):
        out |= _schema_types(alt)
    return out - {"null"} or {"string"}


def coerce(value: Any, prop: dict) -> Any:
    """Shell text -> the JSON type the tool parameter wants."""
    if not isinstance(value, str):
        return value
    types = _schema_types(prop)
    v = value.strip()
    if "boolean" in types and v.lower() in ("true", "false", "1", "0", "yes", "no", "on", "off"):
        return v.lower() in ("true", "1", "yes", "on")
    if "integer" in types:
        try:
            return int(v.lstrip("+"))
        except ValueError:
            pass
    if "array" in types:
        if v.startswith("["):
            return json.loads(v)
        items = split_top(v, ",")
        item_t = _schema_types((prop.get("items") or next((a.get("items") for a in prop.get("anyOf", []) if a.get("items")), {})) or {})
        return [int(x) if "integer" in item_t else x for x in items]
    if "object" in types:
        if v.startswith("{"):
            return json.loads(v)
        out: dict[str, Any] = {}
        for pair in v.split(","):
            if "=" not in pair:
                raise CliError(f"expected key=value pairs, got '{pair}'")
            k, x = pair.split("=", 1)
            x = x.strip()
            try:
                out[k.strip()] = json.loads(x)
            except json.JSONDecodeError:
                out[k.strip()] = x
        return out
    if types == {"integer"} or types == {"number"}:
        raise CliError(f"'{value}' is not a number")
    return value


def parse_options(tokens: list[str]) -> tuple[list[str], dict[str, Any]]:
    pos, opts = [], {}
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t.startswith("--") and len(t) > 2:
            key = t[2:].replace("-", "_")
            if "=" in key:
                key, val = key.split("=", 1)
            elif i + 1 < len(tokens) and not (tokens[i + 1].startswith("--") and len(tokens[i + 1]) > 2):
                val = tokens[i + 1]
                i += 1
            else:
                val = "true"
            key = ALIASES.get(key, key)
            if key in opts and key in ("assists", "participants", "heat_extras", "tags", "links", "xp"):
                opts[key] = f"{opts[key]},{val}"
            else:
                opts[key] = val
        else:
            pos.append(t)
        i += 1
    return pos, opts


def _assign(params: list[str], pos: list[str], args: dict) -> None:
    for i, name in enumerate(params):
        if name.startswith("*"):
            rest = pos[i:]
            if rest:
                args[name[1:]] = rest
            return
        if i < len(pos):
            args[name] = pos[i]
    if len(pos) > len(params):
        raise CliError(f"too many arguments: {pos[len(params):]}")


def parse_xp(spec: Any) -> dict:
    """'ash=prowess:2,ilaria=insight:2' / 'ash=2' / 'ash=prowess:2+resolve:1' -> {'ash': {'prowess': 2}, ...}."""
    out: dict[str, dict] = {}
    if not spec:
        return out
    for item in str(spec).split(","):
        item = item.strip()
        if not item:
            continue
        if "=" not in item:
            raise CliError(f"--xp wants pc=track:N (or pc=N for playbook), got '{item}'")
        pc, val = item.split("=", 1)
        d = out.setdefault(pc.strip(), {})
        for part in re.split(r"[+;]", val):
            part = part.strip()
            if ":" in part:
                t, n = part.split(":", 1)
            else:
                t, n = "playbook", part
            try:
                d[t.strip()] = d.get(t.strip(), 0) + int(n)
            except ValueError:
                raise CliError(f"--xp amount must be a number, got '{n}'") from None
    return out


def build_call(cmd: str, pos: list[str], opts: dict) -> tuple[str, dict]:
    """Map a shell command onto (tool name, raw args)."""
    args: dict[str, Any] = dict(opts)
    if cmd in SIMPLE:
        tool, params = SIMPLE[cmd]
        _assign(params, pos, args)
        if tool == "fortune_roll" and isinstance(args.get("reason"), list):
            args["reason"] = " ".join(args["reason"])
        if tool == "group_action" and isinstance(args.get("participants"), list):
            args["participants"] = ",".join(args["participants"])
        if tool == "session_brief" and "detail" not in args and "checklist" not in args and opts.get("full"):
            args["detail"] = "true"
        return tool, args
    if cmd == "advance":
        _assign(["op", "character", "*choice"], pos, args)
        if isinstance(args.get("choice"), list):
            args["choice"] = " ".join(args["choice"])
        c = args.get("cancel")
        if c is not None and c != "false":
            if c != "true":
                args["choice"] = c
            args["cancel"] = "true"
        xp = parse_xp(args.pop("xp", None))
        cx = args.get("characters_xp")
        if isinstance(cx, str) and not cx.strip().startswith("{"):
            xp = {**parse_xp(cx), **xp}
            args.pop("characters_xp")
        elif isinstance(cx, str):
            try:
                cx = json.loads(cx)
            except json.JSONDecodeError as e:
                raise CliError(f"--characters-xp is not valid JSON ({e.msg})") from None
            args["characters_xp"] = cx
        if xp:
            merged = dict(args.get("characters_xp") or {})
            for pc, tracks in xp.items():
                merged[pc] = {**(merged.get(pc) or {}), **tracks} if isinstance(merged.get(pc), dict) else tracks
            args["characters_xp"] = json.dumps(merged)
        elif isinstance(args.get("characters_xp"), dict):
            args["characters_xp"] = json.dumps(args["characters_xp"])
        return "advance", args
    if cmd == "consequence":
        if pos and pos[0] == "list":
            return "consequence", {**args, "op": "list"}
        if pos and pos[0] == "add":
            _assign(["op", "character", "*text"], pos, args)
            if isinstance(args.get("text"), list):
                args["text"] = " ".join(args["text"])
            return "consequence", args
        if len(pos) >= 2 and pos[1].lower() == "protect":
            args["op"] = "protect"
            key = "ref" if re_cref(pos[0]) else "character"
            args[key] = pos[0]
            if len(pos) > 2:
                args["by"] = pos[2]
            return "consequence", args
        _assign(["character", "choice"], pos, args)
        ch = str(args.get("choice") or "").lower()
        if ch in ("accept", "cancel"):
            args["op"] = ch
            args.pop("choice")
        else:
            args["op"] = "resist"
        if str(args.get("character", "")).startswith("c") and str(args.get("character"))[1:].isdigit():
            args["ref"] = args.pop("character")
        return "consequence", args
    if cmd == "resist":
        _assign(["character", "attribute"], pos, args)
        if args.get("attribute") in ("special", "normal", "heavy"):
            args["armor"] = args.pop("attribute")
        return "resist", args
    if cmd == "score":
        op = pos[0] if pos else ""
        per_op = {"start": ["op", "name"], "item": ["op", "character", "item"], "drop": ["op", "character", "item"],
                  "flashback": ["op", "character", "stress", "*description"], "position": ["op", "position", "effect"],
                  "payoff": ["op", "coin"], "abort": ["op"]}
        if op not in per_op:
            raise CliError(f"score <{'|'.join(per_op)}> ...")
        _assign(per_op[op], pos, args)
        if isinstance(args.get("description"), list):
            args["description"] = " ".join(args["description"])
        return "score", args
    if cmd == "downtime":
        first = pos[0] if pos else ""
        if first in ("start", "entanglement", "end"):
            _assign(["op"], pos, args)
        elif first in ("batch", "activities"):
            args["op"] = "activities"
            if len(pos) > 1:
                args["activities"] = pos[1]
        else:
            args["op"] = "activity"
            _assign(["character", "activity"], pos, args)
        return "downtime", args
    if cmd == "harm":
        if pos and pos[0] == "clear":
            args["op"] = "clear"
            _assign(["character", "*description"], pos[1:], args)
        else:
            args["op"] = "take"
            _assign(["character", "level", "*description"], pos, args)
        if isinstance(args.get("description"), list):
            args["description"] = " ".join(args["description"])
        return "harm", args
    if cmd == "clock":
        op = pos[0] if pos else ""
        third = {"tick": "n", "create": "size"}.get(op, "*reason")
        _assign(["op", "clock", third], pos, args)
        if isinstance(args.get("reason"), list):
            args["reason"] = " ".join(args["reason"])
        return "clock", args
    if cmd == "note":
        kind = pos[0] if pos else ""
        if kind in ("fact", "npc", "place"):
            _assign(["kind", "subject", "*text"], pos, args)
        elif kind == "asset" and len(pos) > 1 and pos[1] in ("update", "remove"):
            _assign(["kind", "op", "subject", "*text"], pos, args)
        elif kind == "asset":
            _assign(["kind", "subject", "*text"], pos, args)
        elif kind == "thread" and len(pos) > 1 and pos[1] in ("close", "update"):
            _assign(["kind", "op", "ref", "*text"], pos, args)
        else:
            _assign(["kind", "*text"], pos, args)
        if isinstance(args.get("text"), list):
            args["text"] = " ".join(args["text"])
        return "note", args
    if cmd == "journal":
        if pos and pos[0] == "fill":
            args["op"] = "fill"
            if len(pos) > 2 and re.fullmatch(r"\d+(?:\.\d+)?", pos[1].lstrip("#")):
                args["log_ref"] = pos[1].lstrip("#")
                pos = pos[2:]
            else:
                pos = pos[1:]
            args["text"] = " ".join(pos)
        else:
            args["text"] = " ".join(pos)
        return "journal", args
    if cmd == "adjust":
        _assign(["target", "field", "amount", "*reason"], pos, args)
        amt = str(args.pop("amount", "")).strip()
        if amt.startswith("="):
            args["value"] = amt[1:]
        elif amt:
            args["delta"] = amt
        args["reason"] = " ".join(args.get("reason") or []) or args.get("reason_text", "") or "GM adjust"
        return "adjust", args
    if cmd == "configure":
        if opts.get("reset"):
            return "configure", {"op": "reset"}
        out: dict[str, Any] = {"op": "set" if ("preset" in opts or "set" in opts or "resist_policy" in opts) else "get"}
        if "resist_policy" in opts:
            out["resist_policy"] = opts["resist_policy"]
        if "preset" in opts:
            out["preset"] = opts["preset"]
        if "set" in opts:
            out["flags"] = opts["set"]
        return "configure", out
    if cmd == "new":
        _assign(["seed"], pos, args)
        return "create_campaign", args
    if cmd == "call":
        if not pos:
            raise CliError("call <tool> key=value ...")
        tool = pos[0]
        for kv in pos[1:]:
            if "=" not in kv:
                raise CliError(f"call: expected key=value, got '{kv}'")
            k, v = kv.split("=", 1)
            args[k] = v
        return tool, args
    raise CliError(f"unknown command '{cmd}' (help)")


CALL = re.compile(r"mcp__blades__(\w+)\(([^()]*)\)")
ARG = re.compile(r"(\w+)=('(?:[^'\\]|\\.)*'|\"[^\"]*\"|\[[^\]]*\]|\{[^}]*\}|[^,]+)")
REVERSE = {v[0]: k for k, v in SIMPLE.items() if k not in ("export",)}


def _q(v: str) -> str:
    v = v.strip()
    if v[:1] in ("'", '"'):
        v = v[1:-1]
    return shlex.quote(v) if (" " in v or not v or any(c in v for c in "'\"$;&|")) else v


def cli_hint(m: re.Match) -> str:
    """mcp__blades__harm(character='ash', level=2, ...) -> blades harm ash 2 ... (the CLI spelling)."""
    tool, argtext = m.group(1), m.group(2)
    kv = {k: v for k, v in ARG.findall(argtext)}
    kv.pop("campaign", None)
    first = {"harm": ["character", "level", "description"], "resist": ["character", "attribute"],
             "action_roll": ["character", "action"], "fortune_roll": ["dice", "reason"],
             "clock": ["op", "clock"], "advance": ["op", "character"]}.get(tool, [])
    name = {"action_roll": "roll", "fortune_roll": "fortune", "harm": "harm", "resist": "resist", "clock": "clock",
            "journal": "journal", "score": "score", "downtime": "downtime", "note": "note", "adjust": "adjust",
            "faction": "faction", "group_action": "group", "consequence": "consequence"}.get(tool) or REVERSE.get(tool)
    if not name:
        return "blades call " + tool + "".join(f" {k}={_q(v)}" for k, v in kv.items())
    if tool in ("score", "downtime") and "op" in kv:
        first = ["op"] + (["character", "activity"] if tool == "downtime" else [])
        if tool == "downtime" and "character" in kv:
            first = ["character"]
            kv.pop("op", None)
    if tool == "consequence":
        op = kv.pop("op", "'resist'").strip("'\"")
        first = ["character", "choice"] if op == "resist" else ["character"]
        if op == "add":
            first = ["character", "text"]
            name = "consequence add"
        elif op in ("accept", "cancel"):
            kv["choice"] = op
            first = ["character", "choice"]
    parts = [f"blades {name}"]
    for k in first:
        if k in kv:
            parts.append(_q(kv.pop(k)))
    parts += [f"--{k.replace('_', '-')} {_q(v)}" for k, v in kv.items()]
    return " ".join(parts)


def render(text: str) -> str:
    """Terse plain text: the brief verbatim, then one line per item."""
    try:
        out = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return text
    if not isinstance(out, dict):
        return json.dumps(out, ensure_ascii=False)
    lines = []
    if isinstance(out.get("brief"), str):
        lines.append(out.pop("brief"))
        out.pop("more", None)
    from .server import render_text

    body = CALL.sub(cli_hint, render_text(out))
    body = re.sub(r"\bop=(\w+)", r"\1", body.replace("mcp__blades__", "blades "))
    prefix = os.environ.get("BLADES_CLI_PREFIX", "blades")
    if prefix != "blades":
        body = re.sub(r"\bblades (?=[a-z_]+)", prefix + " ", body)
    return "\n".join(lines + ([body] if body else []))


def pick_campaign(store, requested: str | None) -> str:
    if requested:
        return requested
    names = store.list()
    if len(names) == 1:
        return names[0]
    raise CliError(f"which campaign? -c NAME or BLADES_CAMPAIGN (have: {names})")


def run(argv: list[str], store=None) -> tuple[int, str]:
    """Run one command; returns (exit code, text). Used by main() and by tests."""
    argv = list(argv)
    campaign = os.environ.get("BLADES_CAMPAIGN")
    for flag in ("-c", "--campaign"):
        if flag in argv:
            i = argv.index(flag)
            campaign = argv[i + 1]
            del argv[i:i + 2]
    if "--campaigns-dir" in argv:
        i = argv.index("--campaigns-dir")
        os.environ["BLADES_CAMPAIGNS_DIR"] = os.path.abspath(argv[i + 1])
        del argv[i:i + 2]
    if not argv or argv[0] in ("help", "-h", "--help"):
        return 0, HELP
    cmd, rest = argv[0], argv[1:]
    from .server import _dice, build_server
    from .store import CampaignStore

    store = store or CampaignStore(dice=_dice())
    try:
        if ("--help" in rest or "-h" in rest) and (cmd in USAGE or cmd in EXTRA_USAGE):
            return 0, usage_text(cmd)
        if cmd == "lore":
            return run_lore(rest, store, campaign)
        if cmd == "dashboard":
            from . import dashboard

            return dashboard.main(rest, store, pick_campaign(store, campaign)), ""
        if cmd in EXTRA_USAGE:
            return run_extra(cmd, rest, store, campaign)
        if cmd == "lint":
            from .lint import lint_campaign

            name = pick_campaign(store, campaign)
            rep = lint_campaign(store.root / name, fix="--fix" in rest)
            return (1 if rep["errors"] else 0), rep["text"]
        if "--help" in rest or "-h" in rest:
            if cmd not in USAGE:
                raise CliError(f"unknown command '{cmd}'")
            return 0, usage_text(cmd)
        server = build_server(store, interface="cli")
        if cmd != "call":  # key=value words are options too (advance session_end crew_xp=2)
            params = {p for t in asyncio.run(server.list_tools()) for p in t.input_schema.get("properties", {})}
            conv = []
            for i, t in enumerate(rest):
                after_flag = i > 0 and rest[i - 1].startswith("--") and "=" not in rest[i - 1]
                m = None if after_flag else re.match(r"^([a-z][a-z_-]*)=(.*)$", t, re.S)
                if m and ALIASES.get(m.group(1).replace("-", "_"), m.group(1).replace("-", "_")) in params | {"xp"}:
                    conv.append(f"--{m.group(1)}={m.group(2)}")
                else:
                    conv.append(t)
            rest = conv
        pos, opts = parse_options(rest)
        tool, raw = build_call(cmd, pos, opts)
        tools = {t.name: t for t in asyncio.run(server.list_tools())}
        if tool not in tools:
            raise CliError(f"unknown tool '{tool}'")
        props = tools[tool].input_schema.get("properties", {})
        args = {}
        for k, v in raw.items():
            if k not in props:
                raise CliError(f"{cmd}: unknown option --{k.replace('_', '-')} (known: {', '.join(p for p in props if p != 'campaign')})")
            args[k] = coerce(v, props[k])
        if "campaign" in props:
            if tool == "create_campaign":
                args["campaign"] = campaign or args.get("seed") or "campaign"
            else:
                args["campaign"] = pick_campaign(store, campaign)
        missing = [p for p in tools[tool].input_schema.get("required", []) if p not in args]
        if missing:
            raise CliError(f"{cmd}: missing {', '.join(missing)} (help)")
        res = asyncio.run(server.call_tool(tool, args))
        text = res.content[0].text if res.content else ""
        if getattr(res, "isError", False) or getattr(res, "is_error", False):
            return 1, "ERROR: " + text
        return 0, render(text)
    except CliError as e:
        u = usage_text(cmd)
        return 2, f"ERROR: {e}" + (f"\n{u}" if u else "")
    except Exception as e:  # ToolError and friends: one line, no traceback
        msg = str(e)
        if msg.startswith("Error executing tool"):
            msg = msg.split(": ", 1)[-1]
        if "validation error" in msg or msg.startswith("Rejected (input)"):
            u = usage_text(cmd)
            return 1, f"ERROR: {msg}" + (f"\n{u}" if u else "")
        return 1, f"ERROR: {msg}"


def run_lore(rest: list[str], store, campaign: str | None) -> tuple[int, str]:
    """blades lore <cmd>: the lore store of this campaign (campaigns/<name>/lore, or $LORE_DIR)."""
    import contextlib
    import io

    from .lore import campaign as lc
    from .lore.cli import main as lore_main

    name = pick_campaign(store, campaign)
    st = lc.open_lore(store, name)
    if not rest or rest[0] in ("help", "-h", "--help"):
        from .lore import cli as lcli

        return 0, (lcli.__doc__ or "") + "\n  seed [--llm] [files...]   seed this campaign's lore from its seed files " \
                                         "(status + story) and link the state\n  link   (re-link the blades state)"
    if rest[0] == "seed":
        args = [a for a in rest[1:] if a != "--llm"]
        meta = store.load(name).get("meta", {})
        files = [Path(a) for a in args] or lc.seed_files(meta.get("seed") or "") or \
            lc.seed_files(meta.get("campaign") or name) or lc.seed_files(name)
        if not files:
            raise CliError("lore seed: no seed files (pass status/story markdown files)")
        stats = lc.seed(st, files, store.state_path(name))
        if "--llm" in rest:
            from .lore.ingest import llm_extract

            stats["llm"] = llm_extract(st, [str(f) for f in files], base=files[0].parent)
        return 0, json.dumps(stats, ensure_ascii=False)
    if rest[0] == "link" and len(rest) == 1:
        return 0, lc.link_state(st, store.state_path(name))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = lore_main(list(rest))
    return code or 0, buf.getvalue().rstrip()


def run_extra(cmd: str, rest: list[str], store, campaign: str | None) -> tuple[int, str]:
    pos, opts = parse_options(rest)
    name = pick_campaign(store, campaign)
    if cmd == "oracle":
        from .oracle import oracle, render as render_oracle

        if not pos:
            raise CliError("oracle needs a kind")
        try:
            res = oracle(pos[0], " ".join(pos[1:]) or None, int(opts.get("n", 3)), store.dice, store.load(name))
        except ValueError as e:
            raise CliError(str(e)) from None
        return 0, render_oracle(res)
    from .handoff import write_handoff

    return 0, write_handoff(store, name)


def main(argv: list[str] | None = None) -> None:
    code, text = run(sys.argv[1:] if argv is None else argv)
    print(text)
    sys.exit(code)


def shell_split(line: str) -> list[str]:
    return shlex.split(line)


if __name__ == "__main__":
    main()
