"""Round 13: live read-only dashboard + dashboard_mode preset."""
import json
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from blades_mcp import bcli, dashboard, features
from blades_mcp.dice import Dice, FixedDice
from blades_mcp.engine import Engine
from blades_mcp.importer import import_seed
from blades_mcp.store import CampaignStore
from test_round11 import _clean_env

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def camp(tmp_path, monkeypatch):
    monkeypatch.setenv("BLADES_CAMPAIGNS_DIR", str(tmp_path / "c"))
    _clean_env(monkeypatch)
    store = CampaignStore(tmp_path / "c", dice=Dice(seed=3))
    import_seed(store, "lantern_tide", name="h")
    store.dice = FixedDice([5, 4, 3, 3, 2, 4, 4, 2, 2])
    run = lambda *a: bcli.run(list(a), store=store)  # noqa: E731
    run("roll", "ash", "consort", "--narr", "Ash leans on Marr's stall and sells him the Severos story, coin first.")
    run("score", "start", "Counting house", "--target", "Ledger House", "--tier", "2", "--loads", "ash=light")
    run("score", "item", "ash", "lockpicks, rope")
    run("roll", "ash", "prowl", "--cons", "the clerk spots her on the landing")
    return store


@pytest.fixture
def live(camp):
    srv = dashboard.make_server(camp, "h", "127.0.0.1", 0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def get(path, headers=None, method="GET"):
        req = urllib.request.Request(base + path, headers=headers or {}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, dict(r.headers), r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read().decode()
    get.store = camp
    yield get
    srv.shutdown()
    srv.server_close()


def test_page_has_every_section_and_no_external_assets(live):
    code, hdr, html = live("/")
    assert code == 200 and hdr["Content-Type"].startswith("text/html")
    for sec in ("Waiting on the player", "Crew", "Clocks", "Events", "Story", "Reminders", "Threads",
                "Factions &amp; NPCs", "Lore", "/api/snapshot", "setTimeout(poll,2000)"):
        assert sec in html, sec
    assert "http://" not in html.replace("http://127.0.0.1", "") and "https://" not in html  # no CDN


def test_snapshot_content(live):
    code, hdr, body = live("/api/snapshot")
    d = json.loads(body)
    assert code == 200 and d["phase"] == "score" and d["score"]["name"] == "Counting house"
    ash = next(p for p in d["pcs"] if p["id"] == "ash")
    assert ash["stress_max"] == 9 and ash["special"] == "Shadow" and ash["load"]["items"] == ["lockpicks (1)", "rope (1)"]
    assert {p["name"] for p in d["pcs"]} == {"Ash", "Ilaria"}
    w = d["waiting"][0]
    assert w["kind"] == "consequence" and "spots her" in w["text"] and any("Shadow special armor" in o for o in w["options"])
    assert d["events"][0]["seq"] >= d["events"][-1]["seq"]  # newest first
    assert any(e["text"].startswith("\U0001F3B2 Ash · Prowl") for e in d["events"])
    assert any("Engagement" in e["text"] for e in d["events"])
    assert d["story"] and "Severos story" in d["story"][0]["text"]
    assert d["reminders"] and any("PENDING consequence" in r for r in d["reminders"])
    assert any(t["decision"] for t in d["threads"])
    assert d["crew"]["rep_max"] == 12 and d["clocks"] and d["factions"]
    assert d["lore"] is False


def test_etag_change_detection(live):
    code, hdr, _ = live("/api/snapshot")
    etag = hdr["ETag"]
    assert live("/api/snapshot", {"If-None-Match": etag})[0] == 304
    v = json.loads(live("/api/version")[2])["version"]
    assert f'"{v}"' == etag
    time.sleep(0.01)
    bcli.run(["clock", "create", "Guards break the door", "4"], store=live.store)
    code, hdr2, body = live("/api/snapshot", {"If-None-Match": etag})
    assert code == 200 and hdr2["ETag"] != etag and "Guards break the door" in body


def test_read_only(live):
    for m in ("POST", "PUT", "DELETE"):
        assert live("/api/snapshot", method=m)[0] == 405
    assert live("/nope")[0] == 404


def test_lore_search_endpoint(live):
    d = json.loads(live("/api/lore?q=Old%20Marr")[2])
    assert d["enabled"] is False
    bcli.run(["lore", "seed"], store=live.store)
    d = json.loads(live("/api/lore?q=Old%20Marr")[2])
    assert d["enabled"] and d["results"] and "Old Marr" in d["who"]
    assert json.loads(live("/api/snapshot")[2])["lore"] is True


def test_event_lines_and_story_parser(tmp_path):
    chars = {"ash": {"name": "Ash"}}
    assert dashboard.event_line({"type": "journal"}, chars) is None
    line = dashboard.event_line({"type": "action_roll", "character": "ash", "action": "prowl", "pool": 3,
                                 "position": "risky", "effect": "standard", "dice": [4, 2, 6], "outcome": "success"}, chars)
    assert line.startswith("\U0001F3B2 Ash · Prowl 3d (risky/standard) [4,2,6] → 6 success")
    tr = tmp_path / "t.md"
    tr.write_text("# T\n\n### a <sub>(log #1, score)</sub>\n\n> dice\n_(narration pending: x)_\n\n"
                  "### b <sub>(log #2, score)</sub>\n\nShe **runs**.\n")
    s = dashboard.story(tr)
    assert [x["title"] for x in s] == ["b"] and s[0]["text"] == "She **runs**."


def test_dashboard_mode_quiets_chat(camp):
    feat = features.resolve(None, {"preset": "dashboard"}, env=False)
    assert feat["dashboard_mode"] and feat["reminders_max"] == 1 and feat["hooks_max"] == 1
    assert features.resolve(None, None, env=False)["dashboard_mode"] is False
    code, text = bcli.run(["configure", "--preset", "dashboard"], store=camp)
    assert code == 0, text
    camp.dice = FixedDice([6, 6, 1])
    code, text = bcli.run(["score", "payoff", "3", "--heat", "quiet"], store=camp)
    assert code == 0, text
    reminders = [l for l in text.splitlines() if l.startswith("reminders:")]
    assert len(reminders) <= 1
    auto = [l for l in text.splitlines() if l.startswith("auto:")]
    assert auto and ("more on the dashboard" in text or len(auto) == 1)


def test_cli_and_template_wiring():
    assert "dashboard" in bcli.usage_text("dashboard")
    pj = (ROOT / "harness" / "play.just").read_text()
    assert "\ndashboard *args:" in pj and "\nplay *args:" in pj
    assert "just dashboard" in (ROOT / "play" / "CLAUDE.md").read_text()
    assert "http://127.0.0.1:8777" in (ROOT / "src" / "blades_mcp" / "table.py").read_text()


def test_snapshot_pc_cards_show_action_dice_by_attribute(live):
    code, _, body = live("/api/snapshot")
    snap = json.loads(body)
    ash = next(p for p in snap["pcs"] if p["id"] == "ash")
    groups = {g["name"]: g for g in ash["attrs"]}
    assert set(groups) == {"insight", "prowess", "resolve"}
    acts = dict(a for g in ash["attrs"] for a in g["actions"])
    assert len(acts) == 12 and acts["prowl"] >= 1
    assert groups["prowess"]["rating"] == sum(1 for a, n in groups["prowess"]["actions"] if n > 0)
    assert 'class="attrs"' in live("/")[2]
