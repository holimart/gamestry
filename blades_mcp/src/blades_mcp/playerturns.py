"""Where the tools learn the player's latest message (for the agency checks inside the tools, contract C3).

    TurnStore              voice table: fed by the game service. `start` = a player message arrived (the opencode
                           plugin table/.opencode/plugin/blades-turns.js posts it at turn start); `finish` = advisory's
                           turn webhook (prompt + answer, after the turn). The finished answer is the GM reply the
                           next prompt answers ("1" / "yes" to an offer).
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
    def __init__(self, path: str | os.PathLike | None = None, max_age: float = 6 * 3600):
        self.path = Path(path) if path else None
        self.max_age = max_age
        self.lock = threading.Lock()
        self.cur: dict | None = None        # the turn in progress {prompt, session_id, ts}
        self.last: dict | None = None       # the last finished turn {prompt, answer, session_id, turn_id, ts}
        self._load()

    def _load(self) -> None:
        if self.path and self.path.exists():
            try:
                d = json.loads(self.path.read_text(encoding="utf-8"))
                self.cur, self.last = d.get("cur"), d.get("last")
            except (OSError, ValueError):
                pass

    def _save(self) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"cur": self.cur, "last": self.last}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def start(self, prompt: str, session_id: str = "", message_id: str = "") -> None:
        with self.lock:
            self.cur = {"prompt": player_text(prompt), "session_id": session_id, "message_id": message_id,
                        "ts": time.time()}
            self._save()

    def finish(self, prompt: str, answer: str, session_id: str = "", turn_id: str = "") -> None:
        with self.lock:
            self.last = {"prompt": player_text(prompt), "answer": answer or "", "session_id": session_id,
                         "turn_id": turn_id, "ts": time.time()}
            # the started turn is over once its answer is in; a different prompt started in the last 2 s (the next
            # message, queued while this answer was delivered) stays current
            if self.cur and (self.cur.get("prompt") == self.last["prompt"] or self.cur["ts"] < self.last["ts"] - 2):
                self.cur = None
            self._save()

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
            hs = json.loads((self.store.dir(name) / "hook_state.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        sid = hs.get("last_prompt_session")
        if not sid:
            return None
        files = glob.glob(str(self.projects / "*" / f"{sid}.jsonl"))
        if not files:
            return None
        prompt, prev, _cur = last_exchange(files[0])
        return (prompt, prev) if prompt else None
