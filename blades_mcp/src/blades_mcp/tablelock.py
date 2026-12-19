"""Who holds a campaign's table right now: the voice table (game service, dev or deployed) or a Claude Code play session.

Two tables writing the same story at once would interleave narration and state. Each holder writes
`<repo>/.voice/locks/<campaign>.lock` ({holder, pid, start, campaign}); a lock whose process is gone (pid dead, or the
pid reused by another process: the start time differs) is stale and ignored. Lock dir: $BLADES_LOCK_DIR overrides.

    python -m blades_mcp.tablelock guard claude-play [--pid N] [--campaign C] [--warn]
        exit 3 (and a message) when the OTHER holder has a live lock; with --pid, record N as the holder.
    python -m blades_mcp.tablelock status
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

HOLDERS = ("voice-table", "claude-play")
WHAT = {"voice-table": "the voice table (game service; `just deploy-status` / `just deploy-stop` if deployed)",
        "claude-play": "a Claude Code play session (`just play` / `just resume`)"}
REPO = Path(__file__).resolve().parents[3]


def lock_dir(environ: dict | None = None) -> Path:
    env = os.environ if environ is None else environ
    return Path(env.get("BLADES_LOCK_DIR") or REPO / ".voice" / "locks")


def _start(pid: int) -> str | None:
    """The process start time (clock ticks since boot, /proc/<pid>/stat field 22); None when unknown."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()  # raw-io: process table
    except OSError:
        return None
    return stat.rsplit(")", 1)[-1].split()[19]


def alive(pid: int, start: str | None = None) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    now = _start(pid)
    return not (start and now and now != start)


def _path(d: Path, campaign: str | None) -> Path:
    return d / f"{campaign or '_'}.lock"


def live_locks(d: Path) -> list[dict]:
    out = []
    if not d.is_dir():  # raw-io: lock dir
        return out
    for f in sorted(d.glob("*.lock")):  # raw-io: lock files
        try:
            info = json.loads(f.read_text(encoding="utf-8"))  # raw-io: lock file
        except (OSError, ValueError):
            continue
        if isinstance(info, dict) and alive(int(info.get("pid") or 0), info.get("start")):
            out.append(info)
    return out


def conflict(holder: str, campaign: str | None, d: Path) -> dict | None:
    """A live lock of the other kind on this campaign (or on any campaign when either side does not name one)."""
    for info in live_locks(d):
        other = info.get("campaign") or None
        if info.get("holder") != holder and (not campaign or not other or other == campaign):
            return info
    return None


def hold(holder: str, campaign: str | None, pid: int, d: Path) -> dict | None:
    """Record `pid` as the holder; returns the conflicting live lock (written anyway: the caller decides)."""
    other = conflict(holder, campaign, d)
    d.mkdir(parents=True, exist_ok=True)  # raw-io: lock dir
    f = _path(d, campaign)
    tmp = f.with_suffix(f".{pid}.tmp")
    tmp.write_text(json.dumps({"holder": holder, "pid": pid, "start": _start(pid), "campaign": campaign or "",  # raw-io: lock file
                               "since": time.strftime("%Y-%m-%dT%H:%M:%S")}) + "\n", encoding="utf-8")
    os.replace(tmp, f)  # raw-io: lock file
    return other


def release(campaign: str | None, pid: int, d: Path) -> None:
    f = _path(d, campaign)
    try:
        info = json.loads(f.read_text(encoding="utf-8"))  # raw-io: lock file
        if int(info.get("pid") or 0) == pid:
            f.unlink()  # raw-io: lock file
    except (OSError, ValueError):
        pass


def message(info: dict) -> str:
    c = info.get("campaign") or "?"
    return f"campaign {c} is held by {WHAT.get(info.get('holder'), info.get('holder'))} (pid {info.get('pid')}, " \
           f"since {info.get('since', '?')})"


def _campaign(requested: str | None) -> str | None:
    if requested:
        return requested
    if os.environ.get("BLADES_CAMPAIGN"):
        return os.environ["BLADES_CAMPAIGN"]
    d = Path(os.environ.get("BLADES_CAMPAIGNS_DIR") or "campaigns")
    try:
        from .storage import get_storage

        names = get_storage(d).campaigns()
    except Exception:  # noqa: BLE001 - unknown campaign: the guard then checks every lock
        return None
    return names[0] if len(names) == 1 else None


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="tablelock")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("guard")
    g.add_argument("holder", choices=HOLDERS)
    g.add_argument("--pid", type=int)
    g.add_argument("--campaign")
    g.add_argument("--warn", action="store_true", help="warn only, exit 0")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    d = lock_dir()
    if a.cmd == "status":
        locks = live_locks(d)
        print("\n".join(message(i) for i in locks) if locks else "no live table locks")
        return 0
    camp = _campaign(a.campaign)
    other = conflict(a.holder, camp, d)
    if other and not a.warn:
        print(f"refused: {message(other)}. Stop it first; two tables would write the same story.", file=sys.stderr)
        return 3
    if other:
        print(f"warning: {message(other)}", file=sys.stderr)
    if a.pid:
        hold(a.holder, camp, a.pid, d)
    return 0


if __name__ == "__main__":
    sys.exit(main())
