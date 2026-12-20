"""Voice table, gamestry side (contract C3): MCP over HTTP, agency checks inside the tools, media (fake avis +
fake advisory), the turn webhook, the game service process and the launcher (dry run, key parsing).
Every server binds a random loopback port; nothing touches table/campaigns."""
import asyncio
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from blades_mcp import agency, bcli, media
from blades_mcp.canon import NarrationLog
from blades_mcp.canon.capture import capture_turn
from blades_mcp.dice import Dice
from blades_mcp.importer import import_seed
from blades_mcp.playerturns import ClaudeTranscriptSource, TurnStore
from blades_mcp.server import build_server
from blades_mcp.store import CampaignStore
from test_round11 import _clean_env
from test_round14 import ev_asst, ev_user, write_jsonl

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def camp(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    for v in ("BLADES_ADVISORY_URL", "BLADES_AVIS_URL", "AVIS_SERVE_TOKEN_FILE", "ADVISORY_SERVICE_TOKEN",
              "BLADES_TURN_TOKEN", "ADVISORY_TURN_WEBHOOK_TOKEN", "CLAUDECODE"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("BLADES_CAMPAIGNS_DIR", str(tmp_path / "table" / "campaigns"))
    monkeypatch.setenv("BLADES_CAMPAIGN", "lt")
    store = CampaignStore(tmp_path / "table" / "campaigns", dice=Dice(seed=3))
    import_seed(store, "lantern_tide", name="lt")
    return store


def call(server, tool, **args):
    try:
        res = asyncio.run(server.call_tool(tool, {"campaign": "lt", **args}))
    except Exception as e:  # noqa: BLE001 - in-process calls raise ToolError
        return True, str(e)
    err = bool(getattr(res, "isError", False) or getattr(res, "is_error", False))
    return err, (res.content[0].text if res.content else "")


def wait_http(url: str, secs: float = 20) -> None:
    t0 = time.time()
    while time.time() - t0 < secs:
        try:
            urllib.request.urlopen(url, timeout=1).read()
            return
        except Exception:  # noqa: BLE001
            time.sleep(0.2)
    raise AssertionError(f"{url} did not come up")


def post(url: str, body: dict, headers: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"content-type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


# ------------------------------------------------------------------ agency inside the tools
def test_player_text_strips_advisory_framing():
    p = ("<!-- advise-settings preset=x lang=en -->\n[heard during=answer state=ended line=3/3]\n"
         "[12:01:02] Ash sneaks to the window <!-- advise-seg:a1 -->\n[12:01:09] prowl, roll it <!-- advise-seg:a2 -->")
    assert agency.player_text(p) == "Ash sneaks to the window\nprowl, roll it"


def test_tool_moves_cover_player_owned_tools():
    k = lambda t, **a: [m["kind"] for m in agency.tool_moves(t, a)]  # noqa: E731
    assert k("action_roll", character="ash", action="prowl") == ["action"]
    assert k("action_roll", character="ash", action="prowl", push="dice") == ["action", "push"]
    assert k("action_roll", character="ash", action="prowl", amend_last="push_dice") == ["push"]
    assert k("resist", character="ash", attribute="prowess") == ["resist"]
    assert k("consequence", op="accept", character="ash") == ["resist"]
    assert k("consequence", op="list") == []
    assert k("downtime", op="activity", character="ash", activity="indulge") == ["activity"]
    assert k("downtime", op="activities", activities=[{"character": "ash", "activity": "train"}]) == ["activity"]
    assert k("score", op="start", name="x") == ["engagement"]
    assert k("advance", op="choose", character="ash", choice="Reckless") == ["choose"]
    assert k("fortune_roll", dice=2, reason="x") == [] and k("get_state") == []


def test_roll_guard_inside_tools_with_turn_store(camp, tmp_path):
    turns = TurnStore(tmp_path / "turns.json")
    srv = build_server(camp, player_source=turns)
    # no current turn known: the tools do not block (unchanged behaviour)
    assert not call(srv, "action_roll", character="ash", action="prowl", manual_dice=[4, 2, 6])[0]
    turns.start("[10:00:01] I look around the room <!-- advise-seg:1 -->", "S1")
    err, text = call(srv, "action_roll", character="ash", action="skirmish", manual_dice=[1, 2])
    assert not err  # manual dice: the player rolled them
    err, text = call(srv, "action_roll", character="ash", action="wreck")
    assert err and "hasn't picked" in text and "Nothing was rolled" in text
    err, _ = call(srv, "resist", character="ash", attribute="prowess")
    assert err
    turns.start("Wreck it, roll it", "S1")
    assert not call(srv, "action_roll", character="ash", action="wreck")[0]
    # an offer in the previous reply + "option 2"
    turns.finish("Wreck it, roll it", "Options: 1. Prowl past. 2. Consort with the guard.", "S1", "t1")
    assert turns.latest() is None  # the turn is over
    turns.start("option 2", "S1")
    assert turns.latest() == ("option 2", "Options: 1. Prowl past. 2. Consort with the guard.")
    assert not call(srv, "action_roll", character="ash", action="consort")[0]
    # persisted across a restart of the service
    assert TurnStore(tmp_path / "turns.json").latest()[0] == "option 2"
    # warn mode lets it through with a note; off skips the check
    bcli.run(["-c", "lt", "guard", "warn"], store=camp)
    err, text = call(srv, "action_roll", character="ash", action="survey")
    assert not err and "before the player picked" in text  # the note rides on this response (reminders)
    bcli.run(["-c", "lt", "guard", "block"], store=camp)
    assert call(srv, "action_roll", character="ash", action="survey")[0]


def test_cli_and_plain_server_are_unchanged(camp):
    # no player source: the MCP tools and the CLI never consult a prompt (Claude Code's hook guards the CLI)
    assert not call(build_server(camp), "action_roll", character="ash", action="wreck")[0]
    code, out = bcli.run(["-c", "lt", "roll", "ash", "wreck", "--dice", "3,4"], store=camp)
    assert code == 0, out


def test_claude_transcript_source(camp, tmp_path):
    proj = tmp_path / "projects" / "-x"
    proj.mkdir(parents=True)
    write_jsonl(proj / "SID.jsonl", [ev_user("Ash prowls to the door", "u1", "2026-12-16T10:00:00Z", pid="p1")])
    src = ClaudeTranscriptSource(camp, lambda: "lt", projects=tmp_path / "projects")
    assert src.latest() is None
    (camp.dir("lt") / "hook_state.json").write_text(json.dumps({"last_prompt_session": "SID"}))
    assert src.latest() == ("Ash prowls to the door", "")
    srv = build_server(camp, player_source=src)
    assert not call(srv, "action_roll", character="ash", action="prowl")[0]
    assert call(srv, "action_roll", character="ash", action="wreck")[0]


# ------------------------------------------------------------------ fakes: avis serve (C1) + advisory (C2)
class FakeAvis:
    def __init__(self, token="tok"):
        self.token, self.jobs, self.n, self.events = token, {}, 0, []
        self.reject = None
        self.holds = []
        fa = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _j(self, code, obj):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if self.path == "/health":
                    return self._j(200, {"ok": True})
                if self.headers.get("Authorization") != f"Bearer {fa.token}":
                    return self._j(401, {"error": "unauthorized"})
                if self.path.startswith("/v1/jobs/"):
                    j = fa.jobs.get(self.path.rsplit("/", 1)[1])
                    return self._j(200 if j else 404, j or {"error": "no job"})
                if self.path == "/v1/events":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    for ev in fa.events:
                        self.wfile.write(f": ping\n\nevent: job\ndata: {json.dumps(ev)}\n\n".encode())
                    return
                self._j(404, {})

            def do_POST(self):
                if self.headers.get("Authorization") != f"Bearer {fa.token}":
                    return self._j(401, {"error": "unauthorized"})
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/v1/speech/hold":
                    fa.holds.append(body)
                    return self._j(200, {"open": body["seconds"] > 0})
                if fa.reject:
                    return self._j(400, {"error": fa.reject})
                fa.n += 1
                jid = f"j{fa.n:04d}"
                fa.jobs[jid] = {"id": jid, "status": "queued", **body}
                self._j(202, {"id": jid, "status": "queued"})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


class FakeAdvisory:
    def __init__(self):
        self.got = []
        fa = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fa.got.append((self.path, self.headers.get("x-advisory-service-token"), body))
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


@pytest.fixture
def fakes(tmp_path, monkeypatch):
    av, ad = FakeAvis(), FakeAdvisory()
    tf = tmp_path / "avis.token"
    tf.write_text("tok\n")
    monkeypatch.setenv("BLADES_AVIS_URL", av.url)
    monkeypatch.setenv("AVIS_SERVE_TOKEN_FILE", str(tf))
    monkeypatch.setenv("BLADES_ADVISORY_URL", ad.url)
    monkeypatch.setenv("ADVISORY_SERVICE_TOKEN", "svc-token-0123456789")
    yield av, ad
    av.srv.shutdown()
    ad.srv.shutdown()


def test_scene_tool_posts_jobs_and_pending_events(camp, fakes):
    av, ad = fakes
    srv = build_server(camp, extra_tools=["media"])
    err, text = call(srv, "scene", title="The Drowned Chapel", art="a flooded chapel, green lamplight",
                     music="slow dripping dread")
    assert not err, text
    assert "![The Drowned Chapel](media:j0001)" in text and "[♪ The Drowned Chapel: slow dripping dread](media:j0002)" in text
    img, mus = av.jobs["j0001"], av.jobs["j0002"]
    assert img["kind"] == "image" and img["model"] == "sdxl" and img["params"]["size"] == "768x512"
    assert img["group"] == "scene-art" and Path(img["out_dir"]) == (camp.dir("lt") / "media").resolve()
    assert "flooded chapel" in img["params"]["prompt"]
    assert mus["kind"] == "music" and mus["model"] == "sa3" and mus["params"]["instrumental"] is True
    assert mus["params"]["duration"] == 90 and mus["group"] == "scene-music"
    evs = [(p, t, b) for p, t, b in ad.got]
    assert [b["status"] for _, _, b in evs] == ["pending", "pending"]
    assert evs[0][0] == "/api/media/events" and evs[0][1] == "svc-token-0123456789"
    assert evs[0][2]["kind"] == "image" and evs[1][2]["kind"] == "audio" and evs[1][2]["loop"] is True
    log = camp.read_log("lt")
    assert log[-1]["type"] == "scene" and log[-1]["title"] == "The Drowned Chapel"
    idx = media.read_index(camp.dir("lt") / "media")
    assert set(idx) == {"j0001", "j0002"} and idx["j0001"]["status"] == "pending"
    err, text = call(srv, "art", prompt="Marr's man in the doorway", caption="The offer")
    assert not err and text == "![The offer](media:j0003)"
    err, text = call(srv, "music", mood="tense chase")
    assert not err and text.startswith("[♪ tense chase](media:j0004)")


def test_watcher_posts_ready_and_failed(camp, fakes):
    av, ad = fakes
    srv = build_server(camp, extra_tools=["media"])
    call(srv, "scene", title="Docks", art="grey docks at dawn", music="gulls")
    mdir = camp.dir("lt") / "media"
    (mdir / "j0001.png").write_bytes(b"png")
    (mdir / "j0002.mp3").write_bytes(b"mp3")
    ad.got.clear()
    w = media.Watcher(mdir)
    av.events = [{"id": "j0001", "status": "running"},
                 {"id": "j0001", "status": "done", "files": [str(mdir / "j0001.png")], "seconds": 61},
                 {"id": "j0002", "status": "failed", "error": "CUDA out of memory"},
                 {"id": "zzz", "status": "done", "files": ["/elsewhere/x.png"]}]
    for ev in av.events:
        w.handle(ev)
    w.handle(av.events[1])  # a repeated event posts nothing twice
    bodies = [b for _, _, b in ad.got]
    assert bodies == [{"ref": "j0001", "kind": "image", "caption": "Docks", "status": "ready",
                       "url": "/media/campaign/j0001.png"},
                      {"ref": "j0002", "kind": "audio", "caption": "Docks: gulls", "loop": True, "status": "failed"}]
    idx = media.read_index(mdir)
    assert idx["j0001"]["status"] == "ready" and idx["j0001"]["file"] == "j0001.png"
    assert idx["j0002"]["status"] == "failed" and "CUDA" in idx["j0002"]["error"]


def test_watcher_follows_sse_and_catches_up(camp, fakes):
    av, ad = fakes
    srv = build_server(camp, extra_tools=["media"])
    call(srv, "art", prompt="a lamp", caption="Lamp")
    call(srv, "art", prompt="a boat", caption="Boat")
    mdir = camp.dir("lt") / "media"
    for j in ("j0001", "j0002"):
        (mdir / f"{j}.png").write_bytes(b"png")
    av.jobs["j0001"].update(status="done", files=[str(mdir / "j0001.png")])  # finished while nobody watched
    av.events = [{"id": "j0002", "status": "done", "files": [str(mdir / "j0002.png")]}]
    ad.got.clear()
    w = media.Watcher(mdir)
    assert w.catch_up() == 1
    for ev in media.Avis().events(timeout=5):
        w.handle(ev)
    assert [(b["ref"], b["status"]) for _, _, b in ad.got] == [("j0001", "ready"), ("j0002", "ready")]


def test_media_degrades_when_avis_or_advisory_down(camp, monkeypatch, tmp_path):
    monkeypatch.setenv("BLADES_AVIS_URL", f"http://127.0.0.1:{free_port()}")
    monkeypatch.setenv("AVIS_SERVE_TOKEN_FILE", str(tmp_path / "none"))
    srv = build_server(camp, extra_tools=["media"])
    err, text = call(srv, "scene", title="Rooftops", art="wet slate roofs")
    assert not err and "image unavailable" in text and "unreachable" in text and "media:" not in text
    assert camp.read_log("lt")[-1]["type"] == "scene"  # the scene still opens
    err, text = call(srv, "art", prompt="x")
    assert err and "unavailable" in text
    code, out = bcli.run(["-c", "lt", "art", "a lamp"], store=camp)
    assert code == 1 and "avis serve" in out


def test_out_dir_refusal_names_the_fix(camp, fakes):
    av, _ = fakes
    av.reject = "out_dir must be an absolute path under one of: /avis/out"
    r = media.request(camp, "lt", "image", "a lamp")
    assert "AVIS_SERVE_OUT_ROOTS" in r["error"]


def test_advisory_down_keeps_placeholder(camp, fakes, monkeypatch):
    monkeypatch.setenv("BLADES_ADVISORY_URL", f"http://127.0.0.1:{free_port()}")
    r = media.request(camp, "lt", "image", "a lamp", "Lamp")
    assert r["markdown"] == "![Lamp](media:j0001)" and "not delivered" in r["note"]


def test_cli_scene_art_music(camp, fakes):
    code, out = bcli.run(["-c", "lt", "scene", "start", "The", "Drowned", "Chapel", "--art", "flooded chapel",
                          "--music", "dread"], store=camp)
    assert code == 0 and out.splitlines()[0] == "scene: The Drowned Chapel" and "(media:j0001)" in out, out
    code, out = bcli.run(["-c", "lt", "music", "rooftop chase", "--caption", "Pursuit"], store=camp)
    assert code == 0 and out == "[♪ Pursuit](media:j0003)"
    assert bcli.run(["-c", "lt", "scene", "--help"], store=camp)[1].startswith("usage: blades scene")
    recipes = (ROOT / "harness" / "extras.just").read_text()
    assert all(f"\n{c} *args:" in recipes for c in ("scene", "art", "music"))


# ------------------------------------------------------------------ turn webhook -> narration
def test_capture_turn_ids_ooc_and_idempotent(camp):
    log = NarrationLog(camp.dir("lt"))
    log.init()
    turn = {"user": "u", "workspace": "table", "session_id": "oc1", "turn_id": "T1",
            "prompt": "[10:00:00] Ash sneaks to the window <!-- advise-seg:a -->",
            "answer": "The shutter is latched. What does Ash do?", "finished_at": "2026-12-19T10:00:30Z"}
    r = capture_turn(log, turn)
    assert r["added"] == 2
    e = NarrationLog(camp.dir("lt")).entries
    assert [x["speaker"] for x in e] == ["player", "gm"] and e[0]["text"] == "Ash sneaks to the window"
    assert e[0]["key"] == "p:T1" and e[1]["key"] == "g:T1" and e[0]["src"]["type"] == "advisory"
    assert capture_turn(log, turn)["added"] == 0
    assert capture_turn(log, {**turn, "turn_id": "T2", "prompt": "OOC: what time is it"}).get("ooc")
    assert capture_turn(log, {**turn, "turn_id": "T3", "prompt": "hm", "answer": "[[quiet]]"})["added"] == 1
    assert NarrationLog(camp.dir("lt")).verify() == []


# ------------------------------------------------------------------ the processes
async def _mcp_session(url: str, steps):
    async with streamable_http_client(url) as streams:
        read, write = streams[0], streams[1]
        async with ClientSession(read, write) as s:
            await s.initialize()
            return await steps(s)


def _spawn(args, env, cwd=ROOT):
    return subprocess.Popen([PY, "-m", "blades_mcp.cli", *args], cwd=str(cwd), env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def _env(tmp_path, **extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("BLADES_", "ADVISORY_", "AVIS_"))
           or k == "BLADES_STORAGE"}  # the storage backend under test (D10)
    env.update(BLADES_CAMPAIGNS_DIR=str(tmp_path / "table" / "campaigns"), BLADES_CAMPAIGN="lt",
               BLADES_LOCK_DIR=str(tmp_path / "locks"), **extra)
    return env


def test_serve_http_same_tools_as_stdio(camp, tmp_path):
    port = free_port()
    p = _spawn(["serve", "--http", "--port", str(port)], _env(tmp_path, BLADES_SEED="7"))
    try:
        wait_http_mcp(port, p)

        async def steps(s):
            names = sorted(t.name for t in (await s.list_tools()).tools)
            r = await s.call_tool("get_state", {"campaign": "lt", "section": "ash"})
            return names, r.content[0].text
        names, ash = asyncio.run(_mcp_session(f"http://127.0.0.1:{port}/mcp", steps))
        stdio = sorted(t.name for t in asyncio.run(build_server(camp).list_tools()))
        assert names == stdio and "Ash" in ash
    finally:
        p.terminate()
        p.wait(10)


def wait_http_mcp(port, proc, secs=20):
    t0 = time.time()
    while time.time() - t0 < secs:
        if proc.poll() is not None:
            raise AssertionError(proc.stderr.read().decode())
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.2)
    raise AssertionError("server did not listen")


@pytest.mark.parametrize("dev", [False, True])
def test_game_service_turns_guard_and_capture(camp, tmp_path, dev):
    from blades_mcp import characters

    NarrationLog(camp.dir("lt")).init()
    (tmp_path / "face.png").write_bytes(b"\x89PNG-face")
    characters.upload(camp, "lt", "Ash", str(tmp_path / "face.png"), "portrait", approve=True)
    port = free_port()
    env = _env(tmp_path, BLADES_PLAY="1", ADVISORY_TURN_WEBHOOK_TOKEN="hook")
    p = _spawn(["service", "--port", str(port), "--dashboard-port", "0", "--no-watcher",
                "--state-dir", str(tmp_path / "state")] + (["--dev"] if dev else []), env)
    base = f"http://127.0.0.1:{port}"
    try:
        wait_http(base + "/health")
        h = json.loads(urllib.request.urlopen(base + "/health").read())
        assert h["campaign"] == "lt" and h["play"] is (not dev)
        lock = tmp_path / "locks" / "lt.lock"  # a play table holds the campaign (just play refuses meanwhile)
        assert lock.exists() is (not dev)
        ents = json.loads(urllib.request.urlopen(base + "/entities").read())  # advisory's book-view portraits
        assert [(e["id"], e["image"]) for e in ents] == [
            ("marisol_teve", "/media/campaign/characters/marisol_teve/portrait-v1.png")]
        assert "Ash" in ents[0]["names"]
        if not dev:
            assert json.loads(lock.read_text())["holder"] == "voice-table"
        H = {"x-advisory-webhook-token": "hook"}
        assert post(base + "/turn", {"event": "turn.start", "prompt": "x"})[0] == 401
        assert post(base + "/turn", {"event": "turn.other"}, H)[1].get("ignored") == "turn.other"
        code, out = post(base + "/turn", {"event": "turn.start", "session_id": "oc", "turn_id": "T1",
                                          "prompt": "[10:00:00] I look around <!-- advise-seg:1 -->",
                                          "started_at": "2026-12-19T09:59:59Z"}, H)
        assert code == 200 and out["event"] == "turn.start"
        assert NarrationLog(camp.dir("lt")).entries == []  # nothing is saved at turn start

        async def steps(s):
            names = {t.name for t in (await s.list_tools()).tools}
            bad = await s.call_tool("action_roll", {"campaign": "lt", "character": "ash", "action": "wreck"})
            ok = await s.call_tool("action_roll", {"campaign": "lt", "character": "ash", "action": "survey"})
            return names, bad, ok
        names, bad, ok = asyncio.run(_mcp_session(base + "/mcp", steps))
        assert not (getattr(ok, "isError", False) or getattr(ok, "is_error", False)), ok.content[0].text
        assert {"scene", "art", "music", "recall", "explain", "sheet"} <= names
        assert (getattr(bad, "isError", False) or getattr(bad, "is_error", False)) and "hasn't picked" in bad.content[0].text
        assert post(base + "/turn", {"prompt": "x", "answer": "y"})[0] == 401
        code, out = post(base + "/turn", {"event": "turn.end", "session_id": "oc", "turn_id": "T1",
                                          "prompt": "[10:00:00] I look around <!-- advise-seg:1 -->",
                                          "answer": "Rain. What does Ash do?", "finished_at": "2026-12-19T10:00:00Z"}, H)
        assert code == 200 and out["saved"] is (not dev)
        ents = NarrationLog(camp.dir("lt")).entries
        assert [e["key"] for e in ents] == ([] if dev else ["p:T1", "g:T1"])
        # the older body (no event) is a turn end too
        code, out = post(base + "/turn", {"turn_id": "T2", "prompt": "hm", "answer": "Rain."}, H)
        assert code == 200 and out["saved"] is (not dev)
    finally:
        p.terminate()
        p.wait(10)


# ------------------------------------------------------------------ the launcher
def test_read_env_var_reads_only_that_line(tmp_path):
    from blades_mcp.voicetable import read_env_var

    f = tmp_path / ".env"
    f.write_text("AUTH_MODE=cf\n# ANTHROPIC_API_KEY=commented\nexport ANTHROPIC_API_KEY=\"sk-ant-123\"\n"
                 "OTHER='x'\nANTHROPIC_API_KEY_OLD=nope\n")
    assert read_env_var(f, "ANTHROPIC_API_KEY") == "sk-ant-123"
    f.write_text("ANTHROPIC_API_KEY=sk-a # comment\n")
    assert read_env_var(f, "ANTHROPIC_API_KEY") == "sk-a"
    f.write_text("ANTHROPIC_API_KEY='q#x'\n")
    assert read_env_var(f, "ANTHROPIC_API_KEY") == "q#x"
    f.write_text("ANTHROPIC_API_KEY=\n")
    assert read_env_var(f, "ANTHROPIC_API_KEY") is None
    assert read_env_var(tmp_path / "missing", "ANTHROPIC_API_KEY") is None


def _args(**kw):
    d = dict(dev=False, campaign=None, port=8750, opencode_port=8752, mcp_port=8771, dashboard_port=8777,
             avis_port=8760, avis_tts_port=8742)
    d.update(kw)
    return SimpleNamespace(**d)


def test_launcher_plan_env_and_dry_run_hides_the_key(camp, tmp_path):
    from blades_mcp import voicetable as vt

    adv = tmp_path / "advisory"
    (adv / "server").mkdir(parents=True)
    (adv / "server" / "index.js").write_text("")
    (adv / ".env").write_text("AUTH_MODE=cf\nADVISORY_MODEL=ollama/x\nANTHROPIC_API_KEY=sk-ant-SECRET\n")
    env = {"ADVISORY_ROOT": str(adv), "AVIS_ROOT": str(tmp_path / "avis"), "PATH": os.environ["PATH"],
           "BLADES_CAMPAIGNS_DIR": str(tmp_path / "table" / "campaigns")}
    p = vt.plan(_args(), env, probe=False)
    ea, es = p["env_advisory"], p["env_service"]
    assert ea["ANTHROPIC_API_KEY"] == "sk-ant-SECRET" and p["key_source"] == "advisory .env"
    assert ea["AUTH_MODE"] == "dev" and ea["ADVISORY_MODEL"] == "anthropic/claude-opus-5-5"
    assert ea["PORT"] == "8750" and ea["OPENCODE_PORT"] == "8752" and ea["ADVISORY_AGENT"] == "gm"
    assert ea["UI_VIEW"] == "book" and ea["ADVISORY_TURN_WEBHOOK"] == "http://127.0.0.1:8771/turn"
    assert ea["ADVISORY_ENTITY_INDEX_URL"] == "http://127.0.0.1:8771/entities"  # book-view portraits
    assert ea["ADVISORY_SESSION_IMPORT"] == "1", "just app-history import needs POST /api/sessions/import"
    assert ea["ADVISORY_WORKSPACE_DIR"].endswith("/table")
    data = Path(ea["ADVISORY_DATA_DIR"])
    assert data == vt.REPO / ".voice" / "advisory"  # outside the agent's workspace
    assert not data.is_relative_to(Path(ea["ADVISORY_WORKSPACE_DIR"]))
    assert not Path(p["overlay"]).is_relative_to(Path(ea["ADVISORY_WORKSPACE_DIR"]))
    assert ea["ADVISORY_CONFIG_DIR"].endswith("blades_mcp/voice/config")
    assert ea["ADVISORY_UI_OVERLAY_DIR"].endswith("blades_mcp/voice/overlay")
    assert json.loads(ea["ADVISORY_PANELS"])[0]["url"] == "http://127.0.0.1:8777"
    assert ea["ADVISORY_MEDIA_DIRS"] == f"campaign={tmp_path / 'table' / 'campaigns' / 'lt' / 'media'}"
    assert ea["ADVISORY_TURN_WEBHOOK_TOKEN"] == es["ADVISORY_TURN_WEBHOOK_TOKEN"]
    assert ea["ADVISORY_SERVICE_TOKEN"] == es["ADVISORY_SERVICE_TOKEN"] and len(es["ADVISORY_SERVICE_TOKEN"]) >= 16
    assert ea["TTS_ENGINE"] == "piper"  # no avis facade probed
    assert ea["TTS_TEXT_PROFILE"] == "blades" and ea["TTS_TABLES"] == "first_cell"  # avis speech text profile
    assert Path(ea["TTS_TEXT_PROFILE_DIRS"], "blades.json").is_file()
    assert vt.plan(_args(), {**env, "VOICE_TABLE_TEXT_PROFILE": ""}, probe=False)["env_advisory"]["TTS_TEXT_PROFILE"] == ""
    assert "ADVISORY_MODELS" not in ea and ea["DOTENV_CONFIG_PATH"].endswith("empty.env")
    assert p["overlay_json"]["mcp"]["blades"]["url"] == "http://127.0.0.1:8771/mcp"
    assert es["BLADES_AUTO_MUSIC"] == "1"  # score / downtime starts cue music at the voice table
    assert es["BLADES_SPEECH_HOLD"] == "180"  # avis holds GPU jobs while a turn is written and read aloud
    assert es["BLADES_MUSIC_COMPOSER"] == "1" and es["ANTHROPIC_API_KEY"] == ea["ANTHROPIC_API_KEY"]  # the composer
    assert vt.plan(_args(), {**env, "BLADES_AUTO_MUSIC": "0"}, probe=False)["env_service"]["BLADES_AUTO_MUSIC"] == "0"
    assert es["BLADES_PLAY"] == "1" and vt.plan(_args(dev=True), env, probe=False)["env_service"]["BLADES_PLAY"] == "0"
    assert "--dev" in vt.plan(_args(dev=True), env, probe=False)["cmd_service"]
    text = vt.dry_run_text(p)
    assert "sk-ant-SECRET" not in text and "ANTHROPIC_API_KEY=<set from advisory .env>" in text
    assert es["ADVISORY_SERVICE_TOKEN"] not in text and "PORT=8750" in text and "UI_VIEW=book" in text
    # the environment wins over the file
    assert vt.plan(_args(), {**env, "ANTHROPIC_API_KEY": "sk-env"}, probe=False)["env_advisory"]["ANTHROPIC_API_KEY"] == "sk-env"
    (adv / ".env").write_text("AUTH_MODE=cf\n")
    p2 = vt.plan(_args(), env, probe=False)
    assert "ANTHROPIC_API_KEY" not in p2["env_service"]
    assert "ANTHROPIC_API_KEY" not in p2["env_advisory"] and any("ANTHROPIC_API_KEY missing" in w for w in p2["warnings"])
    assert "ANTHROPIC_API_KEY=<missing>" in vt.dry_run_text(p2)


def test_launcher_dry_run_starts_nothing(camp, tmp_path, monkeypatch, capsys):
    from blades_mcp import voicetable as vt

    monkeypatch.setenv("ADVISORY_ROOT", str(tmp_path / "nope"))
    monkeypatch.setattr(vt, "_up", lambda *a, **k: None)
    monkeypatch.setattr(vt, "port_free", lambda *a, **k: True)
    monkeypatch.setattr(vt.subprocess, "Popen", lambda *a, **k: pytest.fail("dry run started a process"))
    assert vt.main(["--dry-run", "--dev"]) == 0
    out = capsys.readouterr().out
    assert "dry run" in out and "advisory not found" in out and "BLADES_PLAY=0" in out
    assert not (tmp_path / "table" / "campaigns" / "lt" / "media").exists()
    sh = (ROOT / "harness" / "voice_table.sh").read_text()
    assert "blades_mcp.voicetable" in sh and "\nvoice-table *args:" in (ROOT / "harness" / "play.just").read_text()


def test_auto_music_at_score_and_downtime_start(camp, fakes, monkeypatch):
    av, ad = fakes
    srv = build_server(camp, extra_tools=["media"])
    err, text = call(srv, "score", op="start", name="Counting house", target="Ledger House", target_tier=2,
                     plan_type="stealth", detail="skylight")
    assert not err and "media:" not in text and not av.jobs  # BLADES_AUTO_MUSIC unset: off
    call(srv, "score", op="abort")
    monkeypatch.setenv("BLADES_AUTO_MUSIC", "1")
    err, text = call(srv, "score", op="start", name="Counting house", target="Ledger House", target_tier=2,
                     plan_type="stealth", detail="skylight")
    assert not err, text
    assert "places itself" in text and "media:" not in text  # placed by code, never by the GM
    job = av.jobs["j0001"]
    assert job["kind"] == "music" and job["group"] == "scene-music" and job["params"]["instrumental"] is True
    assert "held breath" in job["params"]["caption"] and "Ledger House" in job["params"]["caption"]
    assert ad.got[-1][2] == {"ref": "j0001", "kind": "audio", "status": "pending", "caption": "Counting house",
                             "loop": True}
    # the same score started again (replaced / after undo): no second cue
    err, text = call(srv, "score", op="start", name="Counting house", target="Ledger House")
    assert "media:" not in text and len(av.jobs) == 1
    # payoff opens downtime -> its cue, once
    err, text = call(srv, "score", op="payoff", coin=2, heat_profile="quiet", entanglement=False)
    assert not err, text
    assert "places itself" in text and "downtime after the job" in av.jobs["j0002"]["params"]["caption"]
    idx = media.read_index(camp.dir("lt") / "media")
    assert idx["j0001"]["cue"].startswith("score:") and idx["j0002"]["cue"] == "downtime:after:" + idx["j0001"]["cue"]
    err, text = call(srv, "downtime", op="start")  # already in downtime: nothing new
    assert "media:" not in text and len(av.jobs) == 2
    call(srv, "downtime", op="end")
    err, text = call(srv, "downtime", op="start")  # same downtime key (after the same score): not re-cued
    assert "media:" not in text and len(av.jobs) == 2


def test_auto_music_avis_down_is_quiet(camp, monkeypatch):
    monkeypatch.setenv("BLADES_AUTO_MUSIC", "1")
    monkeypatch.setenv("BLADES_AVIS_URL", f"http://127.0.0.1:{free_port()}")
    srv = build_server(camp, extra_tools=["media"])
    err, text = call(srv, "downtime", op="start")
    assert not err and "carry on without music" in text



def test_turn_hold_speech_first(camp, fakes, monkeypatch):
    av, _ = fakes
    assert media.turn_hold("turn.start", wait=True) is None and av.holds == []  # BLADES_SPEECH_HOLD unset: off
    monkeypatch.setenv("BLADES_SPEECH_HOLD", "180")
    assert media.turn_hold("turn.start", wait=True) == 180
    answer = "![The chapel](media:j1)\n\n" + "Rain hammers the slate roofs. " * 10 + '[[voice:pell]]"Go."[[/voice]]'
    secs = media.turn_hold("turn.end", answer, wait=True)
    assert 20 < secs < 30  # ~300 spoken characters at ~15/s, +5 s
    assert av.holds == [{"seconds": 180, "reason": "turn.start"}, {"seconds": round(secs, 1), "reason": "turn.end"}]
    assert media.turn_hold("turn.end", "x" * 100000, wait=True) == 180  # capped
    monkeypatch.setenv("BLADES_AVIS_URL", f"http://127.0.0.1:{free_port()}")
    assert media.turn_hold("turn.start", wait=True) == 180  # avis down: quiet


def test_turn_hold_synth_mode_releases_soon_after_the_turn(camp, fakes, monkeypatch):
    av, _ = fakes
    monkeypatch.setenv("BLADES_SPEECH_HOLD", "180")
    monkeypatch.setenv("BLADES_SPEECH_HOLD_END", "synth")
    assert media.turn_hold("turn.end", "Rain hammers the slate roofs. " * 40, wait=True) == 5.0
