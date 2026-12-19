"""Start the real server over stdio with the MCP client SDK and drive a few tools."""
import json
import os
import sys
from pathlib import Path

import anyio
import pytest

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

ROOT = Path(__file__).resolve().parents[1]


def payload(res):
    """Structured content if present, else parse the text block."""
    if getattr(res, "structured_content", None) or getattr(res, "structuredContent", None):
        sc = getattr(res, "structured_content", None) or res.structuredContent
        return sc.get("result", sc) if set(sc) == {"result"} else sc
    return json.loads(res.content[0].text)


def is_error(res):
    return bool(getattr(res, "is_error", None) or getattr(res, "isError", None))


async def _session_run(data_dir: Path):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "blades_mcp.cli", "--campaigns-dir", str(data_dir), "serve"],
        env={"BLADES_SEED": "7", "BLADES_VERBOSITY": "full", "BLADES_STORAGE": os.environ.get("BLADES_STORAGE", "files")},
        cwd=str(ROOT),
    )
    out = {}
    C = {"campaign": "smoke"}
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as s:
            await s.initialize()
            tools = await s.list_tools()
            out["tools"] = sorted(t.name for t in tools.tools)
            r = await s.call_tool("create_campaign", {**C, "seed": "lantern_tide"})
            assert not is_error(r), r
            out["brief"] = payload(await s.call_tool("session_brief", {**C, "checklist": True}))
            out["ash"] = payload(await s.call_tool("get_state", {**C, "section": "ash"}))["state"]
            out["roll"] = payload(await s.call_tool("action_roll", {
                **C, "character": "ash", "action": "prowl", "position": "risky", "push": "dice",
                "devils_bargain": "Marr's boy sees her", "manual_dice": [2, 4, 3, 1, 1],
                "reason": "sneak past the enforcers",
                "narration": "Ash slides along the wet tiles above the counting house."}))
            out["amend"] = payload(await s.call_tool("action_roll", {**C, "character": "ash", "action": "prowl",
                                                                     "amend_last": "push_effect", "confirm": "late_push"}))
            r = await s.call_tool("action_roll", {**C, "character": "nobody", "action": "prowl"})
            out["err"] = (is_error(r), r.content[0].text)
            out["start"] = payload(await s.call_tool("score", {**C, "op": "start", "name": "Counting house",
                                                               "target": "Ledger House counting house", "target_tier": 2,
                                                               "loads": {"ash": "light", "ilaria": "light"},
                                                               "manual_dice": [5, 6]}))
            out["payoff"] = payload(await s.call_tool("score", {**C, "op": "payoff", "coin": 4, "heat_profile": "quiet",
                                                                "entanglement_dice": [3, 4],
                                                                "narration": "They row home with the ledgers."}))
            out["dt"] = payload(await s.call_tool("downtime", {**C, "op": "activities", "activities": [
                {"character": "ash", "activity": "train", "track": "prowess",
                 "narration": "Ash runs the rooftops of Silkshore until her legs shake."},
                {"character": "ilaria", "activity": "long_term_project", "action": "study",
                 "clock": "ilaria_publish_the_proof", "manual_dice": [6]}]}))
            out["journal"] = payload(await s.call_tool("journal", {**C, "title": "Pell", "text": "Pell goes white at Corve's name."}))
            out["clock"] = payload(await s.call_tool("clock", {**C, "op": "tick", "clock": "ledger_house_falls", "n": 2,
                                                               "reason": "trial evidence"}))
            out["undo"] = payload(await s.call_tool("undo_last", C))
            out["export"] = payload(await s.call_tool("export_status", C))
            t = await s.call_tool("fortune_roll", {**C, "dice": 2, "reason": "rain?", "verbosity": "terse"})
            out["terse"] = t.content[0].text
    return out


def test_mcp_stdio_smoke(tmp_path):
    out = anyio.run(_session_run, tmp_path)
    for t in ("session_brief", "journal", "get_state", "get_options", "action_roll", "resist", "score", "downtime",
              "clock", "advance", "note", "undo_last", "reference", "export_status", "create_campaign"):
        assert t in out["tools"]
    assert "Lantern Tide" in out["brief"]["brief"] and out["brief"]["checklist"]
    assert out["ash"]["stress"] == 4 and out["ash"]["attributes"]["prowess"] == 2

    roll = out["roll"]
    assert roll["result"]["pool"] == 5 and roll["result"]["outcome"] == "partial"
    assert roll["changed"]["characters.ash.stress"] == [4, 6]
    assert any("devil's bargain" in w for w in roll["warnings"])     # soft rule: applied + warned
    for key in ("auto_applied", "reminders", "hooks", "next_options"):
        assert key in roll
    assert roll["journal"]["log_ref"] >= 1
    assert out["amend"]["result"]["effect"] == "great" and out["amend"]["warnings"]
    assert out["err"][0] and "No character" in out["err"][1]          # nonsense input stays a hard error

    assert out["start"]["result"]["modifiers"] == {"base": 1, "tier gap": -1}
    pay = out["payoff"]
    assert pay["result"]["entanglement"]["result"] == 3
    assert any("Upkeep" in a for a in pay["auto_applied"]) and any("Passive heat" in a for a in pay["auto_applied"])
    assert pay["phase"] == "downtime"
    assert [r["activity"] for r in out["dt"]["result"]] == ["train", "long_term_project"]
    assert out["clock"]["result"]["filled"] == 6
    assert out["undo"]["changed"]["clocks.ledger_house_falls.filled"] == [6, 4]

    # the JSON on disk
    st = json.loads((tmp_path / "smoke" / "state.json").read_text())
    assert st["characters"]["ash"]["stress"] == 8  # push 2 + late push 2
    assert st["clocks"]["ledger_house_falls"]["filled"] == 4
    assert st["clocks"]["ilaria_publish_the_proof"]["filled"] == 6
    log = [json.loads(l) for l in (tmp_path / "smoke" / "log.jsonl").read_text().splitlines()]
    types = [e["type"] for e in log]
    for t in ("action_roll", "amend_roll", "engagement_roll", "payoff", "upkeep", "entanglement", "journal", "undo"):
        assert t in types
    roll_ev = next(e for e in log if e["type"] == "action_roll")
    assert roll_ev["dice"] == [2, 4, 3, 1, 1] and roll_ev["reason"] == "sneak past the enforcers"
    assert any(e.get("warnings") for e in log)
    transcript = (tmp_path / "smoke" / "transcript.md").read_text()
    assert "Ash slides along the wet tiles" in transcript and "ash prowl 5d [2, 4, 3, 1, 1]" in transcript
    assert "Pell goes white" in transcript and "entanglement [3, 4]" in transcript
    assert "Ash runs the rooftops" in transcript and out["dt"]["journal"]
    assert all(isinstance(o, str) for o in roll["next_options"])
    assert (tmp_path / "smoke" / "recent.json").exists()
    assert (tmp_path / "smoke" / "status.md").exists()
    terse = json.loads(out["terse"])
    assert terse["show_player"].startswith("\U0001F3B2 Fortune 2d") and terse["result"].startswith("fortune 2d") and "changed" not in terse and len(out["terse"]) < 1000
