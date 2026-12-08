"""Round 11: dice visibility, XP integrity, name matching, guards, consequence typing, MCP meta, lore merge."""
import asyncio
import json
import os
from pathlib import Path

import pytest

from blades_mcp import bcli, cchooks
from blades_mcp.dice import Dice, FixedDice
from blades_mcp.errors import RuleError
from blades_mcp.importer import import_seed
from blades_mcp.server import build_server, player_line
from blades_mcp.store import CampaignStore
from conftest import fixed
from test_round8 import write_session

ROOT = Path(__file__).resolve().parents[1]
GM = "[GM-only, never mention to the player]"


def _call(server, tool, args):
    try:
        r = asyncio.run(server.call_tool(tool, args))
    except Exception as e:  # ToolError in-process
        return str(e), True
    return "".join(getattr(b, "text", "") for b in r.content), bool(getattr(r, "is_error", False))


def _clean_env(monkeypatch):
    for v in ("BLADES_CAMPAIGN", "BLADES_FEATURES", "BLADES_CLI_PREFIX", "BLADES_EXTRA_TOOLS", "LORE_DIR",
              "LORE_INJECT_LAST_REPLY"):
        monkeypatch.delenv(v, raising=False)


@pytest.fixture
def srv(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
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
    return call


@pytest.fixture
def cli(tmp_path, monkeypatch):
    monkeypatch.setenv("BLADES_CAMPAIGNS_DIR", str(tmp_path / "c"))
    _clean_env(monkeypatch)
    store = CampaignStore(tmp_path / "c", dice=Dice(seed=3))
    import_seed(store, "lantern_tide", name="h")

    def run(*argv):
        return bcli.run(list(argv), store=store)
    run.store = store
    run.state = lambda: json.loads((tmp_path / "c" / "h" / "state.json").read_text())
    return run


# ------------------------------------------------------------------ 1. dice visibility
def test_cli_roll_output_starts_with_one_player_line(cli):
    cli.store.dice = FixedDice([4, 2, 6])
    code, text = cli("roll", "ash", "prowl", "--narr", "Ash takes the gutter line over the counting house roof.")
    first, rest = text.split("\n", 1)
    assert first == "\U0001F3B2 Ash · Prowl 3d (risky/standard) [4,2,6] → 6 success"
    assert "\U0001F3B2" not in rest  # exactly one player-facing line


@pytest.mark.parametrize("tool,args,dice,want", [
    ("fortune_roll", {"dice": 2, "reason": "does Corve act tonight?"}, [5, 3], "\U0001F3B2 Fortune 2d [5,3] → 5"),
    ("resist", {"character": "ash", "attribute": "prowess", "consequence": "a club blow"}, [3, 5],
     "\U0001F3B2 Ash resists with Prowess [3,5] → 1 stress"),
    ("group_action", {"leader": "ash", "action": "prowl", "participants": ["ash", "ilaria"]}, [6, 1, 1, 4, 2],
     "\U0001F3B2 Group Prowl led by Ash"),
])
def test_mcp_roll_responses_carry_show_player(srv, tool, args, dice, want):
    srv.store.dice = FixedDice(dice)
    out = srv(tool, **args)
    assert out["show_player"].startswith(want), out
    assert not out["result"].startswith("\U0001F3B2")


def test_consequence_resist_and_downtime_batch_lines(cli):
    cli.store.dice = FixedDice([4, 2, 1])
    cli("roll", "ash", "prowl", "--cons", "a club to the ribs", "--harm", "2", "--narr", "The guard swings low and hard.")
    cli.store.dice = FixedDice([5, 2])
    code, text = cli("consequence", "ash", "prowess")
    assert text.startswith("\U0001F3B2 Ash resists with Prowess [5,2] → 1 stress"), text
    cli("downtime", "start", "--no-upkeep")
    cli.store.dice = FixedDice([3, 6])
    code, text = cli("downtime", "batch", json.dumps([{"character": "ash", "activity": "indulge"},
                                                      {"character": "ilaria", "activity": "indulge"}]))
    first = text.split("\n")[0]
    assert first.startswith("\U0001F3B2 Ash · Indulge [3]") and "Ilaria · Indulge [6]" in first


def test_unshown_rolls_reported_on_next_prompt(cli, tmp_path):
    cli("roll", "ash", "prowl", "--narr", "Ash goes over the roof.")  # first check only sets the baseline
    path = write_session(tmp_path / "s.jsonl", ("prompt", "go"))
    assert cchooks.handle("prompt_lite", {"transcript_path": path}) == {}
    cli.store.dice = FixedDice([4, 2, 1])
    _, a = cli("roll", "ash", "prowl", "--narr", "Ash tests the gutter.")
    cli.store.dice = FixedDice([6, 5, 3])
    _, b = cli("roll", "ash", "finesse", "--confirm", "zero_d", "--narr", "She palms the key.")
    write_session(path, ("text", "m1", "🎲 Ash · Finesse 2d (risky/standard) [6,5] → 6 success\n\nShe palms it."))
    out = cchooks.handle("prompt_lite", {"transcript_path": path})
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert ctx.startswith(GM) and "never saw these rolls" in ctx and "[4, 2, 1]" in ctx and "[6, 5" not in ctx
    assert cchooks.handle("prompt_lite", {"transcript_path": path}) == {}  # cleared


def test_prompt_lite_delivers_next_context(camp_store):
    st = camp_store
    hs = cchooks._hook_state(st, "h")
    hs["next_context"] = ["fill narration for log #3"]
    cchooks._save_hook_state(st, "h", hs)
    out = cchooks.handle("prompt_lite", {})
    assert "fix quietly: fill narration for log #3" in out["hookSpecificOutput"]["additionalContext"]
    assert "next_context" not in cchooks._hook_state(st, "h")


@pytest.fixture
def camp_store(tmp_path, monkeypatch):
    monkeypatch.setenv("BLADES_CAMPAIGNS_DIR", str(tmp_path / "c"))
    _clean_env(monkeypatch)
    store = CampaignStore(tmp_path / "c", dice=Dice(seed=5))
    import_seed(store, "lantern_tide", name="h")
    return store


def test_journal_hook_keeps_prose_around_dice_line():
    para = ("🎲 Ash · Prowl 3d (risky/standard) [4,2,6] → 6 success\n"
            "Ash crosses the wet tiles like a rumour, and the watchman below never looks up from his pipe.")
    assert cchooks.narrative([para]) == [para.split("\n")[1]]


def test_prompts_carry_the_dice_rule():
    for f in ("harness/gm-system.md", "harness/gm-system-cli.md", "harness/gm-system-cli-hooks.md", "play/CLAUDE.md",
              "play/.claude/skills/blades-gm/SKILL.md"):
        t = (ROOT / f).read_text()
        assert "Copy each 🎲 line verbatim" in t and "lore who" not in t, f  # round 12: lore rule lives in lore-rule.md


def test_all_settings_deliver_quiet_channel():
    for f in ("settings.json", "settings-enforce.json", "settings-full.json", "settings-lore.json"):
        s = json.loads((ROOT / "hooks" / f).read_text())
        cmds = [h["command"].split()[-1] for m in s["hooks"]["UserPromptSubmit"] for h in m["hooks"]]
        assert set(cmds) & {"prompt_lite", "prompt_ambient", "lore_inject"}, f
        assert all(c in cchooks.HANDLERS for ev in s["hooks"].values() for m in ev
                   for c in [h["command"].split()[-1] for h in m["hooks"]])


# ------------------------------------------------------------------ 2. XP integrity
def test_xp_waiver_is_gone(eng):
    with pytest.raises(RuleError, match="XP checks can't be waived"):
        eng.session_end({"ash": {"vice_trauma": 1}}, waive=["threads", "xp"])


def test_top_level_why_and_unknown_args_rejected(srv):
    text, err = srv.raw("advance", op="session_end", characters_xp={"ash": {"vice_trauma": 1}, "why": "generous"})
    assert err and "belongs inside each PC" in text
    text, err = srv.raw("advance", op="session_end", characters_xp={"ash": {"vice_trauma": 1}}, why="generous")
    assert err and "why= goes inside each PC's entry" in text and GM in text
    text, err = srv.raw("advance", op="session_end", generous=True)
    assert err and "unknown argument(s) ['generous']" in text and GM in text


def test_playbook_relabel_needs_evidence(eng):
    with pytest.raises(RuleError, match=r"Ash \+2 playbook XP but the log shows 0"):
        eng.session_end({"ash": 2}, waive=["threads"])
    with pytest.raises(RuleError, match="Ash playbook XP 2"):
        eng.session_end({"ash": {"playbook": 2}}, waive=["threads"])
    fixed(eng, 4, 2, 1).action_roll("ash", "prowl")
    with pytest.raises(RuleError, match="Ash playbook XP 2: .* 1 prowl/finesse"):
        eng.session_end({"ash": {"playbook": 2}}, waive=["threads"])
    eng.session_end({"ash": {"playbook": 1}}, waive=["threads"])


def test_unknown_trigger_rejected(eng):
    with pytest.raises(RuleError, match="'trouble' is not an XP trigger"):
        eng.session_end({"ash": {"trouble": 1}}, waive=["threads"])


def test_xp_after_session_close_is_checked(cli):
    assert cli("advance", "session_end", "--crew-xp", "1", "--waive", "threads")[0] == 0
    code, text = cli("advance", "xp", "ash", "--track", "playbook", "--n", "2")
    assert code != 0 and "XP after session_end" in text
    code, text = cli("advance", "xp", "ash", "--track", "prowess", "--n", "1")
    assert code != 0 and "no desperate prowess roll" in text
    code, text = cli("adjust", "crew", "xp", "+2", "trouble")
    assert code != 0 and "Crew XP after session_end" in text
    code, text = cli("advance", "xp", "ash", "--track", "playbook", "--n", "1", "--why", "log #1: talked her way past the clerk")
    assert code == 0, text


def test_missed_triggers_flagged(eng):
    fixed(eng, 4, 2, 1).action_roll("ash", "prowl")
    fixed(eng, 4, 2, 1).action_roll("ash", "prowl")
    with pytest.raises(RuleError, match=r"\[missed_xp\] Ash rolled prowl/finesse 2x"):
        eng.session_end({}, waive=["threads"])
    eng.session_end({"ash": {"playbook": 2}}, waive=["threads"])


# ------------------------------------------------------------------ 3. names across gate, notes, factions
def test_note_fact_resolves_leader_aliases(srv):
    out = srv("note", kind="fact", subject="Old Marr", text="has a watcher on the quay")
    assert srv.state()["aliases"]["Old Marr"] == {"kind": "faction", "id": "rival_smugglers"}
    assert "rival_smugglers" in json.dumps(out)
    out = srv("note", kind="fact", subject="Master Oswin Crane", text="wants the black book back")
    assert "ledger_house" in json.dumps(out)
    srv("note", kind="fact", subject="Crane", text="moved his ledgers")
    assert "moved his ledgers" in json.dumps(srv.state()["factions"]["ledger_house"])
    srv("note", kind="npc", subject="Old Marr", text="limps since the fire")
    assert srv.state()["npcs"] == {}  # no duplicate NPC beside the faction


def test_faction_tool_refuses_unknown_names(srv):
    n = len(srv.state()["factions"])
    text, err = srv.raw("faction", name="Veldren", fact="sells vapour")
    assert err and "create=true" in text and "note npc" in text
    srv("faction", name="Old Marr", delta=-1, reason="the crew stopped paying")
    assert srv.state()["factions"]["rival_smugglers"]["status"] == -2 and len(srv.state()["factions"]) == n
    srv("faction", name="Iron Gulls", create=True, label="new rivals")
    assert len(srv.state()["factions"]) == n + 1


def test_gate_counts_faction_facts_and_skips_option_lists(srv):
    srv("journal", text="Corin leans on the bar. Corin wants his cut, and Corin means to have it tonight.\n"
                        "- Darmot could help (option)\n- Darmot owes you\n| Darmot | ally |")
    text, err = srv.raw("advance", op="session_end", waive=["threads"])
    assert err and "Corin was in this session's scenes" in text and "Darmot" not in text
    srv("faction", name="Corin", fact="wants his cut tonight")
    srv("advance", op="session_end", waive=["threads"])
    assert srv.state()["session"]["n"] == 2


def test_gate_catches_role_title_npcs(srv):
    srv("journal", text="At the gate Sgt. Hale waves them through. Later Hale counts the coin while Clerk Dunmore "
                        "writes it down, and Dunmore does not look up once.")
    text, err = srv.raw("advance", op="session_end", waive=["threads"])
    assert err and "'Sgt. Hale'" in text and "'Clerk Dunmore'" in text


def test_gate_flags_thread_with_completed_clock(srv):
    srv("note", kind="thread", text="Find the Ledger House source before they find ours")
    srv("clock", op="create", clock="Ledger House source", size=4)
    srv("clock", op="complete", clock="Ledger House source")
    text, err = srv.raw("advance", op="session_end", waive=["npc_facts"])
    assert err and "its clock 'Ledger House source' completed" in text


# ------------------------------------------------------------------ 4. guards
def test_engagement_override_guarded(srv):
    srv("score", op="start", name="job", target_tier=1, manual_dice=[2])
    text, err = srv.raw("score", op="position", position="risky")
    assert err and "engagement roll set the start at desperate" in text and GM in text
    srv("score", op="position", position="risky", confirm="engagement")
    assert srv.state()["score"]["position"] == "risky"


def test_zero_d_guard_keys_on_action_not_reason(eng):
    with pytest.raises(RuleError, match="0 sway.*consort 1"):
        fixed(eng, 3, 2).action_roll("ash", "sway", reason="plant false info on the Ledger House spy")
    eng.char("ash")["actions"]["consort"] = 0
    fixed(eng, 3, 2).action_roll("ash", "sway")  # no rated sibling: warning only
    assert any("0 sway" in w for w in eng.warnings)


def test_preemptive_confirm_does_not_cover_crit(srv):
    srv("score", op="start", name="job", manual_dice=[4])
    srv.store.dice = FixedDice([6, 6, 1])
    srv("action_roll", character="ash", action="prowl")
    srv.store.dice = FixedDice([4, 2])
    text, err = srv.raw("action_roll", character="ash", action="finesse", effect="great", confirm=True)
    assert err and "crit's +1 effect" in text
    out = srv("action_roll", character="ash", action="finesse", effect="great", confirm=True)  # re-sent after
    assert any("confirmed" in w for w in out["warnings"])


def test_confirm_naming_the_kind_works_first_time(eng):
    eng.start_score("job", manual=[4])
    fixed(eng, 6, 6, 1).action_roll("ash", "prowl")
    with pytest.raises(RuleError, match="confirm='crit'"):
        fixed(eng, 4, 2).action_roll("ash", "finesse", effect="great", confirm=True)
    fixed(eng, 4, 2).action_roll("ash", "finesse", effect="great", confirm="crit")


def test_reroll_after_undo_detected(cli):
    cli.store.dice = FixedDice([2, 1, 1])
    cli("roll", "ash", "prowl", "--narr", "Ash slips on the tiles.")
    cli("undo")
    cli.store.dice = FixedDice([6, 5, 4])
    code, text = cli("roll", "ash", "prowl", "--narr", "Ash tries the roof again.")
    assert code == 0 and "Re-roll after undo" in text
    assert any(e.get("type") == "reroll_after_undo" for e in cli.store.read_log("h"))
    assert any("Re-roll after undo" in c for c in cchooks._hook_state(cli.store, "h")["next_context"])


def test_unquiet_dead_has_no_invented_option():
    from blades_mcp.data import load

    ent = load("entanglements")
    choices = " | ".join(ent["mechanics"]["Unquiet Dead"]["choices"])
    assert "+1 stress" not in choices and "level 1 harm" not in choices
    assert ent["table"]["heat 0-3"] == {"1-3": ["Gang Trouble", "The Usual Suspects"], "4-5": ["Rivals", "Unquiet Dead"],
                                        "6": ["Cooperation"]}
    assert load("rules")["entanglement_dice"] == "raw"  # house rule: wanted 0 = 2d keep lowest


# ------------------------------------------------------------------ 5. consequence typing
def test_detection_offers_prowess_or_insight(srv):
    srv.store.dice = FixedDice([4, 2, 1])
    out = srv("action_roll", character="ilaria", action="tinker", consequence="the patrol spots her",
              harm_type="detection")
    choose = " | ".join(out["choose"])
    assert "resist Prowess" in choose and "resist Insight" in choose
    assert "ask which" in choose


def test_vapour_types_as_poison_and_offers_fortitude(srv):
    srv("adjust", target="ilaria", field="special_armor_used", value=False, reason="new day")
    srv.store.dice = FixedDice([4, 2])
    out = srv("action_roll", character="ilaria", action="tinker", consequence="her own sleep vapour blows back",
              harm=2, harm_type="physical")
    p = srv.state()["pending_consequences"][0]
    assert "poison" in p["types"] and any("Fortitude special armor" in c for c in out["choose"])


# ------------------------------------------------------------------ 6. MCP meta
def test_mcp_errors_and_gate_are_gm_only(srv):
    text, err = srv.raw("advance", op="session_end")
    assert err and GM in text and "say nothing about it to the player" in text
    ins = build_server(srv.store).instructions
    assert "TABLE TALK STAYS IN THE FICTION" in ins and "🎲 line verbatim" in ins


def test_cli_errors_stay_plain(cli):
    code, text = cli("advance", "session_end")
    assert code != 0 and GM not in text


# ------------------------------------------------------------------ 7. lore add-on
def test_lore_cli_seed_and_lookup(cli):
    code, text = cli("lore", "seed")
    stats = json.loads(text)
    assert code == 0 and stats["seed_facts"] > 50
    code, text = cli("lore", "who", "Old Marr")
    assert code == 0 and "Rival smugglers" in text and "Ledger House spy" in text
    code, text = cli("lore", "who", "Celene")
    assert "late wife" in text
    code, text = cli("lore", "conflicts")
    assert code == 0
    assert (cli.store.dir("h") / "lore" / "entities.json").exists()


def test_lore_mcp_tools_only_with_extra(srv, monkeypatch):
    names = [t.name for t in asyncio.run(build_server(srv.store).list_tools())]
    assert not any(n.startswith("lore_") for n in names)
    monkeypatch.setenv("BLADES_EXTRA_TOOLS", "lore")
    monkeypatch.setenv("BLADES_CAMPAIGN", "r")
    s = build_server(srv.store)
    names = [t.name for t in asyncio.run(s.list_tools())]
    assert "lore_who" in names and "mcp__blades__lore_who" in s.instructions and "once per scene" in s.instructions
    from blades_mcp.lore import campaign as lc

    lc.seed(lc.open_lore(srv.store, "r"), lc.seed_files("lantern_tide"), srv.store.state_path("r"))
    text, err = _call(s, "lore_who", {"name": "Master Oswin Crane"})
    assert not err and "charity tonic" in text


def test_lore_inject_only_player_named(cli, tmp_path):
    cli("lore", "seed")
    path = write_session(tmp_path / "s.jsonl", ("prompt", "x"), ("text", "m1", "Pell waits at the quay."))
    out = cchooks.handle("lore_inject", {"prompt": "We go and see Old Marr.", "transcript_path": path})
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert ctx.startswith(GM) and "Old Marr" in ctx and "## Pell" not in ctx
    assert cchooks.handle("lore_inject", {"prompt": "We wait.", "transcript_path": path}) == {}


def test_lore_just_and_settings():
    j = (ROOT / "harness" / "lore.just").read_text()
    assert "lore *args:" in j and "lore who" in j
    s = json.loads((ROOT / "hooks" / "settings-lore.json").read_text())
    assert s["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"].endswith("lore_inject")


def test_player_line_empty_without_dice():
    assert player_line({"character": "ash", "activity": "train"}, {}) == ""
