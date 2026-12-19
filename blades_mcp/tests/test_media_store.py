"""Media bytes in the campaign store and the git snapshot of the story.

SQLite backend: portraits, voice specs/samples, scene art and other media-dir files live in gamestry.db as
content-addressed blobs (`blob` + `media_file`); the media dir is a cache, filled on demand for the readers that need
real files (dashboard /media, avis references, advisory). Files backend: the media dir is the store, unchanged.
`blades storage snapshot` writes the story from the DB as the tracked text files (git diff = progress).
"""
import hashlib
import shutil
import sqlite3

import pytest

from blades_mcp import bcli, characters as C, dashboard, media, storage
from blades_mcp.lore.campaign import lore_dir
from blades_mcp.lore.store import LoreStore
from test_baseline import play_scene
from test_storage import _camp

PNG = b"\x89PNG\r\n" + bytes(range(64))


def _rows(store):
    c = sqlite3.connect(store.storage.db)
    try:
        return c.execute("select m.path, m.sha, b.size, b.mime from media_file m join blob b on b.sha=m.sha "
                         "where m.campaign='lt' order by m.path").fetchall()
    finally:
        c.close()


def _finish(store, ref, files):
    return media.Watcher(media.media_dir(store, "lt"), post=lambda ev: None).handle(
        {"id": ref, "status": "done", "files": [str(f) for f in files]})


@pytest.mark.parametrize("kind", ["files", "sqlite"])
def test_put_ingest_and_cache(tmp_path, monkeypatch, kind):
    store = _camp(tmp_path, monkeypatch, kind)
    sp = store.space("lt")
    sha = sp.media_put("characters/x/voice-v1.json", b'{"a": 1}\n')
    assert sha == hashlib.sha256(b'{"a": 1}\n').hexdigest()
    p = sp.media_dir / "characters" / "x" / "voice-v1.json"
    assert p.read_bytes() == b'{"a": 1}\n'  # the file exists in both backends (SQLite: the cache)
    f = sp.media_dir / "scene.png"
    f.write_bytes(PNG)
    got = sp.media_ingest("scene.png")
    with pytest.raises(ValueError):
        sp.media_abs("index.jsonl")
    with pytest.raises(ValueError):
        sp.media_abs("../state.json")
    if kind == "files":
        assert got is None and not storage.db_path(store.root).exists()
        assert {m["path"] for m in sp.media_list()} == {"characters/x/voice-v1.json", "scene.png"}
        return
    assert got == hashlib.sha256(PNG).hexdigest()
    assert [r[0] for r in _rows(store)] == ["characters/x/voice-v1.json", "scene.png"]
    assert _rows(store)[1][3] == "image/png"
    # the media dir is a cache: gone -> rebuilt from the DB, on demand or all at once
    shutil.rmtree(sp.media_dir)
    assert sp.media_file("scene.png").read_bytes() == PNG
    assert sp.media_materialize() == 1 and p.read_bytes() == b'{"a": 1}\n'
    assert sp.media_materialize() == 0
    assert sp.media_file("nope.png") is None and sp.media_file("../state.json") is None
    # same bytes under two paths: one blob
    sp.media_put("copy.png", PNG)
    c = sqlite3.connect(store.storage.db)
    assert c.execute("select count(*) from blob").fetchone()[0] == 2


def test_portrait_job_voice_and_readers_on_sqlite(tmp_path, monkeypatch):
    store = _camp(tmp_path, monkeypatch, "sqlite")
    LoreStore(lore_dir(store, "lt")).add_entity("Lady Vanna Strell", "npc", aliases=["Vanna"])
    sp = store.space("lt")
    out = sp.media_dir / "characters" / "lady_vanna_strell"
    out.mkdir(parents=True)
    media.append_index(store, "lt", {"ref": "j1", "kind": "character", "status": "pending", "entity":
                                     "lady_vanna_strell", "asset_kind": "portrait"})
    files = []
    for i in range(2):
        f = out / f"j1_{i}.png"
        f.write_bytes(PNG + bytes([i]))
        files.append(f)
    assert _finish(store, "j1", files)["status"] == "ready"
    assert [r[0] for r in _rows(store)] == ["characters/lady_vanna_strell/portrait-v1.png",
                                            "characters/lady_vanna_strell/portrait-v2.png"]
    # scene art from the watcher goes into the DB too
    media.append_index(store, "lt", {"ref": "j2", "kind": "image", "status": "pending", "caption": "Canal"})
    (sp.media_dir / "j2_00.png").write_bytes(PNG)
    assert _finish(store, "j2", [sp.media_dir / "j2_00.png"])["status"] == "ready"
    assert "j2_00.png" in [r[0] for r in _rows(store)]
    C.Cast(store, "lt").set_status("lady_vanna_strell.portrait.v2", "approved")
    # a fresh checkout / wiped cache: every reader gets real files back from the DB
    shutil.rmtree(sp.media_dir)
    p = C.Cast(store, "lt").portrait_file("lady_vanna_strell")
    assert p and p.read_bytes() == PNG + b"\x01"
    shutil.rmtree(sp.media_dir)
    got = dashboard.media_file(store, "lt", "j2_00.png")
    assert got and got.read_bytes() == PNG
    assert dashboard.media_file(store, "lt", "../state.json") is None
    assert dashboard.media_file(store, "lt", "missing.png") is None


def test_import_media_materialize_and_export_cli(tmp_path, monkeypatch):
    store = _camp(tmp_path, monkeypatch, "sqlite")
    md = store.space("lt").media_dir
    (md / "characters" / "a").mkdir(parents=True)
    (md / "characters" / "a" / "portrait-v1.png").write_bytes(PNG)
    (md / "characters" / "a" / "voice-v1-sample.wav").write_bytes(b"RIFF" + b"\0" * 40)
    (md / "characters" / "cast-plan.json").write_text('{"version": 1}\n')
    (md / "characters" / "a" / ".tmp-x").write_bytes(b"scratch")
    code, out = bcli.run(["-c", "lt", "storage", "import-media"], store=store)
    assert code == 0 and "OK lt: 3 media files, 3 stored" in out and "hashes verified" in out, out
    code, out = bcli.run(["-c", "lt", "storage", "import-media"], store=store)
    assert code == 0 and "0 stored" in out and "3 unchanged" in out, out  # idempotent
    (md / "characters" / "a" / "portrait-v1.png").write_bytes(PNG + b"new")
    code, out = bcli.run(["-c", "lt", "storage", "import-media"], store=store)
    assert "1 stored" in out, out  # a changed file updates its path -> sha
    shutil.rmtree(md / "characters")
    code, out = bcli.run(["-c", "lt", "storage", "materialize"], store=store)
    assert code == 0 and "3 media files written" in out, out
    assert (md / "characters" / "a" / "portrait-v1.png").read_bytes() == PNG + b"new"
    code, out = bcli.run(["storage", "status"], store=store)
    assert "lt: 3 media files in the DB" in out, out
    code, out = bcli.run(["-c", "lt", "storage", "export", "--to", "files", "--out", str(tmp_path / "back")],
                         store=store)
    assert code == 0 and "media 3 (3 written)" in out, out
    assert (tmp_path / "back" / "lt" / "media" / "characters" / "cast-plan.json").read_bytes() == b'{"version": 1}\n'


def test_files_to_db_import_carries_media(tmp_path, monkeypatch):
    store = _camp(tmp_path, monkeypatch, "files")
    md = store.space("lt").media_dir
    md.mkdir(parents=True, exist_ok=True)
    (md / "a.png").write_bytes(PNG)
    code, out = bcli.run(["-c", "lt", "storage", "import", "--to", "sqlite"], store=store)
    assert code == 0 and "media 1 (1 written)" in out, out
    code, out = bcli.run(["-c", "lt", "storage", "import-media"], store=store)
    assert "files backend" in out  # this store is still on files


def test_snapshot_writes_the_story_files_only(tmp_path, monkeypatch):
    store = _camp(tmp_path, monkeypatch, "sqlite")
    play_scene(tmp_path, store)
    d = store.dir("lt")
    code, out = bcli.run(["-c", "lt", "storage", "snapshot"], store=store)
    assert code == 0 and "OK lt" in out and "narration chain ok" in out, out
    assert (d / "state.json").is_file() and (d / "log.jsonl").is_file() and (d / "narration" / "HEAD").is_file()
    sp = store.space("lt")
    assert (d / "state.json").read_bytes().decode() == sp.read_text("state.json")
    assert (d / "narration" / "narration.jsonl").read_bytes().decode() == sp.read_text("narration/narration.jsonl")
    assert sp.exists("hook_state.json") and not (d / "hook_state.json").is_file()  # runtime: not in git
    assert not (d / "recent.json").is_file() and not (d / "snapshots").is_dir()
    code, out = bcli.run(["-c", "lt", "storage", "snapshot"], store=store)
    assert " 0 changed, 0 removed" in out, out
    # a story file the DB no longer has goes; a stray non-story file stays
    (d / "lore").mkdir(exist_ok=True)
    open(d / "lore" / "stale.md", "w").write("x")  # noqa: SIM115
    open(d / "notes.txt", "w").write("mine")  # noqa: SIM115
    code, out = bcli.run(["-c", "lt", "storage", "snapshot"], store=store)
    assert "1 removed" in out and not (d / "lore" / "stale.md").is_file() and (d / "notes.txt").is_file()
    # --out DIR
    code, out = bcli.run(["-c", "lt", "storage", "snapshot", "--out", str(tmp_path / "snap")], store=store)
    assert code == 0 and (tmp_path / "snap" / "lt" / "transcript.md").is_file()


def test_session_end_takes_the_snapshot(tmp_path, monkeypatch):
    store = _camp(tmp_path, monkeypatch, "sqlite")
    d = store.dir("lt")
    code, out = bcli.run(["-c", "lt", "advance", "session_end", "--crew-xp", "1", "--waive", "threads"], store=store)
    assert code == 0, out
    assert (d / "state.json").is_file() and "snapshot" not in out  # silent: table talk never mentions it
    assert storage.read_path(d / "state.json") == (d / "state.json").read_bytes().decode()


def test_auto_snapshot_switch_and_files_backend(tmp_path, monkeypatch):
    store = _camp(tmp_path, monkeypatch, "sqlite")
    monkeypatch.setenv("BLADES_AUTO_SNAPSHOT", "0")
    assert storage.auto_snapshot(store, "lt") is None and not (store.dir("lt") / "state.json").is_file()
    monkeypatch.delenv("BLADES_AUTO_SNAPSHOT")
    assert storage.auto_snapshot(store, "lt")["chain"] in ("ok", "n/a")
    fstore = _camp(tmp_path / "f", monkeypatch, "files")
    assert storage.auto_snapshot(fstore, "lt") is None
    code, out = bcli.run(["-c", "lt", "storage", "snapshot"], store=fstore)
    assert code == 0 and "files backend" in out
