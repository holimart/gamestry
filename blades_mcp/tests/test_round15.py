"""Round 15: the player's hands (roll guard, PC voice setting), table guard, OOC, and the table's tool bugs
(XP to attributes, session-close dry run, downtime bonus/aliases/passive heat, engagement breakdown + bonus,
load synonyms, ref abilities, explain / sheet / doctor / voice / guard / state --json)."""
import json

import pytest

from blades_mcp import agency, bcli, cchooks
from blades_mcp.canon import NarrationLog
from blades_mcp.canon.capture import OOC_RE, capture_prompt
from blades_mcp.dice import Dice, FixedDice
from blades_mcp.engine import RuleError
from blades_mcp.explain import explain, topics
from blades_mcp.importer import import_seed
from blades_mcp.store import CampaignStore
from conftest import fixed
from test_round11 import _clean_env
from test_round14 import ev_asst, ev_user, write_jsonl

WAIVE = ["threads", "crew_xp", "missed_xp", "npc_facts", "new_names", "pending", "phase"]


@pytest.fixture
def camp(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.setenv("BLADES_CAMPAIGNS_DIR", str(tmp_path / "table" / "campaigns"))
    monkeypatch.setenv("BLADES_CAMPAIGN", "lt")
    store = CampaignStore(tmp_path / "table" / "campaigns", dice=Dice(seed=3))
    import_seed(store, "lantern_tide", name="lt")
    return store


def cli(store, *args):
    return bcli.run(["-c", "lt", *args], store=store)


def transcript(tmp_path, prompt, prev_reply="", reply=""):
    evs = []
    if prev_reply:
        evs += [ev_user("earlier", "u0", "2026-12-16T10:00:00Z", pid="p0"),
                ev_asst([{"type": "text", "text": prev_reply}], "a0", "2026-12-16T10:00:05Z")]
    evs.append(ev_user(prompt, "u1", "2026-12-16T10:01:00Z", pid="p1"))
    if reply:
        evs.append(ev_asst([{"type": "text", "text": reply}], "a1", "2026-12-16T10:01:05Z"))
    return str(write_jsonl(tmp_path / "s.jsonl", evs))


# ------------------------------------------------------------------ 1. agency: what is a player-owned move
def test_dice_commands_kinds():
    k = lambda c: [m["kind"] for m in agency.dice_commands(c)]  # noqa: E731
    assert k("just roll ash prowl --pos risky") == ["action"]
    assert k("cd /t && just resist ash prowess") == ["resist"]
    assert k("just consequence ash accept") == ["resist"]
    assert k("just downtime ilaria indulge") == ["activity"]
    assert k("just fortune 2 does the guard notice") == []
    assert not agency.unpicked("just roll ash prowl --dice 4,5", "hmm", "")  # physical dice: the player rolled them
    assert k("just state") == [] and k("ls -la") == []


def test_authorized_by_named_action_or_confirmed_offer():
    assert not agency.unpicked("just roll ash prowl", "Ash prowls to the window, roll it", "")
    assert agency.unpicked("just roll ash prowl", "we go upstairs", "")
    offer = "| A | Prowl 3d risky |\n| B | Finesse 2d |\nWhich?"
    assert not agency.unpicked("just roll ash prowl", "A", offer)
    assert agency.unpicked("just roll ash prowl", "A", "")  # a bare letter without an offer names nothing
    assert not agency.unpicked("just resist ash prowess", "resist it", "")


def test_pc_speech_detects_quotes_but_not_the_players_own_line():
    names = ["Ash", "Ilaria"]
    reply = 'The door creaks. Ash leans in. "We were never here," Ash whispers.'
    assert agency.pc_speech([reply], names)
    assert not agency.pc_speech([reply], names, prompt='Ash says "We were never here"')
    assert not agency.pc_speech(['The Warden squints. "Have we met?" he asks Ash.'], names)


# ------------------------------------------------------------------ 2. hooks: roll guard + voice
def pre(tmp_path, cmd, prompt, prev=""):
    return cchooks.handle("pre_bash", {"tool_input": {"command": cmd}, "transcript_path": transcript(tmp_path, prompt, prev),
                                       "session_id": "S1", "hook_event_name": "PreToolUse"})


def test_roll_guard_blocks_unpicked_roll(tmp_path, camp):
    out = pre(tmp_path, "just roll ash prowl", "we go upstairs")
    hso = out["hookSpecificOutput"]
    assert hso["permissionDecision"] == "deny" and "Nothing was rolled" in hso["permissionDecisionReason"]
    assert pre(tmp_path, "just roll ash prowl", "Ash prowls, roll it") in ({}, None)


def test_roll_guard_warn_and_off(tmp_path, camp):
    cli(camp, "guard", "warn")
    assert not pre(tmp_path, "just roll ash prowl", "we go upstairs")
    assert any("before the player picked" in n for n in camp.load_recent("lt").get("pending_notes", []))
    cli(camp, "guard", "off")
    assert not pre(tmp_path, "just roll ash prowl", "we go upstairs")
    assert "guard: off" in cli(camp, "guard")[1]


def test_voice_setting_blocks_pc_quotes_only_when_off(tmp_path, camp):
    path = transcript(tmp_path, "Ash talks to the Warden", reply='"Not tonight," Ash says, and smiles.')
    stop = {"transcript_path": path, "session_id": "S1", "hook_event_name": "Stop"}
    assert cchooks.handle("stop", dict(stop)).get("decision") != "block"  # default: voice on
    assert "voice off" in cli(camp, "voice", "off")[1]
    out = cchooks.handle("stop", dict(stop))
    assert out["decision"] == "block" and "PC voice is OFF" in out["reason"]
    assert cchooks.handle("stop", {**stop, "stop_hook_active": True}).get("decision") != "block"
    cli(camp, "voice", "on")
    ctx = cchooks.brief_context(camp, "lt", False)
    assert "PC voice ON" in ctx and "Roll guard block" in ctx


def test_table_guard_outside_table(tmp_path, monkeypatch):
    monkeypatch.setenv("BLADES_TABLE_DIR", str(tmp_path / "table"))
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    out = cchooks.handle("table_guard", {"cwd": str(tmp_path), "session_id": "Z", "hook_event_name": "SessionStart"})
    assert "cd " + str(tmp_path / "table") in out["hookSpecificOutput"]["additionalContext"]
    post = {"cwd": str(tmp_path), "session_id": "Y", "hook_event_name": "PostToolUse",
            "tool_input": {"command": "just roll ash prowl"}}
    assert "hooks are OFF" in cchooks.handle("table_guard", dict(post))["hookSpecificOutput"]["additionalContext"]
    assert not cchooks.handle("table_guard", dict(post))  # once per 20 min
    inside = {**post, "cwd": str(tmp_path / "table"), "session_id": "X"}
    assert not cchooks.handle("table_guard", inside)


# ------------------------------------------------------------------ 3. OOC table talk stays out of canon
def test_ooc_prompt_not_captured_and_narr_ooc_excludes(tmp_path, camp):
    log = NarrationLog(camp.dir("lt"))
    log.init()
    assert OOC_RE.match("OOC: fix the dice tool") and OOC_RE.match("(dev) ...") and not OOC_RE.match("Ash develops")
    assert capture_prompt(log, {"prompt": "ooc can you fix the tool", "prompt_id": "q1", "session_id": "S"}) is None
    log.append("gm", "Marr wants twelve coin for the barge.", src={"type": "manual"})
    log.append("gm", "Baseline tests pass; checking the store.", src={"type": "manual"})
    bad = log.entries[-1]["id"]
    code, out = cli(camp, "narr", "ooc", bad, "--reason", "dev chat")
    assert code == 0 and "marked 1" in out
    log = NarrationLog(camp.dir("lt"))
    assert bad in log.excluded() and all(e["id"] != bad for e in log.canon_entries)
    assert "Baseline" not in cli(camp, "recall", "baseline tests store")[1]
    assert "store" not in " ".join(e["text"] for e in log.tail(5) if e["speaker"] == "gm")


# ------------------------------------------------------------------ 4. XP: triggers to attributes, dry run
def test_session_trigger_to_attribute_track(eng):
    fixed(eng, 4, 4, 4, 4).action_roll("ash", "prowl")
    eng.state["pending_consequences"] = []
    r = eng.session_end({"ash": {"playbook": 1, "heritage@insight": 1,
                                 "why": "slipped the patrol unseen; spoke for her family name at the gala"}},
                        waive=WAIVE)
    ash = eng.char("ash")
    assert ash["xp"]["insight"] == 1 and ash["xp"]["playbook"] == 3, r


def test_session_end_bad_trigger_shows_example(eng):
    with pytest.raises(RuleError, match="beliefs@insight"):
        eng.session_end({"ash": {"heroics": 1}}, waive=WAIVE)


def test_session_end_dry_run_applies_nothing(eng):
    n0 = eng.state["session"]["n"]
    r = eng.session_end({"ash": {"playbook": 1, "why": "slipped the patrol unseen"}}, waive=["threads"], dry_run=True)
    assert r["dry_run"] and "would_award" in r and isinstance(r["blockers"], list)
    assert eng.state["session"]["n"] == n0 and eng.char("ash")["xp"]["playbook"] == 2


def test_cli_xp_syntax_and_per_pc_why(camp):
    code, out = cli(camp, "advance", "session_end", "--xp", "ash=playbook:1+background:1@resolve",
                    "--why", "ash=slipped the patrol unseen; stood by her house", "--waive", ",".join(WAIVE),
                    "--dry-run")
    assert code == 0, out
    assert bcli.parse_xp("ash=beliefs:1@insight") == {"ash": {"beliefs@insight": 1}}


# ------------------------------------------------------------------ 5. downtime: bonus, aliases, passive heat
def test_downtime_bonus_dice_and_aliases(eng):
    eng.start_score("job", target_tier=1, manual=[4])
    eng.payoff(coin=4, heat_profile="quiet", entanglement_manual=[3, 4])
    fixed(eng, 2, 3, 6)
    r = eng.downtime_activity("ilaria", "project", clock="Still", clock_size=8, action="tinker", bonus_dice=1,
                              reason="Roslyn helps")
    assert r["activity"] == "long_term_project" and len(r["roll"]["dice"]) == eng.char("ilaria")["actions"]["tinker"] + 1
    r2 = eng.downtime_activity("ash", "action", description="visit Roslyn")
    assert r2["activity"] == "other"
    assert "passive heat" in json.dumps(eng.auto).lower() or "heat this downtime" in json.dumps(eng.auto).lower()


def test_passive_heat_is_announced(eng):
    eng.crew["heat"] = 4
    eng.start_downtime()
    text = json.dumps([eng.auto, getattr(eng, "warnings", [])])
    assert "passive heat -2" in text.lower()


def test_cli_downtime_custom_action(camp):
    cli(camp, "downtime", "start")
    code, out = cli(camp, "downtime", "ash", "action", "case", "the", "Ledger", "House")
    assert code == 0, out
    assert camp.load("lt")["downtime"]["actions"]["ash"]


# ------------------------------------------------------------------ 6. engagement: breakdown, friends, late bonus
def test_engagement_breakdown_and_unclaimed(eng):
    r = eng.start_score("job", target_tier=1, detail_bonus=1, manual=[2, 3])
    text = json.dumps(eng.auto)
    assert "Engagement pool" in text and "detail +1" in text and "--friends 1" in text, text


def test_engagement_friends_and_late_bonus(eng):
    eng.start_score("job", target_tier=1, help_bonus=1, manual=[2, 3])
    assert eng.state["score"]["position"] == "desperate"
    r = eng.engagement_bonus(1, "Roslyn's servants open the side door", manual=[6])
    assert r["position"] == "controlled" and eng.state["score"]["position"] == "controlled"
    fixed(eng, 4, 4, 4).action_roll("ash", "prowl")
    with pytest.raises(RuleError):
        eng.engagement_bonus(1, "too late", manual=[6])


def test_load_synonyms(eng):
    eng.start_score("job", target_tier=1, loads={"ash": "medium", "ilaria": "lite"}, manual=[4])
    lo = eng.state["score"]["loadout"]
    assert lo["ash"]["load"] == "normal" and lo["ilaria"]["load"] == "light"


def test_cli_score_bonus_and_friends(camp):
    code, out = cli(camp, "score", "start", "job", "--tier", "1", "--friends", "1", "--dice", "2,3")
    assert code == 0, out
    code, out = cli(camp, "score", "bonus", "1", "Kestrel's", "bouncers", "--dice", "6")
    assert code == 0 and "🎲" in out and "controlled" in out, out


# ------------------------------------------------------------------ 7. CLI: ref abilities, explain, sheet, json, doctor
def test_ref_ability_synonyms(camp):
    code, out = cli(camp, "ref", "abilities", "Lurk")
    assert code == 0 and "Infiltrator" in out, out
    code, out = cli(camp, "ref", "ability", "something on the side")
    assert code == 0 and "Little Something" in out, out


def test_explain_topics():
    assert "engagement" in topics()
    assert "FORTUNE roll" in explain("engagement", {})
    assert "playbook or an attribute".upper() in explain("xp", {}).upper()
    assert "retirement" in explain("stash", {}) and "resist" in explain("can i push resist", {}).lower()
    assert explain("passive heat", {"passive_heat_reduction": [{"name": "Hidden", "amount": 1}]}).count("Hidden -1")
    assert "Topics" in explain(None, {}) and "No topic" in explain("zzzz", {})
    assert "voice on|off" in explain("voice", {})


def test_sheet_state_json_and_doctor(camp, tmp_path, monkeypatch):
    code, out = cli(camp, "sheet", "ash")
    assert code == 0 and "Ash" in out and "stress" in out and "Prowess" in out
    code, out = cli(camp, "state", "--json")
    assert code == 0 and json.loads(out)["characters"]["ash"]["name"] == "Ash"
    monkeypatch.chdir(tmp_path)
    code, out = cli(camp, "doctor")
    assert "!! this shell is in" in out and "voice on" in out and "guard block" in out
    monkeypatch.chdir(tmp_path / "table")
    out = cli(camp, "doctor")[1]
    assert "OK running in the table dir" in out


def test_template_and_table_hooks_have_roll_guard():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    s = json.loads((root / "play" / ".claude" / "settings.json").read_text())
    assert "pre_bash" in json.dumps(s["hooks"]["PreToolUse"])
    assert "lore.just" in (root / "play" / "justfile").read_text()


# ------------------------------------------------------------------ 8. only a play launch saves the story
def test_dev_session_saves_nothing(tmp_path, camp, monkeypatch):
    log = NarrationLog(camp.dir("lt"))
    log.init()
    monkeypatch.delenv("BLADES_PLAY", raising=False)
    path = transcript(tmp_path, "fix the dice tool", reply="Patched the engine.")
    out = cchooks.handle("session_start", {"session_id": "D1", "hook_event_name": "SessionStart",
                                           "transcript_path": path})
    assert "NOT started with `just play`" in out["hookSpecificOutput"]["additionalContext"]
    cchooks.handle("prompt_lite", {"prompt": "fix the dice tool", "prompt_id": "p1", "session_id": "D1",
                                   "transcript_path": path, "hook_event_name": "UserPromptSubmit"})
    cchooks.handle("stop", {"transcript_path": path, "session_id": "D1", "hook_event_name": "Stop"})
    assert NarrationLog(camp.dir("lt")).entries == []
    monkeypatch.setenv("BLADES_PLAY", "1")
    cchooks.handle("prompt_lite", {"prompt": "we sneak in", "prompt_id": "p2", "session_id": "P1",
                                   "transcript_path": path, "hook_event_name": "UserPromptSubmit"})
    assert NarrationLog(camp.dir("lt")).entries[-1]["text"] == "we sneak in"
    root = __import__("pathlib").Path(__file__).resolve().parents[1]
    assert "BLADES_PLAY=1 claude" in (root / "harness" / "play.just").read_text()
    assert "BLADES_PLAY=1 claude" in (root / "harness" / "resume.sh").read_text()
