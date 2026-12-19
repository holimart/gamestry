"""The source narration log: one append-only, hash-chained JSONL per campaign.

    campaigns/<c>/narration/narration.jsonl   the SOURCE (never rewritten; corrections are new entries)
    campaigns/<c>/narration/HEAD              last seq + hash (detects a truncated tail)
    campaigns/<c>/narration/sessions/sN.md    rendered per-session markdown (derived, `narr render`)
    campaigns/<c>/narration/index.sqlite      FTS5 paragraph index (derived, `narr reindex`)

Entry fields:
    seq      global, monotonically increasing (1, 2, ...)
    id       "s<session>.t<turn>" (turn counts every entry of that session)
    session  int; turn int
    speaker  player | gm | dice | system
    kind     say (an utterance) | retcon | errata | note
    text     verbatim
    ts       ISO timestamp of the utterance (original time for imports)
    src      {type: claude-code|chat-md|text|manual|hook|auditor|llm, via: import|hook|sweep|cli, file?, session_id?,
              uuid?, prompt_id?, tool_use_id?, part?}
    key      dedupe key (re-import / re-capture of the same utterance is a no-op)
    ch       sha256(text)[:16]
    refs     ids this entry points at (retcon/errata: the wrong turns)
    extra    kind-specific fields (retcon: wrong/right; errata: claim/canon/by; dice: log_ref)
    prev, h  hash chain: h = sha256(prev + canonical json of the entry without h)
"""
from __future__ import annotations

import contextlib
import datetime as _dt
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any, Iterable, Iterator

GENESIS = "0" * 16
SPEAKERS = ("player", "gm", "dice", "system")
KINDS = ("say", "retcon", "errata", "note")
ID_RE = re.compile(r"^s(\d+)\.t(\d+)$")


def now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def sha(text: str, n: int = 16) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:n]


def canonical(entry: dict) -> str:
    return json.dumps({k: v for k, v in entry.items() if k != "h"}, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))


def chain_hash(prev: str, entry: dict) -> str:
    return sha(prev + canonical(entry), 24)


def norm_text(t: str) -> str:
    return re.sub(r"\s+", " ", (t or "").strip())


class TamperError(Exception):
    pass


class NarrationLog:
    """Append-only narration log of one campaign directory."""

    def __init__(self, campaign_dir: str | os.PathLike):
        self.cdir = Path(campaign_dir)
        self.dir = self.cdir / "narration"
        self.path = self.dir / "narration.jsonl"
        self._entries: list[dict] | None = None
        self._keys: dict[str, dict] | None = None

    # ------------------------------------------------------------------ basics
    def exists(self) -> bool:
        return self.path.exists()

    def init(self) -> bool:
        """Create the narration dir (capture and the other canon features switch on when it exists)."""
        self.dir.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.touch()
            (self.dir / "HEAD").write_text(json.dumps({"seq": 0, "h": GENESIS}) + "\n", encoding="utf-8")
            return True
        return False

    @contextlib.contextmanager
    def lock(self) -> Iterator[None]:
        self.dir.mkdir(parents=True, exist_ok=True)
        lf = open(self.dir / ".lock", "a+")
        try:
            try:
                import fcntl

                fcntl.flock(lf, fcntl.LOCK_EX)
            except ImportError:  # pragma: no cover - non-posix
                pass
            yield
        finally:
            lf.close()

    def reload(self) -> None:
        self._entries = None
        self._keys = None

    @property
    def entries(self) -> list[dict]:
        if self._entries is None:
            out = []
            if self.path.exists():
                for line in self.path.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        try:
                            out.append(json.loads(line))
                        except json.JSONDecodeError:
                            out.append({"_bad": line})
            self._entries = out
        return self._entries

    @property
    def keys(self) -> dict[str, dict]:
        if self._keys is None:
            self._keys = {e["key"]: e for e in self.entries if e.get("key")}
        return self._keys

    def get(self, eid: str) -> dict | None:
        for e in self.entries:
            if e.get("id") == eid or str(e.get("seq")) == str(eid).lstrip("#"):
                return e
        return None

    def index_of(self, eid: str) -> int | None:
        for i, e in enumerate(self.entries):
            if e.get("id") == eid or str(e.get("seq")) == str(eid).lstrip("#"):
                return i
        return None

    def sessions(self) -> dict[int, dict]:
        out: dict[int, dict] = {}
        for e in self.entries:
            s = e.get("session")
            if s is None:
                continue
            d = out.setdefault(s, {"session": s, "entries": 0, "first": e.get("ts"), "last": e.get("ts"),
                                   "sources": set(), "first_id": e.get("id")})
            d["entries"] += 1
            d["last"] = e.get("ts")
            d["last_id"] = e.get("id")
            src = e.get("src") or {}
            d["sources"].add(src.get("session_id") or src.get("file") or src.get("type") or "")
        for d in out.values():
            d["sources"] = sorted(x for x in d["sources"] if x)
        return out

    def session_for(self, session_id: str | None) -> int | None:
        """The narration session that already holds entries of this Claude Code session id."""
        if not session_id:
            return None
        for e in reversed(self.entries):
            if (e.get("src") or {}).get("session_id") == session_id:
                return e.get("session")
        return None

    def next_session(self) -> int:
        return max([e.get("session") or 0 for e in self.entries] or [0]) + 1

    # ------------------------------------------------------------------ append
    def append(self, speaker: str, text: str, *, session: int | None = None, kind: str = "say", ts: str | None = None,
               src: dict | None = None, key: str | None = None, refs: Iterable[str] | None = None,
               extra: dict | None = None) -> dict | None:
        """Append one entry; returns it, or None when its key is already in the log (idempotent)."""
        if speaker not in SPEAKERS:
            raise ValueError(f"speaker must be one of {SPEAKERS}")
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {KINDS}")
        text = (text or "").rstrip()
        if not text.strip():
            return None
        with self.lock():
            self.reload()
            self.verify_tail()
            key = key or f"c:{sha(speaker + chr(0) + (ts or '') + chr(0) + text, 20)}"
            if key in self.keys:
                return None
            ents = self.entries
            last = ents[-1] if ents else None
            if session is None:
                sid = (src or {}).get("session_id")
                session = self.session_for(sid) if sid else None
                if session is None:  # a new Claude Code session = a new narration session; manual entries join the last
                    session = self.next_session() if sid else ((last.get("session") if last else None) or 1)
            turn = 1 + max([e.get("turn", 0) for e in ents if e.get("session") == session] or [0])
            e: dict[str, Any] = {
                "seq": (last.get("seq", 0) if last else 0) + 1,
                "id": f"s{session}.t{turn}", "session": session, "turn": turn,
                "speaker": speaker, "kind": kind, "text": text, "ts": ts or now(),
                "src": {k: v for k, v in (src or {}).items() if v not in (None, "")},
                "key": key, "ch": sha(text),
            }
            if refs:
                e["refs"] = list(dict.fromkeys(refs))
            if extra:
                e["extra"] = extra
            e["prev"] = last.get("h", GENESIS) if last else GENESIS
            e["h"] = chain_hash(e["prev"], e)
            self.dir.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
            (self.dir / "HEAD").write_text(json.dumps({"seq": e["seq"], "h": e["h"]}) + "\n", encoding="utf-8")
            ents.append(e)
            self.keys[key] = e
            return e

    # ------------------------------------------------------------------ integrity
    def verify(self) -> list[str]:
        """Problems with the chain: edited, deleted, reordered or truncated entries. [] = intact."""
        problems: list[str] = []
        prev = GENESIS
        seq = 0
        ids: set[str] = set()
        for i, e in enumerate(self.entries, 1):
            if "_bad" in e:
                problems.append(f"line {i}: does not parse")
                continue
            if e.get("prev") != prev:
                problems.append(f"line {i} ({e.get('id')}): prev hash does not match line {i - 1} "
                                f"(an entry was deleted, reordered or edited)")
            if chain_hash(e.get("prev", ""), e) != e.get("h"):
                problems.append(f"line {i} ({e.get('id')}): content hash mismatch (entry was edited)")
            if e.get("ch") != sha(e.get("text", "")):
                problems.append(f"line {i} ({e.get('id')}): text hash mismatch (text was edited)")
            if e.get("seq") != seq + 1:
                problems.append(f"line {i} ({e.get('id')}): seq {e.get('seq')} after {seq}")
            if e.get("id") in ids:
                problems.append(f"line {i}: duplicate id {e.get('id')}")
            ids.add(e.get("id"))
            seq = e.get("seq", seq)
            prev = e.get("h", prev)
        head = self.dir / "HEAD"
        if head.exists():
            try:
                hd = json.loads(head.read_text(encoding="utf-8"))
                if hd.get("seq") != seq or hd.get("h", GENESIS) != prev:
                    problems.append(f"HEAD says seq {hd.get('seq')} but the log ends at {seq} "
                                    "(entries were removed from the end, or HEAD was edited)")
            except (OSError, json.JSONDecodeError):
                problems.append("HEAD does not parse")
        return problems

    def verify_tail(self) -> None:
        """Cheap check before an append: the last entry matches HEAD."""
        head = self.dir / "HEAD"
        if not head.exists():
            return
        try:
            hd = json.loads(head.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        last = self.entries[-1] if self.entries else None
        seq, h = (last.get("seq", 0), last.get("h", GENESIS)) if last else (0, GENESIS)
        if hd.get("seq") != seq or hd.get("h") != h:
            raise TamperError(f"narration log does not match HEAD (seq {seq} vs {hd.get('seq')}): run `narr verify`; "
                              "the log is append-only, restore it from backup")

    # ------------------------------------------------------------------ reading
    def window(self, eid: str, before: int = 0, after: int = 0, same_session: bool = True) -> list[dict]:
        i = self.index_of(eid)
        if i is None:
            return []
        ents = self.entries
        lo, hi = max(0, i - before), min(len(ents), i + after + 1)
        out = ents[lo:hi]
        if same_session:
            s = ents[i].get("session")
            out = [e for e in out if e.get("session") == s]
        return out

    def excluded(self) -> set[str]:
        """round 15: ids marked out of character (`narr ooc <ids>`: a note entry with extra.ooc and refs) - kept in
        the source log (append-only) but left out of recall, dossiers, checks and the index."""
        out: set[str] = set()
        for e in self.entries:
            if e.get("kind") == "note" and (e.get("extra") or {}).get("ooc"):
                out |= set(e.get("refs") or [])
                out.add(e.get("id", ""))
        return out

    @property
    def canon_entries(self) -> list[dict]:
        ex = self.excluded()
        return [e for e in self.entries if e.get("id") not in ex] if ex else self.entries

    def retcons(self) -> list[dict]:
        return [e for e in self.entries if e.get("kind") == "retcon"]

    def errata(self) -> list[dict]:
        return [e for e in self.entries if e.get("kind") == "errata"]

    def corrections_for(self, eid: str) -> list[dict]:
        return [e for e in self.entries if e.get("kind") in ("retcon", "errata") and eid in (e.get("refs") or [])]

    def tail(self, n: int = 10, speakers: tuple = ("player", "gm")) -> list[dict]:
        return [e for e in self.canon_entries if e.get("speaker") in speakers][-n:]


def label(e: dict) -> str:
    sp = e.get("speaker", "?")
    if e.get("kind") == "retcon":
        return "RETCON"
    if e.get("kind") == "errata":
        return "ERRATA"
    return {"player": "PLAYER", "gm": "GM", "dice": "DICE", "system": "SYSTEM"}.get(sp, sp.upper())


def fmt_entry(e: dict, limit: int | None = None, corrections: list[dict] | None = None) -> str:
    text = e.get("text", "")
    if limit and len(text) > limit:
        text = text[:limit].rstrip() + " …"
    head = f"[{e.get('id')}] {label(e)} ({(e.get('ts') or '')[:16].replace('T', ' ')})"
    if e.get("refs"):
        head += " refs " + ", ".join(e["refs"])
    out = head + "\n" + text
    for c in corrections or []:
        out += f"\n  ⚠ corrected by [{c['id']}]: {c.get('text', '')[:300]}"
    return out


def render_session(log: NarrationLog, session: int) -> str:
    ents = [e for e in log.entries if e.get("session") == session]
    if not ents:
        return ""
    src = sorted({(e.get("src") or {}).get("session_id") or (e.get("src") or {}).get("file") or "" for e in ents} - {""})
    lines = [f"# Narration, session {session}", "",
             f"_{len(ents)} entries, {ents[0].get('ts', '')[:16]} → {ents[-1].get('ts', '')[:16]}; "
             f"source: {', '.join(src) or 'manual'}. Rendered from narration.jsonl (do not edit; corrections are "
             "new entries)._", ""]
    for e in ents:
        lines.append(f"## [{e['id']}] {label(e)}")
        lines.append("")
        corr = log.corrections_for(e["id"])
        for c in corr:
            lines.append(f"> ⚠ corrected by [{c['id']}]: {c.get('text', '')[:400]}")
            lines.append("")
        lines.append(e.get("text", ""))
        lines.append("")
    return "\n".join(lines)


def render_all(log: NarrationLog) -> list[Path]:
    out = []
    d = log.dir / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    for s in sorted(log.sessions()):
        p = d / f"s{s}.md"
        p.write_text(render_session(log, s), encoding="utf-8")
        out.append(p)
    return out
