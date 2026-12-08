"""Round 8 (opt-in extras): enforcing Stop hook, ambient prompt hook, oracles, handoff, play template, style anchor."""
import asyncio
import json
import re
from pathlib import Path

import pytest

from blades_mcp import bcli, cchooks
from blades_mcp.dice import Dice
from blades_mcp.importer import import_seed
from blades_mcp.oracle import KINDS, oracle
from blades_mcp.server import build_server
from blades_mcp.store import CampaignStore

ROOT = Path(__file__).resolve().parents[1]
HOOK = str(ROOT / "hooks" / "blades_hook.sh")


@pytest.fixture
def camp(tmp_path, monkeypatch):
    monkeypatch.setenv("BLADES_CAMPAIGNS_DIR", str(tmp_path / "c"))
    for v in ("BLADES_CAMPAIGN", "BLADES_FEATURES", "BLADES_CLI_PREFIX", "BLADES_EXTRA_TOOLS"):
        monkeypatch.delenv(v, raising=False)
    store = CampaignStore(tmp_path / "c", dice=Dice(seed=5))
    import_seed(store, "lantern_tide", name="h")
    return store


def write_session(path: Path, *events):
    """('prompt', text) | ('text', mid, text) | ('tool', mid, tid, cmd) | ('result', tid, out)."""
    with open(path, "a", encoding="utf-8") as f:
        for ev in events:
            if ev[0] == "prompt":
                rec = {"type": "user", "message": {"role": "user", "content": ev[1]}}
            elif ev[0] == "result":
                rec = {"type": "user", "message": {"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": ev[1], "content": ev[2]}]}}
            elif ev[0] == "text":
                rec = {"type": "assistant", "message": {"id": ev[1], "content": [{"type": "text", "text": ev[2]}]}}
            else:
                rec = {"type": "assistant", "message": {"id": ev[1], "content": [
                    {"type": "tool_use", "id": ev[2], "name": "Bash", "input": {"command": ev[3]}}]}}
            f.write(json.dumps(rec) + "\n")
    return str(path)


# ------------------------------------------------------------------ 1. enforcing Stop
def test_stop_enforce_blocks_unlogged_dice_once(camp, tmp_path):
    t = write_session(tmp_path / "s.jsonl", ("prompt", "I sneak in"),
                      ("text", "m1", "Ash rolls [5, 3] and slips past the guard."))
    out = cchooks.handle("stop_enforce", {"transcript_path": t})
    assert out["decision"] == "block" and "[5, 3]" in out["reason"] and "just roll" in out["reason"]
    assert cchooks.handle("stop_enforce", {"transcript_path": t, "stop_hook_active": True}) == {}


def test_stop_enforce_roll_claim_without_roll(camp, tmp_path):
    t = write_session(tmp_path / "s.jsonl", ("prompt", "go"),
                      ("text", "m1", "Partial success: Ash gets the ledger but the stair creaks behind her."))
    out = cchooks.handle("stop_enforce", {"transcript_path": t})
    assert out["decision"] == "block" and "made no roll" in out["reason"]


def test_stop_enforce_pending_narration_this_turn(camp, tmp_path):
    code, res = bcli.run(["roll", "ash", "prowl"], store=camp)
    n = int(res.split("journal: log #")[1].split()[0])
    t = write_session(tmp_path / "s.jsonl", ("prompt", "go"), ("tool", "m1", "tu1", "just roll ash prowl"),
                      ("result", "tu1", res), ("text", "m2", "Done."))
    out = cchooks.handle("stop_enforce", {"transcript_path": t})
    assert out == {}  # round 10: fill-only findings never block; they come back on the next prompt
    nxt = cchooks.handle("prompt_ambient", {"prompt": "next"})["hookSpecificOutput"]["additionalContext"]
    assert f"fill narration for log #{n}" in nxt and nxt.startswith("[GM-only")


def test_stop_enforce_clean_turn_and_previous_turns_ignored(camp, tmp_path):
    code, res = bcli.run(["roll", "ash", "prowl", "--narr", "Ash goes over the roof, quick and quiet."], store=camp)
    t = write_session(tmp_path / "s.jsonl", ("prompt", "earlier"), ("text", "m0", "Ash rolls [2, 2] (old turn)."),
                      ("prompt", "go"), ("tool", "m1", "tu1", "just roll ash prowl"), ("result", "tu1", res),
                      ("text", "m2", "The roof tiles are slick, and the gulls scatter as she lands."))
    assert cchooks.handle("stop_enforce", {"transcript_path": t}) == {}


def test_stop_enforce_lint_error(camp, tmp_path):
    sp = camp.state_path("h")
    st = json.loads(sp.read_text())
    st["characters"]["ash"]["stress"] = 12
    sp.write_text(json.dumps(st, indent=2, ensure_ascii=False) + "\n")
    t = write_session(tmp_path / "s.jsonl", ("prompt", "go"), ("text", "m1", "Quiet night."))
    out = cchooks.handle("stop_enforce", {"transcript_path": t})
    assert out == {}
    assert any("stress = 12" in c for c in cchooks.take_next_context(camp, "h"))


# ------------------------------------------------------------------ 2. ambient prompt
def test_prompt_ambient_reports_changes(camp):
    first = cchooks.handle("prompt_ambient", {"prompt": "what now"})
    c = first["hookSpecificOutput"]["additionalContext"]
    assert c.startswith("[GM-only, never mention to the player] [blades now]") and "coin 3" in c and len(c) < 760
    bcli.run(["adjust", "crew", "coin", "+2", "tip"], store=camp)
    bcli.run(["clock", "tick", "Ledger House falls", "1"], store=camp)
    c = cchooks.handle("prompt_ambient", {"prompt": "next"})["hookSpecificOutput"]["additionalContext"]
    line = c.split("\n")[0]
    assert "crew coin 3->5" in line and "Ledger House falls 4/8->5/8" in line and len(line) <= 320
    assert c.count("\n- ") <= 2
    c = cchooks.handle("prompt_ambient", {"prompt": "again"})["hookSpecificOutput"]["additionalContext"]
    assert "no changes" in c


# ------------------------------------------------------------------ settings files
@pytest.mark.parametrize("fname,events", [
    ("settings-enforce.json", {"SessionStart", "UserPromptSubmit", "PostToolUse", "Stop"}),
    ("settings.json", {"SessionStart", "UserPromptSubmit", "PostToolUse", "Stop"}),
    ("settings-ambient.json", {"UserPromptSubmit"}),
    ("settings-full.json", {"SessionStart", "UserPromptSubmit", "PostToolUse", "Stop"}),
])
def test_settings_files(fname, events):
    s = json.loads((ROOT / "hooks" / fname).read_text())
    assert set(s["hooks"]) == events
    cmds = [h["command"] for ev in s["hooks"].values() for m in ev for h in m["hooks"]]
    assert all(c.startswith(HOOK + " ") and c.split()[-1] in cchooks.HANDLERS for c in cmds)
    if "Stop" in events and fname != "settings.json":
        assert any(c.endswith("stop_enforce") for c in cmds)
    if "UserPromptSubmit" in events:  # round 11: every variant delivers the quiet channel on each player message
        assert any(c.endswith(("prompt_lite", "prompt_ambient")) for c in cmds)


def test_existing_settings_unchanged():
    s = json.loads((ROOT / "hooks" / "settings.json").read_text())
    assert [h["command"].split()[-1] for h in s["hooks"]["Stop"][0]["hooks"]] == ["stop"]


# ------------------------------------------------------------------ 3. oracles
@pytest.mark.parametrize("kind", KINDS)
def test_oracle_kinds_seeded(camp, kind):
    a = oracle(kind, None, 3, Dice(seed=9), camp.load("h"))
    b = oracle(kind, None, 3, Dice(seed=9), camp.load("h"))
    assert a == b and len(a["options"]) == 3 and len(set(a["options"])) == 3


def test_oracle_subjects(camp):
    st = camp.load("h")
    assert oracle("complication", "desperate", 2, Dice(seed=1), st)["subject"] == "desperate"
    assert oracle("district", "silk", 3, Dice(seed=1), st)["subject"] == "silkshore"
    assert "merchant" in oracle("entanglement", "Ledger House", 2, Dice(seed=1), st)["subject"]
    with pytest.raises(ValueError):
        oracle("weather", None, 2, Dice(seed=1), st)


def test_oracle_cli_and_gated_mcp_tool(camp, monkeypatch):
    code, text = bcli.run(["oracle", "bargain", "--n", "2"], store=camp)
    assert code == 0 and text.startswith("oracle bargain:") and text.count("\n- ") == 2
    assert bcli.run(["oracle", "--help"], store=camp)[1].startswith("usage: blades oracle")
    names = {t.name for t in asyncio.run(build_server(camp).list_tools())}
    assert "oracle" not in names and "handoff" not in names            # off by default
    monkeypatch.setenv("BLADES_EXTRA_TOOLS", "oracle,handoff")
    srv = build_server(camp)
    names = {t.name for t in asyncio.run(srv.list_tools())}
    assert {"oracle", "handoff"} <= names
    res = asyncio.run(srv.call_tool("oracle", {"campaign": "h", "kind": "npc", "n": 2}))
    assert len(json.loads(res.content[0].text)["options"]) == 2


# ------------------------------------------------------------------ 5. handoff
def test_handoff(camp):
    bcli.run(["roll", "ash", "prowl", "--narr", "Ash drops onto the sill. The clerk sleeps over his ledgers. "
                                               "A moth bumps the lamp glass, again and again."], store=camp)
    code, text = bcli.run(["handoff"], store=camp)
    assert code == 0 and len(text) <= 1500
    assert text.startswith("# Previously on Lantern Tide") and "Ash: stress" in text and "Open threads:" in text
    assert "Last scene: Ash drops onto the sill." in text
    assert (camp.root / "h" / "handoff.md").read_text().strip() == text


# ------------------------------------------------------------------ 4. play template
def test_new_table_scaffold(tmp_path):
    from blades_mcp.table import new_table

    r = new_table(tmp_path / "table", seed="lantern_tide")
    d = Path(r["dir"])
    for f in ("CLAUDE.md", "justfile", ".claude/settings.json", ".claude/skills/blades-gm/SKILL.md",
              "campaigns/lantern_tide/state.json"):
        assert (d / f).exists(), f
    s = json.loads((d / ".claude" / "settings.json").read_text())
    assert s["env"]["BLADES_CAMPAIGNS_DIR"] == str(d / "campaigns") and s["env"]["BLADES_CAMPAIGN"] == "lantern_tide"
    assert "Bash(just *)" in s["permissions"]["allow"]
    cmds = [h["command"].split()[-1] for ev in s["hooks"].values() for m in ev for h in m["hooks"]]
    assert set(cmds) <= set(cchooks.HANDLERS) and "stop" in cmds and "prompt_lite" in cmds  # recommended (batch-4 tested) hook set
    skill = (d / ".claude" / "skills" / "blades-gm" / "SKILL.md").read_text()
    assert skill.startswith("---\nname: blades-gm\ndescription:")
    with pytest.raises(SystemExit):
        new_table(d)                                   # not empty, no --force
    r2 = new_table(tmp_path / "t2", from_campaign=str(d / "campaigns" / "lantern_tide"), name="copy")
    assert (Path(r2["dir"]) / "campaigns" / "copy" / "state.json").exists()


def test_play_justfile_imports_extras_and_skill_commands_exist():
    jf = (ROOT / "play" / "justfile").read_text()
    assert "harness/play.just" in jf and "harness/extras.just" in jf
    recipes = set(re.findall(r"^([a-z_-]+)(?: \*args)?:", (ROOT / "harness" / "play.just").read_text()
                             + (ROOT / "harness" / "extras.just").read_text(), re.M))
    skill = (ROOT / "play" / ".claude" / "skills" / "blades-gm" / "SKILL.md").read_text()
    for cmd in set(re.findall(r"`just ([a-z_-]+)", skill)):
        assert cmd in recipes, cmd


# ------------------------------------------------------------------ 6. style anchor
def test_style_anchor():
    text = (ROOT / "harness" / "style-anchor.md").read_text()
    parts = re.split(r"^## \d\. ", text, flags=re.M)[1:]
    assert len(parts) == 3
    for p in parts:
        assert 350 <= len(p) <= 900 and "|---|" in p and "?" in p
