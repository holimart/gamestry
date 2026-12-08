"""Round 12: consequence lifecycle/typing, guard confirms, XP evidence, CLI journal fidelity, parsing hygiene."""
import json
from pathlib import Path

import pytest

from blades_mcp import cchooks, reminders
from blades_mcp.dice import FixedDice
from blades_mcp.engine import build_aliases, split_top
from blades_mcp.errors import RuleError
from conftest import fixed
from test_round11 import GM, _call, cli, srv  # noqa: F401  (fixtures)
from test_round8 import write_session

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(__file__).parent / "data"


# ------------------------------------------------------------------ 1. consequence lifecycle and typing
def roll_with(eng, text, *dice):
    fixed(eng, *dice).action_roll("ash", "prowl")
    return eng.record_consequence(eng.state["last_roll"], text, None)


def test_push_to_success_voids_the_pending_consequence(eng):
    roll_with(eng, "the clerk spots her", 3, 2, 1)
    assert [p["id"] for p in eng.state["pending_consequences"]] == ["c1"]
    r = fixed(eng, 6).amend_last_roll("push_dice", confirm="late_push")
    assert r["outcome"] == "success" and r["voided_consequences"] == ["c1"]
    assert eng.state["pending_consequences"] == []


def test_push_that_still_fails_keeps_the_consequence(eng):
    roll_with(eng, "the clerk spots her", 3, 2, 1)
    fixed(eng, 2).amend_last_roll("push_dice", confirm="late_push")
    assert len(eng.state["pending_consequences"]) == 1


def test_older_consequence_survives_a_later_amend(eng):
    roll_with(eng, "the clerk spots her", 3, 2, 1)
    eng.state["meta"]["seq"] += 1
    roll_with(eng, "a bell-wire rings", 3, 2, 1)
    fixed(eng, 6).amend_last_roll("push_dice", confirm="late_push")
    assert [p["id"] for p in eng.state["pending_consequences"]] == ["c1"]


def test_resolve_needs_ref_with_two_pending(eng):
    eng.add_consequence("ash", "the guard spots her")
    eng.add_consequence("ash", "the lock jams")
    with pytest.raises(RuleError, match=r"2 pending consequences: c1 .* c2 .*ref=<id>"):
        eng.resolve_consequence("ash", "accept")
    eng.resolve_consequence("ash", "accept", ref="c2")
    eng.resolve_consequence("ash", "accept")  # one left: no ref needed
    assert eng.state["pending_consequences"] == []


def test_pending_is_not_waivable(eng):
    eng.add_consequence("ash", "the guard spots her")
    with pytest.raises(RuleError) as e:
        eng.session_end({}, waive=["threads", "pending", "crew_xp", "missed_xp", "npc_facts", "new_names", "phase"])
    assert "[pending]" in str(e.value) and "consequence cancel" in str(e.value)


@pytest.mark.parametrize("text", [
    "The roof guard spots her on the sill",                       # hooks_2 c2 wording
    "A night clerk glimpses a shadow on the stairs",              # mcp_2 c3
    "A door guard catches movement at the window as they leave",  # hooks_2 c5
    "The guard's lantern catches the skiff as they cast off",     # hooks_2 c6
    "The clerk notices the open door",
    "The watchman sees her on the roof",
])
def test_detection_keywords(eng, text):
    assert "detection" in eng.consequence_types(text)
    assert "insight" in eng.resist_attributes(eng.consequence_types(text))


def test_sees_through_stays_suspicion(eng):
    assert eng.consequence_types("Marr sees through the lie")[0] != "detection"


@pytest.mark.parametrize("text,poison", [
    ("The vapour hisses audibly through the grille and the dozing guard stirs, alerted", False),   # mcp_1 c2
    ("The vapour thins out and one guard stays on his feet, hammering the bar a notch further", False),  # mcp_1 c5
    ("the guard below stirs; the vapour is failing and she has seconds to get out", False),       # lore c4
    ("The flue backdrafts: vapour gusts back in her face on the roof, leaving her woozy", True),  # lore c3
    ("Ilaria breathes in a lungful of the sleep vapour", True),
    ("a poisoned needle in the lock", True),
])
def test_vapour_is_poison_only_when_the_pc_is_exposed(eng, text, poison):
    assert ("poison" in eng.consequence_types(text)) is poison


def test_explicit_poison_type_is_kept(eng):
    assert "poison" in eng.consequence_types("the vapour hits the guards", harm_type="poison")


def test_untyped_consequence_does_not_rule_out_shadow(eng):
    eng.char("ash")["armor"]["special_used"] = False
    p = eng.add_consequence("ash", "she misreads a cipher and draws a wrong conclusion")
    assert p["types"] == []
    assert not any("not this" in o for o in p["options"])
    assert any("Shadow special armor covers" in o and "type=" in o for o in p["options"])
    typed = eng.add_consequence("ash", "a club blow to the ribs", harm=2)
    assert any("not this" in o for o in typed["options"])


def test_menu_clause_consequence_rejected(eng):
    with pytest.raises(RuleError, match="menu of options"):
        eng.add_consequence("ash", "The roof guard stirs or someone below spots her")


# ------------------------------------------------------------------ 2. guard confirms
def test_late_push_needs_a_resend_not_a_preemptive_confirm(eng):
    fixed(eng, 3, 2, 1).action_roll("ash", "prowl")
    with pytest.raises(RuleError, match="late_push"):
        fixed(eng, 6).amend_last_roll("push_dice", confirm=True)  # pre-emptive, generic confirm
    assert fixed(eng, 6).amend_last_roll("push_dice", confirm=True)["outcome"] == "success"  # re-sent after the guard


def test_crit_guard_covers_another_pc(eng):
    eng.start_score("job", manual=[4])
    fixed(eng, 6, 6, 1).action_roll("ash", "prowl")
    with pytest.raises(RuleError, match="crit's \\+1 effect"):
        fixed(eng, 4, 4).action_roll("ilaria", "tinker", effect="great", confirm="zero_d")


def test_zero_d_guard_is_strict(eng):
    with pytest.raises(RuleError, match="zero_d"):
        fixed(eng, 4, 4).action_roll("ash", "tinker", intent="pick the lock", confirm=True)


def test_prowl_climb_gets_no_study_suggestion(eng):
    eng.char("ilaria")["actions"]["prowl"] = 0
    eng.char("ilaria")["actions"]["study"] = max(1, eng.char("ilaria")["actions"]["study"])
    # no guard: the intent (climb) fits Prowl itself; 'key' must not suggest Study
    fixed(eng, 4, 4).action_roll("ilaria", "prowl", intent="climb to the window and fetch the key")
    assert not any("could do this" in w for w in eng.warnings)


def test_mcp_guard_asks_the_player(srv):
    srv.store.dice = FixedDice([3, 2, 1])
    srv("action_roll", character="ash", action="prowl")
    text, err = srv.raw("action_roll", character="ash", action="prowl", amend_last="push_dice", confirm=True)
    assert err and text.count(GM) == 1 and "ask the player whether" in text and "Fix this quietly" not in text


def test_server_instructions_cover_bare_tool_names(srv):
    from blades_mcp.server import INSTRUCTIONS
    assert "No such tool" in INSTRUCTIONS and "mcp__blades__<tool>" in INSTRUCTIONS
    text, err = srv.raw("get_state", section="nobody")
    assert err and GM in text


# ------------------------------------------------------------------ 3. XP
def test_playbook_why_must_cite_the_log(eng):
    with pytest.raises(RuleError, match="Ilaria playbook XP 1"):
        eng.session_end({"ilaria": {"playbook": 1, "why": "technical brilliance all night long"}}, waive=["threads"])
    eng.state["meta"]["seq"] = 4
    eng.session_end({"ilaria": {"playbook": 1, "why": "log #3: rigged the still to blow the door"}}, waive=["threads"])


def test_plain_playbook_over_log_needs_a_cited_event(eng):
    with pytest.raises(RuleError, match="Ilaria \\+2 playbook XP but the log shows 0"):
        eng.session_end({"ilaria": {"xp": 2, "why": "she was brilliant with the vials"}}, waive=["threads"])


def test_beliefs_why_must_match_the_journal(eng):
    fixed(eng, 4, 4, 4, 4).action_roll("ash", "prowl")
    eng.state["pending_consequences"] = []
    journal = "Ash climbs the counting house wall while the clerk sleeps over his ledgers."
    with pytest.raises(RuleError, match="beliefs XP: the why doesn't match"):
        eng.session_end({"ash": {"playbook": 1, "beliefs": 1, "why": "protected her sister from the warden"}},
                        waive=["threads", "missed_xp"], session_text=journal)
    eng.session_end({"ash": {"playbook": 1, "beliefs": 1, "why": "climbed the counting house to steal the ledgers"}},
                    waive=["threads", "missed_xp"], session_text=journal)


def test_phantom_protect_is_flagged(eng):
    with pytest.raises(RuleError, match="no protect was logged"):
        eng.session_end({"ash": {"beliefs": 1, "why": "protected Ilaria from the guard"}}, waive=["threads"])
    eng.add_consequence("ilaria", "the guard spots her")
    eng.protect_consequence("c1", None, "ash")
    eng.resolve_consequence("ash", "accept", ref="c1")
    eng.session_end({"ash": {"beliefs": 1, "why": "protected Ilaria from the guard"}}, waive=["threads"])


def test_under_award_and_overindulge_flagged(eng):
    eng.char("ilaria")["actions"]["tinker"] = 2
    for _ in range(3):
        fixed(eng, 4, 4).action_roll("ilaria", "tinker")
    eng.state["pending_consequences"] = []
    eng.state["session"]["overindulged"] = ["ilaria"]
    with pytest.raises(RuleError) as e:
        eng.session_end({"ilaria": {"playbook": 1}}, waive=["threads"])
    msg = str(e.value)
    assert "gets 1 for that trigger: the log supports playbook 2" in msg
    assert "Ilaria overindulged this session: vice_trauma 1" in msg
    eng.session_end({"ilaria": {"playbook": 2, "vice_trauma": 1}}, waive=["threads"])


def test_session_close_reminder_after_score_and_downtime(eng):
    eng.start_score("job", manual=[4])
    eng.payoff(coin=2, heat_profile="quiet", entanglement=False)
    if eng.state["phase"] == "downtime":
        eng.end_downtime()
    else:
        eng.start_downtime(upkeep=False)
        eng.end_downtime()
    assert eng.state["session"]["score_done"] and eng.state["session"]["downtime_done"]
    assert any("close the session now" in r for r in reminders.reminders(eng))
    assert "close it now" in (cchooks.session_close_due(eng.state) or "")
    eng.session_end({}, waive=["threads", "crew_xp", "missed_xp", "npc_facts", "new_names"])
    assert cchooks.session_close_due(eng.state) is None


# ------------------------------------------------------------------ 4. CLI journal fidelity (b4_hooks_1/2 regression)
def test_b4_dropped_prose_paragraphs_now_journaled():
    paras = json.loads((DATA / "b4_dropped_paras.json").read_text())
    prose = [p["text"] for p in paras["prose"]]
    assert len(prose) >= 40 and {p["run"] for p in paras["prose"]} == {"b4_hooks_1", "b4_hooks_2"}
    kept = cchooks.narrative(prose)
    assert kept == prose  # stress '5/9', 'hook' (the chain's hook), arrows: all story prose now
    lists = [p["text"] for p in paras["lists"]]
    assert cchooks.narrative(lists) == []  # stat blocks / option lists stay out


def test_prose_after_a_roll_fills_its_placeholder_not_a_new_entry(cli, tmp_path):
    cli.store.dice = FixedDice([4, 2, 5])
    code, out = cli("roll", "ash", "prowl")
    tr = cli.store.transcript_path("h")
    assert "narration pending" in tr.read_text()
    prose = ("Ash takes the gutter line over the counting house roof, and the slates hold. Below, the clerk's lamp "
             "swings once, and then the night is quiet again.")
    t = write_session(tmp_path / "s.jsonl", ("prompt", "go"), ("text", "m9", "\U0001F3B2 Ash · Prowl\n\n" + prose))
    cchooks.session_reader({"transcript_path": t}, "Stop")
    text = tr.read_text()
    assert "narration pending" not in text and "### Narration" not in text and prose in text


def test_two_pending_rolls_link_to_one_prose(cli, tmp_path):
    cli.store.dice = FixedDice([4, 2, 5, 3, 3])
    cli("roll", "ash", "prowl")
    cli("roll", "ilaria", "tinker", "--confirm", "zero_d")
    prose = ("Ash goes over the roof while Ilaria works the lock below; the tumblers fight her, and the roof slates "
             "creak under Ash, but the house sleeps on.")
    t = write_session(tmp_path / "s.jsonl", ("text", "m9", prose))
    cchooks.session_reader({"transcript_path": t}, "Stop")
    text = cli.store.transcript_path("h").read_text()
    assert "narration pending" not in text and "_(narrated with log #" in text and text.count(prose) == 1


# ------------------------------------------------------------------ 5. hygiene
def test_split_respects_parentheses():
    assert split_top("sleep vapour (second vial, dosed into Pip's gin), rope; lockpicks") == \
        ["sleep vapour (second vial, dosed into Pip's gin)", "rope", "lockpicks"]


def test_declared_parenthetical_is_one_item_and_drop(eng):
    eng.start_score("job", loads={"ilaria": "normal"}, manual=[4])
    r = eng.declare_item("ilaria", "sleep vapour (second vial, dosed into Pip's gin)", 1)
    assert r["item"].startswith("sleep vapour (")
    r = eng.declare_item("ilaria", "rope, lockpicks")
    assert len(r["items"]) == 2
    d = eng.drop_item("ilaria", "rope")
    assert d["dropped"].lower() == "rope"


def test_cli_loot_list_respects_parentheses(cli):
    cli("score", "start", "job", "--target", "x", "--tier", "1")
    code, text = cli("score", "payoff", "2", "--heat", "quiet", "--loot", "debtor files (31, red-dotted),Corve date")
    names = [a["name"] for a in cli.state()["assets"]]
    assert "debtor files (31, red-dotted)" in names and "Corve date" in names and "red-dotted)" not in names


def test_upkeep_detector_ignores_entanglement_fees(eng):
    eng.adjust("crew", "coin", delta=-2, reason='Rivals entanglement: Ash pays Old Marr a 2-coin "dock fee" by hand')
    assert not any(u.get("paid_manually") for u in eng.crew["upkeep"])
    eng.adjust("crew", "coin", delta=-1, reason="Weekly payment to Old Marr")
    assert any(u.get("paid_manually") == 1 for u in eng.crew["upkeep"])
    eng.adjust("crew", "coin", delta=-1, reason="Marr weekly payment")  # once per week
    assert any(u.get("paid_manually") == 1 for u in eng.crew["upkeep"])


@pytest.mark.parametrize("choice", ["trauma Haunted", "Haunted", "trauma: haunted", "Haunted (by Aldo)"])
def test_trauma_stored_bare(eng, choice):
    ch = eng.char("ilaria")
    ch["pending"] = [{"type": "trauma", "options": eng.cfg["trauma_conditions"]}]
    ch["traumas"] = []
    eng.choose_advance("ilaria", choice)
    assert ch["traumas"] == ["Haunted"]


def test_alias_short_forms(eng):
    al = build_aliases(eng.state)
    for short, fid in (("Master Crane", "ledger_house"), ("Crane", "ledger_house"), ("Marr", "rival_smugglers")):
        assert al.get(short, {}).get("id") == fid, short
    eng.state["aliases"] = al
    assert eng.resolve_entity("Master Crane") == ("faction", "ledger_house")


def test_lore_seed_skips_stat_tables(tmp_path):
    from blades_mcp.lore import campaign as lc
    from blades_mcp.store import CampaignStore
    from blades_mcp.importer import import_seed
    store = CampaignStore(tmp_path)
    import_seed(store, "lantern_tide", name="r")
    st = lc.open_lore(store, "r")
    lc.seed(st, lc.seed_files("lantern_tide_lore"), store.state_path("r"))
    ids = set(st.entities)
    for junk in ("name", "study", "tinker", "survey", "insight_1", "insight_2"):
        assert junk not in ids, junk
    assert lc.junk_name("Study ●") and lc.junk_name("Insight 1") and not lc.junk_name("Old Marr")


def test_lore_rule_only_with_lore():
    rule = (ROOT / "harness" / "lore-rule.md").read_text()
    assert "lore who" in rule
    for f in ("harness/gm-system.md", "harness/gm-system-cli.md", "harness/gm-system-cli-hooks.md", "play/CLAUDE.md",
              "play/.claude/skills/blades-gm/SKILL.md"):
        assert "lore who" not in (ROOT / f).read_text(), f
    assert "lore-rule:" in (ROOT / "harness" / "lore.just").read_text()
    assert cchooks.lore_rule() == rule.strip()
