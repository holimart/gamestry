"""Round 9: fixes from the 5-variant live simulations (audit top 5 + pronouns + decision threads)."""
import asyncio
import json
from pathlib import Path

import pytest

from blades_mcp import bcli, cchooks
from blades_mcp.consequence import cost_distribution, resist_odds
from blades_mcp.data import load
from blades_mcp.dice import Dice, FixedDice
from blades_mcp.errors import RuleError
from blades_mcp.handoff import build_handoff
from blades_mcp.importer import import_seed
from blades_mcp.lint import check_transcript
from blades_mcp.reminders import pronouns_in, reminders
from blades_mcp.server import build_server
from blades_mcp.store import CampaignStore
from conftest import fixed


def _call(server, tool, args):
    try:
        r = asyncio.run(server.call_tool(tool, args))
    except Exception as e:  # ToolError in-process
        return str(e), True
    return "".join(getattr(b, "text", "") for b in r.content), bool(getattr(r, "isError", False))


@pytest.fixture
def srv(tmp_path, monkeypatch):
    for v in ("BLADES_CAMPAIGN", "BLADES_FEATURES", "BLADES_CLI_PREFIX", "BLADES_EXTRA_TOOLS"):
        monkeypatch.delenv(v, raising=False)
    store = CampaignStore(tmp_path, dice=Dice(seed=3))
    import_seed(store, "lantern_tide", name="r")
    s = build_server(store)

    def call(tool, **args):
        text, err = _call(s, tool, {"campaign": "r", **args})
        assert not err, text
        return json.loads(text) if text.startswith("{") else text
    call.store = store
    call.raw = lambda tool, **a: _call(s, tool, {"campaign": "r", **a})
    call.state = lambda: json.loads((tmp_path / "r" / "state.json").read_text())
    call.transcript = lambda: (tmp_path / "r" / "transcript.md").read_text()
    return call


@pytest.fixture
def cli(tmp_path, monkeypatch):
    for v in ("BLADES_CAMPAIGN", "BLADES_FEATURES", "BLADES_CLI_PREFIX", "BLADES_EXTRA_TOOLS"):
        monkeypatch.delenv(v, raising=False)
    store = CampaignStore(tmp_path, dice=Dice(seed=3))
    import_seed(store, "lantern_tide", name="r")

    def run(*argv):
        return bcli.run(list(argv), store=store)
    run.store = store
    run.state = lambda: json.loads((tmp_path / "r" / "state.json").read_text())
    run.transcript = lambda: (tmp_path / "r" / "transcript.md").read_text()
    return run


# ------------------------------------------------------------------ 1. consent-gated consequences
def test_consequence_on_partial_is_pending_with_options(srv):
    srv.store.dice = FixedDice([4, 2, 1])
    out = srv("action_roll", character="ash", action="prowl", consequence="guard's club to the ribs", harm=2,
              resist="resolve")
    st = srv.state()
    assert st["characters"]["ash"]["harm"]["2"] == [] and st["characters"]["ash"]["stress"] == 4  # nothing applied
    pend = st["pending_consequences"][0]
    assert pend["types"] == ["physical"] and pend["attribute"] == "prowess" and pend["harm"] == 2
    choose = " | ".join(out["choose"])
    assert "resist Prowess 2d" in choose and "accept: harm L2" in choose and "ASK THE PLAYER" in choose
    assert "PENDING c1" in out["result"]
    assert any("was NOT rolled" in r for r in out["reminders"])  # resist='resolve' was not auto-rolled


def test_player_resist_resolves_pending_and_lowers_harm(srv):
    srv.store.dice = FixedDice([4, 2, 1])
    srv("action_roll", character="ash", action="prowl", consequence="club blow", harm=2)
    srv.store.dice = FixedDice([5, 3])
    out = srv("consequence", op="resist", character="ash", choice="prowess")
    st = srv.state()
    assert st["pending_consequences"] == [] and st["characters"]["ash"]["harm"]["1"] == ["club blow"]
    assert st["characters"]["ash"]["stress"] == 5 and "harm L1" in out["result"]


def test_accept_applies_full_harm(srv):
    srv.store.dice = FixedDice([4, 2, 1])
    srv("action_roll", character="ash", action="prowl", consequence="club blow", harm=2)
    srv("consequence", op="accept", character="ash")
    st = srv.state()
    assert st["characters"]["ash"]["harm"]["2"] == ["club blow"] and not st["pending_consequences"]


def test_player_chose_resist_keeps_one_call(srv):
    srv.store.dice = FixedDice([4, 2, 1, 5, 3])
    out = srv("action_roll", character="ash", action="prowl", consequence="knife", harm=2, resist="prowess",
              player_chose_resist=True)
    assert "harm 2->1" in out["result"] and not srv.state()["pending_consequences"]


def test_consent_flag_off_restores_old_behaviour(srv):
    srv("configure", op="set", flags={"consequence_consent": False})
    srv.store.dice = FixedDice([4, 2, 1, 5, 3])
    out = srv("action_roll", character="ash", action="prowl", consequence="knife", harm=2, resist="prowess")
    assert "harm 2->1" in out["result"]


def test_wrong_attribute_and_armor_scope_warn(eng):
    eng.start_score("job", manual=[4])
    fixed(eng, 4, 2, 1).action_roll("ash", "prowl")
    eng.record_consequence(eng.state["last_roll"], "a club to the head", 2)
    fixed(eng, 3).resist("ash", "resolve")
    assert any("usually Prowess 2d" in w for w in eng.warnings)
    eng.warnings.clear()
    fixed(eng, 4, 2, 1).action_roll("ilaria", "tinker")
    eng.record_consequence(eng.state["last_roll"], "a club blow", 2)
    eng.resolve_consequence("ilaria", "special")
    assert any("Fortitude covers fatigue/weakness/poison" in w for w in eng.warnings)


def test_shadow_offered_first_for_detection(eng):
    eng.start_score("job", manual=[4])
    fixed(eng, 4, 2, 1).action_roll("ash", "prowl")
    p = eng.record_consequence(eng.state["last_roll"], "spotted by the night watchman", None)
    assert p["types"][0] == "detection" and p["options"][0].startswith("Shadow special armor")
    p2 = eng.record_consequence(eng.state["last_roll"], "crossbow bolt graze", 1)
    assert not p2["options"][0].startswith("Shadow") and any("Shadow covers" in o for o in p2["options"])


def test_mental_and_deception_attributes(eng):
    assert eng.resist_attributes(eng.consequence_types("terror of the ghost", None))[0] == "resolve"
    assert eng.resist_attributes(eng.consequence_types("Marr sees through the lie", None))[0] == "insight"


def test_trauma_odds_exact():
    assert abs(sum(cost_distribution(2).values()) - 1) < 1e-9
    o = resist_odds(2, 8, 9)
    assert o["need"] == 6 and o["p_trauma"] == round(1 - 11 / 36, 2)  # only a 6 (or two) keeps her under


def test_trauma_text_in_options(eng):
    eng.char("ash")["stress"] = 8
    fixed(eng, 4, 2, 1).action_roll("ash", "prowl")
    p = eng.record_consequence(eng.state["last_roll"], "sword-cane cut", 2)
    assert any("only a 6 avoids trauma" in o for o in p["options"])


def test_playbook_scope_tags():
    books = load("playbooks")["playbooks"]
    shadow = next(a for a in books["Lurk"]["abilities"] if a["name"] == "Shadow")
    fort = next(a for a in books["Leech"]["abilities"] if a["name"] == "Fortitude")
    assert shadow["resist_scope"] == ["detection", "security"] and "prowl" in shadow["push_actions"]
    assert "poison" in fort["resist_scope"] and "fatigue" in fort["resist_scope"]


def test_cli_roll_consequence_and_pick(cli):
    code, text = cli("-c", "r", "roll", "ash", "prowl", "--cons", "club blow", "--harm", "2", "--dice", "4,2,1")
    assert code == 0 and "choose: resist Prowess 2d" in text and "blades consequence ash" in text
    code, text = cli("-c", "r", "consequence", "ash", "accept")
    assert code == 0 and cli.state()["characters"]["ash"]["harm"]["2"] == ["club blow"]
    code, text = cli("-c", "r", "roll", "ash", "prowl", "--cons", "knife", "--harm", "2", "--player-resist",
                     "--resist", "prowess", "--dice", "4,2", "--resist-dice", "5,3")  # L2 harm: -1d
    assert code == 0 and "harm 2->1" in text


# ------------------------------------------------------------------ 2. pre-roll checks
def test_zero_rated_action_warns_with_fitting_action(eng):
    with pytest.raises(RuleError, match="finesse 2.* could do this"):
        fixed(eng, 3, 2).action_roll("ash", "tinker", intent="pick the lock on the strongbox")
    fixed(eng, 3, 2).action_roll("ash", "tinker", intent="pick the lock on the strongbox", confirm="zero_d")
    assert any("0 tinker" in w and "finesse 2" in w for w in eng.warnings)


def test_expected_dice_mismatch_and_pool_echo(srv):
    srv.store.dice = FixedDice([6])
    out = srv("action_roll", character="ash", action="tinker", expected_dice=4, push="dice", manual_dice=None,
              confirm="zero_d")
    assert any("expected 4d, rolling 1d" in w for w in out["warnings"])


def test_harm_penalties_applied(eng):
    eng.char("ash")["harm"]["2"] = ["gashed arm"]
    eng.char("ash")["harm"]["1"] = ["bruised"]
    r = fixed(eng, 4, 4).action_roll("ash", "prowl", effect="standard")
    assert r["pool"] == 2 and r["pool_parts"]["harm"] == -1 and r["effect"] == "limited"
    r = fixed(eng, 4, 4, 4).action_roll("ash", "prowl", harm_applies=False)
    assert r["pool"] == 3 and r["effect"] == "standard"


def test_level3_needs_help(eng):
    eng.char("ash")["harm"]["3"] = ["broken leg"]
    fixed(eng, 4, 4, 4).action_roll("ash", "prowl")
    assert any("needs help" in w for w in eng.warnings)


def test_crit_effect_does_not_carry(eng):
    eng.start_score("job", manual=[4])
    fixed(eng, 6, 6, 1).action_roll("ash", "prowl")
    with pytest.raises(RuleError, match="crit's \\+1 effect belonged to that roll"):
        fixed(eng, 4, 2).action_roll("ash", "finesse", effect="great")
    fixed(eng, 4, 2).action_roll("ash", "finesse", effect="great", confirm=True)
    assert any("crit's +1 effect belonged to that roll" in w for w in eng.warnings)


def test_shadow_push_scope(eng):
    eng.start_score("job", manual=[4])
    fixed(eng, 4).action_roll("ash", "tinker", push="dice", push_with_special_armor=True, confirm="zero_d")
    assert any("Shadow pushes only for prowl" in w for w in eng.warnings)
    eng.warnings.clear()
    eng.char("ash")["armor"]["special_used"] = False
    fixed(eng, 4, 4, 4).action_roll("ash", "finesse", push="dice", push_with_special_armor=True, intent="climb the wall")
    assert not any("pushes only" in w for w in eng.warnings)


def test_load_limit_cli_override(cli):
    cli("-c", "r", "score", "start", "job", "--loads", "ash=light", "--dice", "4")
    for it in ("A Blade or Two", "Burglary Gear", "Lantern"):
        assert cli("-c", "r", "score", "item", "ash", it)[0] == 0
    code, text = cli("-c", "r", "score", "item", "ash", "Documents")
    assert code != 0 and "doesn't fit" in text
    code, text = cli("-c", "r", "score", "item", "ash", "Documents", "--override", "--reason", "GM allows")
    assert code == 0 and len(cli.state()["score"]["loadout"]["ash"]["items"]) == 4


# ------------------------------------------------------------------ 3. score
def test_engagement_modifiers_before_roll(eng):
    r = eng.start_score("job", target_tier=1, detail_bonus=1, intel_bonus=1, manual=[4, 4, 4])
    assert r["modifiers"] == {"base": 1, "detail": 1, "intel": 1} and r["pool"] == 3


def test_position_change_after_engagement_warns(eng):
    eng.start_score("job", target_tier=1, manual=[2])
    assert eng.state["score"]["position"] == "desperate"
    with pytest.raises(RuleError, match="engagement roll set the start at desperate"):
        eng.set_position("risky")
    eng.set_position("risky", confirm="engagement")
    assert any("engagement roll set the start at desperate" in w for w in eng.warnings)


def test_zero_stress_flashback_position_warns(eng):
    eng.start_score("job", target_tier=1, manual=[2])
    eng.flashback("ash", "staged crates", 0, position="risky")
    assert any("0-stress flashback improved" in w for w in eng.warnings)


def test_payoff_rep_warning_hints_loot_and_clocks(eng):
    eng.start_score("job", target="Ledger House", target_tier=2, manual=[4, 4])
    eng.create_clock("Muscle arrives", 4)
    del eng.state["clocks"]["muscle_arrives"]["scope"]  # a clock from before scopes: still nagged about at payoff
    r = eng.payoff(4, "quiet", rep=2, loot=["three ledgers", "Corve's slip"], entanglement=False)
    assert any("rep 2 differs" in w and "= 3" in w for w in eng.warnings)
    assert {"above_station", "reputation"} <= set(eng.state["session"]["crew_xp_hints"])
    assert [a["name"] for a in eng.state["assets"] if "loot" in a.get("tags", [])] == ["three ledgers", "Corve's slip"]
    assert any("Score clocks still open: Muscle arrives" in a for a in eng.auto)
    assert r["crew_coin"] is not None


def test_payoff_retire_clocks(eng):
    eng.start_score("job", target_tier=1, manual=[4])
    eng.create_clock("Muscle arrives", 4)
    eng.payoff(2, entanglement=False, retire_clocks=True)
    assert "muscle_arrives" not in eng.state["clocks"]


# ------------------------------------------------------------------ 4. session-end gate
def test_session_end_lists_blockers(srv):
    srv("score", op="start", name="job", target="Ledger House", target_tier=2, manual_dice=[4, 4])
    srv.store.dice = FixedDice([4, 2, 1])
    srv("action_roll", character="ash", action="prowl", consequence="club", harm=2,
        narration="From the gallery, Brother Quill watches. Ash glances at Brother Quill; Pell nods. Pell frowns.")
    text, err = srv.raw("advance", op="session_end", characters_xp={"ash": {"vice_trauma": 1}})
    assert err and "nothing applied" in text
    for want in ("decision thread t7", "decision thread t8", "narration pending", "pending consequence c1",
                 "phase is still score", "Quill", "Pell"):
        assert want in text, want
    assert srv.state()["session"]["n"] == 1  # nothing applied
    assert "Pell was in this session's scenes" in text
    srv("note", kind="fact", subject="Pell", text="nodded at the gallery; knows about the releases")
    text, err = srv.raw("advance", op="session_end", characters_xp={"ash": 1})
    assert err and "Pell was in this session's scenes" not in text


def test_session_end_waiver_applies_with_warning(srv):
    xp = {"ash": {"playbook": 1, "why": f"log #{srv.state()['meta']['seq']}: slipped past the patrol without a roll"}}
    text, err = srv.raw("advance", op="session_end", characters_xp=xp, force=True)
    assert err and "waive=['threads']" in text  # force no longer skips the gate
    out = srv("advance", op="session_end", characters_xp=xp, waive=["threads"])
    assert srv.state()["session"]["n"] == 2 and any("waived item" in w for w in out["warnings"])


def test_session_end_clean_passes(srv):
    srv("note", kind="thread", op="close", ref="t7", text="kept paying Marr")
    srv("note", kind="thread", op="close", ref="t8", text="told Pell")
    srv("advance", op="session_end", characters_xp={"ash": {"playbook": 1, "why": "log #1: slipped past the patrol unseen"}})
    assert srv.state()["session"]["n"] == 2


def test_vice_xp_needs_struggle_and_crew_xp_suggested(eng):
    eng.start_downtime(upkeep=False)
    fixed(eng, 2).downtime_activity("ash", "indulge")
    eng.end_downtime()
    for t in eng.state["threads"]:
        t["status"] = "closed"
    eng.state["session"]["crew_xp_hints"] = {"above_station": "target tier 2 > crew tier 1"}
    with pytest.raises(RuleError) as e:
        eng.session_end({"ash": {"vice_trauma": 1}})
    msg = str(e.value)
    assert "indulging is not struggling" in msg and "crew XP not given" in msg and "above_station" in msg


def test_playbook_trigger_checked(eng):
    with pytest.raises(RuleError, match="Ilaria playbook XP 1: .* 0 tinker/wreck roll"):
        eng.session_end({"ilaria": {"playbook": 1}}, waive=["threads"])
    with pytest.raises(RuleError, match="Ilaria playbook XP 1"):  # round 12: a why must point at the log
        eng.session_end({"ilaria": {"playbook": 1, "why": "rebuilt the still under fire"}}, waive=["threads"])
    eng.session_end({"ilaria": {"playbook": 1, "why": f"log #{eng.state['meta']['seq']}: rebuilt the still under fire"}},
                    waive=["threads"])


# ------------------------------------------------------------------ 5. journal robustness
def test_batch_items_get_own_ids_and_fill_lands_right(cli):
    cli("-c", "r", "downtime", "start")
    code, text = cli("-c", "r", "downtime", "batch",
                     '[{"character":"ash","activity":"indulge"},{"character":"ilaria","activity":"indulge"}]')
    ids = [x.lstrip("#") for x in text.split("journal: log ")[1].split()]
    assert len(ids) == 2 and all("." in i for i in ids)
    seq = ids[0].split(".")[0]
    code, text = cli("-c", "r", "journal", "fill", seq, "Ash loses her stake at Mother Kestrel's tables before dawn.")
    assert code != 0 and "2 pending entries" in text and ids[1] in text
    long_ilaria = "Ilaria drinks with the dock poets at the Silver Nail until the bells ring the shift."
    assert cli("-c", "r", "journal", "fill", ids[1], long_ilaria)[0] == 0
    assert cli("-c", "r", "journal", "fill", ids[0], "Ash loses her stake at Mother Kestrel's tables before dawn.")[0] == 0
    t = cli.transcript()
    ilaria_sec = t.split(f"(log #{ids[1]},")[1].split("###")[0]
    assert "Ilaria drinks" in ilaria_sec and "Ash loses" not in ilaria_sec


def test_filler_fill_rejected_unless_override(cli):
    code, text = cli("-c", "r", "fortune", "1", "rain?")
    n = text.split("journal: log #")[1].split()[0]
    code, text = cli("-c", "r", "journal", "fill", n, "see summary above")
    assert code != 0 and "points elsewhere" in text
    code, text = cli("-c", "r", "journal", "fill", n, "Rain.")
    assert code != 0 and "< 40" in text
    assert cli("-c", "r", "journal", "fill", n, "Rain.", "--override")[0] == 0


def test_undo_strikes_batch_entries(cli):
    cli("-c", "r", "downtime", "start")
    cli("-c", "r", "downtime", "batch",
        '[{"character":"ash","activity":"indulge"},{"character":"ilaria","activity":"indulge"}]')
    code, text = cli("-c", "r", "undo")
    assert "struck 2 journal entries" in text


def test_lint_reports_sub_ids():
    t = "# T\n\n### ash: indulge <sub>(log #4.1, downtime)</sub>\n> 🎲 x\n_(narration pending: blades journal fill 4.1 \"...\")_\n"
    assert check_transcript(t)[3] == ["#4.1"]


def test_enforce_flags_downtime_outcomes(camp_store):
    store, name = camp_store
    turn = {"texts": ["Ash indulges at the tables and clears 3 stress."], "cmds": ["echo hi"], "outputs": []}
    f = cchooks.enforce_findings(store, name, turn)
    assert any("made no roll this turn" in x for x in f)
    turn = {"texts": ["Ash indulges and clears 3 stress; Ilaria's project advances."],
            "cmds": ["just downtime batch '[...]'"], "outputs": ["journal: log #3.1 #3.2"]}
    f = cchooks.enforce_findings(store, name, turn)
    assert any("showed no dice" in x for x in f)
    turn["texts"] = ["Ash indulges [3] and clears 3 stress."]
    assert not any("showed no dice" in x for x in cchooks.enforce_findings(store, name, turn))


@pytest.fixture
def camp_store(tmp_path, monkeypatch):
    monkeypatch.setenv("BLADES_CAMPAIGNS_DIR", str(tmp_path))
    store = CampaignStore(tmp_path, dice=Dice(seed=5))
    import_seed(store, "lantern_tide", name="h")
    return store, "h"


def test_enforce_reads_sub_log_ids(camp_store):
    store, name = camp_store
    eng_state = store.load(name)
    store.append_journal(name, "_(narration pending: just journal fill 0.1 \"...\")_", "ash: indulge", "🎲 ash indulge [3]", sub=1)
    turn = {"texts": ["Ash indulges [3]."], "cmds": ["just downtime batch"], "outputs": ["journal: log #0.1"]}
    f = cchooks.enforce_findings(store, name, turn)
    assert any("log #0.1" in x for x in f) and eng_state


# ------------------------------------------------------------------ pronouns + decision threads
def test_pronouns_in_brief_and_handoff(srv):
    out = srv("session_brief")
    assert "Pronouns:" in out["brief"] and "Pell he/him" in out["brief"]
    h = build_handoff(srv.store, "r")
    assert "Pell he/him" in h


def test_pronouns_in_parses_multi_entries(seed_state):
    assert "Ines she/her" in pronouns_in(seed_state, "Sister Ines opens the door")
    assert pronouns_in(seed_state, "Old Marr taps his pipe") == "Old Marr he/him"


def test_ambient_has_pronouns(camp_store):
    store, name = camp_store
    out = cchooks.on_prompt_ambient({"prompt": "I go see Pell at the chapel"})
    assert "pronouns: Pell he/him" in out["hookSpecificOutput"]["additionalContext"]


def test_seed_decision_threads_tagged(eng):
    tags = {t["id"]: t.get("tags", []) for t in eng.state["threads"]}
    assert "decision" in tags["t7"] and "decision" in tags["t8"] and "decision" not in tags["t1"]


def test_decision_reminder_when_npc_in_play(eng):
    eng.recent_text = "Pell listens, then nods slowly: Corve has been signing the releases."
    r = " ".join(reminders(eng))
    assert "Decision thread t8" in r and "note thread close t8" in r
