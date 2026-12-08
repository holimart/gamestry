"""Claude Code hook scripts: fed sample hook JSON with a fake session transcript."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from blades_mcp import bcli, cchooks
from blades_mcp.dice import Dice
from blades_mcp.importer import import_seed
from blades_mcp.store import CampaignStore

PROSE = ("Ash moves through the counting house like a draft under a door. Brannock Hale, the new watchman, "
         "raises his lantern at the far stair, and Ash folds into the shadow of the rail. Brannock Hale turns "
         "half a second too late.")


@pytest.fixture
def camp(tmp_path, monkeypatch):
    monkeypatch.setenv("BLADES_CAMPAIGNS_DIR", str(tmp_path / "c"))
    monkeypatch.delenv("BLADES_CAMPAIGN", raising=False)
    monkeypatch.delenv("BLADES_FEATURES", raising=False)
    store = CampaignStore(tmp_path / "c", dice=Dice(seed=5))
    import_seed(store, "lantern_tide", name="h")
    return store


def session(path: Path, *events):
    """Append to a fake Claude Code session JSONL. Events: ('text', msg_id, str) | ('tool', msg_id, tool_id, cmd)
    | ('result', tool_id, output). ('text', str) / ('bash', cmd) are shorthands with a fresh message id."""
    with open(path, "a", encoding="utf-8") as f:
        for ev in events:
            if ev[0] == "result":
                f.write(json.dumps({"type": "user", "message": {"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": ev[1], "content": ev[2]}]}}) + "\n")
                continue
            if len(ev) == 2:
                ev = ("text", f"m{abs(hash(ev[1]))}", ev[1]) if ev[0] == "text" else ("tool", f"m{abs(hash(ev[1]))}", "t-" + ev[1], ev[1])
            block = {"type": "text", "text": ev[2]} if ev[0] == "text" else \
                {"type": "tool_use", "id": ev[2], "name": "Bash", "input": {"command": ev[3]}}
            f.write(json.dumps({"type": "assistant", "message": {"id": ev[1], "role": "assistant", "content": [block]}}) + "\n")
    return str(path)


def ctx(out):
    return (out.get("hookSpecificOutput") or {}).get("additionalContext", "")


def test_session_start_injects_brief_once(camp):
    out = cchooks.handle("session_start", {"session_id": "s1"})
    c = ctx(out)
    assert "Lantern Tide" in c and "Ash (Lurk): stress 4/9" in c and "ROLLS" in c
    assert out["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert cchooks.handle("prompt", {"session_id": "s1"}) == {}  # already injected this session
    assert "Lantern Tide" in ctx(cchooks.handle("prompt", {"session_id": "s2"}))


def _log(text):
    return int(text.split("journal: log #")[1].split()[0])


def test_prose_in_same_message_goes_to_that_roll(camp, tmp_path):
    code, out = bcli.run(["roll", "ash", "prowl"], store=camp)
    t = session(tmp_path / "s.jsonl", ("text", "m1", "Let me roll for Ash."), ("text", "m1", PROSE),
                ("tool", "m1", "tu1", "just roll ash prowl"))
    res = cchooks.handle("post_bash", {"transcript_path": t, "tool_use_id": "tu1",
                                       "tool_input": {"command": "just roll ash prowl"}, "tool_response": {"stdout": out}})
    tr = (camp.root / "h" / "transcript.md").read_text()
    head = tr.split(PROSE[:40])[0]
    assert f"(log #{_log(out)}," in head.split("###")[-1]          # inside the roll's own entry
    assert "narration pending" not in tr and "Let me roll" not in tr
    assert f"into the entry of log #{_log(out)}" in ctx(res) and "Brannock Hale" in ctx(res)
    cchooks.handle("post_bash", {"transcript_path": t, "tool_input": {"command": "just brief"}})
    assert (camp.root / "h" / "transcript.md").read_text().count(PROSE[:60]) == 1


def test_prose_after_result_goes_to_previous_roll(camp, tmp_path):
    code, out1 = bcli.run(["roll", "ash", "prowl"], store=camp)
    code, out2 = bcli.run(["roll", "ilaria", "study"], store=camp)
    t = session(tmp_path / "s.jsonl",
                ("tool", "m1", "tu1", "just roll ash prowl"), ("result", "tu1", out1),
                ("text", "m2", PROSE),                                   # after roll 1, before the next tool
                ("tool", "m3", "tu2", "just roll ilaria study"), ("result", "tu2", out2))
    cchooks.handle("post_bash", {"transcript_path": t, "tool_use_id": "tu2", "tool_input": {"command": "just roll ilaria study"},
                                 "tool_response": {"stdout": out2}})
    tr = (camp.root / "h" / "transcript.md").read_text()
    sec1 = [x for x in tr.split("### ") if f"(log #{_log(out1)}," in x][0]
    sec2 = [x for x in tr.split("### ") if f"(log #{_log(out2)}," in x][0]
    assert PROSE[:40] in sec1 and PROSE[:40] not in sec2 and "narration pending" in sec2


def test_ambiguous_prose_gets_its_own_entry(camp, tmp_path):
    code, out = bcli.run(["downtime", "batch", '[{"character":"ash","activity":"indulge"},'
                                              '{"character":"ilaria","activity":"indulge"}]'], store=camp)
    t = session(tmp_path / "s.jsonl", ("text", "m1", PROSE), ("tool", "m1", "tu1", "just downtime batch ..."))
    cchooks.handle("post_bash", {"transcript_path": t, "tool_use_id": "tu1", "tool_input": {"command": "just downtime batch"},
                                 "tool_response": {"stdout": out}})
    tr = (camp.root / "h" / "transcript.md").read_text()
    assert "### Narration <sub>" in tr and tr.count("narration pending") == 2   # not guessed into one of the two rolls


def test_prose_without_pending_roll_becomes_narration_entry(camp, tmp_path):
    t = session(tmp_path / "s.jsonl", ("text", "m1", PROSE))
    cchooks.handle("stop", {"transcript_path": t})
    tr = (camp.root / "h" / "transcript.md").read_text()
    assert "### Narration <sub>(log #" in tr and PROSE[:60] in tr


def test_unlogged_roll_flagged_and_queued(camp, tmp_path):
    bcli.run(["roll", "ash", "prowl", "--dice", "6,2,1"], store=camp)
    t = session(tmp_path / "s.jsonl",
                ("text", "Ash rolls [6, 2, 1] and makes it. Then Ilaria rolls [5, 3] for the lock, which no tool saw."))
    out = cchooks.handle("post_bash", {"transcript_path": t, "tool_input": {"command": "blades clock tick x 1"}})
    c = ctx(out)
    assert "Unlogged roll" in c and "[5, 3]" in c and "[6, 2, 1]" not in c
    code, text = bcli.run(["fortune", "1", "rain"], store=camp)  # queued note shown once in the next response
    assert "Unlogged roll" in text
    code, text = bcli.run(["fortune", "1", "rain"], store=camp)
    assert "Unlogged roll" not in text


def test_post_bash_ignores_other_commands(camp, tmp_path):
    t = session(tmp_path / "s.jsonl", ("text", PROSE))
    assert cchooks.handle("post_bash", {"transcript_path": t, "tool_input": {"command": "ls -la"}}) == {}
    assert not (camp.root / "h" / "transcript.md").exists() or PROSE[:60] not in (camp.root / "h" / "transcript.md").read_text()


def test_post_write_lints_hand_edit(camp):
    sp = camp.root / "h" / "state.json"
    st = json.loads(sp.read_text())
    st["characters"]["ash"]["stress"] = 11
    sp.write_text(json.dumps(st))
    out = cchooks.handle("post_write", {"tool_name": "Write", "tool_input": {"file_path": str(sp)}})
    c = ctx(out)
    assert "stress 11 -> 9" in c and out["hookSpecificOutput"]["hookEventName"] == "PostToolUse"
    assert json.loads(sp.read_text())["characters"]["ash"]["stress"] == 9
    assert cchooks.handle("post_write", {"tool_input": {"file_path": "/tmp/notes.md"}}) == {}


def test_hook_main_reads_stdin_and_never_fails(camp, tmp_path):
    exe = [sys.executable, "-m", "blades_mcp.cchooks"]
    r = subprocess.run(exe + ["session_start"], input=json.dumps({"session_id": "x"}), capture_output=True, text=True)
    assert r.returncode == 0 and "Lantern Tide" in json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
    r = subprocess.run(exe + ["post_bash"], input="not json", capture_output=True, text=True)
    assert r.returncode == 0 and "failed" in json.loads(r.stdout)["systemMessage"]


def test_settings_snippet_points_at_hook_script():
    root = Path(__file__).resolve().parents[1]
    s = json.loads((root / "hooks" / "settings.json").read_text())
    cmds = [h["command"] for ev in s["hooks"].values() for m in ev for h in m["hooks"]]
    assert all(c.startswith(str(root / "hooks" / "blades_hook.sh")) for c in cmds)
    assert {"SessionStart", "PostToolUse", "Stop"} <= set(s["hooks"])


def test_narrative_filter():
    paras = cchooks.narrative(["Let me check the state first, then roll for Ash and see what happens next here.",
                               "Ledger House falls: 4/8 -> 5/8. The clock moved and the hook mentions Kestrel.",
                               PROSE, "```\njust roll ash prowl\n```"])
    assert paras == [PROSE]
