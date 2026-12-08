"""Variant B: the `blades` CLI mirrors the MCP tools (same engine, same state for the same dice)."""
import asyncio
import json

import pytest

from blades_mcp import bcli
from blades_mcp.dice import Dice
from blades_mcp.importer import import_seed
from blades_mcp.server import build_server
from blades_mcp.store import CampaignStore

# (cli argv, equivalent MCP tool call)
SESSION = [
    (["roll", "ash", "survey", "--pos", "controlled", "--reason", "watch the house"],
     ("action_roll", {"character": "ash", "action": "survey", "position": "controlled", "reason": "watch the house"})),
    (["faction", "Old Marr", "--delta", "-1", "--reason", "word gets around"],
     ("faction", {"name": "Old Marr", "delta": -1, "reason": "word gets around"})),
    (["score", "start", "Counting house", "--target", "Ledger House", "--tier", "2", "--loads", "ash=light,ilaria=light"],
     ("score", {"op": "start", "name": "Counting house", "target": "Ledger House", "target_tier": 2,
                "loads": {"ash": "light", "ilaria": "light"}})),
    (["roll", "ash", "prowl", "--assist", "ilaria", "--narr", "Over the roof."],
     ("action_roll", {"character": "ash", "action": "prowl", "assists": ["ilaria"], "narration": "Over the roof."})),
    (["resist", "ash", "prowess", "--cons", "spotted"],
     ("resist", {"character": "ash", "attribute": "prowess", "consequence": "spotted"})),
    (["roll", "ilaria", "study", "--cons", "ink burns", "--resist", "special", "--harm", "1"],
     ("action_roll", {"character": "ilaria", "action": "study", "consequence": "ink burns", "resist": "special", "harm": 1})),
    (["clock", "tick", "Ledger House falls", "2"], ("clock", {"op": "tick", "clock": "Ledger House falls", "n": 2})),
    (["harm", "ash", "1", "Bruised", "ribs"], ("harm", {"character": "ash", "level": 1, "description": "Bruised ribs"})),
    (["score", "flashback", "ash", "1", "bribed", "the", "porter"],
     ("score", {"op": "flashback", "character": "ash", "stress": 1, "description": "bribed the porter"})),
    (["score", "payoff", "4", "--heat", "quiet"], ("score", {"op": "payoff", "coin": 4, "heat_profile": "quiet"})),
    (["downtime", "batch", '[{"character":"ash","activity":"indulge"},{"character":"ilaria","activity":"train","track":"insight"}]'],
     ("downtime", {"op": "activities", "activities": [{"character": "ash", "activity": "indulge"},
                                                       {"character": "ilaria", "activity": "train", "track": "insight"}]})),
    (["note", "thread", "Who tipped the guard?"], ("note", {"kind": "thread", "text": "Who tipped the guard?"})),
    (["note", "thread", "close", "t8", "told", "Pell"], ("note", {"kind": "thread", "op": "close", "ref": "t8", "text": "told Pell"})),
    (["note", "npc", "Brannock Hale", "new watchman"], ("note", {"kind": "npc", "subject": "Brannock Hale", "text": "new watchman"})),
    (["adjust", "crew", "coin", "+1", "tip", "from", "Pip"], ("adjust", {"target": "crew", "field": "coin", "delta": 1, "reason": "tip from Pip"})),
    (["adjust", "ash", "stress", "=2", "rest"], ("adjust", {"target": "ash", "field": "stress", "value": 2, "reason": "rest"})),
    (["fortune", "2", "does", "Corve", "act?"], ("fortune_roll", {"dice": 2, "reason": "does Corve act?"})),
    (["journal", "They count the coin by lamplight.", "--title", "Night"],
     ("journal", {"text": "They count the coin by lamplight.", "title": "Night"})),
]


def _strip(st):
    st = dict(st)
    st.pop("meta", None)
    return st


def _cli_store(tmp_path, seed=11):
    store = CampaignStore(tmp_path, dice=Dice(seed=seed))
    import_seed(store, "lantern_tide", name="p")
    return store


def test_cli_parity_with_mcp(tmp_path):
    cli_store = _cli_store(tmp_path / "cli")
    outs = []
    for argv, _ in SESSION:
        code, text = bcli.run(["-c", "p"] + argv, store=cli_store)
        assert code == 0, (argv, text)
        outs.append(text)
    mcp_store = _cli_store(tmp_path / "mcp")
    server = build_server(mcp_store)
    for _, (tool, args) in SESSION:
        res = asyncio.run(server.call_tool(tool, {"campaign": "p", **args}))
        assert not getattr(res, "isError", False), res.content[0].text
    a = json.loads((tmp_path / "cli" / "p" / "state.json").read_text())
    b = json.loads((tmp_path / "mcp" / "p" / "state.json").read_text())
    assert _strip(a) == _strip(b)
    ta = (tmp_path / "cli" / "p" / "transcript.md").read_text()
    tb = (tmp_path / "mcp" / "p" / "transcript.md").read_text()
    import re
    ph = re.compile(r"_\(narration pending: .*\)_")
    assert ph.sub("PENDING", ta) == ph.sub("PENDING", tb)   # same entries; the placeholder is spelled per interface
    assert "blades journal fill" in ta and "mcp__blades__journal(op='fill'" in tb
    assert outs[0].startswith("\U0001F3B2 Ash · Survey 2d") and "\nresult: ash survey" in outs[0]
    assert all("mcp__blades__" not in o for o in outs)  # hints are spelled as CLI commands


def test_cli_output_is_terse_text(tmp_path):
    store = _cli_store(tmp_path)
    code, text = bcli.run(["-c", "p", "roll", "ash", "prowl", "--dice", "4,2,1"], store=store)
    assert code == 0 and len(text) < 1000 and not text.lstrip().startswith("{")
    assert "the PLAYER picks resist/armor/accept -> blades consequence add ash ... --harm 2" in text


def test_cli_brief_and_help(tmp_path):
    store = _cli_store(tmp_path)
    code, text = bcli.run(["-c", "p", "brief"], store=store)
    assert code == 0 and text.startswith("# Lantern Tide") and "Ash (Lurk): stress 4/9" in text
    code, text = bcli.run(["help"])
    assert code == 0 and 20 <= len(text.splitlines()) <= 45


def test_cli_errors_are_one_line(tmp_path):
    store = _cli_store(tmp_path)
    code, text = bcli.run(["-c", "p", "roll", "nobody", "prowl"], store=store)
    assert code == 1 and text.startswith("ERROR: Rejected") and "\n" not in text
    code, text = bcli.run(["-c", "p", "roll", "ash", "prowl", "--wat", "1"], store=store)
    assert code == 2 and "unknown option --wat" in text
    code, text = bcli.run(["-c", "p", "frobnicate"], store=store)
    assert code == 2 and "unknown command" in text


def test_cli_picks_only_campaign_and_configure(tmp_path):
    store = _cli_store(tmp_path)
    code, text = bcli.run(["configure", "--preset", "helper_full", "--set", "hooks=false"], store=store)
    assert code == 0 and "helper_full" in text
    st = json.loads((tmp_path / "p" / "state.json").read_text())
    assert st["config"]["features"] == {"preset": "helper_full", "hooks": False}
    code, text = bcli.run(["configure", "--reset"], store=store)
    assert code == 0


def test_cli_journal_fill(tmp_path):
    store = _cli_store(tmp_path)
    code, text = bcli.run(["-c", "p", "fortune", "1", "rain?"], store=store)
    ref = text.split("journal: log #")[1].split()[0]
    code, text = bcli.run(["-c", "p", "journal", "fill", ref, "Rain", "all", "night", "on", "the", "canal,", "drumming", "the", "tarps."], store=store)
    assert code == 0
    assert "Rain all night on the canal, drumming the tarps." in (tmp_path / "p" / "transcript.md").read_text()


@pytest.mark.parametrize("argv,tool,args", [
    (["roll", "ash", "prowl", "--push", "dice", "--assist", "ilaria", "--assist", "pip"], "action_roll",
     {"character": "ash", "action": "prowl", "push": "dice", "assists": "ilaria,pip"}),
    (["downtime", "ash", "indulge"], "downtime", {"op": "activity", "character": "ash", "activity": "indulge"}),
    (["downtime", "start", "--with-entanglement"], "downtime", {"op": "start", "with_entanglement": "true"}),
    (["harm", "clear", "ash", "Bruised", "ribs"], "harm", {"op": "clear", "character": "ash", "description": "Bruised ribs"}),
    (["resist", "ash", "special"], "resist", {"character": "ash", "armor": "special"}),
    (["clock", "create", "Watch closes in", "6"], "clock", {"op": "create", "clock": "Watch closes in", "size": "6"}),
    (["call", "advance", "op=session_end", "crew_xp=1"], "advance", {"op": "session_end", "crew_xp": "1"}),
])
def test_cli_parsing(argv, tool, args):
    pos, opts = bcli.parse_options(argv[1:])
    t, a = bcli.build_call(argv[0], pos, opts)
    assert t == tool and a == args
