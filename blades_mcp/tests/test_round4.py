"""Round 4 polish: keyed reminder dedupe, resist-first harm, hook rotation gating, empty hooks,
item-level diffs, always-journaled dice lines."""
import asyncio
import json

from blades_mcp.engine import Engine
from blades_mcp.importer import import_seed
from blades_mcp.options import next_options
from blades_mcp.reminders import _index, hooks, reminders
from blades_mcp.server import build_server, option_labels
from blades_mcp.store import CampaignStore, diff
from blades_mcp.dice import FixedDice
from conftest import fixed


# 1. reminders dedupe by type+subject key
def test_upkeep_reminder_not_repeated_when_text_changes(eng):
    recent: dict = {}
    first = reminders(eng, "", recent=recent)
    assert any(r.startswith("Upkeep:") for r in first)
    eng.state["crew"]["upkeep"][0]["coin"] = 2  # text changes, key does not
    for _ in range(5):
        assert not any(r.startswith("Upkeep:") for r in reminders(eng, "", recent=recent))


def test_special_armor_reminder_keyed_not_by_text(eng):
    eng.start_score("job", manual=[4])
    recent: dict = {}
    assert any(r.startswith("Special armor ready") for r in reminders(eng, "", recent=recent))
    eng.char("ash")["armor"]["special_used"] = True  # list shrinks -> text changes
    for _ in range(3):
        assert not any(r.startswith("Special armor ready") for r in reminders(eng, "", recent=recent))


def test_stress_reminder_reshows_when_value_rises(eng):
    recent: dict = {}
    eng.char("ash")["stress"] = 7
    assert any("Ash at 7/9" in r for r in reminders(eng, "", recent=recent))
    assert not any("Ash at 7/9" in r for r in reminders(eng, "", recent=recent))
    eng.char("ash")["stress"] = 8
    assert any("Ash at 8/9" in r for r in reminders(eng, "", recent=recent))


def test_reminder_returns_after_cooldown(eng):
    recent: dict = {}
    eng.char("ash")["stress"] = 7
    hits = [any("Ash at 7/9" in r for r in reminders(eng, "", recent=recent)) for _ in range(10)]
    assert hits[0] and not any(hits[1:6]) and hits[6]


# 2. resist first
def test_harm_with_resist_lowers_level(eng):
    r = fixed(eng, 5, 2).take_harm("ash", 2, "Knife in the ribs", resist="prowess")
    assert r["level"] == 1 and r["resist"]["roll_type"] == "resist"
    assert "Knife in the ribs" in eng.char("ash")["harm"]["1"]
    assert eng.char("ash")["stress"] == 4 + 1  # 6 - highest(5)


def test_harm_level1_resisted_is_avoided(eng):
    eng.start_score("job", manual=[4])
    r = eng.take_harm("ash", 1, "Bruised", resist="special")
    assert r["avoided"] and r["level"] == 0
    assert "Bruised" not in eng.char("ash")["harm"]["1"]
    assert eng.char("ash")["armor"]["special_used"]


def test_harm_without_resist_after_partial_notes_resist_first(eng):
    eng.start_score("job", manual=[4])
    fixed(eng, 4, 2, 1).action_roll("ash", "prowl")
    eng.take_harm("ash", 1, "Cut hand")
    assert any("Resist first" in n for n in eng.notes_for_gm)


def test_options_offer_resist_before_accept(eng):
    eng.start_score("job", manual=[4])
    r = fixed(eng, 2, 2, 1).action_roll("ash", "prowl")
    eng.feat["consequence_consent"] = False  # old flow; consent mode is tested in test_round9
    labels = option_labels(next_options(eng, r))
    i_res = next(i for i, x in enumerate(labels) if "resist='prowess'" in x and "harm" in x)
    i_acc = next(i for i, x in enumerate(labels) if x.startswith("accept the consequence"))
    assert i_res < i_acc


# 3. rotation only in free play / downtime (or with some relevance)
def test_no_irrelevant_rotation_mid_score(eng):
    eng.start_score("quiet job", manual=[4])
    out = hooks(eng, "zzqx", recent={})
    assert not any(h.startswith("[rotate") for h in out)


def test_rotation_in_free_play(eng):
    eng.feat.update(rotation_phases=["free_play", "downtime"])  # round 7: default is downtime only
    assert eng.state["phase"] == "free_play"
    out = hooks(eng, "zzqx", recent={})
    assert any(h.startswith("[rotate") for h in out)


# 4. empty hook text skipped
def test_empty_npc_not_indexed(eng):
    eng.faction("Bleak Hollis", create=True)
    f = next(f for f in eng.state["factions"].values() if f["name"] == "Bleak Hollis")
    f["notes"], f["status"], f["label"] = "", None, ""
    texts = [it["text"] for it in _index(eng.state) if it["name"] == "Bleak Hollis"]
    assert not any(t.endswith("():") or t.endswith(":") for t in texts)
    assert all(it["text"].strip() for it in _index(eng.state))


# 5. note changes show only the changed item
def test_diff_list_append_and_edit():
    old = {"threads": [{"id": "t1", "status": "open"}, {"id": "t2", "status": "open"}]}
    new = json.loads(json.dumps(old))
    new["threads"][1]["status"] = "closed"
    assert diff(old, new) == {"threads[t2].status": ["open", "closed"]}
    new2 = json.loads(json.dumps(old))
    new2["threads"].append({"id": "t3", "status": "open"})
    assert diff(old, new2) == {"threads[t3]": [None, {"id": "t3", "status": "open"}]}
    assert diff({"f": ["a", "b", "c"]}, {"f": ["a", "c"]}) == {"f[1]": ["b", None]}


def test_note_thread_close_changed_is_small(tmp_path):
    store = CampaignStore(tmp_path, dice=FixedDice([]))
    import_seed(store, "lantern_tide", name="n")
    _, changes, _ = store.transact("n", "note", lambda e: e.note("thread", "done", op="close", ref="t8"))
    assert list(changes) == ["threads[t8].status", "threads[t8].resolution"] or \
        set(k for k in changes if k.startswith("threads")) == {"threads[t8].status", "threads[t8].resolution"}


# 6. every roll is journaled, narration or not
def _call(server, name, args):
    res = asyncio.run(server.call_tool(name, args))
    return json.loads(res.content[0].text)


def test_roll_without_narration_journaled(tmp_path):
    store = CampaignStore(tmp_path, dice=FixedDice([4, 2, 6]))
    import_seed(store, "lantern_tide", name="j")
    server = build_server(store)
    out = _call(server, "fortune_roll", {"campaign": "j", "dice": 2, "reason": "rain?"})
    assert "journal" in out
    text = (tmp_path / "j" / "transcript.md").read_text()
    assert "fortune 2d" in text and "narration pending" in text
    out = _call(server, "note", {"campaign": "j", "kind": "thread", "text": "rain all week"})
    assert "journal" not in out  # plain bookkeeping is not auto-journaled
