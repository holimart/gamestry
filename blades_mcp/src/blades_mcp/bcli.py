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
from .errors import RuleError

HELP = """blades - Blades in the Dark bookkeeping (campaign: -c NAME, $BLADES_CAMPAIGN, or the only one)
Options are --name value (dashes = underscores); lists: a,b or repeat; dicts: k=v,k2=v2; flags: --push-with-special-armor
Dice: real by default; --dice 3,5 for physical dice. Prose: --narr "..." journals it with the dice line.
START   brief [--detail] [--checklist]      state [section] [--json]      options      ref <topic> [name]
        sheet [pc]   explain <topic>   ref ability <name>   doctor   voice on|off   guard block|warn|off   narr ooc <ids>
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
             [--friends 1] [--loads ash=light,ilaria=medium]  (ask the player about detail/friends/intel BEFORE the roll)
        score bonus 1 "<why>"   (a missed engagement +1d, before the first action roll: rolls it, keeps the best)
        score flashback <pc> <stress> "<what>" [--position risky]     score item <pc> "<item>"
        score position <risky> [<effect>]     score abort
        score payoff <coin> [--heat quiet|standard|loud|chaos] [--loot "ledgers,Corve's slip"] [--retire-clocks]
HARM    harm <pc> <level> "<desc>" [--resist prowess|special]       harm clear <pc> ["<desc>"]
CLOCKS  clock create "<name>" <size> --scope scene|score|session|long [--links t3,<clock>]   clock tick|archive|restore "<clock>" [n]   clock list [--archived]   scene end ["<summary>"]
DOWN    downtime start [--with-entanglement]    downtime entanglement    downtime end
        downtime <pc> <indulge|train|recover|acquire_asset|long_term_project|reduce_heat> [--track insight] [--clock ..]
             [--bonus 1 --reason "Roslyn helps"] [--coin 1]   downtime <pc> action "<custom>"   (aliases: vice, heal, project)
        downtime batch '[{"character":"ash","activity":"indulge"},{"character":"ilaria","activity":"train","track":"insight"}]'
XP      advance session_end --xp ash=playbook:2+beliefs:1@insight --why ash="<scene>" --crew-xp 2 [--dry-run]
             (each trigger: playbook or an attribute; heritage/background = beliefs; vice/trauma = vice_trauma)
             [--waive crew_xp,npc_facts,threads,missed_xp] [--skip-narration 38.2]   (xp checks, pending and placeholders
             never waive; playbook why cites the log: "log #12: ..."; per-PC why: --characters-xp '{"ash":{"beliefs":1,"why":"..."}}')
        advance choose <pc> <trauma|ability|action|overindulge result>    advance choose <pc> --cancel [trauma]
NPCS    faction "<name>" [--delta -1] [--status 2] [--label enemy] [--notes ".."] [--fact ".."] [--pronouns she/her]
NOTES   note npc|place|asset "<Name>" "<what>"   note fact "<existing name>" "<text>"   note thread "<text>"    note thread close t3 ["resolution"]    note log "<line>"
JOURNAL journal "<prose>" [--title ".."]   journal fill <log#|N.k> "<prose>"   (a real paragraph; batch items: 12.1, 12.2)
FIX     adjust <pc|crew> <field> <+n|-n|=v> "<reason>"  (stress, coin, heat, armor.special_used =false, pending =clear, ...)
        undo   (also strikes its transcript entries)
CONFIG  configure [--preset helper_terse|helper_full|strict_clerk|silent_bookkeeper|dashboard] [--set hooks=false,reminders_max=2] [--reset]
        configure --resist-policy ash=special_if_in_scope_else_ask (player's standing choice) | --house xp_at_downtime=true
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
    # round 15
    "friends": "help_bonus", "help": "help_bonus", "contacts": "help_bonus", "detail_dice": "detail_bonus",
    "load": "loads", "dry": "dry_run", "preview": "dry_run",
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
    "clock": ("clock <tick|create|freeze|unfreeze|complete|update|archive|restore|remove> <clock> [n|size|reason] "
              "[--scope scene|score|session|long] [--links tN,<clock>] [--on-link-complete remind|archive] | "
              "clock list [--archived]",
              ['clock tick "Ledger House falls" 2',
               'clock create "Watch closes in" 6 --scope long --owner bluecoats --links t4']),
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
    # round 14: canon (the append-only narration log and what indexes it)
    "narr": ("narr <init|import|show|list|sessions|add|verify|reindex|render|ingest|claims|bootstrap|stats|ooc> ...",
             ["narr show s1.t42 --before 2 --after 2", "narr import session.jsonl --since 2026-12-09T21:28"]),
    "recall": ('recall "<query>" [--context N] [--k 5]   (verbatim snippets + ids; corrections first)',
               ['recall "Marr motive coin"', 'recall "Kestrel bouncers" --context 1']),
    "dossier": ('dossier "<npc|faction>"   (what canon says, every line cites narration ids)',
                ['dossier "Mother Kestrel"', 'dossier Corin']),
    "retcon": ('retcon "<wrong>" "<right>" [--ref s2.t12]   (appends a correction; the wrong text stays, marked)',
               ['retcon "Vanna is a vampire" "Vanna wore a vampire costume; she sailed on the Saffron Dawn"',
                'retcon "Marr is in debt" "Marr does coin: 10 a month from the Ledger House" --ref s2.t5']),
    "ledger": ('ledger [--all] | ledger add "<text>" --who X --kind offer --ref id | ledger settle L3 "<how>"',
               ["ledger", 'ledger add "3 coin to sell Marr out" --who Corin --kind offer --ref s1.t900']),
    # round 16: hidden truths (GM-only; decided before the player guesses)
    "prep": ('prep "<subject>" [--kind npc|faction|place|mystery|job|scene]   (canon + far facts + the slots: want, '
             'secret, lie, if ignored, one tie)', ['prep "Silas Venn"', 'prep "who emptied the Venn vault" --kind mystery']),
    "secret": ('secret add "<subject>" "want: ..." "secret: ..." [--kind npc] [--force] | secret [list] [<subject>] [--all] '
               '| secret reveal H3 "<how>" [--ref id] | secret drop H3 "<why>"   (GM-only; checked against canon)',
               ['secret add "Silas Venn" "want: to sell the ledger before the Watch finds it" "lie: says he never met Kellis"',
                'secret reveal H2 "Pip found the letters"']),
    "secrets": ("secrets   (OOC: the player peeks behind the GM's screen; every hidden truth, spoilers)", ["secrets"]),
    "check-draft": ('check-draft "<draft reply>" | --file F   (contradictions with canon before you send)',
                    ['check-draft "Marr owes the Ledger House..."', "check-draft --file draft.txt"]),
    "ideate": ('ideate "<situation>"   (ideas grounded in canon)', ['ideate "the crew meets Kestrel at dawn"',
                                                                    'ideate "a new job from Darmot"']),
    "audit-session": ("audit-session [N] [--model sonnet]   (errata entries for the next session)",
                      ["audit-session", "audit-session 3 --model haiku"]),
    "capture": ("capture [--days 3] [--dry-run] [--file session.jsonl]   (sweep sessions that played this table)",
                ["capture --dry-run", "capture --days 7"]),
    # voice table: scene art and music (avis jobs; placeholders that fill in on the voice table's book page)
    "scene": ('scene end ["<summary>"]   (the scene is over: scene and completed clocks are archived) | '
              'scene start "<title>" [--art "<what the picture shows>"] [--music "<mood>"] [--cast id1,id2]   (logs the '
              "scene; prints the placeholder markdown; up to 3 cast keep their approved faces)",
              ['scene start "The Drowned Chapel" --art "flooded chapel, green lamplight" --music "slow dripping dread"',
               'scene start "Dawn at the docks" --music "grey gulls, low brass"']),
    "art": ('art "<what the picture shows>" [--caption ".."] [--cast id1,id2]', ['art "Marr\'s man in the doorway, rain" --caption "The offer"',
                                                               'art "the counting house at night"']),
    "music": ('music "<mood>" [--caption ".."] [--cast id]   (instrumental, loops)', ['music "tense rooftop chase, rain"',
                                                                         'music "quiet tavern, fiddle" --caption "Kestrel\'s"']),
}
EXTRA_USAGE["character"] = (
    'character card|list|portrait|approve|retire|voice|upload|sync ...   card <name> | list [q] | portrait <name> [--n 4] '
    '[--extra ".."] | approve <aid> | retire <aid> | voice <name> --like "<speaker>" | --mix "a:0.6,b:0.4" | --spec f.json '
    '[--fx pitch_st=-2,room=small,filters=ghost (avis fx keys)] [--gen temperature=0.7] [--sigma 0.02] [--line ".."] [--approve] | '
    'upload <name> <file> [--kind reference] [--approve] | sync (record finished portrait jobs)',
    ['character card "Lady Vanna Strell"', 'character voice "Old Marr" --like "Damien Black" --fx pitch=-2,room=small'])
EXTRA_USAGE["alias"] = (
    'alias list [q] | alias set "<alias>" <faction|npc|place> <id or name> | alias drop "<alias>"   (the state alias '
    'map; logged, undo works; a dropped alias stays out of the automatic alias builder) [--reason ..]',
    ['alias drop "Baron Glass"', 'alias set "Marr" faction rival_smugglers'])
MEDIA_CMDS = ("scene", "art", "music")
CANON_CMDS = ("narr", "recall", "dossier", "retcon", "ledger", "check-draft", "ideate", "audit-session", "capture",
              "prep", "secret", "secrets")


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
            elif key in opts and key == "why":
                opts[key] = f"{opts[key]}\x1f{val}"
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
            if "@" in n:  # round 15: beliefs:1@insight = the trigger's XP onto the insight track
                n, tr = n.split("@", 1)
                t = f"{t.strip()}@{tr.strip()}"
            elif "@" in t:
                t, tr = t.split("@", 1)
                t = f"{t.strip()}@{tr.strip()}"
            try:
                d[t.strip()] = d.get(t.strip(), 0) + int(n)
            except ValueError:
                raise CliError(f"--xp amount must be a number, got '{n}' (form: pc=track:N, pc=trigger:N@track)") from None
    return out


LOAD_SYN = {"medium": "normal", "med": "normal", "mid": "normal", "average": "normal", "standard": "normal",
            "lite": "light", "low": "light", "high": "heavy", "full": "heavy", "max": "heavy"}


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
        whys = args.pop("why", None)
        per_why: dict[str, str] = {}
        if whys is not None and args.get("op") == "session_end":
            for w in str(whys).split("\x1f"):
                m = re.match(r"^\s*([A-Za-z][\w-]*)\s*[=:]\s*(.+)$", w, re.S)
                if not m:
                    raise CliError("--why at session_end is per PC: --why ash=\"<what happened>\" (repeat per PC)")
                per_why[m.group(1)] = m.group(2).strip()
        elif whys is not None:
            args["why"] = str(whys).replace("\x1f", " ")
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
        if per_why:
            for pc, w in per_why.items():
                xp.setdefault(pc, {})["why"] = w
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
                  "payoff": ["op", "coin"], "abort": ["op"], "bonus": ["op", "n", "*reason"]}
        if op not in per_op:
            raise CliError(f"score <{'|'.join(per_op)}> ...")
        _assign(per_op[op], pos, args)
        if isinstance(args.get("description"), list):
            args["description"] = " ".join(args["description"])
        if isinstance(args.get("reason"), list):
            args["reason"] = " ".join(args["reason"])
        if isinstance(args.get("loads"), str) and "=" in args["loads"]:  # --loads ash=medium,ilaria=heavy
            args["loads"] = ",".join(f"{k}={LOAD_SYN.get(v.strip().lower(), v.strip())}" for k, v in
                                     (x.split("=", 1) for x in args["loads"].split(",") if "=" in x))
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
            # round 15: downtime ash action "dose the runner" -> activity other with a description
            if len(pos) > 2 and pos[1].lower() in ("action", "custom", "other", "scene", "free"):
                args.setdefault("description", " ".join(pos[2:]))
                pos = pos[:2]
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
    if cmd == "scene":  # scene end ["<summary>"] (scene start is a media command)
        args["op"] = "scene_end"
        if len(pos) > 1:
            args["clock"] = " ".join(pos[1:])
        return "clock", args
    if cmd == "clock":
        op = pos[0] if pos else ""
        if op == "list":
            _assign(["op"], pos, args)
            return "clock", args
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
        out: dict[str, Any] = {"op": "set" if ("preset" in opts or "set" in opts or "resist_policy" in opts
                                               or "house" in opts) else "get"}
        if "house" in opts:
            out["house_rules"] = opts["house"]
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
        if cmd in LOCAL_CMDS:
            return run_local(cmd, rest, store, campaign)
        if cmd == "storage":  # D10 developer command (not in the GM's cheat-sheet)
            return run_storage(rest, store, campaign)
        if cmd == "lore":
            return run_lore(rest, store, campaign)
        if cmd == "dashboard":
            from . import dashboard

            return dashboard.main(rest, store, pick_campaign(store, campaign)), ""
        if cmd in CANON_CMDS:
            from .canon.cli import run as canon_run

            name = pick_campaign(store, campaign)
            return canon_run(store.dir(name), [cmd] + rest, table_dir=store.root.parent)
        if cmd == "history":  # carry the story into a new voice-table chat (apphistory.py)
            from .apphistory import run as history_run

            return history_run(rest, store, pick_campaign(store, campaign))
        if cmd == "character":
            return run_character(rest, store, pick_campaign(store, campaign))
        if cmd == "alias":
            return run_alias(rest, store, pick_campaign(store, campaign))
        if cmd in EXTRA_USAGE and not (cmd == "scene" and rest[:1] == ["end"]):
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
        want_json = "--json" in rest
        rest = [t for t in rest if t != "--json"]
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
        if want_json:  # round 15: machine-readable (state --json): the bare result, no text rendering
            try:
                obj = json.loads(text)
            except (json.JSONDecodeError, TypeError):
                return 0, text
            if tool == "get_state" and isinstance(obj, dict) and "state" in obj:
                obj = obj["state"]
            return 0, json.dumps(obj, ensure_ascii=False, indent=1)
        out = render(text)
        if "campaign" in args:
            try:  # round 14: inside Claude Code but this table's hooks are silent -> say so (once per 30 min)
                from .canon.hooks import guard_note

                g = guard_note(store, args["campaign"])
                if g:
                    out += "\n" + g
            except Exception:  # noqa: BLE001
                pass
        return 0, out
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
    if rest[0] in ("merge", "hide", "unhide", "retype", "rename"):
        rest = _lore_ensure(rest, store, name)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = lore_main(list(rest))
    return code or 0, buf.getvalue().rstrip()


def _lore_ensure(rest: list[str], store, name: str) -> list[str]:
    """Curation commands name characters the way the table does (a PC, a state NPC, a lore alias): resolve those to
    entity ids, creating the lore entity of a state NPC on first use (`lore hide "Saint Ilvra"`)."""
    from . import characters as C

    args, i, pos_idx = list(rest), 1, []
    while i < len(args):
        if args[i] in ("--source", "--reason", "--dir"):
            i += 2
            continue
        pos_idx.append(i)
        i += 1
    n = 2 if args[0] == "merge" else 1
    try:
        cast = C.Cast(store, name)
        for j in pos_idx[:n]:
            eid = cast.resolve(args[j])
            if eid:
                args[j] = cast.ensure(eid)
    except Exception:  # noqa: BLE001 - leave the names to the lore store's own resolution and its error message
        pass
    return args


def run_extra(cmd: str, rest: list[str], store, campaign: str | None) -> tuple[int, str]:
    pos, opts = parse_options(rest)
    name = pick_campaign(store, campaign)
    if cmd in MEDIA_CMDS:
        return run_media(cmd, pos, opts, store, name)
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


def run_media(cmd: str, pos: list[str], opts: dict, store, name: str) -> tuple[int, str]:
    from . import media

    if cmd == "scene":
        if not pos or pos[0] != "start" or len(pos) < 2:
            raise CliError('scene start "<title>" [--art ..] [--music ..]  | scene end ["<summary>"]')
        r = media.open_scene(store, name, " ".join(pos[1:]), opts.get("art"), opts.get("music"), cast=opts.get("cast"))
        if r.get("error"):
            return 1, "ERROR: " + r["error"]
        lines = [f"scene: {r['scene']}"] + ([r["markdown"]] if r.get("markdown") else [])
        lines += [f"warning: {e}" for e in r.get("errors") or []]
        return 0, "\n".join(lines)
    if not pos:
        raise CliError(f"{cmd} needs a prompt")
    text = " ".join(pos)
    comp = media.compose_music(store, name, "music", text, cast=opts.get("cast")) if cmd != "art" else None
    r = media.request(store, name, "image" if cmd == "art" else "music", text,
                      opts.get("caption") or (comp or {}).get("caption") or "",
                      group=None if cmd == "art" else "scene-music", cast=opts.get("cast"), composed=comp)
    if r.get("error"):
        return 1, "ERROR: " + r["error"]
    return 0, r["markdown"] + "".join(f"\nwarning: {r[k]}" for k in ("note", "cast_note") if r.get(k))


def run_alias(rest: list[str], store, name: str) -> tuple[int, str]:
    """blades alias list|set|drop: fix the state alias map (a state change: snapshot + log, so `undo` reverts it)."""
    pos, opts = parse_options(rest)
    op = pos[0] if pos else "list"
    if op == "list":
        st = store.load(name)
        q = " ".join(pos[1:]).lower()
        rows = [f"{a:<28} {r.get('kind')} {r.get('id')}" for a, r in sorted((st.get("aliases") or {}).items())
                if not q or q in a.lower() or q in str(r.get("id"))]
        blocked = st.get("alias_blocked") or []
        return 0, "\n".join(rows or ["no aliases"]) + (f"\ndropped: {', '.join(blocked)}" if blocked and not q else "")
    reason = str(opts.get("reason") or "")
    if op == "set":
        if len(pos) < 4:
            raise CliError('alias set "<alias>" <faction|npc|place> <id or name>')
        fn = lambda e: e.set_alias("set", pos[1], pos[2], " ".join(pos[3:]), reason)  # noqa: E731
    elif op == "drop":
        if len(pos) < 2:
            raise CliError('alias drop "<alias>"')
        fn = lambda e: e.set_alias("drop", " ".join(pos[1:]), reason=reason)  # noqa: E731
    else:
        raise CliError(f"unknown alias command '{op}'")
    try:
        r, _, eng = store.transact(name, f"alias:{op}", fn)
    except RuleError as e:
        return 1, f"ERROR: {e}"
    return 0, "\n".join(eng.auto) or json.dumps(r, ensure_ascii=False)


def run_character(rest: list[str], store, name: str) -> tuple[int, str]:
    """blades character <sub> ...: one face and one voice per character (characters.py)."""
    from . import characters as C
    from . import media

    if not rest or rest[0] in ("help", "-h", "--help"):
        return 0, usage_text("character")
    sub, (pos, opts) = rest[0], parse_options(rest[1:])
    flag = lambda k: opts.get(k) in (True, "true", "1", "yes")  # noqa: E731
    try:
        if sub == "list":
            rows = C.Cast(store, name).roster(" ".join(pos))
            return 0, "\n".join(f"{r['id']:<28} {r['type']:<7} {r['name']}"
                                 + (f"  portrait:{r['portrait_status']}" if r["portrait_status"] else "")
                                 + ("  voice" if r["voice"] else "") for r in rows) or "no characters"
        if sub == "sync":
            n = media.Watcher(media.media_dir(store, name)).catch_up()
            return 0, f"recorded {n} finished job(s)"
        if not pos:
            raise CliError(f"character {sub} needs a name or an asset id")
        arg = " ".join(pos) if sub in ("card", "portrait", "voice") else pos[0]
        if sub == "card":
            cast = C.Cast(store, name)
            return 0, C.render_card(cast.card(cast.need(arg)))
        if sub == "portrait":
            r = C.request_portrait(store, name, arg, int(opts.get("n") or 0) or None, opts.get("extra") or "")
            if r.get("error"):
                return 1, "ERROR: " + r["error"]
            return 0, "\n".join([r["markdown"], f"portrait candidates for {r['entity']} (job {r['ref']}, n={r['n']}); "
                                 "they arrive as drafts: `character card` lists them, `character approve <aid>` picks one",
                                 f"prompt: {r['prompt']}"] + ([f"warning: {r['note']}"] if r.get("note") else []))
        if sub in ("approve", "retire"):
            r = C.approve_asset(store, name, arg) if sub == "approve" else C.retire_asset(store, name, arg)
            head = f"{sub}d {arg}" + (f" (replaces {r['supersedes']})" if r.get("supersedes") else "")
            return 0, "\n".join([head] + [f"warning: {n}" for n in r.get("notes") or []])
        if sub == "voice":
            r = C.set_voice(store, name, arg, like=opts.get("like"), mix=opts.get("mix"), spec=opts.get("spec"),
                            fx=opts.get("fx"), gen=opts.get("gen"),
                            sigma=float(opts["sigma"]) if opts.get("sigma") not in (None, True) else None,
                            line=opts.get("line"), approve=flag("approve"))
            a = r["asset"]
            return 0, "\n".join([f"voice {a['aid']} ({a['status']}) for {r['entity']}",
                                 f"spec: {json.dumps(a['params']['spec'], ensure_ascii=False)}"]
                                + [f"warning: {n}" for n in r.get("notes") or []])
        if sub == "upload":
            if len(pos) < 2:
                raise CliError("character upload <name> <file> [--kind reference]")
            r = C.upload(store, name, " ".join(pos[:-1]), pos[-1], opts.get("kind") or "reference", flag("approve"))
            return 0, f"stored {r['aid']} ({r['status']}): {r['file']}"
    except C.CharacterError as e:
        return 1, f"ERROR: {e}"
    raise CliError(f"unknown character command '{sub}'")


def main(argv: list[str] | None = None) -> None:
    code, text = run(sys.argv[1:] if argv is None else argv)
    print(text)
    sys.exit(code)


def shell_split(line: str) -> list[str]:
    return shlex.split(line)


if __name__ == "__main__":
    main()


# ------------------------------------------------------------------ round 15: local helper commands
LOCAL_USAGE: dict[str, tuple[str, list[str]]] = {
    "doctor": ("doctor   (is this session at the table? hooks, campaign, table settings, dashboard)", ["doctor", "doctor"]),
    "explain": ("explain <topic>   (a rule in plain words: engagement, push, resist, armor, heat, xp, stash, ...)",
                ["explain engagement", "explain heat"]),
    "sheet": ("sheet [pc]   (character sheet: stress, harm, armor, actions, XP, abilities)", ["sheet ash", "sheet"]),
    "voice": ("voice on|off|status   (may the GM give the PCs words and small actions?)", ["voice off", "voice on"]),
    "guard": ("guard block|warn|off|status   (stop a roll the player didn't pick)", ["guard block", "guard warn"]),
}
LOCAL_CMDS = tuple(LOCAL_USAGE)
EXTRA_USAGE.update(LOCAL_USAGE)


def _feat_of(state: dict) -> dict:
    from . import data as gamedata
    from . import features as feats

    return feats.resolve(gamedata.load("rules").get("features"), (state.get("config") or {}).get("features"))


def run_local(cmd: str, rest: list[str], store, campaign: str | None) -> tuple[int, str]:
    from . import data as gamedata

    if cmd == "explain":
        from .explain import explain

        st = None
        try:
            st = store.load(pick_campaign(store, campaign))
        except Exception:  # noqa: BLE001
            pass
        return 0, explain(" ".join(rest).strip() or None, gamedata.rules_config(), st)
    name = pick_campaign(store, campaign)
    if cmd in ("voice", "guard"):
        flag = "gm_voices_pcs" if cmd == "voice" else "player_roll_guard"
        arg = (rest[0].lower() if rest else "status")
        if arg in ("status", "get", "?"):
            f = _feat_of(store.load(name))
            v = f.get(flag)
            text = (f"voice: {'on - the GM may voice PCs and narrate small PC actions' if v else 'off - the GM never voices or moves a PC'}"
                    if cmd == "voice" else f"guard: {v} (block = a roll the player didn't pick is stopped; warn = noted; off)")
            return 0, text
        if cmd == "voice":
            if arg not in ("on", "off", "true", "false", "yes", "no"):
                raise CliError("voice on|off|status")
            val: Any = arg in ("on", "true", "yes")
        else:
            if arg not in ("block", "warn", "off"):
                raise CliError("guard block|warn|off|status")
            val = arg
        code, out = run(["-c", name, "configure", "--set", f"{flag}={str(val).lower() if isinstance(val, bool) else val}"],
                        store)
        if code:
            return code, out
        return 0, (f"voice {'on: the GM may give the PCs short lines and small actions' if val is True else 'off: the GM never voices or moves a PC'}"
                   if cmd == "voice" else f"guard {val}") + " (saved for this campaign)"
    if cmd == "sheet":
        return 0, sheet(store.load(name), rest[0] if rest else None)
    return doctor(store, name)


def sheet(state: dict, who: str | None) -> str:
    chars = state.get("characters") or {}
    pcs = [c for c in chars.values() if not who or who.lower() in (c["id"], c["name"].lower(), str(c.get("alias") or "").lower())]
    if not pcs:
        raise CliError(f"no character '{who}' (have: {', '.join(c['name'] for c in chars.values())})")
    attrs = {"insight": ("hunt", "study", "survey", "tinker"), "prowess": ("finesse", "prowl", "skirmish", "wreck"),
             "resolve": ("attune", "command", "consort", "sway")}
    out = []
    for c in pcs:
        a = c.get("actions") or {}
        harm = c.get("harm") or {}
        hl = "; ".join(f"L{k} {', '.join(v)}" for k, v in harm.items() if v) or "none"
        armor = c.get("armor") or {}
        abil = ", ".join(x["name"] if isinstance(x, dict) else str(x) for x in c.get("abilities") or [])
        xp = c.get("xp") or {}
        out.append(f"{c['name']} ({c.get('playbook')}){' aka ' + c['alias'] if c.get('alias') else ''} - stress "
                   f"{c.get('stress', 0)}/9, trauma {c.get('trauma', 0)} {c.get('traumas') or ''}".rstrip())
        out.append(f"  harm: {hl} | healing {c.get('healing', 0)}/4 | armor {'used' if armor.get('armor_used') else 'ready'}, "
                   f"special {'spent' if armor.get('special_used') else 'ready'}")
        for at, acts in attrs.items():
            rating = sum(1 for x in acts if a.get(x))
            out.append(f"  {at.title()} {rating} (xp {xp.get(at, 0)}/6): " + "  ".join(
                f"{x} {'●' * a.get(x, 0)}{'○' * (4 - a.get(x, 0))}" for x in acts))
        out.append(f"  playbook xp {xp.get('playbook', 0)}/8 | abilities: {abil or '-'}")
        vice = c.get("vice") or {}
        vtxt = f"{vice.get('type')} ({vice.get('purveyor')})" if isinstance(vice, dict) else str(vice)
        out.append(f"  vice: {vtxt} | stash {c.get('stash', 0)} | pending: {len(c.get('pending') or [])}")
    crew = state.get("crew") or {}
    if crew and not who:
        out.append(f"Crew {crew.get('name')}: tier {crew.get('tier')} {crew.get('hold')} | coin {crew.get('coin')} | "
                   f"rep {crew.get('rep')}/12 | heat {crew.get('heat')} | wanted {crew.get('wanted')} | xp {crew.get('xp')}/8")
    return "\n".join(out)


def doctor(store, name: str) -> tuple[int, str]:
    """Is this session at the table? Lines start with OK / !! (needs a fix) / -- (info)."""
    import socket

    table = store.root.parent
    cwd = Path.cwd().resolve()
    lines = []
    bad = 0

    def ok(cond: bool, good: str, fix: str) -> None:
        nonlocal bad
        lines.append(f"OK {good}" if cond else f"!! {fix}")
        bad += 0 if cond else 1

    at_table = cwd == table.resolve() or table.resolve() in cwd.parents
    ok(at_table, f"running in the table dir ({table})",
       f"this shell is in {cwd}, not the table ({table}). Exit Claude and run: cd {table} && claude "
       f"(or keep this conversation: cd {table} && just resume <session-id>)")
    settings = table / ".claude" / "settings.json"
    hooks: dict = {}
    try:
        hooks = json.loads(settings.read_text(encoding="utf-8")).get("hooks", {})  # raw-io: table settings
    except (OSError, json.JSONDecodeError):
        pass
    ok(bool(hooks), f"table hooks configured ({', '.join(sorted(hooks))})", f"no hooks in {settings}")
    pre = json.dumps(hooks.get("PreToolUse", []))
    ok("pre_bash" in pre, "roll guard hook installed (PreToolUse)",
       f"roll guard hook missing: add PreToolUse Bash -> blades_hook.sh pre_bash in {settings}")
    if os.environ.get("CLAUDECODE"):
        play = os.environ.get("BLADES_PLAY", "") not in ("", "0", "false", "no")
        lines.append("OK play session (started with just play / just resume): the story is being saved" if play else
                     "-- dev session (plain claude): nothing is saved to the story. To play: exit, then just play")
        hs = store.space(name).hook_state()
        import time

        age = time.time() - float(hs.get("last_prompt_ts", 0) or 0)
        if play:
            ok(age < 30 * 60, "hooks fired in the last 30 min (narration is being captured)",
               "the table's hooks have not fired recently: this Claude session was probably started outside the table")
    else:
        lines.append("-- not inside Claude Code (hook check skipped)")
    try:
        jf = (table / "justfile").read_text(encoding="utf-8")  # raw-io: table justfile
        ok("lore.just" in jf, "lore recipes imported", f"`just lore` missing: import lore.just in {table / 'justfile'}")
    except OSError:
        lines.append(f"!! no justfile in {table}")
        bad += 1
    st = store.load(name)
    f = _feat_of(st)
    lines.append(f"-- campaign {name}: session {(st.get('session') or {}).get('n', 1)}, phase {st.get('phase')}")
    lines.append(f"-- table settings: voice {'on' if f.get('gm_voices_pcs') else 'off'} (just voice on|off), "
                 f"guard {f.get('player_roll_guard')} (just guard block|warn|off)")
    ok(store.space(name).exists("narration/narration.jsonl"), "narration log present (recall / dossier / check-draft work)",
       "no narration log: just narr init")
    try:
        with socket.create_connection(("127.0.0.1", 8777), timeout=0.3):
            lines.append("OK dashboard running: http://127.0.0.1:8777")
    except OSError:
        lines.append("-- dashboard not running (optional): just dashboard")
    lines.append("All good." if not bad else f"{bad} thing(s) to fix (see !! lines).")
    return (1 if bad else 0), "\n".join(lines)


# ------------------------------------------------------------------ D10: storage backend (developer command)
STORAGE_HELP = """blades storage status | import [--to sqlite] | export [--to files] [--out DIR] [--db PATH]
                | import-media | materialize | snapshot [--out DIR]
  status                     backend in use (BLADES_STORAGE), campaigns in files and in gamestry.db, play sessions,
                             media files stored in the DB
  import --to sqlite         copy campaigns (all, or -c NAME) from files into the DB ($BLADES_DB or
                             <campaigns dir>/gamestry.db); exact text, FTS rows, empty dirs, media bytes; chain verified
  export --to files          copy campaigns from the DB back to files (into the campaigns dir, or --out DIR), media too
  import-media               ingest the media dir (portraits, voice specs + samples, scene art, cast plan) into the
                             DB as content-addressed blobs; idempotent, every blob re-read and its sha256 checked
  materialize                write every media file stored in the DB that is missing from the media dir (the cache)
  snapshot [--out DIR]       write the story (state, log, narration, lore, canon, transcript) from the DB as the
                             tracked text files, so `git diff` shows progress; never commits; chain verified
Scratch files (locks, LLM caches) stay files. Then switch: BLADES_STORAGE=sqlite (or files)."""


def _opt(rest: list[str], flag: str) -> str | None:
    if flag in rest:
        i = rest.index(flag)
        return rest[i + 1] if i + 1 < len(rest) else None
    for t in rest:
        if t.startswith(flag + "="):
            return t.split("=", 1)[1]
    return None


def run_storage(rest: list[str], store, campaign: str | None) -> tuple[int, str]:
    from . import storage as S

    sub = rest[0] if rest else "status"
    if sub in ("help", "-h", "--help"):
        return 0, STORAGE_HELP
    db = _opt(rest, "--db")
    if sub == "status":
        fs = S.FileStorage(store.root)
        sq = S.SqliteStorage(store.root, db or S.db_path(store.root))
        lines = [f"backend: {S.storage_kind(None, store.root)} (BLADES_STORAGE or {store.root}/.storage)", f"campaigns dir: {store.root}",
                 f"files: {', '.join(fs.campaigns()) or '-'}",
                 f"sqlite {sq.db}: {', '.join(sq.campaigns()) or '-'}"]
        for n in sq.campaigns():
            ss = sq.campaign(n).sessions()
            if ss:
                lines.append(f"  {n}: {len(ss)} play session(s): " + ", ".join(
                    f"{x['kind']}:{x['external_id'][:12]} ({x['entries']} entries)" for x in ss[-5:]))
            ml = sq.campaign(n).media_list()
            if ml:
                lines.append(f"  {n}: {len(ml)} media files in the DB ({sum(m['size'] or 0 for m in ml) // 1024} KiB)")
        return 0, "\n".join(lines)
    if sub in ("import-media", "materialize", "snapshot"):
        st = S.get_storage(store.root, db=db)
        names = [campaign] if campaign else st.campaigns()
        if not names:
            return 0, "no campaigns"
        lines, bad = [], 0
        for n in names:
            sp = st.campaign(n)
            if sub == "import-media":
                if sp.kind != "sqlite":
                    lines.append(f"-- {n}: files backend, the media dir is the store (nothing to import)")
                    continue
                r = sp.media_import()
                bad += 1 if r["bad"] else 0
                lines.append(f"{'!!' if r['bad'] else 'OK'} {n}: {r['files']} media files, {r['stored']} stored "
                             f"({r['bytes'] // 1024} KiB), {r['unchanged']} unchanged"
                             + (f"; hash mismatch: {', '.join(r['bad'][:10])}" if r["bad"] else "; hashes verified"))
            elif sub == "materialize":
                lines.append(f"OK {n}: {sp.media_materialize()} media files written to {sp.media_dir}")
            else:
                r = S.snapshot_campaign(sp, (Path(_opt(rest, "--out")) / n) if _opt(rest, "--out") else None)
                if r.get("skipped"):
                    lines.append(f"-- {n}: {r['skipped']}")
                    continue
                ok = r["chain"] in ("ok", "n/a")
                bad += 0 if ok else 1
                lines.append(f"{'OK' if ok else '!!'} {n} -> {r['out']}: {r['files']} story files, "
                             f"{len(r['written'])} changed, {len(r['removed'])} removed, narration chain "
                             f"{r['chain'] if isinstance(r['chain'], str) else '; '.join(r['chain'][:5])}")
        return (1 if bad else 0), "\n".join(lines)
    if sub not in ("import", "export"):
        raise CliError(f"unknown storage command '{sub}'\n{STORAGE_HELP}")
    to = _opt(rest, "--to") or ("sqlite" if sub == "import" else "files")
    if to not in S.KINDS:
        raise CliError(f"--to must be one of {', '.join(S.KINDS)}")
    res = S.export_campaigns(store.root, to, [campaign] if campaign else None, out=_opt(rest, "--out"), db=db)
    bad = 0
    lines = []
    for r in res:
        ok = not r["diff"] and r.get("chain", "ok") == "ok" and not r["media"]["bad"]
        bad += 0 if ok else 1
        lines.append(f"{'OK' if ok else '!!'} {r['campaign']} -> {r['target']}: {r['files']} files, "
                     f"fts {r['fts_rows'] or '-'}, narration chain {r.get('chain', 'n/a')}"
                     + (f", pruned {len(r['pruned'])}" if r["pruned"] else "")
                     + (f", media {r['media']['files']} ({r['media']['written']} written)" if r["media"]["files"] else "")
                     + (f", media hash mismatch: {', '.join(r['media']['bad'][:5])}" if r["media"]["bad"] else "")
                     + ("" if not r["diff"] else "\n   " + "\n   ".join(r["diff"][:10])))
    if not res:
        lines.append("no campaigns to copy")
    elif not bad:
        lines.append(f"round-trip check: identical text in both backends. Use it with BLADES_STORAGE={to}.")
    return (1 if bad else 0), "\n".join(lines)
