"""Campaign storage: state.json (atomic), log.jsonl (append-only), snapshots for undo."""
from __future__ import annotations

import copy
import datetime as _dt
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Callable

from .dice import Dice
from .engine import Engine, normalize
from .errors import RuleError

SNAPSHOT_KEEP = 200
NAME_RE = re.compile(r"^[a-z0-9_\-]+$")
DEFAULT_ROOT = Path(__file__).resolve().parents[2] / "campaigns"


def campaigns_root(explicit: str | os.PathLike | None = None) -> Path:
    if explicit:
        return Path(explicit)
    env = os.environ.get("BLADES_CAMPAIGNS_DIR")
    return Path(env) if env else DEFAULT_ROOT


def now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def atomic_write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2, ensure_ascii=False)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def diff(old: Any, new: Any, path: str = "", out: dict | None = None, limit: int = 60) -> dict:
    """Flat {path: [old, new]} diff of two JSON-like values."""
    if out is None:
        out = {}
    if len(out) >= limit:
        return out
    if isinstance(old, dict) and isinstance(new, dict):
        for k in list(old.keys()) + [k for k in new.keys() if k not in old]:
            p = f"{path}.{k}" if path else str(k)
            if k not in new:
                out[p] = [old[k], None]
            elif k not in old:
                out[p] = [None, new[k]]
            elif old[k] != new[k]:
                diff(old[k], new[k], p, out, limit)
    elif isinstance(old, list) and isinstance(new, list) and old != new:
        _diff_list(old, new, path, out, limit)
    elif old != new:
        out[path] = [old, new]
    return out


def _elem_path(path: str, lst: list, i: int) -> str:
    e = lst[i]
    tag = e.get("id") if isinstance(e, dict) and isinstance(e.get("id"), (str, int)) else i
    return f"{path}[{tag}]"


def _diff_list(old: list, new: list, path: str, out: dict, limit: int) -> None:
    """Report only the elements that changed (append, removal, or in-place edit), not the whole list."""
    n, m = len(old), len(new)
    if n == m:
        for i in range(n):
            if old[i] != new[i]:
                if isinstance(old[i], (dict, list)) and isinstance(new[i], type(old[i])):
                    diff(old[i], new[i], _elem_path(path, new, i), out, limit)
                else:
                    out[_elem_path(path, new, i)] = [old[i], new[i]]
        return
    if m > n and new[:n] == old:
        for i in range(n, m):
            out[_elem_path(path, new, i)] = [None, new[i]]
        return
    if m < n:
        # one or more removals: keep the elements that remain in order
        j = 0
        removed = []
        for i in range(n):
            if j < m and old[i] == new[j]:
                j += 1
            else:
                removed.append(i)
        if j == m:
            for i in removed:
                out[_elem_path(path, old, i)] = [old[i], None]
            return
    out[path] = [old, new]


PLACEHOLDER_PREFIX = "_(narration pending"
FILLER = re.compile(r"\b(see|cf\.?)\s+(the\s+)?(summary|above|below|previous|next|chat)\b|\bsummary (above|below)\b|"
                    r"^\W*(tbd|todo|n/?a|same as above|as above|ditto|\.\.\.|-+)\W*$", re.I)
FILL_MIN_CHARS = 40


def filler_problem(text: str) -> str | None:
    """Why a journal fill looks like filler instead of narration (None if it reads like prose)."""
    t = (text or "").strip()
    if FILLER.search(t):
        return "it points elsewhere ('see summary' / 'as above') instead of narrating this beat"
    if len(t) < FILL_MIN_CHARS:
        return f"it is {len(t)} chars (< {FILL_MIN_CHARS}); write what happened on this roll"
    return None
NARRATION_PLACEHOLDER = "_(narration pending: fill it with mcp__blades__journal(op='fill', log_ref=N, text=...))_"


class CampaignStore:
    def __init__(self, root: str | os.PathLike | None = None, dice: Dice | None = None):
        self.root = campaigns_root(root)
        self.dice = dice or Dice()

    # paths
    def dir(self, name: str) -> Path:
        if not NAME_RE.match(name or ""):
            raise RuleError("Campaign names use lowercase letters, digits, '_' or '-'.", rule="campaign")
        return self.root / name

    def state_path(self, name: str) -> Path:
        return self.dir(name) / "state.json"

    def log_path(self, name: str) -> Path:
        return self.dir(name) / "log.jsonl"

    def snap_dir(self, name: str) -> Path:
        return self.dir(name) / "snapshots"

    def list(self) -> list[str]:
        if not self.root.exists():
            return []
        return sorted(p.name for p in self.root.iterdir() if (p / "state.json").exists())

    def exists(self, name: str) -> bool:
        return self.state_path(name).exists()

    def load(self, name: str) -> dict:
        p = self.state_path(name)
        if not p.exists():
            raise RuleError(f"No campaign '{name}' under {self.root}. Known: {self.list()}.", rule="campaign")
        with open(p, encoding="utf-8") as f:
            return normalize(json.load(f))

    def save(self, name: str, state: dict) -> None:
        atomic_write_json(self.state_path(name), state)

    def append_log(self, name: str, entries: list[dict]) -> None:
        p = self.log_path(name)
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            for e in entries:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())

    def read_log(self, name: str, last: int | None = None) -> list[dict]:
        p = self.log_path(name)
        if not p.exists():
            return []
        lines = p.read_text(encoding="utf-8").splitlines()
        if last:
            lines = lines[-last:]
        return [json.loads(x) for x in lines if x.strip()]

    # snapshots / undo
    def _snapshot(self, name: str, seq: int) -> None:
        src = self.state_path(name)
        if not src.exists():
            return
        d = self.snap_dir(name)
        d.mkdir(parents=True, exist_ok=True)
        atomic_write_text(d / f"{seq:06d}.json", src.read_text(encoding="utf-8"))
        snaps = sorted(d.glob("*.json"))
        for old in snaps[:-SNAPSHOT_KEEP]:
            old.unlink()

    def undo(self, name: str) -> dict:
        d = self.snap_dir(name)
        snaps = sorted(d.glob("*.json")) if d.exists() else []
        if not snaps:
            raise RuleError("Nothing to undo: no snapshots left.", rule="undo")
        latest = snaps[-1]
        before = self.load(name)
        restored = json.loads(latest.read_text(encoding="utf-8"))
        # keep the sequence counter monotonic so later snapshots never collide
        restored.setdefault("meta", {})["seq"] = before.get("meta", {}).get("seq", 0) + 1
        self.save(name, restored)
        latest.unlink()
        changes = diff(before, restored)
        changes.pop("meta.seq", None)
        undone = int(latest.stem) + 1  # the change made after this snapshot
        struck = self.strike_journal(name, undone)
        self.append_log(name, [{"ts": now(), "seq": restored["meta"]["seq"], "tool": "undo_last", "type": "undo",
                                "reason": f"restored snapshot {latest.stem}", "changes": changes,
                                "undone_seq": undone, "journal_struck": struck}])
        return {"restored_snapshot": latest.stem, "undone_log": undone, "journal_struck": struck, "changes": changes,
                "state": restored}

    def strike_journal(self, name: str, seq: int) -> int:
        """Mark transcript entries of an undone change as struck through: heading and dice line ~~struck~~,
        '(undone)' in the tag, pending placeholder dropped; prose is kept (it may be reused)."""
        p = self.transcript_path(name)
        if not p.exists():
            return 0
        lines = p.read_text(encoding="utf-8").split("\n")
        out, n, inside = [], 0, False
        tag = f"(log #{seq},"
        for line in lines:
            if line.startswith("###"):
                inside = (tag in line or f"(log #{seq}." in line) and "undone" not in line
                if inside:
                    n += 1
                    m = re.match(r"^###\s*(.*?)\s*<sub>\((log #[\d.]+), ([^)]*)\)</sub>\s*$", line)
                    line = (f"### ~~{m.group(1)}~~ <sub>({m.group(2)}, {m.group(3)}; undone)</sub>" if m
                            else f"### ~~{line.lstrip('# ').strip()}~~ (undone)")
            elif inside and line.startswith("> ") and not line.startswith("> ~~"):
                line = f"> ~~{line[2:]}~~"
            elif inside and line.startswith(PLACEHOLDER_PREFIX):
                continue
            out.append(line)
        if n:
            atomic_write_text(p, "\n".join(out))
        return n

    # the one write path
    def transact(self, name: str, tool: str, fn: Callable[[Engine], Any], dice: Dice | None = None,
                 override: bool = False, override_reason: str = "", features: Any = None) -> tuple[Any, dict, Engine]:
        """Load, run fn(engine), snapshot old state, save new state, log events.

        Returns (result, changes, engine). On RuleError nothing is written.
        """
        state = self.load(name)
        before = copy.deepcopy(state)
        eng = Engine(state, dice or self.dice, override=override, override_reason=override_reason, features=features)
        result = fn(eng)
        changes = diff(before, state)
        if not changes and not eng.events:
            return result, {}, eng
        seq = before.get("meta", {}).get("seq", 0)
        state.setdefault("meta", {})["seq"] = seq + 1
        state["meta"]["updated"] = now()
        self._snapshot(name, seq)
        self.save(name, state)
        ts = now()
        entries = [{"ts": ts, "seq": seq + 1, "tool": tool, **ev} for ev in eng.events] or [
            {"ts": ts, "seq": seq + 1, "tool": tool, "type": "change", "reason": ""}]
        entries[-1]["changes"] = changes
        for key, val in (("warnings", eng.warnings), ("overrides", eng.overrides), ("auto_applied", eng.auto)):
            if val:
                entries[-1][key] = val
        self.append_log(name, entries)
        return result, changes, eng

    # recently shown hooks/reminders (for dedupe + rotation); presentation memory, not game state
    def recent_path(self, name: str) -> Path:
        return self.dir(name) / "recent.json"

    def load_recent(self, name: str) -> dict:
        p = self.recent_path(name)
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                return {}
        return {}

    def save_recent(self, name: str, recent: dict) -> None:
        atomic_write_json(self.recent_path(name), recent)

    # journal (rich narrative transcript; never undone, never changes state)
    def transcript_path(self, name: str) -> Path:
        return self.dir(name) / "transcript.md"

    def append_journal(self, name: str, text: str, title: str | None = None, dice_line: str | None = None,
                       sub: int | None = None) -> dict:
        """sub: item number within one change (batched downtime) -> its own id 'log #N.sub'."""
        state = self.load(name)
        seq = state.get("meta", {}).get("seq", 0)
        ref: int | str = f"{seq}.{sub}" if sub else seq
        p = self.transcript_path(name)
        new_file = not p.exists()
        parts = []
        if new_file:
            parts.append(f"# {(state.get('crew') or {}).get('name') or name} — Transcript\n")
        head = f"### {title}" if title else "###"
        parts.append(f"{head} <sub>(log #{ref}, {state['phase']})</sub>\n")
        if dice_line:
            parts.append(f"> {dice_line}\n")
        if text:
            parts.append(text.rstrip() + "\n")
        with open(p, "a", encoding="utf-8") as f:
            f.write(("" if new_file else "\n") + "\n".join(parts))
        self.append_log(name, [{"ts": now(), "seq": seq, "tool": "journal", "type": "journal", "reason": title or "",
                                "chars": len(text or ""), "dice_line": dice_line, "ref": str(ref)}])
        return {"path": str(p), "log_ref": ref}

    def fill_narration(self, name: str, log_ref: int | str | None, text: str, title: str | None = None,
                       check_quality: bool = False, override: bool = False) -> dict:
        """Backfill prose for an auto-journaled roll: replaces the 'narration pending' placeholder of the entry
        tagged log #<log_ref> (the latest pending entry when log_ref is None; title narrows the match).
        log_ref 'N.k' addresses item k of a batch; a bare N that has several pending items is rejected (ambiguous).
        check_quality: filler ('see summary', < 40 chars) is rejected unless override."""
        p = self.transcript_path(name)
        if not p.exists():
            raise RuleError("No transcript yet.", rule="input")
        if check_quality and not override:
            why = filler_problem(text)
            if why:
                raise RuleError(f"Journal fill rejected: {why}. Narrate the beat (a full paragraph), or pass "
                                "override=true (CLI --override) to keep it.", rule="journal")
        lines = p.read_text(encoding="utf-8").split("\n")
        heads = [i for i, l in enumerate(lines) if l.startswith("###")]
        if isinstance(log_ref, str):
            log_ref = log_ref.strip().lstrip("#")
            if log_ref.isdigit():
                log_ref = int(log_ref)
        if isinstance(log_ref, int):
            exact = any(f"(log #{log_ref}," in lines[h] for h in heads)
            subs = [lines[h] for idx, h in enumerate(heads) if f"(log #{log_ref}." in lines[h] and "undone" not in lines[h]
                    and any(lines[i].startswith(PLACEHOLDER_PREFIX)
                            for i in range(h, heads[idx + 1] if idx + 1 < len(heads) else len(lines)))]
            if not exact and len(subs) == 1:
                log_ref = re.search(r"log #([\d.]+),", subs[0]).group(1)
            elif not exact and subs:
                ids = [re.search(r"log #([\d.]+),", h).group(1) + " (" + h.lstrip("# ").split(" <sub>")[0] + ")" for h in subs]
                raise RuleError(f"log #{log_ref} has {len(subs)} pending entries; fill each by its own id: "
                                + ", ".join(ids) + ".", rule="input")
        target = None
        for idx in reversed(range(len(heads))):
            h = heads[idx]
            end = heads[idx + 1] if idx + 1 < len(heads) else len(lines)
            head = lines[h]
            if log_ref is not None and f"(log #{log_ref}," not in head:
                continue
            if title and title.lower() not in head.lower():
                continue
            ph = next((i for i in range(h, end) if lines[i].startswith(PLACEHOLDER_PREFIX)), None)
            if ph is not None or (log_ref is not None and target is None):
                target = (h, end, ph)
                if ph is not None:
                    break
        if target is None:
            raise RuleError(f"No journal entry {'log #' + str(log_ref) if log_ref is not None else 'with a pending narration'}"
                            + (f" titled '{title}'" if title else "") + ".", rule="input")
        h, end, ph = target
        body = text.rstrip()
        if ph is not None:
            lines[ph] = body
        else:
            j = end
            while j > h + 1 and not lines[j - 1].strip():
                j -= 1
            lines.insert(j, body)
        atomic_write_text(p, "\n".join(lines))
        seq = self.load(name).get("meta", {}).get("seq", 0)
        self.append_log(name, [{"ts": now(), "seq": seq, "tool": "journal", "type": "journal_fill",
                                "reason": lines[h][:80], "chars": len(text)}])
        return {"filled": lines[h].lstrip("# ").split(" <sub>")[0], "replaced_placeholder": ph is not None}

    def skip_narration(self, name: str, refs: list) -> int:
        """Mark the placeholders of these log refs as deliberately skipped (they stop counting as pending)."""
        p = self.transcript_path(name)
        if not p.exists():
            return 0
        want = {str(r).strip().lstrip("#") for r in refs if str(r).strip()}
        lines = p.read_text(encoding="utf-8").split("\n")
        cur, n = None, 0
        for i, l in enumerate(lines):
            if l.startswith("###"):
                m = re.search(r"\(log #([\d.]+),", l)
                cur = m.group(1) if m else None
            elif cur in want and l.startswith(PLACEHOLDER_PREFIX):
                lines[i] = "_(no narration: skipped by the GM)_"
                n += 1
        if n:
            atomic_write_text(p, "\n".join(lines))
            self.append_log(name, [{"ts": now(), "seq": self.load(name).get("meta", {}).get("seq", 0), "tool": "journal",
                                    "type": "narration_skipped", "reason": ", ".join(sorted(want)), "count": n}])
        return n

    def journal_tail(self, name: str, lines: int = 12) -> list[str]:
        p = self.transcript_path(name)
        if not p.exists():
            return []
        rows = [r for r in p.read_text(encoding="utf-8").splitlines() if r.strip()]
        return rows[-lines:]

    def create(self, name: str, state: dict, overwrite: bool = False, reason: str = "create") -> None:
        if self.exists(name) and not overwrite:
            raise RuleError(f"Campaign '{name}' already exists (pass overwrite=true to replace it).", rule="campaign")
        d = self.dir(name)
        if overwrite and d.exists():
            for p in (self.snap_dir(name).glob("*.json") if self.snap_dir(name).exists() else []):
                p.unlink()
            if self.log_path(name).exists():
                self.append_log(name, [{"ts": now(), "seq": 0, "tool": "import", "type": "overwrite", "reason": reason}])
        state = copy.deepcopy(state)
        state.setdefault("meta", {})["campaign"] = name
        state["meta"]["seq"] = 0
        state["meta"]["created"] = now()
        self.save(name, state)
        self.append_log(name, [{"ts": now(), "seq": 0, "tool": "import", "type": "campaign_created", "reason": reason}])
