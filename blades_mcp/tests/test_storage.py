"""Masterplan D10: the storage interface, the SQLite backend (gamestry.db) and the files <-> DB round trip.

The whole suite also runs on SQLite: `pytest --storage sqlite` (conftest.py). These tests pin what is specific to the
backends: byte-identical round trips (golden scene, a copy of the live campaign), the hash chain in both, session ids
as master keys, and that no module does raw IO on campaign files outside storage.py.
"""
import json
import re
import shutil
import sqlite3
from pathlib import Path

import pytest

from blades_mcp import bcli, storage
from blades_mcp.canon import NarrationLog
from blades_mcp.canon.index import Index
from blades_mcp.dice import Dice
from blades_mcp.importer import import_seed
from blades_mcp.playerturns import TurnStore
from blades_mcp.store import CampaignStore
from test_baseline import GOLDEN, normalise, play_scene
from test_round11 import _clean_env

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
SRC = ROOT / "src" / "blades_mcp"
LIVE = REPO / "table" / "campaigns" / "lantern_tide"


def _camp(tmp_path, monkeypatch, kind):
    _clean_env(monkeypatch)
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.setenv("BLADES_STORAGE", kind)
    root = tmp_path / "table" / "campaigns"
    monkeypatch.setenv("BLADES_CAMPAIGNS_DIR", str(root))
    monkeypatch.setenv("BLADES_CAMPAIGN", "lt")
    store = CampaignStore(root, dice=Dice(seed=3))
    import_seed(store, "lantern_tide", name="lt")
    return store


def _tree(d: Path) -> dict[str, bytes]:
    """Every data file under a campaign dir (exact bytes); scratch files and derived FTS files left out."""
    return {p.relative_to(d).as_posix(): p.read_bytes() for p in sorted(d.rglob("*"))
            if p.is_file() and storage._is_data(p.relative_to(d).as_posix())}


def _dirs(d: Path) -> set[str]:
    return {p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_dir()}


def _round_trip(root: Path, name: str, tmp: Path) -> tuple[dict, dict]:
    """files (root) -> DB -> files (tmp/out); asserts byte equality and the chain. Returns the two export reports."""
    to_db = storage.export_campaigns(root, "sqlite", [name], db=str(tmp / "rt.db"))[0]
    back = storage.export_campaigns(root, "files", [name], out=str(tmp / "out"), db=str(tmp / "rt.db"))[0]
    for r in (to_db, back):
        assert r["diff"] == [], r["diff"]
        assert r.get("chain", "ok") == "ok", r.get("chain")
    a, b = _tree(root / name), _tree(tmp / "out" / name)
    assert set(a) == set(b)
    for rel in a:
        assert a[rel] == b[rel], f"{rel} differs after files -> DB -> files"
    want = {d for d in _dirs(root / name) if not d.startswith("media") and "llm_cache" not in d}
    assert want <= _dirs(tmp / "out" / name), want - _dirs(tmp / "out" / name)  # empty dirs survive too
    return to_db, back


# ------------------------------------------------------------------ round trips
def test_golden_scene_round_trip_files_db_files(tmp_path, monkeypatch):
    store = _camp(tmp_path, monkeypatch, "files")
    got = play_scene(tmp_path, store)
    for name, text in got.items():  # the files backend still writes the golden bytes
        assert text == (GOLDEN / name).read_text(encoding="utf-8")
    log = NarrationLog(store.dir("lt"))
    Index(log).ensure()  # an FTS index to carry over
    to_db, _ = _round_trip(store.root, "lt", tmp_path)
    assert to_db["fts_rows"].get("narration", 0) >= 2
    # the copy in the DB answers the same search, and its chain verifies
    sq = storage.SqliteStorage(store.root, tmp_path / "rt.db").campaign("lt")
    assert NarrationLog(store.dir("lt"), space=sq).verify() == []
    assert [h["id"] for h in Index(NarrationLog(store.dir("lt"), space=sq)).search("skylight")] == \
        [h["id"] for h in Index(log).search("skylight")]


@pytest.mark.skipif(not (LIVE / "state.json").exists(), reason="no table/campaigns/lantern_tide in this checkout")
def test_live_campaign_copy_round_trip(tmp_path):
    root = tmp_path / "campaigns"
    shutil.copytree(LIVE, root / "lantern_tide")  # a COPY: the live campaign is never touched
    before = _tree(root / "lantern_tide")
    _round_trip(root, "lantern_tide", tmp_path)
    assert _tree(root / "lantern_tide") == before
    sq = storage.SqliteStorage(root, tmp_path / "rt.db").campaign("lantern_tide")
    n = len(NarrationLog(root / "lantern_tide", space=sq).entries)
    assert n > 100 and NarrationLog(root / "lantern_tide", space=sq).verify() == []


def test_sqlite_scene_matches_golden_and_exports_to_the_same_bytes(tmp_path, monkeypatch):
    """The same scripted scene on SQLite: the DB holds the golden bytes; exported to files it equals a files run."""
    a = _camp(tmp_path / "a", monkeypatch, "files")
    fa = play_scene(tmp_path / "a", a)
    b = _camp(tmp_path / "b", monkeypatch, "sqlite")
    fb = play_scene(tmp_path / "b", b)
    assert fa == fb
    assert not any(p.name in ("state.json", "log.jsonl") for p in b.dir("lt").rglob("*") if p.is_file())
    storage.export_campaigns(b.root, "files", ["lt"], out=str(tmp_path / "out"))
    ta, tb = _tree(a.dir("lt")), _tree(tmp_path / "out" / "lt")
    assert set(ta) == set(tb)
    for rel in ta:
        na = normalise(ta[rel].decode(), tmp_path / "a")
        nb = normalise(tb[rel].decode(), tmp_path / "b")
        assert na == nb, rel


# ------------------------------------------------------------------ the SQLite schema and its keys
def test_sqlite_tables_sessions_and_chain(tmp_path, monkeypatch):
    store = _camp(tmp_path, monkeypatch, "sqlite")
    play_scene(tmp_path, store)
    db = store.storage.db
    assert db == store.root / "gamestry.db" and db.exists()
    c = sqlite3.connect(db)
    tables = {r[0] for r in c.execute("select name from sqlite_master where type in ('table')")}
    for t in ("campaign", "game_session", "state", "event_log", "snapshot", "journal", "recent", "hook_state",
              "narration", "narration_head", "narration_fts", "ledger", "lore_doc", "lore_fact", "media",
              "player_turn", "canon_check"):
        assert t in tables, t
    assert c.execute("pragma journal_mode").fetchone()[0] == "wal"
    # the Claude Code session id is a master key: narration rows point at it
    sess = c.execute("select id, kind, external_id from game_session where campaign='lt'").fetchall()
    assert [(k, e) for _, k, e in sess] == [("claude", "S1")]
    rows = c.execute("select eid, speaker, game_session_id, h, prev from narration where campaign='lt' order by n").fetchall()
    assert [r[1] for r in rows][:1] == ["player"] and all(r[2] == sess[0][0] for r in rows if r[1] in ("player", "gm"))
    head = json.loads(c.execute("select text from narration_head where campaign='lt'").fetchone()[0])
    assert head == {"seq": len(rows), "h": rows[-1][3]}
    # parsed columns of the event log
    seqs = [r[0] for r in c.execute("select seq from event_log where campaign='lt' order by n")]
    assert seqs == sorted(seqs) and seqs[-1] >= 4
    st_text, version = c.execute("select text, version from state where campaign='lt'").fetchone()
    assert json.loads(st_text)["meta"]["seq"] == seqs[-1] and version > 1
    # snapshots for undo live in the DB too
    assert c.execute("select count(*) from snapshot where campaign='lt'").fetchone()[0] >= 3
    code, out = bcli.run(["-c", "lt", "undo"], store=store)
    assert code == 0, out
    # tampering is caught exactly as with files
    c.execute("update narration set raw=replace(raw, 'skylight', 'SKYLIGHT') where campaign='lt' and n=1")
    c.commit()
    assert any("edited" in p for p in NarrationLog(store.dir("lt")).verify())


def test_player_turns_and_media_rows(tmp_path, monkeypatch):
    store = _camp(tmp_path, monkeypatch, "sqlite")
    sp = store.space("lt")
    turns = TurnStore(tmp_path / "rt" / "turns.json", space=sp)
    turns.start("Ash picks the lock.", session_id="ses_abc", message_id="m1")
    turns.finish("Ash picks the lock.", "The tumblers give.", session_id="ses_abc", turn_id="t1")
    got = sp.turns()
    assert [(t["event"], t["session_id"]) for t in got] == [("turn.start", "ses_abc"), ("turn.end", "ses_abc")]
    assert got[1]["answer"] == "The tumblers give."
    assert [(s["kind"], s["external_id"]) for s in sp.sessions()] == [("advisory", "ses_abc")]
    # media: the index is rows (with the file's sha256 once ready); the bytes stay files
    (store.dir("lt") / "media").mkdir(parents=True)
    (store.dir("lt") / "media" / "a.png").write_bytes(b"png-bytes")
    from blades_mcp import media

    media.append_index(store, "lt", {"ref": "J1", "kind": "image", "status": "pending", "prompt": "a canal",
                                     "caption": "Canal"})
    media.Watcher(media.media_dir(store, "lt"))._record({"ref": "J1", "status": "ready", "file": "a.png"})
    assert media.read_index(media.media_dir(store, "lt"))["J1"]["status"] == "ready"
    c = sqlite3.connect(store.storage.db)
    rows = c.execute("select ref, status, file, sha256, prompt from media where campaign='lt' order by n").fetchall()
    import hashlib

    assert rows[0][:2] == ("J1", "pending") and rows[0][4] == "a canal"
    assert rows[1][:3] == ("J1", "ready", "a.png") and rows[1][3] == hashlib.sha256(b"png-bytes").hexdigest()
    # files backend: the same calls work and write nothing extra
    fs = storage.DirSpace(tmp_path / "f" / "lt")
    assert fs.touch_session("claude", "x") is None and fs.sessions() == [] and fs.turns() == []


def test_storage_cli_import_export_status(tmp_path, monkeypatch):
    store = _camp(tmp_path, monkeypatch, "files")
    play_scene(tmp_path, store)
    code, out = bcli.run(["-c", "lt", "storage", "import", "--to", "sqlite"], store=store)
    assert code == 0 and "OK lt -> sqlite" in out and "chain ok" in out, out
    code, out = bcli.run(["storage", "export", "--to", "files", "--out", str(tmp_path / "back")], store=store)
    assert code == 0 and "OK lt -> files" in out, out
    assert _tree(store.dir("lt")) == _tree(tmp_path / "back" / "lt")
    code, out = bcli.run(["storage", "status"], store=store)
    assert "files: lt" in out and "gamestry.db: lt" in out and "claude:S1" in out, out
    # switch: the same store on SQLite now reads the imported campaign
    monkeypatch.setenv("BLADES_STORAGE", "sqlite")
    assert CampaignStore(store.root).load("lt") == store.load("lt")
    assert "storage" not in bcli.HELP  # a developer command, not in the GM's cheat-sheet


def test_append_merges_a_line_without_newline_and_reads_back_exactly(tmp_path, monkeypatch):
    monkeypatch.setenv("BLADES_STORAGE", "sqlite")
    sp = storage.get_storage(tmp_path).campaign("x")
    sp.write_text("log.jsonl", '{"seq": 1}')  # no trailing newline
    sp.append_text("log.jsonl", '\n{"seq": 2}\n\n')
    assert sp.read_text("log.jsonl") == '{"seq": 1}\n{"seq": 2}\n\n'
    assert sp.read_lines("log.jsonl", last=2) == ['{"seq": 2}', ""]
    sp.write_text("lore/notes.md", "a")
    sp.append_text("lore/notes.md", "b")
    assert sp.read_text("lore/notes.md") == "ab" and sp.files("lore/") == ["lore/notes.md"]
    assert sp.delete("lore/notes.md") and sp.read_text("lore/notes.md") is None
    assert storage.route("snapshots/000003.json") == ("snapshot", "doc")
    assert storage.route("narration/narration.jsonl") == ("narration", "lines")
    with pytest.raises(ValueError):
        sp.read_text("../evil")


# ------------------------------------------------------------------ no raw campaign IO outside the backends
RAW_IO = re.compile(r"\.read_text\(|\.write_text\(|(^|[^.\w])open\(|\.unlink\(|\.touch\(|sqlite3\.connect|"
                    r"\.r?glob\(|\.iterdir\(|os\.replace\(|shutil\.copy|\.mkdir\(|json\.load\(|\.read_bytes\(|"
                    r"\.write_bytes\(|\.stat\(\)")


def test_no_raw_campaign_io_outside_storage():
    """Every file/dir operation outside storage.py either goes through a storage Space or carries a
    `# raw-io: <why>` marker naming what it touches (Claude Code transcripts, seeds, scratch, media bytes...)."""
    bad = []
    for f in sorted(SRC.rglob("*.py")):
        rel = f.relative_to(SRC).as_posix()
        if rel == "storage.py":
            continue
        for i, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#", 1)[0] if "raw-io:" not in line else ""
            if not RAW_IO.search(code):
                continue
            if re.search(r"\bspace\b|_space\(|\.space\(|\bsp\.|self\.(read|write|append)\(|webbrowser\.open", code):
                continue
            bad.append(f"{rel}:{i}: {line.strip()}")
    assert bad == [], "raw IO outside storage.py (route it through storage, or mark it # raw-io: <why>):\n" + \
        "\n".join(bad)


def test_storage_marker_picks_backend_without_env(tmp_path, monkeypatch):
    from blades_mcp import storage as S
    monkeypatch.delenv("BLADES_STORAGE", raising=False)
    root = tmp_path / "campaigns"
    root.mkdir()
    assert S.storage_kind(None, root) == "files"
    (root / S.MARKER).write_text("sqlite\n")
    assert S.storage_kind(None, root) == "sqlite"
    S._CACHE.clear()
    assert type(S.get_storage(root)).__name__ == "SqliteStorage"
    monkeypatch.setenv("BLADES_STORAGE", "files")
    assert S.storage_kind(None, root) == "files"
    S._CACHE.clear()
