"""`blades history export|import`: the story so far as a chat transcript for the voice table (contract C6)."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from blades_mcp import apphistory, bcli
from blades_mcp.canon import NarrationLog
from blades_mcp.dice import Dice
from blades_mcp.importer import import_seed
from blades_mcp.store import CampaignStore
from test_round11 import _clean_env


@pytest.fixture
def camp(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.delenv("ADVISORY_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("BLADES_ADVISORY_URL", raising=False)
    monkeypatch.setenv("BLADES_CAMPAIGNS_DIR", str(tmp_path / "table" / "campaigns"))
    monkeypatch.setenv("BLADES_CAMPAIGN", "lt")
    store = CampaignStore(tmp_path / "table" / "campaigns", dice=Dice(seed=3))
    import_seed(store, "lantern_tide", name="lt")
    log = NarrationLog(store.dir("lt"))
    log.init()
    ts = iter(f"2026-12-0{d}T10:{m:02d}:00+00:00" for d in range(1, 4) for m in range(60))
    add = lambda sp, text, s, **kw: log.append(sp, text, session=s, ts=next(ts), src={"type": "manual"}, **kw)  # noqa: E731
    add("player", "We take the ghost bottles job.", 1)
    add("gm", "## The barge\n\nFog on the **canal**. Edric's man waits by the crane. What does Ash do?", 1)
    add("player", "Ash sneaks aboard.", 1)
    add("dice", "[4, 6]", 1)
    add("gm", "Ash slips past the watch. The bottles hum in their crate.", 1)
    add("player", "OOC: can you fix the dice tool?", 2)
    add("gm", "Fixed the tool; tests pass.", 2)
    add("player", "We sell the bottles to Marr.", 2)
    add("dice", "🎲 Ash · Consort 2d (risky/standard) [3,5] → 5 partial success", 2)
    add("gm", "Marr pays four coin and smiles too wide. \"Pleasure, lady.\"", 2)
    add("player", "And Ilaria?", 3)
    add("player", "She checks the crate.", 3)
    add("gm", "Ilaria finds a ledger page under the straw.", 3)
    add("system", "RETCON: \"Marr paid five\" is NOT canon. Canon: four coin", 3, kind="retcon", refs=["s2.t5"])
    add("player", "Ash pockets the page.", 3)   # no answer yet: stays out of the transcript
    return store


def cli(store, *args):
    return bcli.run(["-c", "lt", *args], store=store)


def test_stream_roles_dice_and_ooc(camp):
    msgs = apphistory.stream(NarrationLog(camp.dir("lt")))
    roles = [m["role"] for m in msgs]
    assert roles == ["user", "assistant"] * 4 + ["user"]
    text = "\n".join(m["text"] for m in msgs)
    assert "fix the dice tool" not in text and "Fixed the tool" not in text, "OOC turn and its answer left out"
    assert msgs[3]["text"].startswith("🎲 [4, 6]\n\nAsh slips past"), "dice line in front of the GM page"
    assert msgs[5]["text"].startswith("🎲 Ash · Consort 2d"), "a 🎲 line is kept as is"
    assert msgs[6]["text"] == "And Ilaria?\n\nShe checks the crate.", "back-to-back player lines merge"
    assert msgs[1]["text"].startswith("## The barge"), "GM text verbatim (markdown kept)"
    assert msgs[6]["eids"] == ["s3.t1", "s3.t2"]


def test_window_starts_and_ends_on_a_gm_page(camp):
    msgs = apphistory.stream(NarrationLog(camp.dir("lt")))
    start = apphistory.window(msgs, 10_000, turns=2)
    assert msgs[start]["role"] == "assistant"
    assert msgs[-1]["role"] == "user", "the unanswered last line"
    assert sum(1 for m in msgs[start:-1] if m["role"] == "user") <= 2
    tiny = apphistory.window(msgs, apphistory.tokens(msgs[-2]["text"]), turns=None)
    assert msgs[tiny]["role"] == "assistant" and tiny == len(msgs) - 2


def test_export_seed_and_verbatim(camp):
    t = apphistory.build(camp, "lt", turns=1)
    msgs = t["messages"]
    seed = msgs[0]
    assert seed["role"] == "user" and seed["text"].startswith("# Previously on Lt")
    assert seed["display"].startswith("Previously on Lt: the story so far")
    for part in ("## Where things stand now", "## Earlier play, exchange by exchange", "## Corrections",
                 "Canon: four coin", "Do not recap again"):
        assert part in seed["text"], part
    assert "Fog on the canal" in seed["text"], "earlier exchanges are outlined (markdown stripped)"
    assert [m["role"] for m in msgs[1:]] == ["assistant", "user", "assistant"]
    assert msgs[1]["eid"] == "s2.t5" and msgs[-1]["eid"] == "s3.t3"
    assert msgs[-1]["text"] == "Ilaria finds a ledger page under the straw."
    assert t["key"] == "gamestry:lt:history" and t["title"] == "Lt — continued"
    assert t["stats"]["first"] == "s2.t5" and t["stats"]["verbatim_messages"] == 3
    assert all("src" not in m for m in msgs), "no capture metadata (paths, session ids) leaves the campaign"


def test_export_is_read_only(camp):
    sp = camp.space("lt")
    before = {rel: sp.read_text(rel) for rel in ("recent.json", "state.json", "narration/narration.jsonl")}
    code, out = cli(camp, "history", "export", "--md", "--turns", "2")
    assert code == 0 and "## PLAYER (seed)" in out and "## GM [s3.t3]" in out
    assert {rel: sp.read_text(rel) for rel in before} == before


def test_digest_file_and_pending(camp, tmp_path):
    d = tmp_path / "digest.md"
    d.write_text("Ash and Ilaria ran the barge job.", encoding="utf-8")  # raw-io: test digest file
    st = camp.load("lt")
    st["characters"]["ash"]["pending"] = [{"type": "advance", "track": "playbook"}]
    camp.save("lt", st)
    seed = apphistory.build(camp, "lt", digest_file=str(d))["messages"][0]["text"]
    assert "Ash and Ilaria ran the barge job." in seed
    assert "## Earlier play" not in seed
    assert "## Pending character choices" in seed and "pick a new special ability" in seed


class _Advisory(BaseHTTPRequestHandler):
    seen: list = []
    status = 201

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        type(self).seen.append((self.path, dict(self.headers), body))
        out = {"ok": True, "sessionId": "ses_x", "title": body["title"], "turns": 2, "activated": body["activate"]}
        if body.get("dryRun"):
            out = {"ok": True, "dryRun": True, "existing": None}
        if type(self).status == 409:
            out = {"error": "ALREADY_IMPORTED", "message": "already imported as ses_x"}
        data = json.dumps(out).encode()
        self.send_response(200 if body.get("dryRun") else type(self).status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


@pytest.fixture
def advisory():
    _Advisory.seen, _Advisory.status = [], 201
    srv = HTTPServer(("127.0.0.1", 0), _Advisory)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_import_posts_the_transcript(camp, advisory):
    code, out = cli(camp, "history", "import", "--url", advisory, "--token", "t" * 20, "--turns", "1")
    assert code == 0 and "session ses_x" in out and "active conversation" in out
    path, headers, body = _Advisory.seen[-1]
    assert path == "/api/sessions/import"
    assert {k.lower(): v for k, v in headers.items()}.get("x-advisory-service-token") == "t" * 20
    assert body["key"] == "gamestry:lt:history" and body["activate"] is True and body["force"] is False
    assert body["messages"][0]["display"].startswith("Previously on")
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user", "assistant"]
    assert body["messages"][1]["createdAt"] == "2026-12-01T10:09:00+00:00", "original time of the GM page"


def test_import_dry_run_refusal_and_unreachable(camp, advisory):
    code, out = cli(camp, "history", "import", "--url", advisory, "--dry-run")
    assert code == 0 and "not imported yet" in out and _Advisory.seen[-1][2]["dryRun"] is True
    _Advisory.status = 409
    code, out = cli(camp, "history", "import", "--url", advisory)
    assert code == 1 and "ALREADY_IMPORTED" in out
    code, out = cli(camp, "history", "import", "--url", "http://127.0.0.1:1")
    assert code == 1 and "UNREACHABLE" in out
