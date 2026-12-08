import json
import re

import pytest

from blades_mcp.dice import FixedDice
from blades_mcp.errors import RuleError
from blades_mcp.export import render_status
from blades_mcp.importer import export_markdown, import_seed
from blades_mcp.store import CampaignStore
from conftest import STATUS_MD


def sections(md: str) -> dict:
    out, cur = {}, None
    for line in md.splitlines():
        if line.startswith("## "):
            cur = line[3:].strip()
            out[cur] = []
        elif cur:
            out[cur].append(line)
    return out


def parse_numbers(md: str) -> dict:
    """Extract every game number from a status.md-style sheet."""
    secs = sections(md)
    res = {"characters": {}, "clocks": {}, "factions": {}, "threads": [], "log": []}
    for title, lines in secs.items():
        body = "\n".join(lines)
        m = re.search(r"Stress: (\d+)/(\d+).*?Trauma: (\d+)/(\d+)", body)
        if m:
            xp = re.search(r"XP: Insight (\d+)/6 · Prowess (\d+)/6 · Resolve (\d+)/6 · Playbook (\d+)/8", body)
            attrs = re.search(r"\| Insight (\d) \| Prowess (\d) \| Resolve (\d) \|", body)
            acts = {}
            for row in lines:
                if row.startswith("|") and "●" in row:
                    for cell in row.strip("|").split("|"):
                        cell = cell.strip()
                        if cell:
                            name, d = cell.rsplit(" ", 1)
                            acts[name.lower()] = d.count("●")
            res["characters"][title.split(" —")[0]] = {
                "stress": m.group(1, 2), "trauma": m.group(3, 4), "xp": xp.groups(), "attrs": attrs.groups(),
                "actions": acts, "armor_used": "recharges next score" in body}
        if title.startswith("Crew"):
            res["crew"] = re.search(r"Tier (\d)\*\* · Hold (\w+) · Rep (\d+)/(\d+) · Heat (\d+) · Wanted (\d+)", body).groups()
            res["coin"] = re.search(r"Coin: (\d+) · Crew XP (\d+)/(\d+)", body).groups()
        if title == "Clocks":
            for row in lines:
                m = re.match(r"^- (.+?) [●◯]+ (\d+)/(\d+)", row)
                if m:
                    res["clocks"][m.group(1)] = (m.group(2), m.group(3), "frozen" in row)
        if title.startswith("Faction"):
            for row in lines[2:]:
                cells = [c.strip() for c in row.strip("|").split("|")]
                if len(cells) >= 2 and cells[0]:
                    res["factions"][cells[0]] = cells[1]
        if title == "Open threads":
            res["threads"] = [l[2:] for l in lines if l.startswith("- ")]
        if title == "Log":
            res["log"] = [l for l in lines if re.match(r"^\d+\. ", l)]
    return res


def test_seed_matches_status_md_exactly(seed_state, tmp_path):
    original = parse_numbers(STATUS_MD.read_text(encoding="utf-8"))
    store = CampaignStore(tmp_path)
    import_seed(store, "lantern_tide")
    exported = parse_numbers(export_markdown(store, "lantern_tide")["markdown"])
    assert original["characters"] == exported["characters"]
    assert original["crew"] == exported["crew"]
    assert original["coin"] == exported["coin"]
    assert original["clocks"] == exported["clocks"]
    assert original["factions"] == exported["factions"]
    assert original["log"] == exported["log"]
    # all status.md threads present (seed adds the live hooks from story-so-far)
    assert set(original["threads"]) <= set(exported["threads"])
    # spot-check against raw state values too
    st = store.load("lantern_tide")
    assert st["characters"]["ash"]["stress"] == 4 and st["characters"]["ilaria"]["stress"] == 4
    assert st["crew"]["coin"] == 3 and st["crew"]["rep"] == 8 and st["crew"]["heat"] == 2
    assert (tmp_path / "lantern_tide" / "status.md").exists()


def test_round_trip_is_stable(seed_state):
    # state -> markdown -> numbers is deterministic and json-serialisable
    md1 = render_status(seed_state)
    md2 = render_status(json.loads(json.dumps(seed_state)))
    assert md1 == md2


def test_import_refuses_overwrite(tmp_path):
    store = CampaignStore(tmp_path)
    import_seed(store, "lantern_tide")
    with pytest.raises(RuleError, match="already exists"):
        import_seed(store, "lantern_tide")
    import_seed(store, "lantern_tide", overwrite=True)


def test_transact_snapshot_log_and_undo(tmp_path):
    store = CampaignStore(tmp_path, dice=FixedDice([5, 6, 1, 2]))
    import_seed(store, "lantern_tide", name="copy")
    res, changes, _ = store.transact("copy", "action_roll", lambda e: e.action_roll("ash", "prowl", push="dice"))
    assert changes["characters.ash.stress"] == [4, 6]
    st = json.loads((tmp_path / "copy" / "state.json").read_text())
    assert st["characters"]["ash"]["stress"] == 6 and st["meta"]["seq"] == 1
    log = [json.loads(l) for l in (tmp_path / "copy" / "log.jsonl").read_text().splitlines()]
    assert any(e["type"] == "action_roll" and e["dice"] == [5, 6, 1, 2] for e in log)
    assert log[-1]["changes"]["characters.ash.stress"] == [4, 6]
    # a hard (input) error writes nothing
    with pytest.raises(RuleError):
        store.transact("copy", "adjust", lambda e: e.adjust("nobody", "stress", delta=1, reason="x"))
    assert store.load("copy")["crew"]["coin"] == 3
    # a strict-mode rule error writes nothing either
    st = store.load("copy"); st["config"]["strict"] = True; store.save("copy", st)
    with pytest.raises(RuleError, match="strict"):
        store.transact("copy", "adjust", lambda e: e.adjust("crew", "coin", delta=-99, reason="x"))
    st = store.load("copy"); st["config"]["strict"] = False; store.save("copy", st)
    assert store.load("copy")["crew"]["coin"] == 3
    r = store.undo("copy")
    assert store.load("copy")["characters"]["ash"]["stress"] == 4
    assert r["changes"]["characters.ash.stress"] == [6, 4]
    with pytest.raises(RuleError, match="Nothing to undo"):
        store.undo("copy")
    # log is append-only: the undo is recorded too
    log2 = (tmp_path / "copy" / "log.jsonl").read_text().splitlines()
    assert len(log2) == len(log) + 1 and json.loads(log2[-1])["type"] == "undo"
    assert not list((tmp_path / "copy").glob(".tmp-*"))


def test_undo_then_new_change_keeps_order(tmp_path):
    store = CampaignStore(tmp_path)
    import_seed(store, "lantern_tide", name="c")
    for n in (1, 2):
        store.transact("c", "adjust", lambda e: e.adjust("crew", "coin", delta=n, reason="gift"))
    store.undo("c")
    store.transact("c", "adjust", lambda e: e.adjust("crew", "coin", delta=10, reason="gift"))
    assert store.load("c")["crew"]["coin"] == 14
    store.undo("c")
    assert store.load("c")["crew"]["coin"] == 4
    store.undo("c")
    assert store.load("c")["crew"]["coin"] == 3


def test_bad_campaign_name(tmp_path):
    with pytest.raises(RuleError, match="lowercase"):
        CampaignStore(tmp_path).dir("../evil")
