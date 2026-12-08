"""Helper-mode behaviour: soft rules, overrides, announcements, reminders, hooks, journal, batching."""
import json

import pytest

from blades_mcp.dice import FixedDice
from blades_mcp.errors import RuleError
from blades_mcp.importer import import_seed
from blades_mcp.reminders import hooks, reminders
from blades_mcp.store import CampaignStore
from conftest import fixed


# ---------------------------------------------------------------- soft rules
def test_default_is_soft(eng):
    assert eng.strict is False


def test_push_and_bargain_applied_with_warning(eng):
    r = fixed(eng, 1, 1, 1, 1, 6).action_roll("ash", "prowl", push="dice", devils_bargain="the hound sniffs you")
    assert r["pool"] == 5 and r["outcome"] == "success"
    assert any("push OR a devil's bargain" in w for w in eng.warnings)


def test_push_after_roll_is_applied_with_warning(eng):
    fixed(eng, 5, 3, 3).action_roll("ash", "prowl")
    r = fixed(eng, 6).amend_last_roll("push_dice", confirm="late_push")
    assert r["dice"] == [5, 3, 3, 6] and r["outcome"] == "success" and r["before"]["outcome"] == "partial"
    assert eng.char("ash")["stress"] == 6
    assert any("declared before rolling" in w for w in eng.warnings)
    assert any("amended" in a for a in eng.auto)


def test_late_push_effect_and_bargain(eng):
    fixed(eng, 4, 2).action_roll("ilaria", "tinker", effect="limited")
    assert eng.amend_last_roll("push_effect", confirm="late_push")["effect"] == "standard"
    r = fixed(eng, 6).amend_last_roll("devils_bargain", devils_bargain="the clerk wakes", confirm="late_push")
    assert r["outcome"] == "success" and eng.char("ilaria")["stress"] == 6  # bargain costs no stress


def test_late_push_on_zero_d_rolls_one_fresh_die(eng):
    fixed(eng, 6, 2).action_roll("ash", "skirmish")  # 0d -> 2
    r = fixed(eng, 5).amend_last_roll("push_dice", confirm="late_push")
    assert r["dice"] == [5] and r["outcome"] == "partial"


def test_amend_without_roll_is_hard_error(eng):
    with pytest.raises(RuleError, match="no action roll"):
        eng.amend_last_roll("push_dice", confirm="late_push")


def test_flashback_outside_score_warns_but_applies(eng):
    r = eng.flashback("ash", "Pip scouted it last week", 1)
    assert eng.char("ash")["stress"] == 5 and eng.warnings
    assert r["description"]


def test_overload_rejected_unless_override(eng):
    eng.start_score("job", loads={"ash": "light"}, manual=[4])
    for it in ("A Blade or Two", "Burglary Gear", "Lantern"):
        eng.declare_item("ash", it)
    with pytest.raises(RuleError, match="doesn't fit"):
        eng.declare_item("ash", "Documents")
    eng.override = True
    eng.declare_item("ash", "Documents")
    assert any("exceeds" in w for w in eng.overrides)
    assert eng.state["score"]["loadout"]["ash"]["items"][-1]["name"] == "Documents"


def test_clamps_and_never_negative(eng):
    r = eng.adjust("crew", "coin", delta=-10, reason="huge bribe")
    assert r["new"] == 0 and eng.warnings
    r = eng.faction("Darmot", delta=2)
    assert r["faction"]["status"] == 3 and any("clamped" in w for w in eng.warnings)


def test_frozen_clock_ticks_with_warning(eng):
    r = eng.tick_clock("ledger_house_finds_the_source")
    assert r["filled"] == 4 and eng.state["clocks"]["ledger_house_finds_the_source"]["frozen"]
    assert any("frozen" in w for w in eng.warnings)


def test_hard_errors_stay_hard(eng):
    with pytest.raises(RuleError, match="No character"):
        eng.action_roll("bob", "prowl")
    with pytest.raises(RuleError, match="must be a number"):
        eng.adjust("ash", "stress", delta="lots", reason="x")
    with pytest.raises(RuleError, match="Unknown action"):
        eng.action_roll("ash", "swim")


# ---------------------------------------------------------------- override
def test_override_in_strict_mode(eng):
    eng.cfg["strict"] = True
    with pytest.raises(RuleError, match="strict mode"):
        eng.flashback("ash", "x", 1)
    eng.override, eng.override_reason = True, "GM: flashback during free play scene"
    eng.flashback("ash", "x", 1)
    assert eng.overrides and not eng.warnings
    ev = [e for e in eng.events if e["type"] == "override"]
    assert ev and ev[0]["reason"] == "GM: flashback during free play scene"


def test_override_logged_through_store(tmp_path):
    store = CampaignStore(tmp_path)
    import_seed(store, "lantern_tide", name="c")
    st = store.load("c")
    st["config"]["strict"] = True
    store.save("c", st)
    store.transact("c", "faction", lambda e: e.faction("Darmot", delta=5), override=True, override_reason="legendary")
    log = [json.loads(x) for x in (tmp_path / "c" / "log.jsonl").read_text().splitlines()]
    assert any(e["type"] == "override" and e["reason"] == "legendary" for e in log)
    assert log[-1].get("overrides")


# ---------------------------------------------------------------- auto_applied
def test_desperate_xp_announced(eng):
    fixed(eng, 2, 2, 2).action_roll("ash", "prowl", "desperate")
    assert any("prowess XP" in a and "prowl is a prowess action" in a for a in eng.auto)


def test_passive_heat_and_upkeep_announced(eng):
    eng.start_score("job", target_tier=1, manual=[4])
    eng.payoff(coin=2, entanglement_manual=[3, 4])
    joined = " ".join(eng.auto)
    assert "Upkeep: paid 1 coin to rival smugglers (Old Marr)" in joined
    assert "Passive heat -2" in joined and "Entanglement" in joined and "Rep 2 =" in joined


def test_upkeep_owed_when_broke(eng):
    eng.state["crew"]["coin"] = 0
    eng.start_downtime()
    up = eng.state["crew"]["upkeep"][0]
    assert up["owed"] == 1
    assert any("Owed: 1 coin" in r for r in reminders(eng))
    eng.state["crew"]["coin"] = 5
    eng.end_downtime()
    eng.start_downtime()
    assert up["owed"] == 0 and eng.state["crew"]["coin"] == 3  # paid 1 owed + 1 this week


def test_upkeep_can_be_skipped(eng):
    eng.start_downtime(upkeep=False)
    assert eng.state["crew"]["coin"] == 3


def test_healing_announced(eng):
    eng.take_harm("ash", 1, "cut")
    eng.start_downtime(upkeep=False)
    fixed(eng, 6, 1, 1).downtime_activity("ash", "recover", healer="ilaria")
    assert any("Physicker +1d" in a for a in eng.auto)


# ---------------------------------------------------------------- engagement & flashback position
def test_engagement_tier_delta_auto(eng):
    r = eng.start_score("easy mark", target_tier=0, manual=[1, 6])
    assert r["modifiers"] == {"base": 1, "tier gap": 1} and r["pool"] == 2
    assert any("Engagement +1d" in a for a in eng.auto)


def test_engagement_tier_delta_combines_with_plan_mods(eng):
    r = eng.start_score("hard", target_tier=3, engagement_mods=1, manual=[2, 3])
    assert r["modifiers"] == {"base": 1, "plan/detail/advantages": 1, "tier gap": -2} and r["pool"] == 0


def test_flashback_changes_position(eng):
    eng.start_score("job", target_tier=1, manual=[2])
    assert eng.state["score"]["position"] == "desperate"
    r = eng.flashback("ash", "Pip scouted the guard rotation", 1, position="risky")
    assert eng.state["score"]["position"] == "risky" and r["position"] == ["desperate", "risky"]
    assert any("desperate -> risky" in a for a in eng.auto)


# ---------------------------------------------------------------- session XP track
def test_session_end_to_chosen_track(eng):
    fixed(eng, 4, 4, 4, 4).action_roll("ash", "prowl")
    fixed(eng, 4, 4, 4, 4).action_roll("ilaria", "tinker", confirm="zero_d")
    fixed(eng, 4, 4, 4, 4).action_roll("ilaria", "tinker", confirm="zero_d")
    eng.state["pending_consequences"] = []
    r = eng.session_end({"ash": {"playbook": 1, "beliefs": 1, "track": "insight", "why": "slipped the patrol; stood by her sister"},
                         "ilaria": {"playbook": 2, "why": "rebuilt the still and blew the lock twice"}}, waive=["threads", "crew_xp", "missed_xp", "npc_facts", "new_names", "pending", "phase"])
    assert eng.char("ash")["xp"]["insight"] == 2 and eng.char("ash")["xp"]["playbook"] == 2
    assert eng.char("ilaria")["xp"]["playbook"] == 4
    assert eng.state["session"]["n"] == 2 and r["session_summary"]["n"] == 1


# ---------------------------------------------------------------- batching
def test_downtime_batch(eng):
    eng.start_score("job", target_tier=2, manual=[4, 4])
    eng.payoff(coin=4, heat_profile="quiet", entanglement_manual=[3, 4])
    coin0 = eng.state["crew"]["coin"]
    eng.dice = FixedDice([2, 5, 6, 3, 1, 4, 4])
    out = eng.downtime_batch([
        {"character": "ash", "activity": "indulge"},
        {"character": "ash", "activity": "train", "track": "prowess"},
        {"character": "ilaria", "activity": "long_term_project", "action": "study", "clock": "ilaria_publish_the_proof"},
        {"character": "ilaria", "activity": "indulge"},
        {"character": "ilaria", "activity": "long_term_project", "action": "study", "clock": "ledger_house_falls"},
    ])
    assert len(out) == 5
    assert out[4]["extra_cost"] == {"coin": 1} and eng.state["crew"]["coin"] == coin0 - 1
    assert eng.state["clocks"]["ledger_house_falls"]["filled"] == 5  # fail still ticks 1


def test_downtime_batch_bad_item_names_index(eng):
    eng.start_downtime(upkeep=False)
    with pytest.raises(RuleError, match=r"activities\[1\]"):
        eng.downtime_batch([{"character": "ash", "activity": "train", "track": "prowess"},
                            {"character": "ash", "activity": "dance"}])


def test_activity_outside_downtime_opens_it(eng):
    eng.downtime_activity("ash", "train", track="prowess")
    assert eng.state["phase"] == "downtime" and any("opened automatically" in a for a in eng.auto)


# ---------------------------------------------------------------- reminders
def test_reminders_stress_pending_clock(eng):
    ash = eng.char("ash")
    ash["stress"] = 8
    eng.state["clocks"]["ledger_house_falls"]["filled"] = 7
    ash["pending"].append({"type": "advance", "track": "resolve"})
    rs = reminders(eng)
    assert rs[0].startswith("PENDING Ash")
    assert any("Ash at 8/9 stress" in r for r in rs)
    assert any("one tick from full" in r for r in rs)
    assert len(rs) <= 6


def test_reminders_special_armor_and_load_in_score(eng):
    eng.start_score("job", loads={"ash": "light"}, manual=[4])
    rs = reminders(eng)
    assert any("Special armor ready" in r and "Shadow" in r and "Fortitude" in r for r in rs)
    assert any("Load used" in r and "Ash 0/3 light" in r for r in rs)


def test_reminder_frozen_clock_when_subject_in_play(eng):
    rs = reminders(eng, context="Hask drops the investigation of Councilman Vey")
    assert any("Frozen clock" in r and "vey" in r for r in rs)
    assert not any("Frozen clock" in r for r in reminders(eng, context="Ash gambles"))


def test_reminder_xp_trigger_and_heat(eng):
    eng.state["crew"]["heat"] = 7
    fixed(eng, 3, 3, 3).action_roll("ash", "prowl")
    rs = reminders(eng)
    assert any("Lurk XP trigger likely (prowl x1)" in r for r in rs)
    assert any("Heat 7/9" in r for r in rs)


def test_stress_as_consequence_reminder(eng):
    eng.adjust("ilaria", "stress", delta=1, reason="partial consequence")
    assert any("stress comes from push" in n for n in eng.notes_for_gm)


def test_unused_shadow_reminder_on_resist(eng):
    eng.start_score("job", manual=[4])
    fixed(eng, 2, 3).resist("ash", "prowess", "spotted on the roof")
    assert any("Shadow special armor is unused" in r for r in reminders(eng))


# ---------------------------------------------------------------- hooks
def test_hooks_match_names(eng):
    h = hooks(eng, "Ash tells Pell about Lt. Corve")
    assert h and any("Corve" in x for x in h)
    assert len(h) <= 4


def test_hooks_for_score_target(eng):
    eng.start_score("Counting house", target="Ledger House counting house", target_tier=2, manual=[4, 4])
    h = hooks(eng, "")
    assert any("Ledger House" in x for x in h)


def test_hooks_respect_tags(eng):
    eng.note("thread", "Someone is watching the mooring at night", tags=["marr", "barge"])
    assert any("watching the mooring" in x for x in hooks(eng, "Marr sends a boy"))


def test_hooks_empty_without_context(eng):
    assert hooks(eng, "") == []


# ---------------------------------------------------------------- journal
def test_journal_appends_with_log_ref(tmp_path):
    store = CampaignStore(tmp_path)
    import_seed(store, "lantern_tide", name="j")
    store.transact("j", "adjust", lambda e: e.adjust("crew", "coin", delta=-1, reason="paid Marr"))
    r = store.append_journal("j", "Marr counts the coin twice.", "Old Marr", "coin 3 -> 2")
    assert r["log_ref"] == 1
    text = (tmp_path / "j" / "transcript.md").read_text()
    assert text.startswith("# Lantern Tide") and "### Old Marr <sub>(log #1" in text
    assert "> coin 3 -> 2" in text and "Marr counts the coin twice." in text
    store.append_journal("j", "Second scene.")
    assert store.journal_tail("j", 1) == ["Second scene."]
    log = [json.loads(x) for x in (tmp_path / "j" / "log.jsonl").read_text().splitlines()]
    assert log[-1]["type"] == "journal" and store.load("j")["meta"]["seq"] == 1  # journal doesn't bump state
