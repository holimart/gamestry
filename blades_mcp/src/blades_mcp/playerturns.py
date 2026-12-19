"""Where the tools learn the player's latest message (for the agency checks inside the tools, contract C3).

    TurnStore              voice table: fed by advisory's turn webhook through the game service. `start` =
                           turn.start (the player message, before it is dispatched to the GM); `finish` = turn.end
                           (prompt + answer). The finished answer is the GM reply the next prompt answers ("1" / "yes"
                           to an offer).
    ClaudeTranscriptSource Claude Code: the session JSONL of the last prompt the table's hooks saw.

`latest()` -> (prompt, previous GM reply) or None when the source does not know the current turn (then the tools do
not block: the check needs a fresh prompt to be fair).
"""
from __future__ import annotations

import glob
import json
import os
import threading
import time
from pathlib import Path

from .agency import player_text


class TurnStore:
    def __init__(self, path: str | os.PathLike | None = None, max_age: float = 6 * 3600, space=None):
        self.path = Path(path) if path else None
        self.space = space  # D10: the campaign storage also records every turn (player_turn table in SQLite)
        self.max_age = max_age
        self.lock = threading.Lock()
        self.cur: dict | None = None        # the turn in progress {prompt, session_id, ts}
        self.last: dict | None = None       # the last finished turn {prompt, answer, session_id, turn_id, ts}
        self._load()

    def _load(self) -> None:
        if self.path and self.path.exists():
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))  # raw-io: runtime state (not campaign data)
                self.cur, self.last = d.get("cur"), d.get("last")
            except (OSError, ValueError):
                pass

    def _save(self) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)  # raw-io: runtime state
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"cur": self.cur, "last": self.last}, ensure_ascii=False),  # raw-io: runtime state
                       encoding="utf-8")
        os.replace(tmp, self.path)  # raw-io: runtime state

    def start(self, prompt: str, session_id: str = "", message_id: str = "") -> None:
        with self.lock:
            self.cur = {"prompt": player_text(prompt), "session_id": session_id, "message_id": message_id,
                        "ts": time.time()}
            self._save()
        self._record("turn.start", prompt, "", session_id, "", message_id)

    def _record(self, event: str, prompt: str, answer: str, session_id: str, turn_id: str, message_id: str) -> None:
        if self.space is None:
            return
        try:
            self.space.record_turn(event, player_text(prompt), answer or "", session_id, turn_id, message_id)
        except Exception:  # noqa: BLE001 - the turn bookkeeping must never break the webhook
            pass

    def finish(self, prompt: str, answer: str, session_id: str = "", turn_id: str = "") -> None:
        with self.lock:
            self.last = {"prompt": player_text(prompt), "answer": answer or "", "session_id": session_id,
                         "turn_id": turn_id, "ts": time.time()}
            # the started turn is over once its answer is in; a different prompt started in the last 2 s (the next
            # message, queued while this answer was delivered) stays current
            if self.cur and (self.cur.get("prompt") == self.last["prompt"] or self.cur["ts"] < self.last["ts"] - 2):
                self.cur = None
            self._save()
        self._record("turn.end", prompt, answer, session_id, turn_id, "")

    def latest(self) -> tuple[str, str] | None:
        with self.lock:
            cur = self.cur
            if not cur or time.time() - cur["ts"] > self.max_age:
                return None
            prev = self.last["answer"] if self.last and self.last["ts"] <= cur["ts"] else ""
            return cur["prompt"], prev


class ClaudeTranscriptSource:
    """The Claude Code session the table's hooks last saw a prompt from (hook_state.json last_prompt_session)."""

    def __init__(self, store, campaign_of, projects: str | os.PathLike | None = None):
        self.store = store
        self.campaign_of = campaign_of
        self.projects = Path(projects or os.path.expanduser("~/.claude/projects"))

    def latest(self) -> tuple[str, str] | None:
        from .agency import last_exchange

        name = self.campaign_of()
        if not name:
            return None
        try:
            hs = self.store.space(name).hook_state()
        except (OSError, ValueError):
            return None
        sid = hs.get("last_prompt_session")
        if not sid:
            return None
        files = glob.glob(str(self.projects / "*" / f"{sid}.jsonl"))  # raw-io: Claude Code projects
        if not files:
            return None
        prompt, prev, _cur = last_exchange(files[0])
        return (prompt, prev) if prompt else None
