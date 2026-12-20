"""Campaign storage backends (masterplan D10).

Every campaign file goes through a Storage. Two backends:

    FileStorage    (default)  campaigns/<c>/state.json, log.jsonl, transcript.md, narration/... (byte-identical to the
                              pre-D10 layout; nothing changes for a table that never opts in)
    SqliteStorage  (opt-in)   one SQLite DB, BLADES_STORAGE=sqlite, path $BLADES_DB or <campaigns dir>/gamestry.db.
                              Keyed by campaign and by session ids (Claude Code / opencode / advisory) as master keys.
                              Media bytes too: content-addressed `blob` rows + `media_file` (campaign, path -> sha);
                              campaigns/<c>/media/ is then a cache that Space.media_file() fills on demand.

Addressing: a campaign file is named by its path relative to the campaign dir ("state.json", "log.jsonl",
"narration/narration.jsonl", "lore/entities.json", ...). The SQLite backend routes each path to its own table
(ROUTES): document tables hold the exact text, line tables hold one row per line (the exact line text plus parsed
columns for queries). Reading a path back gives the same bytes in both backends, so files -> DB -> files is lossless.

A Space is one campaign in one backend: `get_storage(root).campaign(name)`, or `space_for_dir(<campaign dir>)` for code
that only knows a campaign directory. On top of the path primitives the Space has typed helpers for every kind of
campaign data (state, event log, snapshots, journal, recent, hook state, narration + HEAD, FTS index, ledger,
lore, media index, player turns, game sessions, GM-only hidden truths).

Scratch files (locks, the async canon-check markers, LLM caches) are not campaign data: they stay files under the
campaign dir in both backends. Media bytes go through Space.media_put / media_ingest / media_file (not the text path
primitives). snapshot_campaign() writes the story from any backend as the plain files git tracks.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Iterable, Iterator

KINDS = ("files", "sqlite")
DB_NAME = "gamestry.db"
SCHEMA_VERSION = 1
DOC, LINES = "doc", "lines"

# path (relative to the campaign dir) -> (table, shape). First match wins.
ROUTES: list[tuple[re.Pattern, str, str]] = [(re.compile(rx + r"\Z"), t, s) for rx, t, s in (
    (r"state\.json", "state", DOC),
    (r"recent\.json", "recent", DOC),
    (r"hook_state\.json", "hook_state", DOC),
    (r"transcript\.md", "journal", DOC),
    (r"snapshots/\d+\.json", "snapshot", DOC),
    (r"log\.jsonl", "event_log", LINES),
    (r"narration/narration\.jsonl", "narration", LINES),
    (r"narration/HEAD", "narration_head", DOC),
    (r"narration/checks\.jsonl", "canon_check", LINES),
    (r"canon/ledger\.jsonl", "ledger", LINES),
    (r"canon/secrets\.jsonl", "gm_secret", LINES),
    (r"media/index\.jsonl", "media", LINES),
    (r"lore/facts\.jsonl", "lore_fact", LINES),
    (r"lore/pending\.jsonl", "lore_pending", LINES),
    (r"lore/assets\.jsonl", "character_asset", LINES),
    (r"lore/.+", "lore_doc", DOC),
    (r".+", "doc", DOC),
)]

# parsed columns of the tables (beyond campaign/path/text|raw); filled from the JSON of each row
EXTRA_COLS: dict[str, list[tuple[str, str]]] = {
    "snapshot": [("seq", "integer")],
    "event_log": [("seq", "integer"), ("ts", "text"), ("tool", "text"), ("type", "text")],
    "narration": [("seq", "integer"), ("eid", "text"), ("session", "integer"), ("turn", "integer"),
                  ("speaker", "text"), ("kind", "text"), ("ts", "text"), ("prev", "text"), ("h", "text"),
                  ("game_session_id", "integer references game_session(id) on delete set null")],
    "canon_check": [("ref", "text")],
    "ledger": [("lid", "text"), ("op", "text"), ("kind", "text")],
    "gm_secret": [("sid", "text"), ("op", "text"), ("subject", "text")],
    "media": [("ts", "text"), ("ref", "text"), ("job_id", "text"), ("kind", "text"), ("status", "text"),
              ("file", "text"), ("sha256", "text"), ("prompt", "text"), ("caption", "text"), ("model", "text"),
              ("seed", "text"), ("scene", "text")],
    "lore_fact": [("fid", "text"), ("entity", "text"), ("attr", "text"), ("status", "text")],
    "character_asset": [("aid", "text"), ("entity", "text"), ("kind", "text"), ("version", "integer"),
                        ("status", "text"), ("file", "text"), ("sha256", "text"), ("job_id", "text")],
}
DOC_TABLES = sorted({t for _, t, s in ROUTES if s == DOC})
LINE_TABLES = sorted({t for _, t, s in ROUTES if s == LINES})

# FTS indexes: name -> (file path relative to the campaign/lore dir, fts5 columns, tokenizer, has meta)
FTS_SPECS: dict[str, tuple[str, str, str, bool]] = {
    "narration": ("narration/index.sqlite", "para",
                  "eid unindexed, seq unindexed, session unindexed, speaker unindexed, kind unindexed, pno unindexed, "
                  "text|porter unicode61", True),
    "lore_chunks": ("chunks.sqlite", "chunks", "file, session unindexed, text|porter", False),
}
FTS_DB_TABLE = {"narration": "narration_fts", "lore_chunks": "lore_chunks_fts"}

# never campaign data: scratch and derived binaries (kept as files, skipped by export/import)
SCRATCH_RE = re.compile(r"(^|/)(\.lock|\.check_pending|\.check_draft\.txt|llm_cache/.*|\.tmp-.*|.*\.tmp)\Z")
MEDIA_BYTES_RE = re.compile(r"^media/(?!index\.jsonl\Z).+")
FTS_FILE_RE = re.compile(r"(^|/)(index|chunks)\.sqlite(-wal|-shm|-journal)?\Z")
SESSION_KINDS = ("claude", "opencode", "advisory", "other")


MARKER = ".storage"  # in the campaigns root: "sqlite" or "files"; every process (hooks, just, MCP) agrees on it


def marker_kind(root: str | os.PathLike | None) -> str | None:
    if root is None:
        return None
    try:
        return (Path(root) / MARKER).read_text().strip() or None  # raw-io: backend marker, not campaign data
    except OSError:
        return None


def storage_kind(kind: str | None = None, root: str | os.PathLike | None = None) -> str:
    """Backend: explicit kind > $BLADES_STORAGE > <campaigns root>/.storage marker > files."""
    k = (kind or os.environ.get("BLADES_STORAGE") or marker_kind(root) or "files").strip().lower()
    k = {"file": "files", "fs": "files", "db": "sqlite", "sqlite3": "sqlite"}.get(k, k)
    if k not in KINDS:
        raise ValueError(f"BLADES_STORAGE must be one of {KINDS}, not {k!r}")
    return k


def db_path(root: str | os.PathLike) -> Path:
    env = os.environ.get("BLADES_DB")
    return Path(env) if env else Path(root) / DB_NAME


def route(rel: str) -> tuple[str, str]:
    for rx, table, shape in ROUTES:
        if rx.match(rel):
            return table, shape
    raise ValueError(rel)  # pragma: no cover - the last route matches everything


def _rel(rel: str | os.PathLike) -> str:
    r = Path(rel).as_posix().lstrip("/")
    if r.startswith("../") or "/../" in r or r in ("", ".", ".."):
        raise ValueError(f"bad campaign path {rel!r}")
    return r


def _json(text: str) -> dict:
    try:
        v = json.loads(text)
        return v if isinstance(v, dict) else {}
    except (ValueError, TypeError):
        return {}


def _flock(path: Path) -> contextlib.AbstractContextManager:
    @contextlib.contextmanager
    def cm():
        path.parent.mkdir(parents=True, exist_ok=True)
        lf = open(path, "a+")  # raw-io: lock file (scratch)
        try:
            try:
                import fcntl

                fcntl.flock(lf, fcntl.LOCK_EX)
            except ImportError:  # pragma: no cover - non-posix
                pass
            yield
        finally:
            lf.close()
    return cm()


# ====================================================================== Space: one campaign in one backend
class Space:
    """Path primitives (abstract) + typed helpers over them. `dir` is the campaign directory on disk (media bytes,
    scratch files); in the SQLite backend it may not exist."""

    kind = "?"
    name: str
    dir: Path

    # ---------------------------------------------------------------- primitives
    def read_text(self, rel: str, errors: str = "strict") -> str | None:
        raise NotImplementedError

    def write_text(self, rel: str, text: str, fsync: bool = False) -> None:
        """Atomic replace."""
        raise NotImplementedError

    def append_text(self, rel: str, text: str, fsync: bool = False) -> None:
        raise NotImplementedError

    def exists(self, rel: str) -> bool:
        raise NotImplementedError

    def delete(self, rel: str) -> bool:
        raise NotImplementedError

    def files(self, prefix: str = "") -> list[str]:
        """Paths of the stored files under prefix ('' = all), sorted."""
        raise NotImplementedError

    def dirs(self) -> list[str]:
        """Directories that exist (also empty ones)."""
        raise NotImplementedError

    def mkdir(self, rel: str) -> None:
        raise NotImplementedError

    def is_dir(self, rel: str) -> bool:
        raise NotImplementedError

    def stamp(self, rel: str) -> str:
        """Cheap change token of one file (no content read)."""
        raise NotImplementedError

    def lock(self, rel: str) -> contextlib.AbstractContextManager:
        """Exclusive cross-process lock named by a path (e.g. 'narration/.lock')."""
        raise NotImplementedError

    def fts(self, name: str, prefix: str = "") -> "Fts":
        raise NotImplementedError

    def append_pair(self, rel: str, text: str, head_rel: str, head_text: str, fsync: bool = True) -> None:
        """Append to one file and replace another (narration line + HEAD); one transaction where possible."""
        self.append_text(rel, text, fsync=fsync)
        self.write_text(head_rel, head_text)

    def read_lines(self, rel: str, last: int | None = None, errors: str = "strict") -> list[str]:
        t = self.read_text(rel, errors=errors)
        if t is None:
            return []
        lines = t.splitlines()
        return lines[-last:] if last else lines

    # ---------------------------------------------------------------- game sessions / player turns
    def touch_session(self, kind: str, external_id: str, play: bool = True, ended: bool = False) -> int | None:
        """Register a play session (Claude Code session id, opencode / advisory session id). Files backend: the ids
        live in the narration entries (src.session_id) and hook_state.json, so this is a no-op there."""
        return None

    def sessions(self) -> list[dict]:
        return []

    def record_turn(self, event: str, prompt: str, answer: str = "", session_id: str = "", turn_id: str = "",
                    message_id: str = "", kind: str = "advisory") -> None:
        return None

    def turns(self, limit: int = 50) -> list[dict]:
        return []

    # ---------------------------------------------------------------- typed helpers
    # state
    def read_state_text(self) -> str | None:
        return self.read_text("state.json")

    def save_state(self, state: dict) -> None:
        self.write_text("state.json", json.dumps(state, indent=2, ensure_ascii=False) + "\n", fsync=True)

    # event log
    def append_events(self, entries: list[dict]) -> None:
        self.append_text("log.jsonl", "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries), fsync=True)

    def read_events(self, last: int | None = None) -> list[dict]:
        return [json.loads(x) for x in self.read_lines("log.jsonl", last) if x.strip()]

    # snapshots
    def snapshot_seqs(self) -> list[int]:
        return sorted(int(Path(p).stem) for p in self.files("snapshots/") if re.match(r"snapshots/\d+\.json\Z", p))

    def put_snapshot(self, seq: int, text: str) -> None:
        self.write_text(f"snapshots/{seq:06d}.json", text)

    def get_snapshot(self, seq: int) -> str | None:
        return self.read_text(f"snapshots/{seq:06d}.json")

    def drop_snapshot(self, seq: int) -> None:
        self.delete(f"snapshots/{seq:06d}.json")

    # journal (transcript.md)
    def read_journal(self) -> str | None:
        return self.read_text("transcript.md")

    def write_journal(self, text: str) -> None:
        self.write_text("transcript.md", text)

    def append_journal(self, text: str) -> None:
        self.append_text("transcript.md", text)

    # small JSON documents (recent.json, hook_state.json, ...)
    def load_json(self, rel: str, default: Any = None) -> Any:
        t = self.read_text(rel)
        if t is None:
            return default
        try:
            return json.loads(t)
        except (ValueError, TypeError):
            return default

    def save_json(self, rel: str, obj: Any) -> None:
        """The stable format of state.json / recent.json / hook_state.json: 2-space JSON + newline, fsynced."""
        self.write_text(rel, json.dumps(obj, indent=2, ensure_ascii=False) + "\n", fsync=True)

    def append_jsonl(self, rel: str, records: Iterable[dict], fsync: bool = False) -> None:
        self.append_text(rel, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), fsync=fsync)

    def read_jsonl(self, rel: str, errors: str = "strict") -> list[dict]:
        out = []
        for line in self.read_lines(rel, errors=errors):
            if line.strip():
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
        return out

    def hook_state(self) -> dict:
        v = self.load_json("hook_state.json", {})
        return v if isinstance(v, dict) else {}

    def save_hook_state(self, st: dict) -> None:
        self.save_json("hook_state.json", st)

    # media index (campaigns/<c>/media/index.jsonl); media bytes: see media_put / media_file below
    @property
    def media_dir(self) -> Path:
        return self.dir / "media"

    def append_media(self, rec: dict) -> None:
        self.append_jsonl("media/index.jsonl", [rec])

    def media_index(self) -> list[dict]:
        return self.read_jsonl("media/index.jsonl")

    # character assets (lore/assets.jsonl, append-only; the bytes under media/characters/<entity>/, see media_put)
    def append_asset(self, rec: dict) -> None:
        self.append_jsonl("lore/assets.jsonl", [rec])

    def asset_rows(self) -> list[dict]:
        return self.read_jsonl("lore/assets.jsonl")

    # ---------------------------------------------------------------- media bytes (portraits, voices, scene art)
    # `rel` is relative to the media dir (characters/<eid>/portrait-v1.png), as in asset/index `file` fields.
    # Files backend: the media dir IS the store. SQLite backend: the bytes live in the DB (content-addressed `blob`
    # + per-campaign `media_file` path -> sha); the media dir is a cache that media_file() fills on demand
    # (advisory, avis and the dashboard read real files).
    def media_abs(self, rel: str) -> Path:
        r = _rel(rel)
        if r == "index.jsonl" or r.startswith("index.jsonl/"):
            raise ValueError("media/index.jsonl is campaign data, not media bytes")
        return self.media_dir / r

    def media_put(self, rel: str, data: bytes) -> str:
        """Store bytes under media/<rel> (the file, and the DB on SQLite). -> sha256."""
        _write_bytes(self.media_abs(rel), data)
        return hashlib.sha256(data).hexdigest()

    def media_ingest(self, rel: str) -> str | None:
        """A file another program wrote under the media dir (an avis output) -> stored. -> sha256 (None if missing or,
        on the files backend, always: the file is the store)."""
        return None

    def media_file(self, rel: str) -> Path | None:
        """The file of media/<rel> on disk (materialized from the DB when missing), or None."""
        try:
            p = self.media_abs(rel)
        except ValueError:
            return None
        return p if p.is_file() else None  # raw-io: media bytes (cache file)

    def media_bytes(self, rel: str) -> bytes | None:
        """The stored bytes of media/<rel> (no cache write), or None."""
        try:
            return self.media_abs(rel).read_bytes()  # raw-io: media bytes
        except (OSError, ValueError):
            return None

    def media_list(self) -> list[dict]:
        """[{path, sha256, size}] of every stored media file."""
        if not self.media_dir.is_dir():
            return []
        out = []
        for p in sorted(self.media_dir.rglob("*")):
            r = p.relative_to(self.media_dir).as_posix()
            if p.is_file() and _is_media(r):
                out.append({"path": r, "sha256": None, "size": p.stat().st_size})
        return out

    def media_materialize(self) -> int:
        """Write every stored media file that is missing on disk. -> files written."""
        return 0

    def media_import(self, verify: bool = True) -> dict:
        """Ingest every file under the media dir (idempotent). -> {files, stored, unchanged, bytes, bad}."""
        return {"files": len(self.media_list()), "stored": 0, "unchanged": 0, "bytes": 0, "bad": [],
                "note": "files backend: the media dir is the store"}


def _is_media(rel: str) -> bool:
    """A media-dir-relative path that is media bytes (not the index, not scratch / dotfiles)."""
    parts = rel.split("/")
    return rel != "index.jsonl" and not SCRATCH_RE.search(rel) and not any(p.startswith(".") for p in parts)


def _write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


# ---------------------------------------------------------------------- files
class DirSpace(Space):
    """A campaign directory on disk (also used for a bare lore dir outside any campaign)."""

    kind = "files"

    def __init__(self, directory: str | os.PathLike, storage: "FileStorage | None" = None):
        self.dir = Path(directory)
        self.name = self.dir.name
        self.storage = storage

    def p(self, rel: str) -> Path:
        return self.dir / _rel(rel)

    def read_text(self, rel, errors="strict"):
        try:
            return self.p(rel).read_text(encoding="utf-8", errors=errors)
        except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
            return None

    def write_text(self, rel, text, fsync=False):
        path = self.p(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
                if fsync:
                    f.flush()
                    os.fsync(f.fileno())
            os.replace(tmp, path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    def append_text(self, rel, text, fsync=False):
        path = self.p(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(text)
            if fsync:
                f.flush()
                os.fsync(f.fileno())

    def exists(self, rel):
        return self.p(rel).is_file()

    def delete(self, rel):
        try:
            self.p(rel).unlink()
            return True
        except FileNotFoundError:
            return False

    def files(self, prefix=""):
        base = self.dir / prefix if prefix and prefix.endswith("/") else self.dir
        if not base.is_dir():
            return []
        out = []
        for p in base.rglob("*"):
            if p.is_file():
                r = p.relative_to(self.dir).as_posix()
                if r.startswith(prefix):
                    out.append(r)
        return sorted(out)

    def dirs(self):
        if not self.dir.is_dir():
            return []
        return sorted(p.relative_to(self.dir).as_posix() for p in self.dir.rglob("*") if p.is_dir())

    def mkdir(self, rel):
        self.p(rel).mkdir(parents=True, exist_ok=True)

    def is_dir(self, rel):
        return self.p(rel).is_dir()

    def stamp(self, rel):
        try:
            st = self.p(rel).stat()
            return f"{st.st_mtime_ns}:{st.st_size}"
        except OSError:
            return "-"

    def lock(self, rel):
        return _flock(self.p(rel))

    def fts(self, name, prefix=""):
        return FileFts(self.dir / (prefix + FTS_SPECS[name][0]), name)


class FileStorage:
    kind = "files"

    def __init__(self, root: str | os.PathLike):
        self.root = Path(root)

    def campaign(self, name: str) -> DirSpace:
        return DirSpace(self.root / name, self)

    def campaigns(self) -> list[str]:
        if not self.root.exists():
            return []
        return sorted(p.name for p in self.root.iterdir() if (p / "state.json").exists())

    def has(self, name: str) -> bool:
        return (self.root / name / "state.json").exists()

    def describe(self) -> str:
        return f"files under {self.root}"


# ---------------------------------------------------------------------- sqlite
_INITED: set[str] = set()
_INIT_LOCK = threading.Lock()
_LOCAL = threading.local()


def _schema() -> str:
    out = ["create table if not exists meta(k text primary key, v text);",
           "create table if not exists campaign(name text primary key, created text, updated real);",
           "create table if not exists game_session(id integer primary key, "
           "campaign text not null references campaign(name) on delete cascade, kind text not null, "
           "external_id text not null, started text, last_seen text, ended text, play integer not null default 1, "
           "unique(campaign, kind, external_id));",
           "create table if not exists stream(campaign text not null references campaign(name) on delete cascade, "
           "path text not null, mtime real, primary key(campaign, path));",
           "create table if not exists dir(campaign text not null references campaign(name) on delete cascade, "
           "path text not null, primary key(campaign, path));",
           "create table if not exists player_turn(id integer primary key, "
           "campaign text not null references campaign(name) on delete cascade, "
           "game_session_id integer references game_session(id) on delete set null, session_id text, event text, "
           "prompt text, answer text, turn_id text, message_id text, ts real);",
           "create table if not exists fts_meta(campaign text not null references campaign(name) on delete cascade, "
           "name text not null, k text not null, v text, primary key(campaign, name, k));",
           # media bytes: content-addressed blobs + per-campaign media-dir path -> sha (the media dir is a cache)
           "create table if not exists blob(sha text primary key, mime text, size integer not null, data blob not null, "
           "created real);",
           "create table if not exists media_file(campaign text not null references campaign(name) on delete cascade, "
           "path text not null, sha text not null references blob(sha), size integer, mtime real, "
           "primary key(campaign, path));"]
    for t in DOC_TABLES:
        extra = "".join(f", {c} {ty}" for c, ty in EXTRA_COLS.get(t, []))
        out.append(f"create table if not exists {t}(campaign text not null references campaign(name) on delete "
                   f"cascade, path text not null, text text not null, version integer not null default 1, "
                   f"mtime real{extra}, primary key(campaign, path));")
    for t in LINE_TABLES:
        extra = "".join(f", {c} {ty}" for c, ty in EXTRA_COLS.get(t, []))
        out.append(f"create table if not exists {t}(campaign text not null references campaign(name) on delete "
                   f"cascade, path text not null, n integer not null, raw text not null{extra}, "
                   f"primary key(campaign, path, n));")
    out += ["create index if not exists event_log_seq on event_log(campaign, seq);",
            "create index if not exists narration_eid on narration(campaign, eid);",
            "create index if not exists narration_session on narration(campaign, game_session_id);",
            "create index if not exists media_ref on media(campaign, ref);",
            "create index if not exists character_asset_entity on character_asset(campaign, entity, kind);",
            "create index if not exists player_turn_c on player_turn(campaign, id);"]
    for name, (_, _, cols, _) in FTS_SPECS.items():
        body, tok = cols.split("|")
        out.append(f"create virtual table if not exists {FTS_DB_TABLE[name]} using fts5({body}, "
                   f"campaign unindexed, tokenize='{tok}');")
    return "\n".join(out)


def _extract(table: str, path: str, text: str) -> dict:
    cols = EXTRA_COLS.get(table)
    if not cols:
        return {}
    if table == "snapshot":
        return {"seq": int(Path(path).stem)}
    d = _json(text)
    if table == "narration":
        return {"seq": d.get("seq"), "eid": d.get("id"), "session": d.get("session"), "turn": d.get("turn"),
                "speaker": d.get("speaker"), "kind": d.get("kind"), "ts": d.get("ts"), "prev": d.get("prev"),
                "h": d.get("h")}
    if table == "lore_fact":
        return {"fid": d.get("id"), "entity": d.get("entity"), "attr": d.get("attr"), "status": d.get("status")}
    if table == "media":
        return {"ts": d.get("ts"), "ref": d.get("ref"), "job_id": d.get("job_id") or d.get("ref"),
                "kind": d.get("kind"), "status": d.get("status"), "file": d.get("file"), "sha256": d.get("sha256"),
                "prompt": d.get("prompt"), "caption": d.get("caption"), "model": d.get("model"),
                "seed": None if d.get("seed") is None else str(d.get("seed")), "scene": d.get("scene")}
    out = {}
    for c, ty in cols:
        v = d.get(c)
        out[c] = v if v is None or isinstance(v, (int, float, str)) else json.dumps(v)
    return out


def session_kind(src_type: str | None) -> str:
    t = (src_type or "").lower()
    if t.startswith("claude"):
        return "claude"
    if t in ("advisory", "opencode"):
        return t
    return "other"


class SqliteStorage:
    kind = "sqlite"

    def __init__(self, root: str | os.PathLike, db: str | os.PathLike | None = None):
        self.root = Path(root)
        self.db = Path(db) if db else db_path(self.root)

    # connections: cached per thread (hooks are short-lived processes; the servers are threaded)
    def _conn(self) -> sqlite3.Connection:
        conns = getattr(_LOCAL, "conns", None)
        if conns is None or getattr(_LOCAL, "pid", None) != os.getpid():
            conns = _LOCAL.conns = {}
            _LOCAL.pid = os.getpid()
        key = str(self.db)
        c = conns.pop(key, None)
        if c is None or not self.db.exists():
            if c is not None:
                c.close()
            self._init()
            c = sqlite3.connect(self.db, timeout=30, isolation_level=None, check_same_thread=False)
            c.execute("pragma foreign_keys=on")
            c.execute("pragma busy_timeout=30000")
            c.execute("pragma synchronous=normal")
        conns[key] = c  # most recently used last
        while len(conns) > 4:
            conns.pop(next(iter(conns))).close()
        return c

    @contextlib.contextmanager
    def connect(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        c = self._conn()
        c.row_factory = None
        if not write:
            yield c
            return
        c.execute("begin immediate")
        try:
            yield c
            c.execute("commit")
        except BaseException:
            c.execute("rollback")
            raise

    def _init(self) -> None:
        key = str(self.db.resolve()) if self.db.exists() else ""
        if key and key in _INITED:
            return
        with _INIT_LOCK:
            self.db.parent.mkdir(parents=True, exist_ok=True)
            c = sqlite3.connect(self.db, timeout=30, isolation_level=None)
            try:
                c.execute("pragma busy_timeout=30000")
                c.execute("pragma journal_mode=wal")
                c.executescript(_schema())
                c.execute("insert or ignore into meta values('schema_version', ?)", (str(SCHEMA_VERSION),))
            finally:
                c.close()
            _INITED.add(str(self.db.resolve()))

    def campaign(self, name: str) -> "SqliteSpace":
        return SqliteSpace(self, name)

    def campaigns(self) -> list[str]:
        if not self.db.exists():
            return []
        with self.connect() as c:
            return [r[0] for r in c.execute("select campaign from state where path='state.json' order by campaign")]

    def has(self, name: str) -> bool:
        if not self.db.exists():
            return False
        with self.connect() as c:
            return c.execute("select 1 from state where campaign=? and path='state.json'", (name,)).fetchone() is not None

    def describe(self) -> str:
        return f"sqlite {self.db}"

    def lock_path(self, name: str, rel: str) -> Path:
        return Path(str(self.db) + "-locks") / (name + "." + re.sub(r"[^A-Za-z0-9_.-]+", "_", rel))


class SqliteSpace(Space):
    kind = "sqlite"

    def __init__(self, storage: SqliteStorage, name: str):
        self.storage = storage
        self.name = name
        self.dir = storage.root / name

    # -- helpers
    def _camp(self, c: sqlite3.Connection) -> None:
        c.execute("insert into campaign(name, created, updated) values(?, ?, ?) on conflict(name) do update set "
                  "updated=excluded.updated", (self.name, _now_iso(), time.time()))

    def _dirs_for(self, c: sqlite3.Connection, rel: str) -> None:
        parts = rel.split("/")[:-1]
        for i in range(1, len(parts) + 1):
            c.execute("insert or ignore into dir values(?, ?)", (self.name, "/".join(parts[:i])))

    def _insert_lines(self, c, table: str, rel: str, start: int, pieces: list[str]) -> None:
        cols = [x for x, _ in EXTRA_COLS.get(table, [])]
        for i, raw in enumerate(pieces):
            ex = _extract(table, rel, raw)
            if table == "narration":
                ex["game_session_id"] = self._session_id_of(c, raw)
            if table == "media":
                ex["sha256"] = ex.get("sha256") or self._sha_of(ex.get("file"), ex.get("status"))
            names = ["campaign", "path", "n", "raw"] + cols
            c.execute(f"insert into {table}({', '.join(names)}) values({', '.join('?' * len(names))})",
                      [self.name, rel, start + i, raw] + [ex.get(k) for k in cols])

    def _session_id_of(self, c, raw: str) -> int | None:
        src = _json(raw).get("src") or {}
        sid = src.get("session_id")
        if not sid:
            return None
        return self._touch(c, session_kind(src.get("type")), str(sid), True, False, _json(raw).get("ts"))

    def _sha_of(self, file: str | None, status: str | None) -> str | None:
        if not file or status != "ready":
            return None
        p = self.media_dir / file
        try:
            return hashlib.sha256(p.read_bytes()).hexdigest()  # raw-io: media bytes (the cache file the writer just made)
        except OSError:
            return None

    def _touch(self, c, kind: str, external_id: str, play: bool, ended: bool, ts: str | None = None) -> int:
        kind = kind if kind in SESSION_KINDS else "other"
        t = ts or _now_iso()
        c.execute("insert into game_session(campaign, kind, external_id, started, last_seen, play) values(?,?,?,?,?,?) "
                  "on conflict(campaign, kind, external_id) do update set last_seen=excluded.last_seen",
                  (self.name, kind, external_id, t, t, 1 if play else 0))
        if ended:
            c.execute("update game_session set ended=? where campaign=? and kind=? and external_id=?",
                      (t, self.name, kind, external_id))
        return c.execute("select id from game_session where campaign=? and kind=? and external_id=?",
                         (self.name, kind, external_id)).fetchone()[0]

    # -- primitives
    def read_text(self, rel, errors="strict"):
        rel = _rel(rel)
        table, shape = route(rel)
        with self.storage.connect() as c:
            if shape == DOC:
                r = c.execute(f"select text from {table} where campaign=? and path=?", (self.name, rel)).fetchone()
                return r[0] if r else None
            if not c.execute("select 1 from stream where campaign=? and path=?", (self.name, rel)).fetchone():
                return None
            return "".join(r[0] for r in c.execute(f"select raw from {table} where campaign=? and path=? order by n",
                                                   (self.name, rel)))

    def read_lines(self, rel, last=None, errors="strict"):
        rel = _rel(rel)
        table, shape = route(rel)
        if shape == DOC or not last:
            return super().read_lines(rel, last, errors)
        with self.storage.connect() as c:
            rows = c.execute(f"select raw from {table} where campaign=? and path=? order by n desc limit ?",
                             (self.name, rel, last)).fetchall()
        lines = "".join(r[0] for r in reversed(rows)).splitlines()
        return lines[-last:]

    def _write(self, c, rel: str, text: str) -> None:
        table, shape = route(rel)
        self._camp(c)
        self._dirs_for(c, rel)
        if shape == DOC:
            cols = [x for x, _ in EXTRA_COLS.get(table, [])]
            ex = _extract(table, rel, text)
            names = ["campaign", "path", "text", "version", "mtime"] + cols
            upd = ", ".join(f"{k}=excluded.{k}" for k in ["text", "mtime"] + cols)
            c.execute(f"insert into {table}({', '.join(names)}) values({', '.join('?' * len(names))}) "
                      f"on conflict(campaign, path) do update set {upd}, version={table}.version+1",
                      [self.name, rel, text, 1, time.time()] + [ex.get(k) for k in cols])
            return
        c.execute(f"delete from {table} where campaign=? and path=?", (self.name, rel))
        self._insert_lines(c, table, rel, 1, text.splitlines(keepends=True))
        c.execute("insert into stream values(?,?,?) on conflict(campaign, path) do update set mtime=excluded.mtime",
                  (self.name, rel, time.time()))

    def _append(self, c, rel: str, text: str) -> None:
        table, shape = route(rel)
        self._camp(c)
        self._dirs_for(c, rel)
        if shape == DOC:
            r = c.execute(f"select text from {table} where campaign=? and path=?", (self.name, rel)).fetchone()
            if r is None:
                self._write(c, rel, text)
            else:
                c.execute(f"update {table} set text=text||?, version=version+1, mtime=? where campaign=? and path=?",
                          (text, time.time(), self.name, rel))
            return
        pieces = text.splitlines(keepends=True)
        last = c.execute(f"select n, raw from {table} where campaign=? and path=? order by n desc limit 1",
                         (self.name, rel)).fetchone()
        n = last[0] if last else 0
        if last and pieces and not last[1].endswith(("\n", "\r")):
            merged = last[1] + pieces.pop(0)
            c.execute(f"delete from {table} where campaign=? and path=? and n=?", (self.name, rel, n))
            self._insert_lines(c, table, rel, n, [merged])
        self._insert_lines(c, table, rel, n + 1, pieces)
        c.execute("insert into stream values(?,?,?) on conflict(campaign, path) do update set mtime=excluded.mtime",
                  (self.name, rel, time.time()))

    def write_text(self, rel, text, fsync=False):
        rel = _rel(rel)
        with self.storage.connect(write=True) as c:
            self._write(c, rel, text)

    def append_text(self, rel, text, fsync=False):
        rel = _rel(rel)
        with self.storage.connect(write=True) as c:
            self._append(c, rel, text)

    def append_pair(self, rel, text, head_rel, head_text, fsync=True):
        with self.storage.connect(write=True) as c:
            self._append(c, _rel(rel), text)
            self._write(c, _rel(head_rel), head_text)

    def exists(self, rel):
        rel = _rel(rel)
        table, shape = route(rel)
        if not self.storage.db.exists():
            return False
        with self.storage.connect() as c:
            if shape == DOC:
                return c.execute(f"select 1 from {table} where campaign=? and path=?", (self.name, rel)).fetchone() is not None
            return c.execute("select 1 from stream where campaign=? and path=?", (self.name, rel)).fetchone() is not None

    def delete(self, rel):
        rel = _rel(rel)
        table, shape = route(rel)
        with self.storage.connect(write=True) as c:
            if shape == DOC:
                n = c.execute(f"delete from {table} where campaign=? and path=?", (self.name, rel)).rowcount
            else:
                c.execute(f"delete from {table} where campaign=? and path=?", (self.name, rel))
                n = c.execute("delete from stream where campaign=? and path=?", (self.name, rel)).rowcount
        return bool(n)

    def files(self, prefix=""):
        if not self.storage.db.exists():
            return []
        like = prefix.replace("%", r"\%").replace("_", r"\_") + "%"
        out: set[str] = set()
        with self.storage.connect() as c:
            for t in DOC_TABLES + ["stream"]:
                out |= {r[0] for r in c.execute(f"select path from {t} where campaign=? and path like ? escape '\\'",
                                                (self.name, like))}
        return sorted(out)

    def dirs(self):
        if not self.storage.db.exists():
            return []
        with self.storage.connect() as c:
            return [r[0] for r in c.execute("select path from dir where campaign=? order by path", (self.name,))]

    def mkdir(self, rel):
        rel = _rel(rel)
        with self.storage.connect(write=True) as c:
            self._camp(c)
            self._dirs_for(c, rel + "/x")

    def is_dir(self, rel):
        return _rel(rel) in self.dirs()

    def stamp(self, rel):
        rel = _rel(rel)
        table, shape = route(rel)
        if not self.storage.db.exists():
            return "-"
        with self.storage.connect() as c:
            if shape == DOC:
                r = c.execute(f"select version, mtime, length(text) from {table} where campaign=? and path=?",
                              (self.name, rel)).fetchone()
            else:
                r = c.execute(f"select (select max(n) from {table} where campaign=? and path=?), mtime, 0 from stream "
                              "where campaign=? and path=?", (self.name, rel, self.name, rel)).fetchone()
        return ":".join(str(x) for x in r) if r else "-"

    def lock(self, rel):
        return _flock(self.storage.lock_path(self.name, _rel(rel)))

    def fts(self, name, prefix=""):
        return DbFts(self, name)

    # -- sessions / turns
    def touch_session(self, kind, external_id, play=True, ended=False):
        if not external_id:
            return None
        with self.storage.connect(write=True) as c:
            self._camp(c)
            return self._touch(c, kind, str(external_id), play, ended)

    def sessions(self):
        if not self.storage.db.exists():
            return []
        with self.storage.connect() as c:
            c.row_factory = sqlite3.Row
            return [dict(r) for r in c.execute(
                "select s.*, (select count(*) from narration n where n.game_session_id=s.id) as entries "
                "from game_session s where campaign=? order by id", (self.name,))]

    def record_turn(self, event, prompt, answer="", session_id="", turn_id="", message_id="", kind="advisory"):
        with self.storage.connect(write=True) as c:
            self._camp(c)
            gid = self._touch(c, kind, session_id, True, False) if session_id else None
            c.execute("insert into player_turn(campaign, game_session_id, session_id, event, prompt, answer, turn_id, "
                      "message_id, ts) values(?,?,?,?,?,?,?,?,?)",
                      (self.name, gid, session_id, event, prompt, answer, turn_id, message_id, time.time()))

    def turns(self, limit=50):
        if not self.storage.db.exists():
            return []
        with self.storage.connect() as c:
            c.row_factory = sqlite3.Row
            rows = [dict(r) for r in c.execute("select * from player_turn where campaign=? order by id desc limit ?",
                                               (self.name, limit))]
        return rows[::-1]

    # -- media bytes (DB = store, media dir = cache)
    def _media_store(self, rel: str, data: bytes) -> tuple[str, bool]:
        """-> (sha, changed): the blob (deduplicated) and the path -> sha row."""
        import mimetypes

        sha = hashlib.sha256(data).hexdigest()
        with self.storage.connect(write=True) as c:
            self._camp(c)
            old = c.execute("select sha from media_file where campaign=? and path=?", (self.name, rel)).fetchone()
            if old and old[0] == sha:
                return sha, False
            c.execute("insert or ignore into blob(sha, mime, size, data, created) values(?,?,?,?,?)",
                      (sha, mimetypes.guess_type(rel)[0] or "application/octet-stream", len(data), data, time.time()))
            c.execute("insert into media_file(campaign, path, sha, size, mtime) values(?,?,?,?,?) on conflict(campaign, "
                      "path) do update set sha=excluded.sha, size=excluded.size, mtime=excluded.mtime",
                      (self.name, rel, sha, len(data), time.time()))
        return sha, True

    def _media_blob(self, rel: str) -> bytes | None:
        if not self.storage.db.exists():
            return None
        with self.storage.connect() as c:
            r = c.execute("select b.data from media_file m join blob b on b.sha=m.sha where m.campaign=? and m.path=?",
                          (self.name, rel)).fetchone()
        return bytes(r[0]) if r else None

    def media_put(self, rel, data):
        p = self.media_abs(rel)
        sha, _ = self._media_store(_rel(rel), data)
        _write_bytes(p, data)
        return sha

    def media_ingest(self, rel):
        try:
            p = self.media_abs(rel)
            data = p.read_bytes()
        except (OSError, ValueError):
            return None
        return self._media_store(_rel(rel), data)[0]

    def media_file(self, rel):
        try:
            p = self.media_abs(rel)
        except ValueError:
            return None
        if p.is_file():
            return p
        data = self._media_blob(_rel(rel))
        if data is None:
            return None
        _write_bytes(p, data)
        return p

    def media_bytes(self, rel):
        try:
            return self._media_blob(_rel(rel))
        except ValueError:
            return None

    def media_list(self):
        if not self.storage.db.exists():
            return []
        with self.storage.connect() as c:
            return [{"path": r[0], "sha256": r[1], "size": r[2]} for r in c.execute(
                "select path, sha, size from media_file where campaign=? order by path", (self.name,))]

    def media_materialize(self):
        n = 0
        for m in self.media_list():
            p = self.media_abs(m["path"])
            if not p.is_file():
                self.media_file(m["path"])
                n += 1
        return n

    def media_import(self, verify=True):
        files = DirSpace(self.dir).media_list()
        out: dict[str, Any] = {"files": len(files), "stored": 0, "unchanged": 0, "bytes": 0, "bad": []}
        for m in files:
            data = self.media_abs(m["path"]).read_bytes()
            sha, changed = self._media_store(m["path"], data)
            out["stored" if changed else "unchanged"] += 1
            out["bytes"] += len(data) if changed else 0
            if verify:
                back = self._media_blob(m["path"])
                if back is None or hashlib.sha256(back).hexdigest() != sha:
                    out["bad"].append(m["path"])
        return out


def _now_iso() -> str:
    import datetime as _dt

    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


# ====================================================================== FTS indexes
class Fts:
    """A derived full-text index (narration paragraphs, lore chunks). File backend: a .sqlite file next to the data;
    SQLite backend: an fts5 table in gamestry.db with a campaign column."""

    name: str

    def cols(self) -> list[str]:
        return [c.strip().split()[0] for c in FTS_SPECS[self.name][2].split("|")[0].split(",")]

    def reset(self) -> None: ...
    def meta_get(self, k: str) -> str | None: ...
    def meta_set(self, items: dict) -> None: ...
    def insert(self, rows: list[tuple]) -> None: ...
    def delete_where(self, col: str, value: Any) -> None: ...
    def query(self, select: str, match: str, order: str, limit: int) -> list[tuple]:
        """select uses {t} for the table name, e.g. "eid, text, bm25({t})"."""
        ...


class FileFts(Fts):
    def __init__(self, path: Path, name: str):
        self.path = Path(path)
        self.name = name
        _, self.table, cols, self.has_meta = FTS_SPECS[name]
        body, tok = cols.split("|")
        self.ddl = f"create virtual table if not exists {self.table} using fts5({body}, tokenize='{tok}')"

    @contextlib.contextmanager
    def db(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        c = sqlite3.connect(self.path)
        try:
            c.execute(self.ddl)
            if self.has_meta:
                c.execute("create table if not exists meta(k text primary key, v text)")
            yield c
            c.commit()
        finally:
            c.close()

    def reset(self):
        if self.path.exists():
            self.path.unlink()

    def meta_get(self, k):
        with self.db() as c:
            r = c.execute("select v from meta where k=?", (k,)).fetchone()
        return r[0] if r else None

    def meta_set(self, items):
        with self.db() as c:
            for k, v in items.items():
                c.execute("insert or replace into meta values (?, ?)", (k, v))

    def insert(self, rows):
        if not rows:
            with self.db():
                return
        with self.db() as c:
            c.executemany(f"insert into {self.table} values ({','.join('?' * len(rows[0]))})", rows)

    def delete_where(self, col, value):
        with self.db() as c:
            c.execute(f"delete from {self.table} where {col} = ?", (value,))

    def query(self, select, match, order, limit):
        t = self.table
        with self.db() as c:
            return c.execute(f"select {select.format(t=t)} from {t} where {t} match ? order by {order.format(t=t)} "
                             "limit ?", (match, limit)).fetchall()

    def rows(self) -> list[tuple]:
        if not self.path.exists():
            return []
        with self.db() as c:
            return c.execute(f"select * from {self.table}").fetchall()


class DbFts(Fts):
    def __init__(self, space: SqliteSpace, name: str):
        self.space = space
        self.name = name
        self.table = FTS_DB_TABLE[name]

    def reset(self):
        with self.space.storage.connect(write=True) as c:
            c.execute(f"delete from {self.table} where campaign=?", (self.space.name,))
            c.execute("delete from fts_meta where campaign=? and name=?", (self.space.name, self.name))

    def meta_get(self, k):
        with self.space.storage.connect() as c:
            r = c.execute("select v from fts_meta where campaign=? and name=? and k=?",
                          (self.space.name, self.name, k)).fetchone()
        return r[0] if r else None

    def meta_set(self, items):
        with self.space.storage.connect(write=True) as c:
            self.space._camp(c)
            for k, v in items.items():
                c.execute("insert or replace into fts_meta values (?,?,?,?)", (self.space.name, self.name, k, v))

    def insert(self, rows):
        if not rows:
            return
        with self.space.storage.connect(write=True) as c:
            self.space._camp(c)
            c.executemany(f"insert into {self.table} values ({','.join('?' * (len(rows[0]) + 1))})",
                          [tuple(r) + (self.space.name,) for r in rows])

    def delete_where(self, col, value):
        with self.space.storage.connect(write=True) as c:
            c.execute(f"delete from {self.table} where {col} = ? and campaign = ?", (value, self.space.name))

    def query(self, select, match, order, limit):
        t = self.table
        with self.space.storage.connect() as c:
            return c.execute(f"select {select.format(t=t)} from {t} where {t} match ? and campaign = ? "
                             f"order by {order.format(t=t)} limit ?", (match, self.space.name, limit)).fetchall()

    def rows(self) -> list[tuple]:
        with self.space.storage.connect() as c:
            n = len(self.cols())
            return [r[:n] for r in c.execute(f"select * from {self.table} where campaign=?", (self.space.name,))]


# ====================================================================== resolution
_CACHE: dict[tuple, Any] = {}


def get_storage(root: str | os.PathLike, kind: str | None = None, db: str | os.PathLike | None = None):
    root = Path(root)
    k = storage_kind(kind, root)
    if k == "files":
        key = (k, str(root))
        if key not in _CACHE:
            _CACHE[key] = FileStorage(root)
        return _CACHE[key]
    dbp = Path(db) if db else db_path(root)
    key = (k, str(root), str(dbp))
    if key not in _CACHE:
        _CACHE[key] = SqliteStorage(root, dbp)
    return _CACHE[key]


def space_for_dir(cdir: str | os.PathLike, kind: str | None = None) -> Space:
    """The Space of a campaign directory (<campaigns root>/<name>) in the configured backend."""
    cdir = Path(cdir)
    return get_storage(cdir.parent, kind).campaign(cdir.name)


def lore_space(root: str | os.PathLike) -> tuple[Space, str]:
    """(space, path prefix) of a lore dir: a campaign's lore/ (stored with the campaign), else a plain directory."""
    root = Path(root)
    if root.name == "lore" and storage_kind(None, root.parent.parent) == "sqlite":
        sp = space_for_dir(root.parent)
        if sp.exists("state.json"):
            return sp, "lore/"
    return DirSpace(root), ""


KNOWN_TOP = {"state.json", "log.jsonl", "transcript.md", "recent.json", "hook_state.json", "handoff.md", "status.md",
             "snapshots", "narration", "canon", "lore", "media"}


def locate(path: str | os.PathLike) -> tuple[Space, str]:
    """(space, rel) for a path inside a campaign dir (the nearest ancestor whose child is a known campaign entry)."""
    path = Path(path)
    parts = path.parts
    for i in range(len(parts) - 1, 0, -1):
        if parts[i] in KNOWN_TOP:
            cdir = Path(*parts[:i])
            return space_for_dir(cdir), Path(*parts[i:]).as_posix()
    raise ValueError(f"{path} is not inside a campaign dir")


def read_path(path: str | os.PathLike) -> str | None:
    """Text of a campaign file named by its path: from the configured backend, else from the plain file (a state.json
    outside any campaign, e.g. a test fixture or an export)."""
    try:
        sp, rel = locate(path)
        t = sp.read_text(rel)
        if t is not None:
            return t
    except ValueError:
        pass
    try:
        return Path(path).read_text(encoding="utf-8")  # raw-io: a plain file outside the campaign store
    except OSError:
        return None


class CPath:
    """A campaign file addressed like a Path, stored in the configured backend (for code and tests that hold paths)."""

    def __init__(self, path: str | os.PathLike):
        self.path = Path(path)
        self.space, self.rel = locate(self.path)

    def __fspath__(self) -> str:
        return str(self.path)

    def __str__(self) -> str:
        return str(self.path)

    @property
    def name(self) -> str:
        return self.path.name

    def read_text(self, encoding: str = "utf-8", errors: str = "strict") -> str:
        t = self.space.read_text(self.rel, errors=errors)
        if t is None:
            raise FileNotFoundError(str(self.path))
        return t

    def write_text(self, text: str, encoding: str = "utf-8") -> int:
        self.space.write_text(self.rel, text)
        return len(text)

    def exists(self) -> bool:
        return self.space.exists(self.rel) or self.space.is_dir(self.rel)

    def unlink(self, missing_ok: bool = False) -> None:
        if not self.space.delete(self.rel) and not missing_ok:
            raise FileNotFoundError(str(self.path))


# ====================================================================== export / import (files <-> sqlite)
def _is_data(rel: str) -> bool:
    return not (SCRATCH_RE.search(rel) or MEDIA_BYTES_RE.match(rel) or FTS_FILE_RE.search(rel))


def copy_campaign(src: Space, dst: Space, skip: tuple[str, ...] = ()) -> dict:
    """Copy every campaign file (exact text), the empty dirs and the FTS rows of one campaign between backends.
    Scratch files are not copied; media bytes go separately (copy_media). skip: path prefixes to leave."""
    n = 0
    for d in src.dirs():
        if _is_data(d + "/x") and not d.startswith(("media/", "llm_cache")) and "/llm_cache" not in d \
                and not (d + "/").startswith(skip):
            dst.mkdir(d)
    keep = set()
    for rel in src.files():
        if not _is_data(rel) or rel.startswith(skip):
            continue
        text = src.read_text(rel)
        if text is None:
            continue
        dst.write_text(rel, text)
        keep.add(rel)
        n += 1
    pruned = [rel for rel in dst.files() if _is_data(rel) and rel not in keep and not rel.startswith(skip)]
    for rel in pruned:  # the copy is exact: stale files of an earlier copy go
        dst.delete(rel)
    fts = {}
    for name, (frel, _, _, has_meta) in FTS_SPECS.items():
        prefixes = [""] if name == "narration" else ["lore/"]
        for pre in prefixes:
            if isinstance(src, DirSpace) and not (src.dir / (pre + frel)).exists():
                continue
            s, d = src.fts(name, pre), dst.fts(name, pre)
            rows = s.rows()
            if not rows and isinstance(src, SqliteSpace):
                continue
            d.reset()
            d.insert(rows)
            if has_meta:
                meta = {k: s.meta_get(k) for k in ("seq", "h")}
                if any(v is not None for v in meta.values()):
                    d.meta_set({k: v for k, v in meta.items() if v is not None})
            fts[name] = len(rows)
    return {"files": n, "fts_rows": fts, "pruned": pruned}


def copy_media(src: Space, dst: Space) -> dict:
    """Copy the media bytes of one campaign between backends: files -> DB ingests the media dir (verified), DB -> files
    writes every stored file that is missing or differs."""
    if isinstance(dst, SqliteSpace) and dst.dir.resolve() == src.dir.resolve():
        r = dst.media_import()
        return {"files": r["files"], "written": r["stored"], "bad": r["bad"]}
    out: dict[str, Any] = {"files": 0, "written": 0, "bad": []}
    items = {m["path"]: m for m in src.media_list()}
    cache = DirSpace(src.dir) if isinstance(src, SqliteSpace) else None
    if cache:  # cache files not ingested yet (an older table) travel too
        for m in cache.media_list():
            items.setdefault(m["path"], m)
    for m in items.values():
        data = src.media_bytes(m["path"])
        if data is None and cache:
            data = cache.media_bytes(m["path"])
        out["files"] += 1
        if data is None or (m.get("sha256") and hashlib.sha256(data).hexdigest() != m["sha256"]):
            out["bad"].append(m["path"])
            continue
        if dst.media_bytes(m["path"]) != data:
            dst.media_put(m["path"], data)
            out["written"] += 1
    return out


def compare(a: Space, b: Space) -> list[str]:
    """Differences between two spaces (file set + exact text); [] = identical."""
    out = []
    fa = {r for r in a.files() if _is_data(r)}
    fb = {r for r in b.files() if _is_data(r)}
    for r in sorted(fa ^ fb):
        out.append(f"only in {'first' if r in fa else 'second'}: {r}")
    for r in sorted(fa & fb):
        if a.read_text(r) != b.read_text(r):
            out.append(f"differs: {r}")
    return out


def export_campaigns(root: str | os.PathLike, to: str, names: list[str] | None = None, out: str | None = None,
                     db: str | None = None) -> list[dict]:
    """Copy campaigns between backends. to='sqlite': files under root -> DB; to='files': DB -> files under out (or
    root). Every copied narration chain is verified after the copy."""
    from .canon.log import NarrationLog

    root = Path(root)
    files_root = Path(out) if out else root
    fs = FileStorage(root if to == "sqlite" else files_root)
    sq = SqliteStorage(root, db or db_path(root))
    src, dst = (fs, sq) if to == "sqlite" else (sq, fs)
    if to not in KINDS:
        raise ValueError(f"--to must be one of {KINDS}")
    names = names or src.campaigns()
    res = []
    for n in names:
        s, d = src.campaign(n), dst.campaign(n)
        if not s.exists("state.json"):
            raise ValueError(f"no campaign {n!r} in {src.describe()}")
        r = copy_campaign(s, d)
        r.update(campaign=n, to=to, target=dst.describe(), diff=compare(s, d), media=copy_media(s, d))
        if s.exists("narration/narration.jsonl"):
            r["chain"] = NarrationLog(d.dir, space=d).verify() or "ok"
        res.append(r)
    return res


# ====================================================================== git snapshot (DB -> tracked text files)
# The story as text files that git tracks, so `git diff` shows campaign progress. Runtime state (hook_state.json,
# recent.json, undo snapshots/), media bytes and derived FTS files are left out (they are gitignored).
SNAPSHOT_RE = re.compile(r"(state\.json|log\.jsonl|transcript\.md|handoff\.md|narration/.+|lore/.+|canon/.+)\Z")


def _in_snapshot(rel: str) -> bool:
    return bool(SNAPSHOT_RE.match(rel)) and _is_data(rel)


def snapshot_campaign(src: Space, out_dir: str | os.PathLike | None = None) -> dict:
    """Write the story files of a campaign (state, log, narration, lore, canon, transcript) as plain files into
    out_dir (default: the campaign dir). Files are rewritten only when their text changed; stale story files go; the
    narration chain of the copy is verified. Never commits. Files backend in place: nothing to do (the files are the
    store)."""
    from .canon.log import NarrationLog

    out = Path(out_dir) if out_dir else src.dir
    if isinstance(src, DirSpace) and src.dir.resolve() == out.resolve():
        return {"campaign": src.name, "skipped": "files backend: the campaign files are the store", "written": [],
                "removed": [], "chain": "n/a"}
    dst = DirSpace(out)
    keep, written = set(), []
    for rel in src.files():
        if not _in_snapshot(rel):
            continue
        text = src.read_text(rel)
        if text is None:
            continue
        keep.add(rel)
        if dst.read_text(rel) != text:
            dst.write_text(rel, text)
            written.append(rel)
    removed = [rel for rel in dst.files() if _in_snapshot(rel) and rel not in keep]
    for rel in removed:
        dst.delete(rel)
    chain = "n/a"
    if dst.exists("narration/narration.jsonl"):
        chain = NarrationLog(dst.dir, space=dst).verify() or "ok"
    return {"campaign": src.name, "out": str(out), "files": len(keep), "written": written, "removed": removed,
            "chain": chain}


def auto_snapshot(store: Any, name: str) -> dict | None:
    """The optional snapshot after session_end / deploy-stop: BLADES_AUTO_SNAPSHOT (default 1) and a SQLite campaign.
    Never raises (a failed snapshot must not break the table)."""
    if os.environ.get("BLADES_AUTO_SNAPSHOT", "1").strip().lower() in ("0", "", "false", "no", "off"):
        return None
    try:
        sp = store.space(name)
        if sp.kind != "sqlite":
            return None
        return snapshot_campaign(sp)
    except Exception as e:  # noqa: BLE001
        return {"campaign": name, "error": str(e)}
