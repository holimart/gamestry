"""Compute the legal moves ("next_options") for the GM at the current point."""
from __future__ import annotations

from typing import Any

from .engine import Engine


def _o(move: str, tool: str, hint: str, **args: Any) -> dict:
    d = {"move": move, "tool": tool, "hint": hint}
    if args:
        d["args"] = args
    return d


def after_roll(eng: Engine, result: dict) -> list[dict]:
    """Options that follow directly from a roll result."""
    out: list[dict] = []
    rt = result.get("roll_type")
    if rt in ("action", "group"):
        cid = result.get("character") or result.get("leader")
        outcome = result["outcome"]
        if outcome in ("partial", "fail"):
            attr = result.get("attribute") or eng.attr_of(result["action"])
            ch = eng.char(cid)
            ab = eng.special_armor_ability(ch)
            risky = ch["stress"] >= eng.cfg.get("reminder_stress_at", 7)
            warn = f" (\u26a0 at {ch['stress']}/{eng.cfg['stress_max']} stress: may trauma)" if risky else ""
            pc = result.get("pending_consequence")
            if eng.feat.get("consequence_consent", True):
                # The player chooses: record the consequence, show the options, then resolve their pick.
                if isinstance(pc, dict):
                    out.append(_o(f"player picks for {pc['id']}: resist {pc['attribute']}" + warn, "consequence",
                                  "; ".join(pc["options"]), character=cid, op="resist", choice=pc["attribute"]))
                    if ab and not ch["armor"]["special_used"] and any(o.startswith(ab) for o in pc["options"]):
                        out.append(_o(f"player picks for {pc['id']}: {ab} armor", "consequence", "0 stress",
                                      character=cid, op="resist", choice="special"))
                    out.append(_o(f"player picks for {pc['id']}: accept", "consequence", pc["text"],
                                  character=cid, op="accept"))
                else:
                    out.append(_o("state the consequence; the PLAYER picks resist/armor/accept" + warn, "consequence",
                                  "op=add records it and lists the player's options (attribute, dice, odds).",
                                  character=cid, op="add", text="...", harm=2))
            else:
                # Resist comes FIRST: decide it before any harm is written down.
                if ab and not ch["armor"]["special_used"]:
                    out.append(_o(f"1st: harm resisted with special armor ({ab})", "harm",
                                  f"No stress if the consequence fits {ab}; harm lands one level lower (level 1 = avoided).",
                                  character=cid, level=2, description="...", resist="special"))
                out.append(_o("1st: harm + resist in one call" + warn.replace("may trauma", "may trauma"), "harm",
                              f"Rolls {attr} ({eng.attribute_rating(ch, attr)}d), stress = 6 - highest die, then harm one level lower.",
                              character=cid, level=2, description="...", resist=attr))
                out.append(_o("resist a non-harm consequence", "resist",
                              "Clock tick / position / complication reduced or avoided.", character=cid, attribute=attr))
                out.append(_o("accept the consequence (no resist)", "harm / clock / adjust",
                              "Apply harm (harm tool), tick a danger clock (clock op=tick), worsen position (score op=position) or add heat/complication."))
            out.append(_o("push / bargain after the fact", "action_roll",
                          "amend_last='push_dice'|'push_effect'|'devils_bargain' (applied with a RAW warning)."))
        if outcome in ("success", "crit"):
            out.append(_o("tick a progress clock if one applies", "clock", "op=tick, n by effect: limited 1, standard 2, great 3."))
        if result.get("desperate_xp"):
            out.append(_o("note: desperate roll XP marked", "-", "Attribute XP was marked automatically."))
    elif rt == "entanglement":
        out.append(_o("narrate the entanglement", "journal / faction / adjust",
                      "Pick one option, tie it to an NPC from hooks, apply costs (adjust coin, faction delta)."))
    elif rt == "resist":
        out.append(_o("narrate the reduced/avoided consequence", "harm / clock", "If harm still lands, use the harm tool at the reduced level."))
    return out


def pre_action_warnings(eng: Engine) -> list[dict]:
    """Heads-up BEFORE the GM makes a call that will likely backfire (helper, not a gate)."""
    st = eng.state
    out: list[dict] = []
    smax = eng.cfg["stress_max"]
    for ch in st["characters"].values():
        if ch["status"] != "active":
            continue
        ab = eng.special_armor_ability(ch)
        armor = f"; {ab} special armor is ready (resist/push for 0 stress)" if ab and not ch["armor"]["special_used"] else ""
        if ch["stress"] >= eng.cfg.get("reminder_stress_at", 7):
            out.append(_o(f"\u26a0 {ch['name']} {ch['stress']}/{smax}: a push (+2), flashback or resist (6 - highest die) "
                          f"may cause trauma{armor}", "-", ""))
        elif ch["stress"] + 2 >= smax and armor:
            out.append(_o(f"\u26a0 {ch['name']} {ch['stress']}/{smax}: one push reaches trauma{armor}", "-", ""))
        if st["phase"] == "downtime" and st.get("downtime") and not st["downtime"].get("entanglement_pending"):
            if ch["stress"] == 0:
                out.append(_o(f"\u26a0 {ch['name']} has 0 stress: indulging now will overindulge", "-", ""))
            elif ch["stress"] <= 2:
                attrs = eng.attributes(ch)
                low = min(attrs.values())
                out.append(_o(f"\u26a0 {ch['name']} has {ch['stress']} stress: an indulge roll above {ch['stress']} "
                              f"overindulges (lowest attribute {low}d)", "-", ""))
    crew = st.get("crew") or {}
    if st["phase"] == "downtime" and crew and crew.get("coin", 0) < 1 and crew.get("rep", 0) < 1:
        out.append(_o("\u26a0 crew has no coin or rep: extra downtime activities can't be paid", "-", ""))
    return out


def next_options(eng: Engine, result: dict | None = None) -> list[dict]:
    st = eng.state
    phase = st["phase"]
    out: list[dict] = pre_action_warnings(eng)
    if result:
        out += after_roll(eng, result)

    # pending choices, upgrade boxes, rep-full etc. are surfaced as reminders
    crew = st.get("crew")
    if phase == "free_play":
        out += [
            _o("action roll in free play", "action_roll", "Pick character, action, position, effect."),
            _o("plan and start a score", "score", "op=start: name, target, target_tier (tier gap auto-applied to engagement), plan_type, detail, loads {char: light|normal|heavy}, engagement_mods (+/-1d plan/detail/advantages)."),
            _o("extra downtime without a score", "downtime", "op=start (no entanglement); every activity then costs 1 coin or rep beyond the 2 free"),
            _o("fortune roll", "fortune_roll", "For NPC/faction/uncertain outcomes."),
            _o("end of session XP", "advance", "op=session_end with trigger counts (0-2 each)."),
        ]
    elif phase == "score":
        sc = st["score"]
        out.append(_o(f"action roll (current position: {sc['position']}, effect {sc['effect']})", "action_roll",
                      "Options on the roll: push (2 stress, +1d or +1 effect), devils_bargain (+1d), assists (helper takes 1 stress), setup_for."))
        out.append(_o("group action", "group_action", "Leader takes 1 stress per participant who rolls 1-3."))
        out.append(_o("flashback", "score", "op=flashback, stress 0/1/2; position= if it improves the situation."))
        loads = []
        for cid, lo in sc["loadout"].items():
            used = sum(i["load"] for i in lo["items"])
            loads.append(f"{cid} {used}/{lo['capacity']} ({lo['load']})")
        out.append(_o("declare an item from load", "score", "op=item. Load: " + "; ".join(loads)))
        armor = [f"{c['name']}: {eng.special_armor_ability(c)}" for c in st["characters"].values()
                 if eng.special_armor_ability(c) and not c["armor"]["special_used"] and c["id"] in sc["participants"]]
        if armor:
            out.append(_o("special armor available", "resist / action_roll", "; ".join(armor)))
        out.append(_o("change position/effect", "score", "op=position"))
        out.append(_o("end the score: payoff", "score",
                      "op=payoff: coin, heat_profile quiet/standard/loud/chaos (+ extras). One call also starts downtime, charges upkeep, rolls the entanglement and applies passive heat."))
        out.append(_o("abort the score", "score", "op=abort (no payoff)."))
    elif phase == "downtime":
        dt = st["downtime"]
        if dt["entanglement_pending"]:
            dice = eng.entanglement_dice()
            note = "0d: 2d keep lowest" if dice == 0 else f"{dice}d"
            out.append(_o("roll the entanglement (required first)", "downtime",
                          f"op=entanglement: {note} (rule '{eng.cfg['entanglement_dice']}'), heat {crew['heat']}. Passive heat reduction is applied after."))
            return out
        free = eng.cfg["downtime_free_actions"]
        cost = eng.cfg["downtime_extra_action_cost"]
        for cid, slot in dt["actions"].items():
            ch = st["characters"][cid]
            rem = free - slot["used"]
            price = "free" if rem > 0 else f"{cost} coin or {cost} rep (pay_with)"
            acts = ["indulge (lowest attribute, overindulge if roll > stress)",
                    "train (+1 XP to a track)",
                    "acquire_asset (crew tier dice, +1d per coin)",
                    "long_term_project (action roll ticks a clock)",
                    "reduce_heat (action roll)",
                    "other (spend the activity on fiction)"]
            if any(ch["harm"][k] for k in ("1", "2", "3")):
                acts.insert(1, "recover (healing clock)")
            out.append(_o(f"{ch['name']}: {slot['used']} used, next costs {price}", "downtime",
                          "op=activity: " + "; ".join(acts) + ". coin_spent adds +1d.", character=cid))
        out.append(_o("batch activities", "downtime", "op=activities, activities=[{character, activity, ...}, ...] in one call"))
        out.append(_o("end downtime", "downtime", "op=end -> free play"))
    out.append(_o("write the scene", "journal", "Prose to transcript.md (or pass narration= on roll tools)."))
    return out
