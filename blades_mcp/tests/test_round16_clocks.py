"""Round 16: clock lifecycle. Every clock has a scope (scene | score | session | long) and links (threads, clocks);
lifecycle events archive what is finished or out of scope (kept in archived_clocks, undo/restore bring it back)."""
import pytest
from test_round11 import _clean_env

from blades_mcp import bcli, dashboard
from blades_mcp.dice import Dice
from blades_mcp.engine import RuleError
from blades_mcp.importer import import_seed
from blades_mcp.lint import lint_campaign
from blades_mcp.store import CampaignStore


@pytest.fixture
def camp(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.setenv("BLADES_CAMPAIGNS_DIR", str(tmp_path / "table" / "campaigns"))
    monkeypatch.setenv("BLADES_CAMPAIGN", "lt")
    store = CampaignStore(tmp_path / "table" / "campaigns", dice=Dice(seed=3))
    import_seed(store, "lantern_tide", name="lt")
    return store


def cli(store, *args):
    return bcli.run(["-c", "lt", *args], store=store)


def ok(store, *args):
    code, text = cli(store, *args)
    assert code == 0, text
    return text


def clocks(store):
    return store.load("lt")["clocks"]


def archived(store):
    return store.load("lt").get("archived_clocks") or {}


# ------------------------------------------------------------------ 1. scope at creation
def test_create_with_scope_and_links(eng):
    c = eng.create_clock("Corve smells the trap", 4, scope="scene", links=["t3", "Ledger House falls"])
    assert c["scope"] == "scene" and c["links"] == ["t3", "ledger_house_falls"]
    assert not eng.next_notes
    eng.create_clock("Watch closes in", 6, scope="long-term")
    assert eng.state["clocks"]["watch_closes_in"]["scope"] == "long"


def test_missing_scope_is_inferred_with_a_warning(eng):
    eng.create_clock("Hask's patience", 6, owner="ilaria")
    assert eng.state["clocks"]["hask_s_patience"]["scope"] == "long"
    assert "owner ilaria" in eng.next_notes[0] and eng.next_notes[0].startswith("⚠")
    eng.create_clock("Rival crew", 6, kind="faction")
    assert eng.state["clocks"]["rival_crew"]["scope"] == "long"
    eng.create_clock("Tonight's tide", 4)
    assert eng.state["clocks"]["tonight_s_tide"]["scope"] == "session"
    eng.start_score("job", target_tier=1, manual=[4])
    eng.create_clock("Alarm", 4)
    assert eng.state["clocks"]["alarm"]["scope"] == "score"
    assert len(eng.next_notes) == 4


def test_bad_scope_and_links_rejected(eng):
    with pytest.raises(RuleError, match="scope"):
        eng.create_clock("X", 4, scope="forever")
    with pytest.raises(RuleError, match="neither a thread"):
        eng.create_clock("X", 4, scope="scene", links=["t999"])
    with pytest.raises(RuleError, match="itself"):
        eng.create_clock("Loop", 4, scope="scene", links=["loop"])
    assert "x" not in eng.state["clocks"]


def test_legacy_clock_without_scope_is_long(eng):
    c = eng.state["clocks"]["ledger_house_finds_the_source"]
    assert "scope" not in c and eng.clock_scope(c) == "long"


# ------------------------------------------------------------------ 2. lifecycle events
def test_scene_end_archives_scene_and_completed_only(eng):
    eng.create_clock("Guards notice", 4, scope="scene")
    eng.create_clock("Tonight", 4, scope="session")
    eng.create_clock("Done thing", 4, scope="long")
    eng.tick_clock("Done thing", 4)
    assert "done_thing" in eng.state["clocks"]  # completed: stays until the boundary (on_complete is narrated)
    r = eng.scene_end("the chapel is quiet")
    assert set(r["archived"]) == {"guards_notice", "done_thing"}
    assert {"tonight", "ledger_house_falls", "ledger_house_finds_the_source"} <= set(eng.state["clocks"])
    assert eng.state["archived_clocks"]["guards_notice"]["archived"]["why"] == "scene ended"
    assert eng.state["archived_clocks"]["done_thing"]["archived"]["why"].startswith("completed")
    assert any("archived clock 'Guards notice' (scene ended)" in a for a in eng.auto)
    assert any(e["type"] == "clock_archived" for e in eng.events) and eng.events[-1]["type"] == "scene_end"


def test_frozen_long_clock_untouched(eng):
    eng.freeze_clock("ledger_house_finds_the_source", True, "until they look")
    eng.scene_end()
    eng.start_downtime()
    eng.end_downtime()
    assert eng.state["clocks"]["ledger_house_finds_the_source"]["frozen"]


def test_phase_change_ends_scene(eng):
    eng.create_clock("Dock scene", 4, scope="scene")
    eng.create_clock("Prep for the job", 4, scope="score")  # made before the score: lives through it
    eng.start_score("job", target_tier=1, manual=[4])
    assert "dock_scene" not in eng.state["clocks"] and "prep_for_the_job" in eng.state["clocks"]
    eng.create_clock("Alarm", 4, scope="score")
    eng.create_clock("Inside scene", 4, scope="scene")
    eng.create_clock("Tonight", 4, scope="session")
    eng.payoff(2, entanglement=False)
    left = set(eng.state["clocks"])
    assert not {"alarm", "inside_scene", "prep_for_the_job"} & left and "tonight" in left
    assert eng.state["archived_clocks"]["alarm"]["archived"]["why"] == "score ended"
    assert not any("still open" in a for a in eng.auto)
    eng.create_clock("Downtime bit", 4, scope="scene")
    eng.end_downtime()
    assert "downtime_bit" not in eng.state["clocks"]


def test_abort_archives_score_clocks(eng):
    eng.start_score("job", target_tier=1, manual=[4])
    eng.create_clock("Alarm", 4, scope="score")
    eng.abort_score("called off")
    assert "alarm" in eng.state["archived_clocks"] and eng.state["archived_clocks"]["alarm"]["archived"]["why"] == \
        "score aborted"


def test_retire_clocks_flag_still_works(eng):
    eng.start_score("job", target_tier=1, manual=[4])
    eng.create_clock("Muscle arrives", 4, scope="long")
    eng.payoff(2, entanglement=False, retire_clocks=True)
    assert "muscle_arrives" not in eng.state["clocks"] and "muscle_arrives" in eng.state["archived_clocks"]


def test_session_end_archives_session_and_scene(eng):
    eng.create_clock("Tonight", 4, scope="session")
    eng.create_clock("Here", 4, scope="scene")
    eng.feat["session_end_gate"] = False
    out = eng.session_end(characters={}, crew=0)
    assert set(out["archived_clocks"]) >= {"tonight", "here"}
    assert "ledger_house_falls" in eng.state["clocks"]


def test_session_end_dry_run_archives_nothing(eng):
    eng.create_clock("Tonight", 4, scope="session")
    eng.session_end(characters={}, crew=0, dry_run=True)
    assert "tonight" in eng.state["clocks"]


def test_thread_close_archives_linked_clocks(eng):
    t = eng.note("thread", "Find who sold the ledgers")["thread"]["id"]
    eng.create_clock("The seller hides", 6, scope="long", links=[t])
    eng.create_clock("Unrelated", 6, scope="long")
    eng.note("thread", "found him", op="close", ref=t)
    assert "the_seller_hides" in eng.state["archived_clocks"] and "unrelated" in eng.state["clocks"]
    assert eng.state["archived_clocks"]["the_seller_hides"]["archived"]["why"] == f"thread {t} closed"


def test_linked_clock_complete_reminds_or_archives(eng):
    eng.create_clock("Big plan", 4, scope="long")
    eng.create_clock("Side effect", 4, scope="long", links=["big_plan"])
    eng.create_clock("Gone with it", 4, scope="long", links=["big_plan"], on_link_complete="archive")
    eng.tick_clock("Big plan", 4)
    assert "side_effect" in eng.state["clocks"] and any("Side effect" in n for n in eng.notes_for_gm)
    assert "gone_with_it" in eng.state["archived_clocks"]
    eng.complete_clock("side_effect")  # complete op also fires (nothing linked left to remind)


def test_completed_archived_clock_still_blocks_open_thread(eng):
    t = eng.note("thread", "Ledger House business")["thread"]["id"]
    eng.create_clock("Ledger end", 4, scope="long", links=[t])
    eng.tick_clock("Ledger end", 4)
    eng.scene_end()
    assert "ledger_end" in eng.state["archived_clocks"]
    keys = [k for k, _ in eng.session_blockers(True)]
    assert f"thread:{t}" in keys


def test_auto_archive_flag_off(eng):
    eng.feat["auto_clock_archive"] = False
    eng.create_clock("Here", 4, scope="scene")
    eng.scene_end()
    assert "here" in eng.state["clocks"]


# ------------------------------------------------------------------ 3. archive / restore / list
def test_archive_restore_list(eng):
    eng.archive_clock("Ledger House falls", "concluded")
    assert "ledger_house_falls" not in eng.state["clocks"]
    rows = eng.list_clocks(archived=True)["archived"]
    assert rows[0]["id"] == "ledger_house_falls" and rows[0]["why"] == "concluded"
    eng.restore_clock("Ledger House falls")
    assert "ledger_house_falls" in eng.state["clocks"] and "archived" not in eng.state["clocks"]["ledger_house_falls"]
    # same name archived twice keeps both
    eng.archive_clock("ledger_house_falls")
    eng.create_clock("Ledger House falls", 8, scope="long")
    eng.archive_clock("ledger_house_falls")
    assert set(eng.state["archived_clocks"]) == {"ledger_house_falls", "ledger_house_falls~2"}
    with pytest.raises(RuleError):
        eng.restore_clock("no such clock")


def test_update_scope_links(eng):
    eng.create_clock("Tide", 4)
    eng.update_clock("Tide", scope="scene", links="t3", on_link_complete="archive")
    c = eng.state["clocks"]["tide"]
    assert (c["scope"], c["links"], c["on_link_complete"]) == ("scene", ["t3"], "archive")


# ------------------------------------------------------------------ 4. CLI + MCP + store (both backends)
def test_cli_lifecycle_with_undo(camp):
    out = ok(camp, "clock", "create", "Guards notice", "4")
    assert "⚠ clock 'Guards notice' has no scope" in out
    ok(camp, "clock", "update", "Guards notice", "--scope", "scene", "--links", "t3")
    assert clocks(camp)["guards_notice"]["scope"] == "scene"
    ok(camp, "clock", "create", "Corve smells it", "4", "--scope", "scene", "--links", "guards_notice",
       "--on-link-complete", "archive")
    out = ok(camp, "scene", "end", "the chapel is quiet")
    assert "archived clock 'Guards notice' (scene ended)" in out
    assert {"guards_notice", "corve_smells_it"} <= set(archived(camp))
    assert "Guards notice" in ok(camp, "clock", "list", "--archived")
    ok(camp, "undo")
    assert "guards_notice" in clocks(camp) and not archived(camp)
    ok(camp, "clock", "archive", "Ledger House falls", "concluded")
    assert archived(camp)["ledger_house_falls"]["archived"]["why"] == "concluded"
    ok(camp, "clock", "restore", "Ledger House falls")
    assert "ledger_house_falls" in clocks(camp)
    code, _ = cli(camp, "clock", "create", "Bad", "4", "--scope", "forever")
    assert code == 1


def test_cli_scope_events_score_thread_session(camp):
    ok(camp, "score", "start", "job", "--target", "Ledger House", "--tier", "1", "--dice", "4")
    ok(camp, "clock", "create", "Alarm", "4", "--scope", "score")
    ok(camp, "score", "payoff", "2", "--heat", "quiet")
    assert "alarm" in archived(camp)
    ok(camp, "downtime", "end")
    ok(camp, "note", "thread", "Who tipped Corve")
    tid = store_last_thread(camp)
    ok(camp, "clock", "create", "Tipster runs", "6", "--scope", "long", "--links", tid)
    out = ok(camp, "note", "thread", "close", tid, "it was Pip")
    assert "archived clock 'Tipster runs'" in out


def store_last_thread(store):
    return store.load("lt")["threads"][-1]["id"]


def test_mcp_clock_tool_ops(camp):
    import asyncio
    import json

    from blades_mcp.server import build_server

    s = build_server(camp)

    def call(**a):
        r = asyncio.run(s.call_tool("clock", {"campaign": "lt", **a}))
        return r.content[0].text
    call(op="create", clock="Scene bit", size=4, scope="scene", links=["t3"])
    assert clocks(camp)["scene_bit"]["links"] == ["t3"]
    call(op="scene_end", clock="over")
    assert "scene_bit" in archived(camp)
    assert "Scene bit" in json.dumps(call(op="list", archived=True))
    call(op="restore", clock="scene_bit")
    assert "scene_bit" in clocks(camp)


def test_dashboard_groups_and_finished(camp):
    ok(camp, "clock", "create", "Scene bit", "4", "--scope", "scene", "--links", "t3,ledger_house_falls")
    ok(camp, "clock", "create", "Tonight", "4", "--scope", "session")
    ok(camp, "clock", "tick", "Tonight", "4")
    ok(camp, "clock", "archive", "ledger_house_finds_the_source")
    d = dashboard.snapshot(camp, "lt")
    live = {c["id"]: c for c in d["clocks"]}
    assert "tonight" not in live and "ledger_house_finds_the_source" not in live  # completed / archived: finished
    assert live["scene_bit"]["scope"] == "scene" and "Ledger House falls" in live["scene_bit"]["link_names"]
    assert live["ledger_house_falls"]["scope"] == "long"
    done = {c["id"]: c for c in d["clocks_done"]}
    assert {"tonight", "ledger_house_finds_the_source"} <= set(done)
    assert any("archived" in e["text"] for e in d["events"])
    assert 'details class="done"' in dashboard.PAGE and "Long-term" in dashboard.PAGE


def test_lint_accepts_thread_and_archived_links(camp):
    ok(camp, "clock", "create", "Scene bit", "4", "--scope", "scene", "--links", "t3")
    ok(camp, "clock", "create", "Other", "4", "--scope", "long", "--links", "scene_bit")
    ok(camp, "clock", "archive", "Scene bit")
    rep = lint_campaign(camp.root / "lt")
    assert not [e for e in rep["errors"] if "links" in e or "scope" in e]
