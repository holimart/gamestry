"""Round 10: precision of the enforcement (batch-2 audit) + guards, typed notes, mechanics, policy, meta hygiene."""
import asyncio
import json
from pathlib import Path

import pytest

from blades_mcp import bcli, cchooks
from blades_mcp.dice import Dice, FixedDice
from blades_mcp.engine import new_session_names
from blades_mcp.errors import RuleError
from blades_mcp.importer import import_seed
from blades_mcp.reminders import pronoun_map
from blades_mcp.server import build_server
from blades_mcp.store import CampaignStore
from conftest import fixed

ROOT = Path(__file__).resolve().parents[1]
BLOCKS = json.loads((ROOT / "tests" / "data" / "stop_blocks_b2.json").read_text())
REQUIRED = "re-send your complete player-facing reply after fixing; do not mention this check to the player"


def _call(server, tool, args):
    try:
        r = asyncio.run(server.call_tool(tool, args))
    except Exception as e:  # ToolError in-process
        return str(e), True
    return "".join(getattr(b, "text", "") for b in r.content), bool(getattr(r, "isError", False))


def _clean_env(monkeypatch):
    for v in ("BLADES_CAMPAIGN", "BLADES_FEATURES", "BLADES_CLI_PREFIX", "BLADES_EXTRA_TOOLS"):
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
    call.server = s
    call.raw = lambda tool, **a: _call(s, tool, {"campaign": "r", **a})
    call.state = lambda: json.loads((tmp_path / "r" / "state.json").read_text())
    return call


@pytest.fixture
def cli(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    store = CampaignStore(tmp_path, dice=Dice(seed=3))
    import_seed(store, "lantern_tide", name="r")

    def run(*argv):
        return bcli.run(["-c", "r", *argv], store=store)
    run.store = store
    run.state = lambda: json.loads((tmp_path / "r" / "state.json").read_text())
    return run


@pytest.fixture
def camp(tmp_path, monkeypatch):
    monkeypatch.setenv("BLADES_CAMPAIGNS_DIR", str(tmp_path / "c"))
    _clean_env(monkeypatch)
    store = CampaignStore(tmp_path / "c", dice=Dice(seed=5))
    import_seed(store, "lantern_tide", name="h")
    return store


def turn(texts, cmds=(), outputs=()):
    return {"texts": list(texts), "cmds": list(cmds), "outputs": list(outputs)}


# ------------------------------------------------------------------ 1. Stop hook precision
@pytest.mark.parametrize("i", range(len(BLOCKS)))
def test_audit_false_positive_blocks_no_longer_block(camp, i):
    """Every Stop-hook block of the batch-2 runs (tests/data/stop_blocks_b2.json): consequence / payoff turns,
    recaps, pre-roll option tables and the push die are no longer blocks; fill/lint findings are context."""
    block, _ = cchooks.enforce_split(camp, "h", BLOCKS[i])
    assert block == [], (BLOCKS[i]["old_reason"], block)


@pytest.mark.parametrize("texts,cmds,outputs", [
    (["Ash takes the hit on the shoulder and stays on her feet. Partial success, but it costs."],
     ["just consequence ash prowess"], ["\U0001F3B2 ash resist prowess [3, 5] -> 5 ..."]),
    (["The payoff lands: 6 coin, and the Wardens rolled a 4 on the entanglement."], ["just score payoff --coin 6"], []),
    (["Ilaria shrugs it off: entanglement handled."], ["just entanglement"], []),
    (["Recap of the session so far: Ash rolled a 6 on the roof, a critical success, and Ilaria cleared 3 stress."], [], []),
    (["| Option | Cost |\n|---|---|\n| Push the roll for +1d | 2 stress |\n| Devil's bargain | Pell owes |\nWhich do you take?"], [], []),
    (["Ash pushes: the extra die shows [2], not enough."], ["just roll ash prowl --amend push_dice --confirm"],
     ["\U0001F3B2 ash prowl 4d [5, 1, 2, 2] -> 5 PARTIAL"]),
])
def test_stop_precision_set(camp, texts, cmds, outputs):
    block, _ = cchooks.enforce_split(camp, "h", turn(texts, cmds, outputs))
    assert block == []


def test_stop_still_blocks_real_problems(camp, tmp_path):
    from test_round8 import write_session

    t = write_session(tmp_path / "s.jsonl", ("prompt", "I climb"),
                      ("text", "m1", "Ash rolled a 6. Full success: she is over the wall."))
    out = cchooks.handle("stop_enforce", {"transcript_path": t})
    assert out["decision"] == "block" and REQUIRED in out["reason"]
    assert out["reason"].startswith(cchooks.GM_ONLY) and "made no roll" in out["reason"]
    block, _ = cchooks.enforce_split(camp, "h", turn(["The dice: [6, 3]. She makes it."], ["just status"]))
    assert block and "match no logged roll" in block[0]


def test_fill_only_is_context_on_next_prompt(camp, tmp_path):
    from test_round8 import write_session

    code, res = bcli.run(["roll", "ash", "prowl"], store=camp)
    n = int(res.split("journal: log #")[1].split()[0])
    t = write_session(tmp_path / "s.jsonl", ("prompt", "go"), ("tool", "m1", "tu1", "just roll ash prowl"),
                      ("result", "tu1", res), ("text", "m2", "The roof holds."))
    assert cchooks.handle("stop_enforce", {"transcript_path": t}) == {}
    assert any(f"#{n}" in x for x in camp.load_recent("h")["pending_notes"])
    ctx = cchooks.handle("prompt_ambient", {"prompt": "next"})["hookSpecificOutput"]["additionalContext"]
    assert ctx.startswith(cchooks.GM_ONLY) and f"fill narration for log #{n}" in ctx and "fix quietly" in ctx
    ctx2 = cchooks.handle("prompt_ambient", {"prompt": "again"})["hookSpecificOutput"]["additionalContext"]
    assert "fix quietly" not in ctx2  # shown once


def test_all_hook_context_is_gm_only(camp):
    out = cchooks._out("PostToolUse", "[blades hook] something")
    assert out["hookSpecificOutput"]["additionalContext"].startswith("[GM-only, never mention to the player]")
    assert cchooks._out("PostToolUse", "") == {}


# ------------------------------------------------------------------ 2. session-end gate precision
def test_new_names_multiword_only_no_ui_words_or_places(srv):
    st = srv.state()
    text = ("Resist Both options. How Ash moves. She meets Brannock Hale at the gate. Later Brannock Hale "
            "smiles. Accept Both. Resist Both. The Crows Foot boards creak in Crows Foot. Then Ash waits.\n"
            "Vane Oster speaks once.")
    names = new_session_names(st, text, [])
    assert names == ["Brannock Hale"]


def test_gate_waivers_and_placeholders(srv):
    srv.store.dice = FixedDice([4, 2, 1])
    srv("action_roll", character="ash", action="prowl")  # journaled with a placeholder
    text, err = srv.raw("advance", op="session_end", waive=["threads", "placeholders"])
    assert err and "[placeholders]" in text and "can't be waived" in text and "[thread:t7]" not in text
    ref = srv.state()["meta"]["seq"]
    out = srv("advance", op="session_end", waive=["threads", "missed_xp"], skip_narration=[str(ref)])
    assert srv.state()["session"]["n"] == 2 and any("waived item" in w for w in out["warnings"])


def test_gate_crew_xp_waiver_via_cli(cli):
    cli("score", "start", "job", "--dice", "4")
    cli("score", "payoff", "--coin", "2", "--tier", "2", "--heat-profile", "quiet")
    cli("downtime", "end")
    code, text = cli("advance", "session_end", "--waive", "threads")
    assert code != 0 and "[crew_xp]" in text and "--waive" in text
    refs = sorted(set(__import__("re").findall(r"#(\d+)", text.split("[placeholders]")[1].split("\n")[0])))
    code, text = cli("advance", "session_end", "--waive", "threads,crew_xp", "--skip-narration", ",".join(refs))
    assert code == 0, text


def test_attribute_xp_needs_desperate_roll(eng):
    with pytest.raises(RuleError, match="no desperate prowess roll"):
        eng.session_end({"ash": {"prowess": 1}}, waive=["threads"])
    eng.feat["auto_desperate_xp"] = False
    fixed(eng, 6, 1, 1).action_roll("ash", "prowl", position="desperate")
    with pytest.raises(RuleError, match=r"\[missed_xp\] Ash rolled prowl"):
        eng.session_end({"ash": {"prowess": 1}}, waive=["threads"])
    eng.session_end({"ash": {"prowess": 1}}, waive=["threads", "missed_xp"])
    assert eng.state["session"]["n"] == 2


def test_vice_xp_needs_struggle_and_harm_xp_needs_harm(eng):
    with pytest.raises(RuleError, match="vice_trauma XP needs a struggle"):
        eng.session_end({"ash": {"vice_trauma": 1}}, waive=["threads"])
    with pytest.raises(RuleError, match="no harm was logged"):
        eng.session_end({"ash": {"vice_trauma": 1, "why": "struggled with her craving while wounded"}},
                        waive=["threads"])
    eng.take_harm("ash", 1, "bruised", _accepted=True)
    eng.session_end({"ash": {"vice_trauma": 1, "why": "struggled with her craving while wounded"}}, waive=["threads"])
    assert eng.state["session"]["n"] == 2


def test_npc_facts_only_for_known_entities_named_twice(srv):
    srv("journal", text="Corin waits by the canal. Corin counts the coin twice and says nothing at all, which "
                        "is how Corin always bargains. Roslyn is mentioned once.")
    text, err = srv.raw("advance", op="session_end", waive=["threads"])
    assert err and "Corin was in this session's scenes" in text and "Roslyn" not in text
    srv("note", kind="fact", subject="corin", text="wants the ledger back")
    out = srv("advance", op="session_end", waive=["threads"])
    assert srv.state()["session"]["n"] == 2, out


# ------------------------------------------------------------------ 3. guards before the roll
def test_late_push_rejected_unless_confirm(cli):
    cli.store.dice = FixedDice([4, 2, 1, 5])
    assert cli("roll", "ash", "prowl")[0] == 0
    code, text = cli("roll", "ash", "prowl", "--amend", "push_dice")
    assert code != 0 and "declared BEFORE the roll" in text
    code, text = cli("roll", "ash", "prowl", "--amend", "push_dice", "--confirm")
    assert code == 0, text


def test_zero_d_guard_off_in_strict_feature(eng):
    eng.feat["roll_guard"] = False
    fixed(eng, 3, 2).action_roll("ash", "tinker", intent="pick the lock")
    assert any("0 tinker" in w for w in eng.warnings)


def test_consequence_type_picks_attribute_and_armor(srv):
    srv.store.dice = FixedDice([4, 2, 1])
    out = srv("action_roll", character="ash", action="prowl", consequence="Pell loses faith in her", harm_type="social")
    p = srv.state()["pending_consequences"][0]
    assert p["types"] == ["social"] and p["attribute"] == "resolve"
    assert any("resist Resolve" in c for c in out["choose"])
    text, err = srv.raw("consequence", op="add", character="ilaria", text="noticed", harm_type="sneaky")
    assert err and "Unknown consequence type" in text


def test_consequence_type_cli_alias(cli):
    cli.store.dice = FixedDice([4, 2, 1])
    cli("roll", "ash", "prowl")
    cli("adjust", "ash", "special_armor_used", "=false", "new day")
    code, text = cli("consequence", "add", "ash", "the", "patrol", "spots", "her", "--type", "detection")
    assert code == 0 and "Shadow special armor" in text


def test_menu_style_consequence_rejected(srv):
    srv.store.dice = FixedDice([4, 2, 1])
    text, err = srv.raw("action_roll", character="ash", action="prowl",
                        consequence="lose the ledger, or take level 2 harm")
    assert err and "menu of options" in text


# ------------------------------------------------------------------ 4. typed notes
def test_fact_resolves_existing_and_never_creates_factions(srv):
    n = len(srv.state()["factions"])
    out = srv("note", kind="fact", subject="nyelle", text="sells to the Wardens too")
    assert "factions.nyelle" in json.dumps(out)
    srv("note", kind="fact", subject="Mother Kestral", text="owes Ash a favour")  # typo -> Mother Kestrel
    assert "owes Ash a favour" in json.dumps(srv.state()["factions"])
    for junk in ("black red-cross ledger", "Both"):
        text, err = srv.raw("note", kind="fact", subject=junk, text="x")
        assert err and "note npc" in text
    assert len(srv.state()["factions"]) == n


def test_note_npc_place_asset(cli):
    assert cli("note", "npc", "Brannock Hale", "watchman, bad knee", "--pronouns", "he/him")[0] == 0
    assert cli("note", "place", "The Drowned Bell", "a canal tavern")[0] == 0
    assert cli("note", "asset", "Black ledger", "the real accounts")[0] == 0
    assert cli("note", "fact", "brannock", "takes bribes in rum")[0] == 0
    assert cli("note", "fact", "drowned bell", "Corin drinks here")[0] == 0
    assert cli("note", "fact", "black ledger", "coded in Iruvian")[0] == 0
    st = cli.state()
    npc = next(iter(st["npcs"].values()))
    assert npc["name"] == "Brannock Hale" and npc["facts"] == ["takes bribes in rum"]
    assert next(iter(st["places"].values()))["facts"] == ["Corin drinks here"]
    assert "coded in Iruvian" in st["assets"][-1]["notes"]
    assert pronoun_map(st)["Brannock Hale"] == "he/him"
    assert cli("note", "npc", "brannock hale", "limps")[0] == 0  # existing: a fact, not a duplicate
    assert len(cli.state()["npcs"]) == 1


# ------------------------------------------------------------------ 5. mechanics
def test_protect_moves_consequence(cli):
    cli.store.dice = FixedDice([4, 2, 1])
    cli("roll", "ash", "prowl", "--cons", "a club to the ribs", "--harm", "2")
    code, text = cli("consequence", "c1", "protect", "ilaria")
    assert code == 0 and "Ilaria protects Ash" in text.replace("ilaria", "Ilaria")
    p = cli.state()["pending_consequences"][0]
    assert p["character"] == "ilaria" and p["protected"]
    cli.store.dice = FixedDice([6])
    assert cli("consequence", "ilaria", "accept")[0] == 0
    st = cli.state()
    assert st["characters"]["ilaria"]["harm"]["2"] == ["a club to the ribs"] and st["characters"]["ash"]["harm"]["2"] == []


def test_comma_listed_items_count_separately(eng):
    eng.start_score("job", loads={"ash": "normal"}, manual=[4])
    r = eng.declare_item("ash", "Burglary Gear, Lantern, a pistol")
    assert len(r["items"]) == 3 and len(eng.state["score"]["loadout"]["ash"]["items"]) == 3
    eng.declare_item("ilaria", "Blowgun & darts, syringes")  # a listed item with a comma stays one item
    assert eng.state["score"]["loadout"]["ilaria"]["items"][-1]["name"] == "Blowgun & darts, syringes"


def test_every_batched_activity_gets_an_id(cli):
    cli("downtime", "start", "--no-upkeep")
    code, text = cli("downtime", "batch", json.dumps([
        {"character": "ash", "activity": "train", "track": "prowess"},
        {"character": "ilaria", "activity": "indulge", "manual_dice": [3]}]))
    assert code == 0, text
    refs = [l for l in text.splitlines() if l.startswith("journal:")][0]
    assert ".1" in refs and ".2" in refs


def test_upkeep_skips_manual_payment(srv):
    srv("adjust", target="crew", field="coin", delta=-1, reason="paid Old Marr his weekly cut early")
    coin = srv.state()["crew"]["coin"]
    out = srv("downtime", op="start")
    assert srv.state()["crew"]["coin"] == coin and "already paid 1 by hand" in json.dumps(out)


def test_harness_prompts_name_report_path_and_ban_meta():
    for f in ("harness/gm-system.md", "harness/gm-system-cli.md", "harness/gm-system-cli-hooks.md", "play/CLAUDE.md"):
        t = (ROOT / f).read_text()
        assert "`report.md` in the current working directory" in t and "Never discuss tools, hooks, checks" in t


# ------------------------------------------------------------------ 6. resist policy
def test_resist_policy_special_in_scope(srv):
    srv("configure", op="set", resist_policy={"ash": "special_if_in_scope_else_ask"})
    srv("adjust", target="ash", field="special_armor_used", value=False, reason="new day")
    srv.store.dice = FixedDice([4, 2, 1])
    out = srv("action_roll", character="ash", action="prowl", consequence="the patrol spots her", harm_type="detection")
    st = srv.state()
    assert st["pending_consequences"] == [] and st["characters"]["ash"]["armor"]["special_used"]
    assert "standing choice" in json.dumps(out)
    srv.store.dice = FixedDice([4, 2, 1])
    srv("action_roll", character="ash", action="prowl", consequence="a knife in the arm", harm=2)
    assert len(srv.state()["pending_consequences"]) == 1  # armor used / out of scope: ask


def test_resist_policy_default_ask_and_validation(srv):
    assert "ask" in json.dumps(srv("configure"))
    text, err = srv.raw("configure", op="set", resist_policy={"ash": "always"})
    assert err and "resist_policy is one of" in text


# ------------------------------------------------------------------ 7. ToolSearch line
def test_instructions_list_every_tool_in_one_select(srv, monkeypatch):
    line = srv.server.instructions.splitlines()[-1]
    names = [t.name for t in asyncio.run(srv.server.list_tools())]
    assert line.count("mcp__blades__") == len(names) == 24 and '"select:mcp__blades__' in line
    monkeypatch.setenv("BLADES_EXTRA_TOOLS", "oracle,handoff")
    assert "mcp__blades__oracle" in build_server(srv.store).instructions


# ------------------------------------------------------------------ oracle nudges
def test_oracle_nudges_flag(srv):
    out = srv("score", op="start", name="job", manual_dice=[4])
    assert "idea" not in out
    srv("score", op="abort", reason="test")
    srv("configure", op="set", flags={"oracle_nudges": True})
    out = srv("score", op="start", name="job2", manual_dice=[4])
    assert out["idea"].startswith("oracle (optional):")


def test_resist_policy_cli(cli):
    code, text = cli("configure", "--resist-policy", "ash=special_if_in_scope_else_ask")
    assert code == 0 and cli.state()["config"]["resist_policy"] == {"ash": "special_if_in_scope_else_ask"}
