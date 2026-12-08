"""Scripted mini session through the in-process server; returns response sizes (chars of the text block)."""
import asyncio
import json

from blades_mcp.dice import Dice
from blades_mcp.importer import import_seed
from blades_mcp.server import build_server
from blades_mcp.store import CampaignStore

C = {"campaign": "m"}
CALLS = [
    ("session_brief", {}),
    ("action_roll", {"character": "ash", "action": "survey", "position": "risky",
                     "reason": "watch the counting house"}),
    ("faction", {"name": "Old Marr", "delta": -1, "reason": "word gets around"}),
    ("score", {"op": "start", "name": "Counting house", "target": "Ledger House counting house", "target_tier": 2,
               "loads": {"ash": "light", "ilaria": "light"}}),
    ("action_roll", {"character": "ash", "action": "prowl", "reason": "past the guard"}),
    ("resist", {"character": "ash", "attribute": "prowess", "consequence": "spotted"}),
    ("action_roll", {"character": "ilaria", "action": "study", "reason": "find the ledger"}),
    ("clock", {"op": "tick", "clock": "ledger_house_falls", "n": 1, "reason": "ledger found"}),
    ("action_roll", {"character": "ash", "action": "finesse", "reason": "lift the key"}),
    ("harm", {"character": "ash", "level": 1, "description": "Bruised ribs"}),
    ("score", {"op": "payoff", "coin": 4, "heat_profile": "quiet", "entanglement_dice": [3, 4]}),
    ("downtime", {"op": "activities", "activities": [
        {"character": "ash", "activity": "indulge"},
        {"character": "ilaria", "activity": "train", "track": "insight"}]}),
    ("note", {"kind": "thread", "text": "Who tipped the guard?"}),
    ("journal", {"title": "Night", "text": "They count the coin by lamplight."}),
]


async def _run(tmp, verbosity=None, extra=None):
    store = CampaignStore(tmp, dice=Dice(seed=3))
    import_seed(store, "lantern_tide", name="m")
    server = build_server(store)
    sizes = []
    for name, args in CALLS:
        a = {**C, **args}
        if verbosity and name not in ("journal",):
            a["verbosity"] = verbosity
        res = await server.call_tool(name, a)
        text = res.content[0].text
        if getattr(res, "isError", False) or getattr(res, "is_error", False):
            raise AssertionError(f"{name}: {text}")
        sizes.append((name, len(text)))
    return sizes


def run(tmp, verbosity=None):
    return asyncio.run(_run(tmp, verbosity))


if __name__ == "__main__":
    import sys, tempfile, pathlib
    v = sys.argv[1] if len(sys.argv) > 1 else None
    with tempfile.TemporaryDirectory() as d:
        s = run(pathlib.Path(d), v)
    for n, l in s:
        print(f"{l:6d} {n}")
    print("avg", sum(l for _, l in s) // len(s), "total", sum(l for _, l in s))
