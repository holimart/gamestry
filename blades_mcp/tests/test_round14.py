"""Round 14: the append-only source narration log and everything that indexes it (canon)."""
import json
import os
import stat
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from blades_mcp import bcli, cchooks, dashboard
from blades_mcp.canon import Canon, NarrationLog
from blades_mcp.canon.capture import capture_prompt, capture_transcript, game_turns, sweep
from blades_mcp.canon.importers import add_utts, import_file, parse_chat_text, parse_claude_session
from blades_mcp.canon.index import Index
from blades_mcp.canon.ledger import Ledger
from blades_mcp.canon.log import TamperError
from blades_mcp.canon.ops import parse_issues
from blades_mcp.dice import Dice
from blades_mcp.importer import import_seed
from blades_mcp.lint import lint_campaign
from blades_mcp.store import CampaignStore
from test_round11 import _clean_env

ROOT = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------ fixtures
def ev_user(text, uuid, ts, sid="S1", pid=None, cwd="/x"):
    e = {"type": "user", "uuid": uuid, "timestamp": ts, "sessionId": sid, "cwd": cwd,
         "message": {"role": "user", "content": text}}
    if pid:
        e["promptId"] = pid
    return e


def ev_asst(blocks, uuid, ts, sid="S1", cwd="/x"):
    return {"type": "assistant", "uuid": uuid, "timestamp": ts, "sessionId": sid, "cwd": cwd,
            "message": {"id": "m" + uuid, "role": "assistant", "content": blocks}}


def ev_result(tid, text, uuid, ts, sid="S1"):
    return {"type": "user", "uuid": uuid, "timestamp": ts, "sessionId": sid,
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": text}]}}


def session_events(sid="S1", cwd="/x", cmd="just roll ash prowl"):
    return [
        ev_user("we sneak onto the barge", "u1", "2026-12-06T16:20:00Z", sid, "p1", cwd),
        ev_asst([{"type": "text", "text": "Fog on the canal. Old Marr's collector waits on the quay."}], "a1",
                "2026-12-06T16:20:05Z", sid, cwd),
        ev_asst([{"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": cmd}}], "a2",
                "2026-12-06T16:20:06Z", sid, cwd),
        ev_result("t1", "🎲 Ash · Prowl 2d (risky/standard) [4,6] → 6 success\nresult: ...\njournal: log #12", "u2",
                  "2026-12-06T16:20:07Z", sid),
        ev_asst([{"type": "text", "text": "🎲 Ash · Prowl 2d → 6\n\nAsh slips past him. Marr does coin, not causes."}],
                "a3", "2026-12-06T16:20:09Z", sid, cwd),
        ev_user("<task-notification>x</task-notification>", "u3", "2026-12-06T16:21:00Z", sid, None, cwd),
        ev_user("what does Marr want?", "u4", "2026-12-06T16:22:00Z", sid, "p2", cwd),
        ev_asst([{"type": "text", "text": "Marr wants coin: ten a month from the Ledger House."}], "a4",
                "2026-12-06T16:22:05Z", sid, cwd),
    ]


def write_jsonl(path, events):
    path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    return path


@pytest.fixture
def camp(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("BLADES_LLM_CMD", raising=False)
    monkeypatch.setenv("BLADES_CAMPAIGNS_DIR", str(tmp_path / "table" / "campaigns"))
    monkeypatch.setenv("BLADES_CAMPAIGN", "lt")
    store = CampaignStore(tmp_path / "table" / "campaigns", dice=Dice(seed=3))
    import_seed(store, "lantern_tide", name="lt")
    return store


@pytest.fixture
def narr(camp):
    log = NarrationLog(camp.dir("lt"))
    log.init()
    return log


def fake_llm(tmp_path, monkeypatch, answer):
    script = tmp_path / "fakellm.sh"
    script.write_text(f"#!/bin/sh\ncat > /dev/null\nprintf '%s\\n' {json.dumps(answer)}\n")
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("BLADES_LLM_CMD", str(script))
    return script


# ------------------------------------------------------------------ 1. the log: ids, chain, tamper, idempotency
def test_append_ids_and_chain(narr):
    a = narr.append("player", "hello", session=1, key="k1")
    b = narr.append("gm", "Fog on the canal.", session=1, key="k2")
    c = narr.append("player", "next", session=2, key="k3")
    assert (a["id"], b["id"], c["id"]) == ("s1.t1", "s1.t2", "s2.t1")
    assert [e["seq"] for e in (a, b, c)] == [1, 2, 3] and b["prev"] == a["h"]
    assert narr.append("player", "hello", session=1, key="k1") is None  # same key: no-op
    assert narr.verify() == []


def test_tamper_detected_edit_delete_truncate(narr, camp):
    for i in range(4):
        narr.append("gm", f"line {i}", session=1)
    p = narr.path
    lines = p.read_text().splitlines()
    p.write_text("\n".join([lines[0], lines[1].replace("line 1", "line ONE")] + lines[2:]) + "\n")
    assert any("edited" in x for x in NarrationLog(camp.dir("lt")).verify())
    p.write_text("\n".join([lines[0]] + lines[2:]) + "\n")  # deleted a middle line
    assert NarrationLog(camp.dir("lt")).verify()
    p.write_text("\n".join(lines[:3]) + "\n")  # truncated tail: HEAD disagrees
    probs = NarrationLog(camp.dir("lt")).verify()
    assert any("HEAD" in x for x in probs)
    with pytest.raises(TamperError):
        NarrationLog(camp.dir("lt")).append("gm", "more")
    assert any("tampered" in e for e in lint_campaign(camp.dir("lt"))["errors"])


# ------------------------------------------------------------------ 2. importers
def test_claude_session_import_turns_dice_and_idempotent(tmp_path, narr):
    f = write_jsonl(tmp_path / "s.jsonl", session_events())
    utts = parse_claude_session(f)
    assert [u.speaker for u in utts] == ["player", "dice", "gm", "player", "gm"]
    gm = utts[2].text
    assert "Fog on the canal" in gm and "Ash slips past him" in gm  # the whole turn, both messages
    assert utts[1].text.startswith("🎲 Ash · Prowl") and utts[1].extra["log_ref"] == "12"
    r = import_file(narr, f)
    assert r["added"] == 5 and r["first"] == "s1.t1"
    assert import_file(narr, f)["added"] == 0  # re-import: nothing new
    # a fork (same message uuids/prompt ids, new session id) adds nothing but its own new turns
    fork = session_events(sid="S2") + [ev_user("and Kestrel?", "u9", "2026-12-09T21:30:00Z", "S2", "p9"),
                                        ev_asst([{"type": "text", "text": "Kestrel is +2 since the bouncers."}], "a9",
                                                "2026-12-09T21:30:05Z", "S2")]
    r2 = import_file(narr, write_jsonl(tmp_path / "fork.jsonl", fork))
    assert r2["added"] == 2 and r2["first"] == "s2.t1"


def test_import_time_range_and_turns(tmp_path, narr):
    f = write_jsonl(tmp_path / "s.jsonl", session_events())
    r = import_file(narr, f, since="2026-12-06T16:21")
    assert r["added"] == 2 and narr.entries[0]["text"] == "what does Marr want?"
    log2 = NarrationLog(tmp_path / "other")
    r = import_file(log2, f, turns=(1, 1))
    assert r["added"] == 3


def test_chat_md_and_txt_import(tmp_path, narr):
    md = tmp_path / "chat.md"
    md.write_text("## PLAYER\n\nhi\n\n## GM\n\nThe canal is cold.\n\n## DICE\n\n🎲 [3, 5]\n\n## PLAYER\n\nhi\n")
    r = import_file(narr, md)
    assert r["added"] == 4  # the repeated "hi" is a second utterance, not a duplicate
    assert import_file(narr, md)["added"] == 0
    assert parse_chat_text("User: a\nmore\nAssistant: b") == [("player", "a\nmore"), ("gm", "b")]
    assert parse_chat_text("**Player:** x\n**GM:** y") == [("player", "x"), ("gm", "y")]


def test_gm_turn_captured_in_pieces_gets_only_the_remainder(tmp_path, narr):
    evs = session_events()[:2]
    f = write_jsonl(tmp_path / "s.jsonl", evs)
    capture_transcript(narr, str(f))
    assert [e["speaker"] for e in narr.entries] == ["player", "gm"]
    write_jsonl(f, session_events()[:5])  # the turn went on (tool call, more text)
    capture_transcript(narr, str(f))
    gms = [e for e in narr.entries if e["speaker"] == "gm"]
    assert len(gms) == 2 and gms[1]["text"].startswith("🎲 Ash · Prowl 2d → 6") and "Fog" not in gms[1]["text"]
    capture_transcript(narr, str(f))
    assert len([e for e in narr.entries if e["speaker"] == "gm"]) == 2


# ------------------------------------------------------------------ 3. recall, retcon, dossier, ledger
def seeded_canon(narr, camp):
    narr.append("gm", "Marr's man laughs. \"Marr doesn't do causes, lady. Marr does coin.\"", session=1)
    narr.append("gm", "Old Marr, smuggler: 10 a month (eyes on the canals).", session=1)
    narr.append("gm", "Marr is drowning in debt to the Ledger House and they promised him a canal.", session=2)
    narr.append("player", "Kestrel is +2, Ilaria treated her bouncers for free.", session=2)
    return Canon(camp.dir("lt"))


def test_recall_verbatim_ids_and_context(narr, camp):
    c = seeded_canon(narr, camp)
    out = c.recall("Marr coin causes", context=1)
    assert "[s1.t1]" in out and "Marr does coin" in out and "narr show" in out
    assert "s1.t2" in out  # a context neighbour
    assert "Canon is silent" in c.recall("zeppelin armada")


def test_retcon_autofinds_ref_and_shows_first(narr, camp):
    c = seeded_canon(narr, camp)
    e = c.retcon("Marr is in debt to the Ledger House and was promised a canal",
                 "Marr does coin: 10 a month from the Ledger House")
    assert e["refs"] == ["s2.t1"] and e["kind"] == "retcon"
    with pytest.raises(ValueError):
        c.retcon("Marr is in debt to the Ledger House and was promised a canal",
                 "Marr does coin: 10 a month from the Ledger House")
    out = c.recall("Marr debt canal")
    assert out.index("CORRECTIONS") < out.index("[s2.t1]") and "partly retracted" in out
    assert "corrected by" in c.show("s2.t1")
    with pytest.raises(ValueError):
        c.retcon("x", "y", refs=["s9.t9"])


def test_dossier_cites_ids_and_silent_canon(narr, camp):
    c = seeded_canon(narr, camp)
    d = c.dossier("Old Marr")
    assert "first appears [s1.t1]" in d and "s2.t1" in d
    assert "Canon is silent" in c.dossier("Nobody Atall")


def test_ledger_open_settle_reopen(camp):
    L = Ledger(camp.dir("lt"))
    it = L.add("3 coin to find who feeds the Ledger House about Marisol", who="Corin", kind="offer", refs=["s3.t4"])
    assert it["lid"] == "L1" and L.add("3 coin to find who feeds the Ledger House about Marisol", who="Corin") is None
    assert [i["lid"] for i in L.match("Corin coin")] == ["L1"]
    L.settle("L1", "bagman intercepted", refs=["s3.t9"])
    assert L.open_items() == [] and "SETTLED" in L.render(include_settled=True)
    L.reopen("L1", "Kestrel never paid")
    assert L.open_items()[0]["lid"] == "L1"
    with pytest.raises(KeyError):
        L.settle("L9")


def test_named_in_uses_state_names_and_aliases(narr, camp):
    c = Canon(camp.dir("lt"))
    names = c.named_in("Old Marr and Mother Kestrel met Ash at the docks; Crane sent word")
    assert "Old Marr" in names or "Rival smugglers" in names
    assert any("Kestrel" in n for n in names) and "Ash" not in names


# ------------------------------------------------------------------ 4. checks (LLM-agnostic backend)
def test_check_draft_with_any_llm_command(tmp_path, monkeypatch, narr, camp):
    c = seeded_canon(narr, camp)
    fake_llm(tmp_path, monkeypatch, "CONTRADICTION | Marr owes a debt | Marr does coin | s1.t1")
    r = c.check_draft("Old Marr owes a debt to the Ledger House.")
    assert not r["ok"] and r["issues"][0]["ref"] == "s1.t1"
    code, out = bcli.run(["check-draft", "Old Marr owes a debt to the Ledger House."], store=camp)
    assert code == 0 and "CONTRADICTION" in out and "[s1.t1]" in out
    fake_llm(tmp_path, monkeypatch, "OK")
    assert "OK" in bcli.run(["check-draft", "Rain."], store=camp)[1]


def test_parse_issues_formats():
    got = parse_issues("- CONTRADICTION | a | b | s1.t2\nnoise\nUNSUPPORTED | c | canon silent | - | s3.t4")
    assert [(i["type"], i["ref"], i["at"]) for i in got] == [("CONTRADICTION", "s1.t2", ""), ("UNSUPPORTED", "", "s3.t4")]


def test_audit_session_appends_errata(tmp_path, monkeypatch, narr, camp):
    c = seeded_canon(narr, camp)
    fake_llm(tmp_path, monkeypatch, "CONTRADICTION | drowning in debt | Marr does coin | s1.t1 | s2.t1")
    r = c.audit_session(2)
    assert r["errata"] == 1 and NarrationLog(camp.dir("lt")).errata()[-1]["refs"] == ["s2.t1"]


# ------------------------------------------------------------------ 5. hooks
def prompt_inp(tmp_path, text, pid, sid="S1"):
    return {"prompt": text, "prompt_id": pid, "session_id": sid, "transcript_path": str(tmp_path / "s.jsonl"),
            "hook_event_name": "UserPromptSubmit"}


def test_hooks_inert_without_narration(tmp_path, camp):
    write_jsonl(tmp_path / "s.jsonl", session_events())
    cchooks.handle("prompt_lite", prompt_inp(tmp_path, "hello", "p1"))
    cchooks.handle("stop", {"transcript_path": str(tmp_path / "s.jsonl"), "session_id": "S1"})
    assert not (camp.dir("lt") / "narration").exists()


def test_hooks_capture_prompt_and_reply(tmp_path, narr, camp):
    f = write_jsonl(tmp_path / "s.jsonl", [])
    cchooks.handle("prompt_lite", prompt_inp(tmp_path, "we sneak onto the barge", "p1"))
    assert narr.__class__(camp.dir("lt")).entries[-1]["text"] == "we sneak onto the barge"
    write_jsonl(f, session_events()[:5])
    cchooks.handle("stop", {"transcript_path": str(f), "session_id": "S1"})
    ents = NarrationLog(camp.dir("lt")).entries
    assert [e["speaker"] for e in ents] == ["player", "dice", "gm"]  # the JSONL prompt (p1) was already captured
    assert ents[0]["src"]["via"] == "hook"


def test_precompact_and_compact_reinjects_scene(tmp_path, narr, camp):
    f = write_jsonl(tmp_path / "s.jsonl", session_events())
    cchooks.handle("precompact", {"transcript_path": str(f), "session_id": "S1"})
    assert len(NarrationLog(camp.dir("lt")).entries) == 5
    out = cchooks.handle("session_start", {"session_id": "S1", "source": "compact", "transcript_path": str(f)})
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert "compacted" in ctx and "ten a month" in ctx


def test_errata_delivered_on_next_prompt_once(tmp_path, narr, camp):
    c = seeded_canon(narr, camp)
    c.add_errata([{"type": "CONTRADICTION", "claim": "Marr owes", "canon": "Marr does coin", "ref": "s1.t1"}],
                 ["s2.t1"], by="checker")
    write_jsonl(tmp_path / "s.jsonl", [])
    ctx = cchooks.handle("prompt_lite", prompt_inp(tmp_path, "go on", "p7"))["hookSpecificOutput"]["additionalContext"]
    assert "correction" in ctx.lower() and "Marr does coin" in ctx
    out = cchooks.handle("prompt_lite", prompt_inp(tmp_path, "and then", "p8"))
    assert "Marr does coin" not in json.dumps(out)


def test_recall_inject_only_with_flag(tmp_path, narr, camp):
    seeded_canon(narr, camp)
    write_jsonl(tmp_path / "s.jsonl", [])
    out = cchooks.handle("prompt_lite", prompt_inp(tmp_path, "we visit Old Marr", "p1"))
    assert "CANON for what the player named" not in json.dumps(out)
    bcli.run(["configure", "--set", "recall_inject=true"], store=camp)
    out = cchooks.handle("prompt_lite", prompt_inp(tmp_path, "we visit Old Marr", "p2"))
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert "CANON for what the player named" in ctx and "s1.t1" in ctx


def test_gated_check_runs_only_for_known_names(tmp_path, monkeypatch, narr, camp):
    seeded_canon(narr, camp)
    bcli.run(["configure", "--set", "canon_check=gated"], store=camp)
    fake_llm(tmp_path, monkeypatch, "CONTRADICTION | Marr owes | Marr does coin | s1.t1")
    monkeypatch.setenv("BLADES_CHECK_SYNC", "1")
    monkeypatch.setenv("PYTHONPATH", str(ROOT / "src"))
    long_plain = "The rain keeps falling on the canal. " * 8
    f = write_jsonl(tmp_path / "s.jsonl", [ev_user("look around", "u1", "2026-12-10T10:00:00Z", "S1", "p1"),
                                             ev_asst([{"type": "text", "text": long_plain}], "a1", "2026-12-10T10:00:05Z")])
    cchooks.handle("stop", {"transcript_path": str(f), "session_id": "S1"})
    assert not NarrationLog(camp.dir("lt")).errata()
    named = "Old Marr leans on the rail; he owes the Ledger House a fortune, he says. " * 4
    write_jsonl(f, [ev_user("talk to Marr", "u2", "2026-12-10T10:01:00Z", "S1", "p2"),
                    ev_asst([{"type": "text", "text": named}], "a2", "2026-12-10T10:01:05Z")])
    cchooks.handle("stop", {"transcript_path": str(f), "session_id": "S1"})
    err = NarrationLog(camp.dir("lt")).errata()
    assert len(err) == 1 and err[0]["extra"]["by"] == "checker"
    ctx = cchooks.handle("prompt_lite", prompt_inp(tmp_path, "ok", "p3"))["hookSpecificOutput"]["additionalContext"]
    assert "Canon check of your previous reply" in ctx
    assert "check-draft" in ctx  # the gated rule, once per session


def test_guard_note_when_hooks_silent(narr, camp, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    code, out = bcli.run(["brief"], store=camp)
    assert "narration capture looks inactive" in out
    code, out = bcli.run(["brief"], store=camp)
    assert "narration capture looks inactive" not in out  # once per 30 min
    monkeypatch.delenv("CLAUDECODE")


# ------------------------------------------------------------------ 6. sweeper (play outside the table dir)
def test_sweep_finds_play_outside_table(tmp_path, narr, camp):
    table = camp.root.parent
    proj = tmp_path / "projects" / "-root"
    proj.mkdir(parents=True)
    played = session_events(sid="R1", cwd="/root", cmd=f"cd {table} && just roll ash prowl")
    dev = [ev_user("fix the tests", "d1", "2026-12-06T10:00:00Z", "D1", "dp1", "/root"),
           ev_asst([{"type": "tool_use", "id": "x", "name": "Bash", "input": {"command": "just test"}}], "d2",
                   "2026-12-06T10:00:05Z", "D1", "/root")]
    write_jsonl(proj / "R1.jsonl", played)
    write_jsonl(proj / "D1.jsonl", dev)
    assert game_turns(proj / "R1.jsonl", table) == {"p1"}
    r = sweep(narr, table, projects=tmp_path / "projects")
    assert r["added"] == 5 and len(r["sessions"]) == 1  # the dev session is skipped; the window keeps turn 2
    assert sweep(narr, table, projects=tmp_path / "projects")["added"] == 0
    code, out = bcli.run(["capture", "--dry-run", "--file", str(proj / "R1.jsonl")], store=camp)
    assert code == 0 and "0 new" in out


# ------------------------------------------------------------------ 7. CLI + bootstrap
def test_cli_narr_commands(tmp_path, camp):
    f = write_jsonl(tmp_path / "s.jsonl", session_events())
    assert "created" in bcli.run(["narr", "init"], store=camp)[1]
    out = bcli.run(["narr", "import", str(f)], store=camp)[1]
    assert "+5 new" in out
    assert "Fog on the canal" in bcli.run(["narr", "show", "s1.t3", "--before", "1"], store=camp)[1]
    assert "hash chain intact" in bcli.run(["narr", "verify"], store=camp)[1]
    assert "s1:" in bcli.run(["narr", "sessions"], store=camp)[1]
    assert "reindexed" in bcli.run(["narr", "reindex"], store=camp)[1]
    assert "rendered s1.md" in bcli.run(["narr", "render"], store=camp)[1]
    assert "[s1.t" in bcli.run(["recall", "Marr", "coin"], store=camp)[1]
    out = bcli.run(["retcon", "Marr does coin, not causes", "Marr does coin, never causes", "--ref", "s1.t3"], store=camp)[1]
    assert "recorded [s1.t6]" in out
    assert "added L1" in bcli.run(["ledger", "add", "pay Marr weekly", "--who", "Old Marr", "--kind", "debt"], store=camp)[1]
    assert "L1" in bcli.run(["ledger"], store=camp)[1]
    assert "usage:" in bcli.run(["recall", "--help"], store=camp)[1]
    assert bcli.run(["narr", "show"], store=camp)[0] == 2


def test_bootstrap_with_ranges_retcons_and_ledger(tmp_path, camp):
    f = write_jsonl(tmp_path / "s.jsonl", session_events())
    g = write_jsonl(tmp_path / "t.jsonl", session_events(sid="S9")[:1] and [
        ev_user("is Kestrel angry?", "k1", "2026-12-09T21:00:00Z", "S9", "kp1"),
        ev_asst([{"type": "text", "text": "Kestrel is furious with you."}], "k2", "2026-12-09T21:00:05Z", "S9")])
    rj = tmp_path / "retcons.json"
    rj.write_text(json.dumps([{"wrong": "Kestrel is furious", "right": "Kestrel is +2: Ilaria treated her bouncers"}]))
    lj = tmp_path / "ledger.json"
    lj.write_text(json.dumps([{"text": "1 coin a week to Old Marr", "who": "Old Marr", "kind": "debt", "ref": "s1.t5"},
                              {"text": "3 coin job", "who": "Corin", "kind": "offer", "settled": "done"}]))
    out = bcli.run(["narr", "bootstrap", f"{f}@..2026-12-06T16:21", str(g), "--retcons", str(rj),
                    "--ledger", str(lj)], store=camp)[1]
    assert "+3" in out and "retcons: +1 of 1" in out and "ledger: +2 of 2" in out and "verify: OK" in out
    log = NarrationLog(camp.dir("lt"))
    assert log.retcons()[0]["refs"] == ["s2.t2"]
    assert (log.dir / "sessions" / "s2.md").read_text().count("corrected by") == 1
    assert len(Ledger(camp.dir("lt")).open_items()) == 1
    out2 = bcli.run(["narr", "bootstrap", str(f), str(g), "--retcons", str(rj)], store=camp)[1]
    assert "retcons: +0 of 1" in out2


# ------------------------------------------------------------------ 8. passive heat (bug I)
def test_passive_heat_applies_in_a_downtime_without_score(eng):
    eng.crew["heat"] = 4
    out = eng.start_downtime()
    assert out["passive_heat"]["reduction"] == 2 and eng.crew["heat"] == 2
    eng.downtime_activity("ash", "train", track="resolve")
    assert eng.crew["heat"] == 2  # once per downtime


def test_passive_heat_still_once_with_entanglement(eng):
    eng.crew["heat"] = 5
    eng.begin_downtime(entanglement=True)
    assert eng.crew["heat"] == 5  # waits for the entanglement roll
    eng.roll_entanglement(manual=[3, 2])
    assert eng.crew["heat"] == 3
    eng.downtime_activity("ash", "train", track="resolve")
    assert eng.crew["heat"] == 3


def test_passive_heat_first_activity_of_old_downtime(eng):
    eng.crew["heat"] = 4
    eng.state["phase"] = "downtime"
    eng.state["downtime"] = {"entanglement_pending": False, "passive_heat_applied": False, "actions": {}}
    eng.downtime_activity("ash", "train", track="resolve")
    assert eng.crew["heat"] == 2


# ------------------------------------------------------------------ 9. dashboard + MCP + template
def test_dashboard_canon_endpoints(narr, camp):
    c = seeded_canon(narr, camp)
    c.retcon("drowning in debt", "Marr does coin", refs=["s2.t1"])
    Ledger(camp.dir("lt")).add("3 coin job", who="Corin", kind="offer", refs=["s1.t1"])
    srv = dashboard.make_server(camp, "lt", "127.0.0.1", 0)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        get = lambda p: json.loads(urllib.request.urlopen(base + p, timeout=5).read())  # noqa: E731
        snap = get("/api/snapshot")
        assert snap["canon"]["enabled"] and snap["canon"]["open_business"][0]["who"] == "Corin"
        assert snap["canon"]["corrections"][0]["kind"] == "retcon"
        r = get("/api/recall?q=Marr+debt&context=1")
        assert r["corrections"] and any(h["corrected_by"] for h in r["hits"])
        n = get("/api/narr?id=s1.t2&before=1&after=1")
        assert [e["id"] for e in n["entries"]] == ["s1.t1", "s1.t2"]
        assert "s1.t1" in get("/api/dossier?name=Old%20Marr")["text"]
        html = urllib.request.urlopen(base + "/", timeout=5).read().decode()
        for sec in ("Canon (verbatim narration)", "Open business", "Corrections", "/api/recall", "/api/dossier"):
            assert sec in html
    finally:
        srv.shutdown()
        srv.server_close()


def test_mcp_canon_tools_opt_in(narr, camp, monkeypatch):
    import asyncio

    from blades_mcp.server import build_server

    seeded_canon(narr, camp)
    names = {t.name for t in asyncio.run(build_server(camp).list_tools())}
    assert "recall" not in names
    monkeypatch.setenv("BLADES_EXTRA_TOOLS", "canon")
    s = build_server(camp)
    names = {t.name for t in asyncio.run(s.list_tools())}
    assert {"recall", "narr_show", "dossier", "retcon", "ledger", "check_draft"} <= names
    res = asyncio.run(s.call_tool("recall", {"campaign": "lt", "query": "Marr coin"}))
    assert "[s1.t1]" in res.content[0].text


def test_new_table_template(tmp_path):
    from blades_mcp.table import new_table

    r = new_table(tmp_path / "t", seed="lantern_tide")
    d = Path(r["dir"])
    assert (d / "campaigns" / "lantern_tide" / "narration" / "narration.jsonl").exists()
    st = json.loads((d / ".claude" / "settings.json").read_text())
    assert "PreCompact" in st["hooks"] and "precompact" in json.dumps(st["hooks"]["PreCompact"])
    assert (d / ".claude" / "agents" / "canon-checker.md").exists()
    md = (d / "CLAUDE.md").read_text()
    for rule in ("Play scenes in beats", "decision point", "just recall", "Style anchor", "Marr does **coin**",
                 "open business"):
        assert rule in md
    skill = (d / ".claude" / "skills" / "blades-gm" / "SKILL.md").read_text()
    assert "just recall" in skill and "just retcon" in skill
