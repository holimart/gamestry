"""Round 3 fixes from the C1/C2 playtests."""
from blades_mcp.engine import Engine
from blades_mcp.options import next_options
from blades_mcp.reminders import hooks, reminders
from blades_mcp.server import INSTRUCTIONS, option_labels
from conftest import fixed


# 1. dedupe + rotation
def test_hooks_not_repeated_within_window_and_rotate(eng):
    eng.feat.update(rotation_phases=["free_play", "downtime"], rotation_every=1)  # round-3 rotation (now opt-in)
    recent: dict = {}
    first = hooks(eng, "Ledger House counting house heist", recent=recent)
    second = hooks(eng, "Ledger House counting house heist", recent=recent)
    assert first and second
    assert not set(first) & set(second)
    assert any(h.startswith("[rotate") for h in first)
    # after the window passes, a hook may come back
    for _ in range(3):
        hooks(eng, "something unrelated about weather", recent=recent)
    again = hooks(eng, "Ledger House counting house heist", recent=recent)
    assert set(again) & {h for h in first if not h.startswith("[rotate")}


def test_rotation_surfaces_neglected_npcs(eng):
    eng.feat.update(rotation_phases=["free_play", "downtime"], rotation_every=1)  # round-3 rotation (now opt-in)
    recent: dict = {}
    seen = " ".join(" ".join(hooks(eng, "Ash", recent=recent)) for _ in range(30))
    for name in ("Mira", "Tam", "Aldo Fenn", "Roslyn"):
        assert name in seen


def test_reminders_deduped_unless_changed(eng):
    recent: dict = {}
    eng.char("ash")["stress"] = 7
    r1 = reminders(eng, recent=recent)
    assert any("Ash at 7/9" in r for r in r1)
    r2 = reminders(eng, recent=recent)
    assert not any("Ash at 7/9" in r for r in r2) and not any("Upkeep" in r for r in r2)
    eng.char("ash")["stress"] = 8  # changed -> shown again
    assert any("Ash at 8/9" in r for r in reminders(eng, recent=recent))


def test_call_specific_notes_always_shown(eng):
    recent: dict = {}
    eng.notes_for_gm.append("note X")
    reminders(eng, recent=recent)
    assert "note X" in reminders(eng, recent=recent)


# 2. compact next_options
def test_option_labels_are_short_strings_with_full_tool_names(eng):
    fixed(eng, 4, 1, 1)
    r = eng.action_roll("ash", "prowl")
    labels = option_labels(next_options(eng, r))
    assert all(isinstance(x, str) for x in labels)
    assert any("mcp__blades__consequence(character='ash', op='add'" in x for x in labels)
    eng.feat["consequence_consent"] = False  # the old one-call flow
    labels = option_labels(next_options(eng, r))
    assert any("mcp__blades__resist(character='ash', attribute='prowess')" in x for x in labels)
    assert sum(len(x) for x in labels) < 1500


# 3. per-item narration in batched downtime
def test_batch_accepts_narration(eng):
    eng.start_downtime(upkeep=False)
    out = fixed(eng, 3).downtime_batch([
        {"character": "ash", "activity": "indulge", "narration": "Cards at Kestrel's until dawn."},
        {"character": "ash", "activity": "train", "track": "prowess"},
    ])
    assert len(out) == 2
    assert eng.narrations[0] == {"title": "ash: indulge", "result": out[0], "text": "Cards at Kestrel's until dawn."}
    assert eng.narrations[1]["text"] is None  # round 4: kept so its dice (if any) still get journaled


# 4. coin message reflects the final total
def test_coin_message_after_extra_activity_and_boost(eng):
    eng.state["crew"]["coin"] = 6
    eng.start_downtime(upkeep=False)
    fixed(eng, 2, 2, 2, 2)
    eng.downtime_activity("ilaria", "train", track="insight")
    eng.downtime_activity("ilaria", "train", track="resolve")
    eng.downtime_activity("ilaria", "long_term_project", action="study", clock="ledger_house_falls", coin_spent=1)
    assert eng.state["crew"]["coin"] == 4
    msg = [a for a in eng.auto if "paid" in a and "extra activity" in a][-1]
    assert "coin 6->4" in msg and "+1d for 1 coin" in msg and "coin now 5" not in msg


# 5. pronouns
def test_seed_pronouns_and_hooks_show_them(eng):
    assert eng.state["factions"]["pell_ines"]["pronouns"].startswith("Pell he/him")
    assert eng.state["factions"]["captain_hask"]["pronouns"] == "she/her"
    h = hooks(eng, "Pell and Sister Ines")
    assert any("[Pell he/him; Sister Ines she/her]" in x for x in h)
    eng.faction("Lt. Corve", pronouns="he/him")
    assert eng.state["factions"]["lt_corve"]["pronouns"] == "he/him"


# 6. pre-action warnings
def test_warning_indulge_at_zero_stress(eng):
    eng.char("ash")["stress"] = 0
    eng.start_downtime(upkeep=False)
    labels = option_labels(next_options(eng))
    assert any("Ash has 0 stress: indulging now will overindulge" in x for x in labels)


def test_warning_high_stress_mentions_shadow(eng):
    eng.start_score("job", manual=[4])  # recharges Shadow
    eng.char("ash")["stress"] = 7
    labels = option_labels(next_options(eng))
    assert any("Ash 7/9" in x and "Shadow special armor is ready" in x for x in labels)
    r = fixed(eng, 2, 2, 2).action_roll("ash", "prowl")
    labels = option_labels(next_options(eng, r))
    assert any("the PLAYER picks resist/armor/accept (⚠ at 7/9" in x for x in labels)
    eng.feat["consequence_consent"] = False
    labels = option_labels(next_options(eng, r))
    assert any("resist in one call (⚠ at 7/9" in x for x in labels)


# 7. clock pacing
def test_clock_pacing_reminder(eng):
    eng.tick_clock("ledger_house_falls", 2)
    assert not any("Pacing" in r for r in reminders(eng))
    eng.tick_clock("ledger_house_falls", 3)
    assert any("Pacing: 'Ledger House falls' moved +4/8" in r for r in reminders(eng))
    eng.session_end({}, waive=["threads", "crew_xp", "missed_xp", "npc_facts", "new_names", "pending", "phase"])
    assert not any("Pacing" in r for r in reminders(eng))


def test_cohort_candidates_on_crew_advance(eng):
    eng.mark_crew_xp(6, "x")
    r = " ".join(reminders(eng))
    assert "Cohort candidates" in r and "Pell (Spirit Warden)" in r and "Pip Mott" in r


# 8. full tool names in instructions
def test_instructions_require_full_names():
    assert "mcp__blades__<tool>" in INSTRUCTIONS


def test_old_state_without_new_keys_still_loads(seed_state):
    seed_state["session"].pop("clock_ticks")
    for f in seed_state["factions"].values():
        f.pop("pronouns", None)
    eng = Engine(seed_state)
    eng.tick_clock("ledger_house_falls", 1)
    assert hooks(eng, "Pell") is not None
