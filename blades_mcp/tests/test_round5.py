"""Round 5 live-run fixes: one dedupe memory for every channel, mechanical entanglements, narration backfill."""
import json

from test_features import ConstDice, _call
from blades_mcp.importer import import_seed
from blades_mcp.server import build_server
from blades_mcp.store import CampaignStore


def _srv(tmp_path, name="r", face=4):
    store = CampaignStore(tmp_path, dice=ConstDice(face))
    import_seed(store, "lantern_tide", name=name)
    return build_server(store), store


def test_upkeep_reminder_not_repeated_across_read_tools(tmp_path):
    s, _ = _srv(tmp_path)
    texts = [_call(s, "session_brief", {"campaign": "r"})[0],
             _call(s, "journal", {"campaign": "r", "text": "Rain on the canal; Old Marr waits."})[0],
             _call(s, "get_options", {"campaign": "r"})[0],
             _call(s, "fortune_roll", {"campaign": "r", "dice": 1, "reason": "rain"})[0],
             _call(s, "action_roll", {"campaign": "r", "character": "ash", "action": "prowl"})[0]]
    assert sum(t.count("Upkeep: 1 coin") for t in texts) == 1


def test_special_armor_reminder_once_per_score(tmp_path):
    s, _ = _srv(tmp_path)
    texts = [_call(s, "score", {"campaign": "r", "op": "start", "name": "job", "target": "x", "target_tier": 1})[0]]
    texts += [_call(s, "action_roll", {"campaign": "r", "character": "ash", "action": "prowl"})[0] for _ in range(4)]
    texts.append(_call(s, "get_options", {"campaign": "r"})[0])
    assert sum(t.count("Special armor ready") for t in texts) == 1  # shown at score start, then quiet


def test_entanglement_has_mechanical_choices(tmp_path):
    s, _ = _srv(tmp_path, face=6)
    _call(s, "score", {"campaign": "r", "op": "start", "name": "job", "target": "x", "target_tier": 1})
    out = json.loads(_call(s, "score", {"campaign": "r", "op": "payoff", "coin": 2, "verbosity": "full"})[0])
    opts = out["result"]["entanglement"]["options"]
    assert all(o["choices"] for o in opts)
    st = json.loads((tmp_path / "r" / "state.json").read_text())
    assert st["downtime"]["entanglement"]["options"]
    assert any(" | " in a for a in out["auto_applied"])  # choices are announced on one line per option


def test_cooperation_names_the_plus3_faction(tmp_path):
    from blades_mcp import data
    from blades_mcp.engine import Engine
    _, store = _srv(tmp_path)
    eng = Engine(store.load("r"))
    o = eng.entanglement_option("Cooperation", data.load("entanglements"))
    plus3 = [f["name"] for f in eng.state["factions"].values() if f.get("status") == 3]
    assert o["who"] and o["who"][0] in plus3
    assert any("status -1" in c for c in o["choices"])


def test_fill_narration_backfills_placeholder(tmp_path):
    s, _ = _srv(tmp_path)
    out = json.loads(_call(s, "score", {"campaign": "r", "op": "start", "name": "job", "target": "x", "target_tier": 1})[0])
    ref = int(out["journal"].split("#")[1].split()[0])
    t = (tmp_path / "r" / "transcript.md").read_text()
    assert "narration pending" in t
    res, err = _call(s, "journal", {"campaign": "r", "op": "fill", "log_ref": ref, "text": "They slip in at the bell, wet boots silent on the counting-house tiles."})
    assert not err, res
    t = (tmp_path / "r" / "transcript.md").read_text()
    assert "narration pending" not in t and "They slip in at the bell, wet boots" in t
    res, err = _call(s, "journal", {"campaign": "r", "op": "fill", "text": "nothing pending here, but this text is long enough to pass the filter."})
    assert err


def test_harness_prompt_keeps_prose_rich():
    from pathlib import Path
    p = Path(__file__).resolve().parents[1] / "harness" / "gm-system.md"
    text = p.read_text()
    assert "tool calls only" in text and "paragraph per roll" in text
