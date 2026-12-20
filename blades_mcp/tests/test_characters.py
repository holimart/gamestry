"""One face and one voice per character (docs/EXPLORE-character-identity.md §3.3-§4, contracts C5): the unified model
(lore entity + lore/assets.jsonl -> character_asset), alias resolution (PCs too), portraits through a fake avis,
approve/retire, voices (/v1/voices, preview, voice map to a fake advisory), cast references in scene art, the CLI,
and the dashboard's Characters view + read-only media route. Runs on both storage backends; nothing touches
table/campaigns; every server binds a random loopback port."""
import asyncio
import json
import sqlite3
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from blades_mcp import bcli, characters as C, dashboard, media, storage
from blades_mcp.dice import Dice
from blades_mcp.importer import import_seed
from blades_mcp.lore.campaign import lore_dir
from blades_mcp.lore.store import LoreStore
from blades_mcp.server import build_server
from blades_mcp.store import CampaignStore
from test_round11 import _clean_env

WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 28


# ------------------------------------------------------------------ fakes: avis serve (C1 + C5) and advisory (C2)
class FakeAvis:
    def __init__(self, token="tok"):
        self.token, self.jobs, self.n = token, {}, 0
        self.voices, self.previews, self.deleted = {}, [], []
        self.preview_json = False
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

            def _auth(self):
                if self.headers.get("Authorization") != f"Bearer {fa.token}":
                    self._j(401, {"error": "unauthorized"})
                    return False
                return True

            def do_GET(self):
                if not self._auth():
                    return
                if self.path.startswith("/v1/jobs/"):
                    j = fa.jobs.get(self.path.rsplit("/", 1)[1])
                    return self._j(200 if j else 404, j or {"error": "no job"})
                self._j(404, {})

            def do_DELETE(self):
                if not self._auth():
                    return
                vid = self.path.rsplit("/", 1)[1]
                fa.deleted.append(vid)
                fa.voices.pop(vid, None)
                self._j(200, {"ok": True})

            def do_POST(self):
                if not self._auth():
                    return
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/v1/voices":
                    if (body["spec"].get("refs") or [{}])[0].get("speaker") == "Nobody":
                        return self._j(400, {"error": "unknown speaker Nobody"})
                    fa.voices[body["id"]] = body["spec"]
                    return self._j(200, {"ok": True, "id": body["id"]})
                if self.path == "/v1/voices/preview":
                    if body["id"] not in fa.voices:
                        return self._j(404, {"error": "no voice"})
                    fa.previews.append(body)
                    if fa.preview_json:
                        return self._j(200, {"audio_b64": __import__("base64").b64encode(WAV).decode()})
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/wav")
                    self.send_header("Content-Length", str(len(WAV)))
                    self.end_headers()
                    self.wfile.write(WAV)
                    return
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
def camp(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    for v in ("BLADES_ADVISORY_URL", "BLADES_AVIS_URL", "AVIS_SERVE_TOKEN_FILE", "ADVISORY_SERVICE_TOKEN", "CLAUDECODE",
              "BLADES_CHARACTER_MODEL", "BLADES_MEDIA_REF_MODEL", "BLADES_CHARACTER_N"):
        monkeypatch.delenv(v, raising=False)
    root = tmp_path / "table" / "campaigns"
    monkeypatch.setenv("BLADES_CAMPAIGNS_DIR", str(root))
    monkeypatch.setenv("BLADES_CAMPAIGN", "lt")
    store = CampaignStore(root, dice=Dice(seed=3))
    import_seed(store, "lantern_tide", name="lt")
    lo = LoreStore(lore_dir(store, "lt"))
    lo.add_entity("Lady Vanna Strell", "npc", aliases=["Vanna"])
    lo.add_entity("Old Marr", "npc")
    lo.add_entity("Mother Kestrel", "npc")
    lo.add_entity("Pip Mott", "npc")
    lo.add_entity("Ledger House", "faction")
    for attr, val in (("hair", "silver-streaked black"), ("eyes", "grey"), ("attire", "mourning silks, a jet brooch"),
                      ("pronouns", "she/her"), ("age", "40"), ("voice", "low, amused, aristocratic")):
        lo.add_fact("lady_vanna_strell", attr, val)
    lo.save_entities()
    lo.recompute()
    lo.save_facts()
    return store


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


def call(server, tool, **args):
    try:
        res = asyncio.run(server.call_tool(tool, {"campaign": "lt", **args}))
    except Exception as e:  # noqa: BLE001 - in-process calls raise ToolError
        return True, str(e)
    err = bool(getattr(res, "isError", False) or getattr(res, "is_error", False))
    return err, res.content[0].text if res.content else ""


def finish_portraits(store, av, jid, n=2):
    """Simulate avis finishing a character job: n png files in its out_dir, then the watcher sees `done`."""
    job = av.jobs[jid]
    out = Path(job["out_dir"])
    files = []
    for i in range(n):
        f = out / f"{jid}_{i:02d}.png"
        f.write_bytes(b"\x89PNG" + bytes([i]) * 10)
        files.append(str(f))
    w = media.Watcher(media.media_dir(store, "lt"), post=lambda ev: None)
    return w.handle({"id": jid, "status": "done", "files": files, "seconds": 90})


# ------------------------------------------------------------------ model, storage, resolution
def test_route_and_round_trip_both_backends(tmp_path, monkeypatch, camp):
    assert storage.route("lore/assets.jsonl") == ("character_asset", storage.LINES)
    assert storage.route("lore/entities.json")[0] == "lore_doc"
    cast = C.Cast(camp, "lt")
    rec = cast.add_asset("lady_vanna_strell", "leitmotif", params={"prompt": "solo cello, D minor, slow waltz"})
    cast.set_status(rec["aid"], "approved")
    rows = camp.space("lt").asset_rows()
    assert [r["status"] for r in rows] == ["draft", "approved"] and rows[1]["aid"] == "lady_vanna_strell.leitmotif.v1"
    assert C.Cast(camp, "lt").current("lady_vanna_strell", "leitmotif")["aid"] == rec["aid"]
    sp = camp.space("lt")
    if sp.kind == "sqlite":
        c = sqlite3.connect(camp.storage.db)
        got = c.execute("select aid, entity, kind, version, status from character_asset where campaign='lt' order by n").fetchall()
        assert got == [("lady_vanna_strell.leitmotif.v1", "lady_vanna_strell", "leitmotif", 1, "draft"),
                       ("lady_vanna_strell.leitmotif.v1", "lady_vanna_strell", "leitmotif", 1, "approved")]
        # DB -> files -> DB is lossless (blades storage export / import)
        out = tmp_path / "exp"
        code, text = bcli.run(["storage", "export", "--to", "files", "--out", str(out)], store=camp)
        assert code == 0, text
        assert (out / "lt" / "lore" / "assets.jsonl").read_bytes().decode() == sp.read_text("lore/assets.jsonl")
    else:
        text = (camp.dir("lt") / "lore" / "assets.jsonl").read_text()
        res = storage.export_campaigns(camp.root, "sqlite", ["lt"], db=str(tmp_path / "rt.db"))[0]
        assert res["diff"] == []
        back = storage.export_campaigns(camp.root, "files", ["lt"], out=str(tmp_path / "back"), db=str(tmp_path / "rt.db"))[0]
        assert back["diff"] == [] and (tmp_path / "back" / "lt" / "lore" / "assets.jsonl").read_text() == text
        c = sqlite3.connect(tmp_path / "rt.db")
        assert c.execute("select count(*) from character_asset where status='approved'").fetchone()[0] == 1


def test_pc_alias_resolution_and_entity(camp):
    cast = C.Cast(camp, "lt")
    assert cast.resolve("Ash") == cast.resolve("Marisol Teve") == cast.resolve("marisol_teve") == "marisol_teve"
    assert cast.resolve("ash") == "marisol_teve" and cast.resolve("Ilaria") == "ilaria"
    assert cast.resolve("Vanna") == cast.resolve("lady vanna strell") == "lady_vanna_strell"
    assert cast.resolve("Nobody Atall") is None
    assert "marisol_teve" not in cast.lore.entities  # resolving writes nothing
    cast.ensure("marisol_teve")
    lo = LoreStore(lore_dir(camp, "lt"))
    e = lo.entities["marisol_teve"]
    assert e["type"] == "pc" and e["blades_id"] == "characters.ash" and "Ash" in e["aliases"]
    assert lo.resolve("Ash") == "marisol_teve"  # the lore index follows the PC's own entity
    card = C.Cast(camp, "lt").card("marisol_teve")
    assert card["name"] == "Marisol Teve" and card["type"] == "pc" and "Ash" in card["aliases"]
    assert card["playbook"] == "Lurk"
    ids = [r["id"] for r in C.Cast(camp, "lt").roster()]
    assert ids[:2] == ["marisol_teve", "ilaria"] and "lady_vanna_strell" in ids and "ledger_house" not in ids
    assert [r["id"] for r in C.Cast(camp, "lt").roster("vanna")] == ["lady_vanna_strell"]


def test_identity_prompt_from_appearance_facts(camp):
    cast = C.Cast(camp, "lt")
    ident = cast.identity("lady_vanna_strell")
    assert ident.startswith("a woman") and "silver-streaked black hair" in ident and "grey eyes" in ident
    assert "40 years old" in ident and "mourning silks" in ident
    assert "Lady Vanna Strell, a woman" in C.portrait_prompt(cast, "lady_vanna_strell")
    assert "Lurk" in cast.identity("marisol_teve")


# ------------------------------------------------------------------ portraits
def test_portrait_job_watcher_drafts_approve_retire(camp, fakes):
    av, ad = fakes
    srv = build_server(camp, extra_tools=["characters", "media"])
    err, text = call(srv, "character_portrait", name="Vanna", n=2)
    assert not err, text
    assert "![Lady Vanna Strell: portrait candidates](media:j0001)" in text
    job = av.jobs["j0001"]
    assert job["kind"] == "character" and job["model"] == "klein" and job["params"]["n"] == 2
    assert job["group"] == "character-lady_vanna_strell" and "grey eyes" in job["params"]["prompt"]
    assert Path(job["out_dir"]) == (camp.dir("lt") / "media" / "characters" / "lady_vanna_strell").resolve()
    assert ad.got[-1][2] == {"ref": "j0001", "kind": "image", "status": "pending",
                             "caption": "Lady Vanna Strell: portrait candidates"}
    ev = finish_portraits(camp, av, "j0001", 2)
    assert ev["status"] == "ready" and ev["url"] == "/media/campaign/characters/lady_vanna_strell/portrait-v1.png"
    d = camp.dir("lt") / "media" / "characters" / "lady_vanna_strell"
    assert sorted(p.name for p in d.iterdir()) == ["portrait-v1.png", "portrait-v2.png"]
    assert finish_portraits.__name__ and media.Watcher(media.media_dir(camp, "lt")).handle(
        {"id": "j0001", "status": "done", "files": []}) is None  # recorded once
    cast = C.Cast(camp, "lt")
    a = cast.assets("lady_vanna_strell")
    assert [(x["aid"], x["status"], x["job_id"]) for x in a] == [
        ("lady_vanna_strell.portrait.v1", "draft", "j0001"), ("lady_vanna_strell.portrait.v2", "draft", "j0001")]
    assert a[0]["sha256"] and a[0]["params"]["model"] == "klein"
    assert cast.current("lady_vanna_strell", "portrait") is None
    err, text = call(srv, "character_approve", aid="lady_vanna_strell.portrait.v2")
    assert not err and text == "approved lady_vanna_strell.portrait.v2"
    err, text = call(srv, "character_approve", aid="lady_vanna_strell.portrait.v1")
    assert "replaces lady_vanna_strell.portrait.v2" in text
    assert C.Cast(camp, "lt").current("lady_vanna_strell", "portrait")["aid"] == "lady_vanna_strell.portrait.v1"
    err, text = call(srv, "character_retire", aid="lady_vanna_strell.portrait.v1")
    assert not err
    assert C.Cast(camp, "lt").current("lady_vanna_strell", "portrait")["aid"] == "lady_vanna_strell.portrait.v2"
    err, text = call(srv, "character_card", name="Lady Vanna Strell")
    assert not err and "lady_vanna_strell.portrait.v2  approved *current*" in text and "aka: Vanna" in text
    err, text = call(srv, "character_approve", aid="nope.portrait.v1")
    assert err and "no asset" in text
    err, text = call(srv, "character_portrait", name="Nobody Atall")
    assert err and "no character named" in text


def test_portrait_avis_down(camp, monkeypatch, tmp_path):
    monkeypatch.setenv("BLADES_AVIS_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("AVIS_SERVE_TOKEN_FILE", str(tmp_path / "none"))
    r = C.request_portrait(camp, "lt", "Old Marr")
    assert "portrait unavailable" in r["error"]


# ------------------------------------------------------------------ cast in scene art
def test_scene_and_art_with_cast_use_approved_portraits(camp, fakes):
    av, ad = fakes
    srv = build_server(camp, extra_tools=["characters", "media"])
    call(srv, "character_portrait", name="Vanna", n=1)
    finish_portraits(camp, av, "j0001", 1)
    call(srv, "character_approve", aid="lady_vanna_strell.portrait.v1")
    err, text = call(srv, "art", prompt="a card table in a smoky salon", caption="The wager", cast="Vanna, Old Marr")
    assert not err, text
    job = av.jobs["j0002"]
    assert job["model"] == "klein"
    portrait = camp.dir("lt") / "media" / "characters" / "lady_vanna_strell" / "portrait-v1.png"
    assert job["params"]["refs"] == [{"image": str(portrait.resolve()), "weight": 1.0, "kind": "subject"}]
    assert "Lady Vanna Strell: a woman" in job["params"]["prompt"] and "; Old Marr" in job["params"]["prompt"]
    assert media.read_index(camp.dir("lt") / "media")["j0002"]["cast"] == ["lady_vanna_strell", "old_marr"]
    # more than 3 cast: text only (identities still in the prompt); unknown names are reported, not fatal
    err, text = call(srv, "scene", title="The salon", art="a crowded salon", cast="Vanna,Old Marr,Mother Kestrel,Pip Mott,Zed")
    assert not err and "unknown cast (text only): Zed" in text
    job = [j for j in av.jobs.values() if j["kind"] == "image"][-1]
    assert job["model"] == "sdxl" and "refs" not in job["params"] and "Mother Kestrel" in job["params"]["prompt"]
    # without cast: unchanged
    call(srv, "art", prompt="rain")
    assert av.jobs[max(av.jobs)]["model"] == "sdxl" and "refs" not in av.jobs[max(av.jobs)]["params"]
    # music with cast: the lead's leitmotif joins the caption
    C.Cast(camp, "lt").add_asset("lady_vanna_strell", "leitmotif", params={"prompt": "solo cello, D minor"},
                                 status="approved")
    call(srv, "music", mood="a slow waltz", cast="Vanna")
    assert av.jobs[max(av.jobs)]["params"]["caption"].endswith("; motif: solo cello, D minor")
    # the scene image with Vanna shows on her card once ready
    jid = "j0002"
    f = camp.dir("lt") / "media" / f"{jid}.png"
    f.write_bytes(b"\x89PNG")
    media.Watcher(media.media_dir(camp, "lt"), post=lambda e: None).handle({"id": jid, "status": "done", "files": [str(f)]})
    card = C.Cast(camp, "lt").card("lady_vanna_strell")
    assert card["scene_media"] == [{"ref": jid, "kind": "image", "caption": "The wager", "url": f"/media/{jid}.png"}]


# ------------------------------------------------------------------ voices
def test_voice_like_preview_approve_pushes_voice_map(camp, fakes):
    av, ad = fakes
    srv = build_server(camp, extra_tools=["characters"])
    err, text = call(srv, "character_voice", name="Vanna", like="Claribel Dervla", fx="pitch=-1.5,room=small",
                     gen="temperature=0.7")
    assert not err and text.startswith("voice lady_vanna_strell.voice.v1 (draft)"), text
    spec = av.voices["lady_vanna_strell.v1"]
    assert spec["refs"] == [{"speaker": "Claribel Dervla", "w": 1.0}] and spec["noise"]["sigma"] == 0.02
    assert spec["fx"] == {"pitch_st": -1.5, "room": "small"} and spec["gen"] == {"temperature": 0.7}
    sample = camp.dir("lt") / "media" / "characters" / "lady_vanna_strell" / "voice-v1-sample.wav"
    assert sample.read_bytes() == WAV and av.previews[0]["id"] == "lady_vanna_strell.v1"
    spec_file = camp.dir("lt") / "media" / "characters" / "lady_vanna_strell" / "voice-v1.json"
    assert json.loads(spec_file.read_text()) == spec
    assert C.Cast(camp, "lt").voice_map() == {}  # drafts are not spoken
    ad.got.clear()
    err, text = call(srv, "character_approve", aid="lady_vanna_strell.voice.v1")
    assert not err, text
    assert av.voices["lady_vanna_strell"] == spec and "lady_vanna_strell.v1" in av.deleted
    assert ad.got == [("/api/tts/voice-map", "svc-token-0123456789", {"xtts": {"lady_vanna_strell": "lady_vanna_strell"}})]
    card = C.Cast(camp, "lt").card("lady_vanna_strell")
    assert card["voice_preset"] == "lady_vanna_strell" and card["voice_desc"] == "low, amused, aristocratic"
    v = [a for a in card["assets"] if a["kind"] == "voice"][0]
    assert v["sample_url"] == "/media/characters/lady_vanna_strell/voice-v1-sample.wav"
    # retire: the map shrinks and is pushed again
    ad.got.clear()
    call(srv, "character_retire", aid="lady_vanna_strell.voice.v1")
    assert ad.got[-1][2] == {"xtts": {}}


def test_voice_mix_spec_errors_and_avis_down(camp, fakes, tmp_path, monkeypatch):
    av, ad = fakes
    r = C.set_voice(camp, "lt", "Ash", mix="Damien Black:0.6, voices/src/x.wav:0.4", approve=True)
    assert r["asset"]["status"] == "approved" and r["entity"] == "marisol_teve"
    assert av.voices["marisol_teve"]["refs"] == [{"speaker": "Damien Black", "w": 0.6}, {"wav": "voices/src/x.wav", "w": 0.4}]
    assert "noise" not in av.voices["marisol_teve"]
    sf = tmp_path / "spec.json"
    sf.write_text(json.dumps({"id": "ignored", "timbre_refs": [{"speaker": "A"}], "delivery_refs": [{"speaker": "B"}],
                              "cond": {"gpt_cond_len": 12}}))
    av.preview_json = True
    r = C.set_voice(camp, "lt", "Old Marr", spec=str(sf), fx="pitch=-2")
    assert av.voices["old_marr.v1"] == {"timbre_refs": [{"speaker": "A"}], "delivery_refs": [{"speaker": "B"}],
                                        "cond": {"gpt_cond_len": 12}, "fx": {"pitch_st": -2}}
    assert (camp.dir("lt") / "media" / "characters" / "old_marr" / "voice-v1-sample.wav").read_bytes() == WAV
    for kw, msg in (({}, "exactly one"), ({"like": "A", "mix": "B"}, "exactly one"), ({"mix": "A:x"}, "bad --mix"),
                    ({"like": "A", "fx": "wobble=3"}, "unknown knob")):
        with pytest.raises(C.CharacterError, match=msg):
            C.set_voice(camp, "lt", "Old Marr", **kw)
    r = C.set_voice(camp, "lt", "Old Marr", like="Nobody")
    assert any("not compiled" in n and "unknown speaker" in n for n in r["notes"])
    monkeypatch.setenv("BLADES_AVIS_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("BLADES_ADVISORY_URL", "http://127.0.0.1:9")
    r = C.set_voice(camp, "lt", "Pip Mott", like="Damien Black", approve=True)
    assert r["asset"]["status"] == "approved"
    assert any("not compiled" in n for n in r["notes"]) and any("voice map not delivered" in n for n in r["notes"])


def test_game_service_pushes_voice_map(camp, fakes):
    from blades_mcp import gameservice

    av, ad = fakes
    C.set_voice(camp, "lt", "Vanna", like="Claribel Dervla", approve=True)
    ad.got.clear()
    assert gameservice.push_voices(camp, "lt") is None
    assert ad.got == [("/api/tts/voice-map", "svc-token-0123456789", {"xtts": {"lady_vanna_strell": "lady_vanna_strell"}})]
    assert "characters" in gameservice.VOICE_EXTRAS


def test_upload_and_kinds(camp, tmp_path):
    img = tmp_path / "ash.PNG"
    img.write_bytes(b"\x89PNG-ash")
    r = C.upload(camp, "lt", "Ash", str(img), "portrait", approve=True)
    assert r["aid"] == "marisol_teve.portrait.v1" and r["file"] == "characters/marisol_teve/portrait-v1.png"
    assert (camp.dir("lt") / "media" / r["file"]).read_bytes() == b"\x89PNG-ash"
    assert C.Cast(camp, "lt").portrait_file("marisol_teve") == camp.dir("lt") / "media" / r["file"]
    with pytest.raises(C.CharacterError, match="upload kind"):
        C.upload(camp, "lt", "Ash", str(img), "voice")
    bad = tmp_path / "x.exe"
    bad.write_bytes(b"x")
    with pytest.raises(C.CharacterError, match="unsupported"):
        C.upload(camp, "lt", "Ash", str(bad))


def test_entity_index_lists_approved_portraits_for_the_book_view(camp, tmp_path):
    img = tmp_path / "face.png"
    img.write_bytes(b"\x89PNG-face")
    assert C.entity_index(camp, "lt") == []
    C.upload(camp, "lt", "Vanna", str(img), "portrait")  # a draft: not shown
    assert C.entity_index(camp, "lt") == []
    C.upload(camp, "lt", "Vanna", str(img), "portrait", approve=True)
    C.upload(camp, "lt", "Ash", str(img), "reference", approve=True)  # an approved reference image counts too
    C.upload(camp, "lt", "Old Marr", str(img), "portrait", approve=True)
    lo = LoreStore(lore_dir(camp, "lt"))
    lo.add_entity("Pip Mott", "npc", aliases=["pip", "Vanna"])  # lowercase alias + a name another character has
    lo.save_entities()
    C.upload(camp, "lt", "Pip Mott", str(img), "portrait", approve=True)
    rows = {r["id"]: r for r in C.entity_index(camp, "lt")}
    assert set(rows) == {"lady_vanna_strell", "marisol_teve", "old_marr", "pip_mott"}
    v = rows["lady_vanna_strell"]
    assert v["name"] == "Lady Vanna Strell" and v["names"] == ["Lady Vanna Strell"]  # "Vanna" is ambiguous now
    assert v["image"] == "/media/campaign/characters/lady_vanna_strell/portrait-v2.png" and v["pronouns"] == "she/her"
    assert "Ash" in rows["marisol_teve"]["names"] and rows["marisol_teve"]["type"] == "pc"
    assert rows["marisol_teve"]["image"].endswith("/reference-v1.png")
    assert rows["pip_mott"]["names"] == ["Pip Mott"]  # "pip" (lowercase) and the shared "Vanna" are dropped
    assert rows["old_marr"]["names"] == ["Old Marr"]
    # the file advisory serves exists (materialized from the DB when only the blob is left)
    f = camp.dir("lt") / "media" / "characters" / "lady_vanna_strell" / "portrait-v2.png"
    assert f.read_bytes() == b"\x89PNG-face"
    # hidden characters stay out
    lo = LoreStore(lore_dir(camp, "lt"))
    lo.hide("old_marr", "test")
    lo.save_entities()
    assert "old_marr" not in {r["id"] for r in C.entity_index(camp, "lt")}


# ------------------------------------------------------------------ CLI
def test_cli_character_commands(camp, fakes, tmp_path):
    av, ad = fakes
    code, out = bcli.run(["character", "list"], store=camp)
    assert code == 0 and "marisol_teve" in out and "lady_vanna_strell" in out
    code, out = bcli.run(["character", "card", "Ash"], store=camp)
    assert code == 0 and out.startswith("Marisol Teve (pc, id marisol_teve)") and "aka: Ash" in out
    code, out = bcli.run(["character", "portrait", "Lady", "Vanna", "Strell", "--n", "3"], store=camp)
    assert code == 0 and "(media:j0001)" in out and av.jobs["j0001"]["params"]["n"] == 3
    job = av.jobs["j0001"]
    f = Path(job["out_dir"]) / "c.png"
    f.write_bytes(b"\x89PNG")
    av.jobs["j0001"].update(status="done", files=[str(f)])
    code, out = bcli.run(["character", "sync"], store=camp)
    assert code == 0 and "recorded 1" in out
    code, out = bcli.run(["character", "approve", "lady_vanna_strell.portrait.v1"], store=camp)
    assert code == 0 and out == "approved lady_vanna_strell.portrait.v1"
    code, out = bcli.run(["character", "voice", "Old Marr", "--like", "Damien Black", "--fx", "pitch=-2,room=small",
                          "--sigma", "0", "--approve"], store=camp)
    assert code == 0 and "voice old_marr.voice.v1 (approved)" in out and "noise" not in av.voices["old_marr"]
    img = tmp_path / "ref.jpg"
    img.write_bytes(b"jpg")
    code, out = bcli.run(["character", "upload", "Old Marr", str(img)], store=camp)
    assert code == 0 and out == "stored old_marr.reference.v1 (draft): characters/old_marr/reference-v1.jpg"
    code, out = bcli.run(["art", "the card table", "--cast", "Vanna"], store=camp)
    assert code == 0 and av.jobs[max(av.jobs)]["params"]["refs"]
    code, out = bcli.run(["character", "card", "Nobody"], store=camp)
    assert code == 1 and "no character named" in out
    code, out = bcli.run(["character", "frob", "x"], store=camp)
    assert code == 2 and "unknown character command" in out
    code, out = bcli.run(["character", "--help"], store=camp)
    assert code == 0 and "character card" in out
    assert "character *args" in (Path(__file__).resolve().parents[1] / "harness" / "extras.just").read_text()


# ------------------------------------------------------------------ dashboard: Characters view + media route
def _get(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def test_dashboard_characters_and_media(camp, fakes, tmp_path):
    av, ad = fakes
    C.request_portrait(camp, "lt", "Vanna", n=2)
    finish_portraits(camp, av, "j0001", 2)
    C.approve_asset(camp, "lt", "lady_vanna_strell.portrait.v2")
    C.set_voice(camp, "lt", "Vanna", like="Claribel Dervla", approve=True)
    (camp.dir("lt") / "media" / ".secret.png").write_bytes(b"x")
    (camp.dir("lt") / "media" / "notes.txt").write_text("x")
    srv = dashboard.make_server(camp, "lt", "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        code, _, page = _get(base + "/")
        assert code == 200 and b'id="charbox"' in page and b"openChar" in page and b"<audio" in page
        assert b"https://" not in page and b"http://" not in page  # no CDN
        code, _, body = _get(base + "/api/snapshot")
        snap = json.loads(body)
        v = [c for c in snap["characters"] if c["id"] == "lady_vanna_strell"][0]
        assert v["portrait"] == "/media/characters/lady_vanna_strell/portrait-v2.png" and v["voice"] is True
        assert v["portrait_status"] == "approved"
        code, _, body = _get(base + "/api/characters?q=ash")
        assert [c["id"] for c in json.loads(body)["characters"]] == ["marisol_teve"]
        code, _, body = _get(base + "/api/character?name=Vanna")
        card = json.loads(body)
        assert card["found"] and card["current"]["portrait"] == "lady_vanna_strell.portrait.v2"
        assert card["current"]["voice"] == "lady_vanna_strell.voice.v1"
        assert [a["status"] for a in card["assets"] if a["kind"] == "portrait"] == ["draft", "approved"]
        sample_url = [a for a in card["assets"] if a["kind"] == "voice"][0]["sample_url"]
        code, _, body = _get(base + "/api/character?id=marisol_teve")
        assert json.loads(body)["name"] == "Marisol Teve"
        code, _, body = _get(base + "/api/character?name=Nobody")
        assert json.loads(body) == {"found": False, "q": "Nobody"}
        # media: types, Range, read-only, traversal
        code, h, body = _get(base + v["portrait"])
        assert code == 200 and h["Content-Type"] == "image/png" and body.startswith(b"\x89PNG")
        assert h["X-Content-Type-Options"] == "nosniff"
        code, h, body = _get(base + sample_url)
        assert code == 200 and h["Content-Type"] == "audio/wav" and body == WAV
        code, h, body = _get(base + sample_url, {"Range": "bytes=4-7"})
        assert code == 206 and body == WAV[4:8] and h["Content-Range"] == f"bytes 4-7/{len(WAV)}"
        code, h, body = _get(base + sample_url, {"Range": "bytes=-4"})
        assert code == 206 and body == WAV[-4:]
        code, _, _ = _get(base + sample_url, {"Range": "bytes=999-"})
        assert code == 416
        for bad in ("/media/../state.json", "/media/%2e%2e/state.json", "/media/characters/%2e%2e/%2e%2e/state.json",
                    "/media/.secret.png", "/media/notes.txt", "/media/characters/lady_vanna_strell/voice-v1.json",
                    "/media/nope.png", "/media/", "/media/%00.png", "/media/..%2fstate.json"):
            code, _, body = _get(base + bad)
            assert code == 404, (bad, code)
        req = urllib.request.Request(base + v["portrait"], data=b"x", method="POST")
        with pytest.raises(urllib.error.HTTPError) as ei:
            urllib.request.urlopen(req, timeout=5)
        assert ei.value.code == 405
    finally:
        srv.shutdown()
        srv.server_close()


def test_dashboard_version_changes_with_assets(camp):
    v1 = dashboard.version(camp, "lt")
    C.Cast(camp, "lt").add_asset("old_marr", "leitmotif", params={"prompt": "low brass"})
    assert dashboard.version(camp, "lt") != v1


# ------------------------------------------------------------------ GM rules
def test_gm_rules_teach_voice_markup_and_portraits():
    root = Path(__file__).resolve().parents[2]
    agents = (root / "table" / "AGENTS.md").read_text()
    claude = (root / "table" / "CLAUDE.md").read_text()
    assert "[[voice:lady_vanna_strell]]" in agents and "blades_character_portrait" in agents
    assert "[[voice:" not in claude  # the Claude Code table has no speech
