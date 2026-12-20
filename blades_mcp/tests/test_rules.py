import pytest

from blades_mcp.errors import RuleError
from conftest import fixed


@pytest.fixture(autouse=True)
def _strict(eng):
    """These tests pin rules-as-written; strict mode turns RAW violations back into errors."""
    eng.cfg["strict"] = True


# ---------------------------------------------------------------- action rolls
def test_action_roll_basic_partial(eng):
    r = fixed(eng, 2, 5, 1).action_roll("ash", "prowl", "risky")
    assert r["pool"] == 3 and r["outcome"] == "partial" and r["result"] == 5
    assert eng.state["last_roll"]["outcome"] == "partial"
    assert [e["type"] for e in eng.events] == ["action_roll"]


def test_action_roll_zero_rating_keeps_lowest(eng):
    r = fixed(eng, 6, 3).action_roll("ash", "skirmish", "risky")
    assert r["zero_d"] and r["result"] == 3 and r["outcome"] == "fail"


def test_crit_raises_effect(eng):
    r = fixed(eng, 6, 6, 2).action_roll("ash", "prowl", "risky", "standard")
    assert r["outcome"] == "crit" and r["effect"] == "great"


def test_push_costs_two_stress_and_adds_die(eng):
    r = fixed(eng, 1, 1, 1, 4).action_roll("ash", "prowl", push="dice")
    assert r["pool"] == 4
    assert eng.char("ash")["stress"] == 6


def test_push_effect_and_both(eng):
    r = fixed(eng, 6, 1, 1).action_roll("ash", "prowl", effect="standard", push="effect")
    assert r["effect"] == "great" and eng.char("ash")["stress"] == 6
    r = fixed(eng, 1, 1, 1, 1).action_roll("ilaria", "tinker", push="both")
    assert r["pool"] == 3 and eng.char("ilaria")["stress"] == 8


def test_push_and_bargain_dice_not_both_by_default(eng):
    with pytest.raises(RuleError, match="push OR a devil's bargain"):
        eng.action_roll("ash", "prowl", push="dice", devils_bargain="the hound sniffs you")
    assert eng.char("ash")["stress"] == 4  # nothing charged
    eng.cfg["allow_push_and_bargain_dice"] = True
    r = fixed(eng, 1, 1, 1, 1, 1).action_roll("ash", "prowl", push="dice", devils_bargain="x")
    assert r["pool"] == 5


def test_devils_bargain_adds_die(eng):
    r = fixed(eng, 3, 3, 3, 3).action_roll("ash", "prowl", devils_bargain="Wardens remember your face")
    assert r["pool"] == 4 and r["devils_bargain"]


def test_assist_pc_takes_stress_npc_free(eng):
    r = fixed(eng, 1, 2, 3).action_roll("ash", "consort", assists=["ilaria", "Roslyn"])
    assert r["pool"] == 3
    assert eng.char("ilaria")["stress"] == 5
    with pytest.raises(RuleError, match="own roll"):
        eng.action_roll("ash", "consort", assists=["ash"])


def test_desperate_marks_attribute_xp_and_advances(eng):
    ash = eng.char("ash")
    assert ash["xp"]["resolve"] == 5
    r = fixed(eng, 4).action_roll("ash", "consort", "desperate")
    assert r["desperate_xp"]["advances"] == 1
    assert ash["xp"]["resolve"] == 0
    assert ash["pending"] == [{"type": "advance", "track": "resolve"}]
    with pytest.raises(RuleError, match="resolve action"):
        eng.choose_advance("ash", "prowl")
    out = eng.choose_advance("ash", "sway")
    assert ash["actions"]["sway"] == 1 and out["still_pending"] == []


def test_invalid_position_and_action(eng):
    with pytest.raises(RuleError, match="Position"):
        eng.action_roll("ash", "prowl", "safe")
    with pytest.raises(RuleError, match="Unknown action"):
        eng.action_roll("ash", "swim")


def test_group_action_leader_stress(eng):
    r = eng.group_action("ilaria", "wreck", ["ash"], manual={"ilaria": [5, 2], "ash": [3, 1]})
    # ash has 0 wreck: 2d keep lowest -> 1 = fail
    assert r["outcome"] == "partial" and r["best"] == "ilaria" and r["failed_participants"] == 1
    assert eng.char("ilaria")["stress"] == 5


def test_setup_gives_next_roll_effect(eng):
    fixed(eng, 5)
    eng.start_score("test", target_tier=1, manual=[5])
    fixed(eng, 4, 4)
    r = eng.action_roll("ilaria", "study", setup_for="ash")
    assert r["setup_granted"]["for"] == "ash"
    r2 = fixed(eng, 6, 1, 1).action_roll("ash", "prowl", effect="standard")
    assert r2["setup_used"] == "effect" and r2["effect"] == "great"


# ---------------------------------------------------------------- resistance
def test_resist_cost_is_six_minus_highest(eng):
    r = fixed(eng, 3, 4).resist("ash", "prowess", "grabbed")
    assert r["stress_cost"] == 2 and eng.char("ash")["stress"] == 6


def test_resist_crit_clears_one(eng):
    r = fixed(eng, 6, 6).resist("ash", "prowess")
    assert r["stress_cost"] == -1 and eng.char("ash")["stress"] == 3


def test_resist_zero_attribute(eng):
    eng.char("ash")["actions"].update(consort=0)
    r = fixed(eng, 5, 2).resist("ash", "resolve")
    assert r["zero_d"] and r["stress_cost"] == 4


def test_special_armor_once_per_score(eng):
    ila = eng.char("ilaria")
    r = eng.resist("ilaria", None, "poison fumes", armor="special")
    assert r["ability"] == "Fortitude" and r["stress_cost"] == 0 and ila["armor"]["special_used"]
    with pytest.raises(RuleError, match="spent"):
        eng.resist("ilaria", None, armor="special")
    # Ash's Shadow is spent in the seed; a new score recharges it
    with pytest.raises(RuleError, match="recharges"):
        eng.resist("ash", None, armor="special")
    eng.start_score("job", target_tier=1, manual=[4])
    assert eng.resist("ash", None, armor="special")["ability"] == "Shadow"


def test_push_with_special_armor(eng):
    eng.start_score("job", target_tier=1, manual=[4])
    r = fixed(eng, 1, 1, 1, 6).action_roll("ash", "prowl", push="dice", push_with_special_armor=True)
    assert r["special_armor_spent"] and eng.char("ash")["stress"] == 4


def test_normal_armor_needs_load(eng):
    eng.start_score("job", target_tier=1, manual=[4])
    with pytest.raises(RuleError, match="not declared"):
        eng.resist("ilaria", None, armor="normal")
    eng.declare_item("ilaria", "Armor")
    assert eng.resist("ilaria", None, armor="normal")["stress_cost"] == 0


# ---------------------------------------------------------------- stress/trauma/harm
def test_trauma_at_nine(eng):
    ash = eng.char("ash")
    ash["stress"] = 7
    info = eng.add_stress(ash, 2, "test")
    assert info["trauma"] and ash["stress"] == 0 and ash["trauma"] == 1
    assert ash["pending"][0]["type"] == "trauma"
    eng.choose_advance("ash", "Reckless")
    assert ash["traumas"] == ["Reckless"]


def test_stress_eight_no_trauma(eng):
    ash = eng.char("ash")
    eng.add_stress(ash, 4, "test")
    assert ash["stress"] == 8 and ash["trauma"] == 0


def test_fourth_trauma_retires(eng):
    ash = eng.char("ash")
    ash["trauma"] = 3
    ash["stress"] = 8
    eng.add_stress(ash, 3, "test")
    assert ash["status"] == "must_retire"
    with pytest.raises(RuleError, match="cannot act"):
        eng.action_roll("ash", "prowl")


def test_harm_bumps_when_full(eng):
    eng.take_harm("ash", 2, "bruised ribs")
    eng.take_harm("ash", 2, "cut arm")
    r = eng.take_harm("ash", 2, "concussion")
    assert r["level"] == 3 and r["bumped"]
    r = eng.take_harm("ash", 3, "broken leg")
    assert r["level"] == 4 and "fatal" in r


# ---------------------------------------------------------------- score
def test_flashback_only_in_score_and_costs(eng):
    with pytest.raises(RuleError, match="score mechanic"):
        eng.flashback("ash", "bribed the guard", 1)
    eng.start_score("job", target_tier=1, manual=[6])
    with pytest.raises(RuleError, match="usually 0 \\(ordinary\\)"):
        eng.flashback("ash", "x", 3)
    eng.flashback("ash", "Roslyn lent the seal ring", 1)
    assert eng.char("ash")["stress"] == 5


def test_engagement_positions(eng):
    r = eng.start_score("a", target_tier=1, engagement_mods=2, manual=[2, 2, 5])
    assert r["position"] == "risky" and r["pool"] == 3
    eng.abort_score()
    assert eng.start_score("b", engagement_mods=-1, manual=[6, 3])["position"] == "desperate"
    eng.abort_score()
    assert eng.start_score("c", manual=[6])["position"] == "controlled"
    eng.abort_score()
    r = eng.start_score("d", engagement_mods=1, manual=[6, 6])
    assert r["outcome"] == "crit" and "past the first obstacle" in r["note"]


def test_load_capacity(eng):
    eng.start_score("job", loads={"ash": "light"}, manual=[4])
    eng.declare_item("ash", "Fine lockpicks")  # 0 load
    eng.declare_item("ash", "A Blade or Two")
    eng.declare_item("ash", "Burglary Gear")
    eng.declare_item("ash", "Lantern")
    with pytest.raises(RuleError, match="doesn't fit"):
        eng.declare_item("ash", "Documents")
    assert eng.declare_item("ilaria", "Laser")["load"] == 1  # unlisted item: 1 load, announced
    assert eng.declare_item("ilaria", "Big laser", load=2)["used"] == 3


def test_payoff_rep_heat_and_wanted(eng):
    r = eng.start_score("job", target_tier=2, manual=[4, 5])  # tier gap -1d -> 0d: 2d keep lowest
    assert r["modifiers"] == {"base": 1, "tier gap": -1} and r["zero_d"] and r["result"] == 4
    r = eng.payoff(coin=4, heat_profile="loud", heat_extras=["high_profile"], entanglement_manual=[3, 5])
    crew = eng.state["crew"]
    assert crew["coin"] == 6  # 3 + 4 - 1 upkeep (Marr) charged at downtime start
    assert r["rep"]["new"] == 11  # 8 + (2 + 2 - 1)
    assert r["heat"]["new"] == 7  # 2 + loud 4 + high profile 1
    assert r["entanglement"]["band"] == "heat 6+" and r["entanglement"]["result"] == 3
    assert crew["heat"] == 5 and crew["wanted"] == 0  # passive -2 after the entanglement
    assert eng.state["phase"] == "downtime" and not eng.state["downtime"]["entanglement_pending"]


def test_heat_overflow_raises_wanted(eng):
    eng.state["crew"]["heat"] = 7
    info = eng.add_heat(4)
    assert info["new"] == 2 and info["wanted"] == 1


def test_rep_caps_at_track(eng):
    eng.state["crew"]["rep"] = 11
    r = eng.add_rep(3)
    assert r["new"] == 12 and r["lost"] == 2 and r["full"]


def test_payoff_requires_score(eng):
    with pytest.raises(RuleError, match="Payoff normally ends a score"):
        eng.payoff(coin=2, target_tier=1)


# ---------------------------------------------------------------- entanglement
def test_entanglement_raw_wanted_zero_two_dice_lowest(eng):
    eng.start_score("job", target_tier=1, manual=[4])
    out = eng.payoff(coin=2, heat_profile="standard", entanglement_manual=[2, 6])  # heat 2 -> 4
    r = out["entanglement"]
    assert r["result"] == 2 and r["band"] == "heat 4-5" and r["row"] == "1-3"
    assert [o["name"] for o in r["options"]] == ["Rivals", "Unquiet Dead"]
    # passive: Just Passing Through + Hidden lair
    assert r["passive_heat"]["reduction"] == 2 and eng.state["crew"]["heat"] == 2
    with pytest.raises(RuleError, match="No entanglement was pending"):
        eng.roll_entanglement()


@pytest.mark.parametrize("mode,dice", [("raw", 0), ("min_1", 1), ("wanted_plus_1", 1)])
def test_entanglement_config_switch(eng, mode, dice):
    eng.cfg["entanglement_dice"] = mode
    assert eng.entanglement_dice() == dice


def test_entanglement_min1_single_die(eng):
    eng.cfg["entanglement_dice"] = "min_1"
    eng.start_downtime(entanglement=True)
    r = eng.roll_entanglement(manual=[6])
    assert r["row"] == "6" and r["options"][0]["name"] == "Cooperation"


def test_downtime_blocked_until_entanglement(eng):
    eng.start_downtime(entanglement=True)
    with pytest.raises(RuleError, match="rolled before downtime"):
        eng.downtime_activity("ash", "train", track="prowess")


# ---------------------------------------------------------------- downtime
def test_two_free_then_cost(eng):
    eng.start_downtime(upkeep=False)
    crew = eng.state["crew"]
    eng.downtime_activity("ash", "train", track="prowess")
    eng.downtime_activity("ash", "train", track="insight")
    r = eng.downtime_activity("ash", "train", track="resolve")  # auto-pays coin
    assert r["extra_cost"] == {"coin": 1} and crew["coin"] == 2
    eng.downtime_activity("ash", "train", track="playbook", pay_with="rep")
    assert crew["rep"] == 7
    crew["coin"], crew["rep"] = 0, 0
    eng.cfg["train_same_track_once_per_downtime"] = False  # house rule: this test is about the cost
    with pytest.raises(RuleError, match="can't pay"):
        eng.downtime_activity("ash", "train", track="playbook")


def test_train_same_track_switch(eng):
    eng.start_downtime()
    eng.downtime_activity("ash", "train", track="resolve")
    assert eng.char("ash")["pending"]  # 5 -> 6 = advance
    eng.cfg["train_same_track_once_per_downtime"] = True
    with pytest.raises(RuleError, match="already trained"):
        eng.downtime_activity("ash", "train", track="resolve")


def test_indulge_lowest_attribute_and_overindulge(eng):
    eng.start_downtime()
    # Ash lowest attribute is 1 (insight/resolve) -> 1 die
    r = fixed(eng, 3).downtime_activity("ash", "indulge")
    assert r["roll"]["pool"] == 1 and r["stress_after"] == 1 and not r["overindulge"]
    r = fixed(eng, 5).downtime_activity("ash", "indulge")
    assert r["overindulge"] and r["stress_after"] == 0
    assert eng.char("ash")["pending"][-1]["type"] == "overindulge"
    out = eng.choose_advance("ash", "brag")
    # round 14: start_downtime (no score) now applies passive heat first (2 -> 0), so brag lands on 0: +2
    assert out["heat"]["new"] == out["heat"]["old"] + 2 == 2


def test_indulge_equal_to_stress_is_not_overindulge(eng):
    eng.start_downtime()
    r = fixed(eng, 4).downtime_activity("ilaria", "indulge")
    assert r["stress_after"] == 0 and not r["overindulge"]


def test_recover_with_physicker(eng):
    eng.take_harm("ash", 2, "cut")
    eng.take_harm("ash", 1, "chill")
    eng.start_downtime()
    # healer Ilaria: Tinker 2 + Physicker 1 = 3 dice -> 6 = 3 ticks
    r = fixed(eng, 6, 1, 2).downtime_activity("ash", "recover", healer="ilaria")
    assert r["roll"]["pool"] == 3 and r["healing_clock"] == 3
    r = fixed(eng, 4, 1, 1).downtime_activity("ash", "recover", healer="ilaria")
    # +2 ticks -> 5: one harm step healed, 1 carries
    assert r["harm_steps_healed"] == 1 and r["harm"]["1"] == ["cut"] and r["healing_clock"] == 1


def test_recover_needs_harm(eng):
    eng.start_downtime()
    with pytest.raises(RuleError, match="no harm"):
        eng.downtime_activity("ash", "recover")


def test_acquire_asset_tier_plus_coin(eng):
    eng.start_downtime(upkeep=False)
    r = fixed(eng, 2, 6).downtime_activity("ash", "acquire_asset", asset="fast boat", coin_spent=1)
    assert r["roll"]["pool"] == 2 and r["asset"]["quality"] == 2
    assert eng.state["crew"]["coin"] == 2
    with pytest.raises(RuleError, match="crew has 2"):
        eng.downtime_activity("ilaria", "acquire_asset", asset="x", coin_spent=5)


def test_long_term_project_and_reduce_heat(eng):
    eng.start_downtime()
    r = fixed(eng, 5, 1).downtime_activity("ilaria", "long_term_project", action="study", clock="ilaria_publish_the_proof", coin_spent=1)
    assert r["clock"]["filled"] == 5
    r = fixed(eng, 6, 6).downtime_activity("ilaria", "long_term_project", action="tinker", clock="Antidote stockpile", clock_size=6)
    assert r["clock"]["filled"] == 5 and "antidote_stockpile" in eng.state["clocks"]
    r = fixed(eng, 4).downtime_activity("ash", "reduce_heat", action="consort")
    assert r["heat"]["new"] == 0


def test_end_downtime(eng):
    eng.start_downtime()
    eng.downtime_activity("ash", "other", description="talk to Pip")
    r = eng.end_downtime()
    assert r["unused_free_activities"] == {"ash": 1, "ilaria": 2}
    assert eng.state["phase"] == "free_play"


# ---------------------------------------------------------------- clocks
def test_clock_overflow_and_complete(eng):
    r = eng.tick_clock("ledger_house_falls", 6)
    assert r["filled"] == 8 and r["overflow"] == 2 and r["completed"]
    assert "collapses" in r["triggered"]["on_complete"]
    with pytest.raises(RuleError, match="already complete"):
        eng.tick_clock("ledger_house_falls")


def test_frozen_clock_cannot_tick(eng):
    with pytest.raises(RuleError, match="frozen"):
        eng.tick_clock("Ledger House finds the source")
    eng.freeze_clock("ledger_house_finds_the_source", False)
    assert eng.tick_clock("ledger_house_finds_the_source")["filled"] == 4


def test_clock_create_validation(eng):
    with pytest.raises(RuleError, match="size"):
        eng.create_clock("Weird", 7)
    c = eng.create_clock("Pell learns of Corve", 4, on_complete="Pell confronts Corve")
    assert c["id"] == "pell_learns_of_corve"
    with pytest.raises(RuleError, match="already exists"):
        eng.create_clock("Pell learns of Corve", 4)
    assert eng.tick_clock("pell_learns_of_corve", -1)["filled"] == 0


# ---------------------------------------------------------------- advancement
def test_crew_advance_and_cohort_cost(eng):
    r = eng.mark_crew_xp(6, "session")
    assert r["advances"] == 1 and eng.state["crew"]["xp"] == 0
    eng.crew_advance_choice("upgrades")
    assert eng.state["crew"]["upgrade_boxes"] == 2
    eng.buy_upgrade("Pell", cohort_type="expert")
    assert eng.state["crew"]["upgrade_boxes"] == 0
    with pytest.raises(RuleError, match="cohort 2"):
        eng.buy_upgrade("Pip", cohort_type="gang")


def test_crew_advance_ability(eng):
    eng.mark_crew_xp(6, "x")
    with pytest.raises(RuleError, match="Smugglers ability"):
        eng.crew_advance_choice("Deadly")
    eng.crew_advance_choice("Ghost Passage")
    assert "Ghost Passage" in eng.state["crew"]["abilities"]


def test_tier_and_hold(eng):
    crew = eng.state["crew"]
    with pytest.raises(RuleError, match="full rep"):
        eng.buy_tier()
    crew["rep"] = 12
    with pytest.raises(RuleError, match="Hold is weak"):
        eng.buy_tier()
    eng.strengthen_hold()
    assert crew["hold"] == "strong" and crew["rep"] == 0
    crew["rep"] = 12
    with pytest.raises(RuleError, match="costs 16"):
        eng.buy_tier()
    crew["coin"] = 20
    r = eng.buy_tier()
    assert r["tier"] == 2 and crew["coin"] == 4 and crew["hold"] == "weak"


def test_session_end_xp(eng):
    eng.char("ash")["actions"]["prowl"] = max(1, eng.char("ash")["actions"]["prowl"])
    for _ in range(2):
        fixed(eng, 4, 4, 4, 4).action_roll("ash", "prowl")
    eng.state["pending_consequences"] = []
    r = eng.session_end({"ash": {"playbook": 2, "beliefs": 1, "why": "two silent climbs; defended her sister's honour"}}, {"crew_type": 2}, waive=["threads", "crew_xp", "missed_xp", "npc_facts", "new_names", "pending", "phase"])
    assert r["characters"]["ash"]["now"] == 5 and r["crew"]["now"] == 4
    with pytest.raises(RuleError, match="0-2 XP"):
        eng.session_end({"ash": {"playbook": 3}})


def test_playbook_advance_picks_ability(eng):
    eng.mark_xp(eng.char("ash"), "playbook", 6, "x")
    with pytest.raises(RuleError, match="not a known ability"):
        eng.choose_advance("ash", "Flying")
    eng.choose_advance("ash", "Reflexes")
    assert eng.has_ability(eng.char("ash"), "Reflexes")


# ---------------------------------------------------------------- factions/adjust/creation
def test_faction_status_range(eng):
    with pytest.raises(RuleError, match="-3 \\(war\\)"):
        eng.faction("Darmot / City Watch", delta=1)
    r = eng.faction("Ledger House", status=-2)
    assert r["faction"]["status"] == -2
    r = eng.faction("Old Marr", status=-1, fact="LH spy, 10/mo")  # leader alias -> Rival smugglers
    assert not r["created"] and r["faction"]["id"] == "rival_smugglers" and r["faction"]["facts"] == ["LH spy, 10/mo"]
    with pytest.raises(RuleError, match="create=true"):
        eng.faction("Veldren")
    assert eng.faction("Iron Gulls", create=True)["created"]


def test_adjust_validation(eng):
    with pytest.raises(RuleError, match="below 0"):
        eng.adjust("crew", "coin", delta=-4, reason="bribe")
    eng.adjust("crew", "coin", delta=-2, reason="paid Marr 2")
    assert eng.state["crew"]["coin"] == 1
    r = eng.adjust("ash", "stress", delta=5, reason="horror")
    assert r["trauma"]
    with pytest.raises(RuleError, match="reason"):
        eng.adjust("crew", "coin", delta=1, reason="")


def test_create_character(eng):
    with pytest.raises(RuleError, match="exactly 4"):
        eng.create_character("Vex", "Cutter", {"command": 1}, "Battleborn")
    with pytest.raises(RuleError, match="above 2"):
        eng.create_character("Vex", "Cutter", {"skirmish": 1, "wreck": 3}, "Battleborn")
    r = eng.create_character("Vex", "Cutter", {"command": 1, "wreck": 2, "hunt": 1}, "Battleborn")
    assert r["attributes"] == {"insight": 1, "prowess": 2, "resolve": 1}


def test_seed_attributes_match_status(eng):
    assert eng.attributes(eng.char("ash")) == {"insight": 1, "prowess": 2, "resolve": 1}
    assert eng.attributes(eng.char("ilaria")) == {"insight": 2, "prowess": 1, "resolve": 1}
