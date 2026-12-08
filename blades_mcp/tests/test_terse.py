"""Token-cost cuts: terse responses (default), one-call roll + consequence, terse session_brief."""
import asyncio
import json

import minisession
from blades_mcp.dice import Dice, FixedDice
from blades_mcp.importer import import_seed
from blades_mcp.server import build_server
from blades_mcp.store import CampaignStore


def _server(tmp_path, dice=None, name="t"):
    store = CampaignStore(tmp_path, dice=dice or Dice(seed=3))
    import_seed(store, "lantern_tide", name=name)
    return build_server(store)


def _text(server, tool, args):
    res = asyncio.run(server.call_tool(tool, args))
    return res.content[0].text


def test_minisession_terse_average_under_800(tmp_path, capsys):
    full = minisession.run(tmp_path / "full", "full")
    terse = minisession.run(tmp_path / "terse", "terse")
    avg_full = sum(n for _, n in full) / len(full)
    avg_terse = sum(n for _, n in terse) / len(terse)
    with capsys.disabled():
        print(f"\nmini session avg response chars: full {avg_full:.0f} -> terse {avg_terse:.0f}")
    assert avg_terse < 800
    assert avg_terse < avg_full / 2


def test_typical_action_roll_terse_under_1000(tmp_path):
    s = _server(tmp_path)
    _text(s, "score", {"campaign": "t", "op": "start", "name": "job", "target": "Ledger House", "target_tier": 2,
                       "loads": {"ash": "light"}})
    t = _text(s, "action_roll", {"campaign": "t", "character": "ash", "action": "prowl", "reason": "over the roof",
                                 "narration": "Ash crosses the wet tiles."})
    assert len(t) < 1000
    out = json.loads(t)
    assert "changed" not in out and out["result"].startswith("ash prowl") and out["show_player"].startswith("\U0001F3B2 Ash · Prowl")
    assert out["journal"].startswith("log #")


def test_full_mode_keeps_changed_and_log_keeps_changes(tmp_path):
    s = _server(tmp_path)
    full = json.loads(_text(s, "adjust", {"campaign": "t", "target": "crew", "field": "coin", "delta": 1,
                                          "reason": "tip", "verbosity": "full"}))
    assert full["changed"]["crew.coin"] == [3, 4]
    t = json.loads(_text(s, "adjust", {"campaign": "t", "target": "crew", "field": "coin", "delta": 1,
                                       "reason": "tip"}))
    assert "changed" not in t and "crew.coin" in t["result"]
    log = [json.loads(l) for l in (tmp_path / "t" / "log.jsonl").read_text().splitlines()]
    assert any("crew.coin" in (e.get("changes") or {}) for e in log)


def test_action_roll_with_resist_and_harm_one_call(tmp_path):
    # ash prowl 3d -> [4, 2, 1] partial; resist prowess 2d -> [5, 3] = 1 stress; harm 2 -> 1
    s = _server(tmp_path, FixedDice([5, 4, 2, 1, 5, 3]))
    _text(s, "score", {"campaign": "t", "op": "start", "name": "job", "target": "Ledger House", "target_tier": 1})
    t = json.loads(_text(s, "action_roll", {"campaign": "t", "character": "ash", "action": "prowl", "consequence": "knife",
                                            "harm": 2, "resist": "prowess", "player_chose_resist": True}))
    assert "PARTIAL" in t["result"] and "resists" in t["result"] and "harm 2->1" in t["result"]
    st = json.loads((tmp_path / "t" / "state.json").read_text())
    assert "knife" in st["characters"]["ash"]["harm"]["1"]
    assert st["characters"]["ash"]["stress"] == 5


def test_action_roll_success_skips_consequence(tmp_path):
    s = _server(tmp_path, FixedDice([5, 6, 2, 1]))
    _text(s, "score", {"campaign": "t", "op": "start", "name": "job", "target": "Ledger House", "target_tier": 1})
    t = json.loads(_text(s, "action_roll", {"campaign": "t", "character": "ash", "action": "prowl", "consequence": "knife",
                                            "harm": 2, "resist": "prowess"}))
    assert "SUCCESS" in t["result"] or "CRIT" in t["result"]
    assert any("skipped" in a for a in t["auto"])
    st = json.loads((tmp_path / "t" / "state.json").read_text())
    assert "knife" not in st["characters"]["ash"]["harm"]["2"]


def test_session_brief_terse_and_detail(tmp_path):
    s = _server(tmp_path)
    terse = _text(s, "session_brief", {"campaign": "t"})
    assert len(terse) <= 1500 and "Ash (Lurk): stress 4/9" in json.loads(terse)["brief"]
    detail = _text(s, "session_brief", {"campaign": "t", "detail": True})
    assert len(detail) > len(terse) and "Attr I" in detail


def test_terse_next_only_on_phase_change(tmp_path):
    s = _server(tmp_path)
    t = json.loads(_text(s, "clock", {"campaign": "t", "op": "tick", "clock": "ledger_house_falls", "n": 1}))
    assert not t.get("next")
    t = json.loads(_text(s, "score", {"campaign": "t", "op": "start", "name": "job", "target": "x", "target_tier": 1}))
    assert t["phase"] == "free_play -> score" and t["next"]
