"""Open-business ledger: offers, promises, debts, unpaid coin and pending choices, each citing narration ids.

campaigns/<c>/canon/ledger.jsonl is an append-only event list:
    {"op": "add", "lid": "L3", "kind": "offer", "who": "Corin", "text": "...", "refs": ["s1.t812"], "ts", "origin"}
    {"op": "settle", "lid": "L3", "how": "accepted, sold Marr to Kestrel", "refs": ["s3.t9"], "ts"}
    {"op": "reopen", "lid": "L3", "why": "...", "refs": [...]}
Status is derived (open until settled). Nothing is rewritten.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .log import now

KINDS = ("offer", "promise", "debt", "favor", "choice", "deadline", "threat", "other")
STOP = {"the", "and", "for", "with", "that", "this", "what", "who", "about", "from", "she", "her", "his", "him",
        "they", "them", "our", "you", "are", "was", "has", "have", "any", "still"}


class Ledger:
    REL = "canon/ledger.jsonl"

    def __init__(self, campaign_dir: str | Path, space=None):
        from ..storage import space_for_dir

        self.path = Path(campaign_dir) / "canon" / "ledger.jsonl"
        self.space = space or space_for_dir(campaign_dir)

    def events(self) -> list[dict]:
        text = self.space.read_text(self.REL)
        if text is None:
            return []
        out = []
        for line in text.splitlines():
            if line.strip():
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
        return out

    def _append(self, ev: dict) -> dict:
        ev = {**ev, "ts": ev.get("ts") or now()}
        self.space.append_jsonl(self.REL, [ev])
        return ev

    def items(self) -> list[dict]:
        items: dict[str, dict] = {}
        for ev in self.events():
            lid = ev.get("lid")
            if ev.get("op") == "add":
                items[lid] = {**{k: v for k, v in ev.items() if k != "op"}, "status": "open", "history": []}
            elif lid in items:
                it = items[lid]
                if ev.get("op") == "settle":
                    it["status"] = "settled"
                    it["how"] = ev.get("how", "")
                    it["settle_refs"] = ev.get("refs", [])
                elif ev.get("op") == "reopen":
                    it["status"] = "open"
                it["history"].append(ev)
        return list(items.values())

    def open_items(self) -> list[dict]:
        return [i for i in self.items() if i["status"] == "open"]

    def next_id(self) -> str:
        n = max([int(e["lid"][1:]) for e in self.events() if e.get("op") == "add" and str(e.get("lid", ""))[1:].isdigit()]
                or [0])
        return f"L{n + 1}"

    def find_similar(self, who: str, text: str) -> dict | None:
        words = _words(text)
        for it in self.items():
            if (it.get("who") or "").lower() != (who or "").lower():
                continue
            if words and len(words & _words(it.get("text", ""))) >= max(2, len(words) // 2):
                return it
        return None

    def add(self, text: str, who: str = "", kind: str = "other", refs: list[str] | None = None, origin: str = "manual",
            dedupe: bool = True) -> dict | None:
        kind = kind if kind in KINDS else "other"
        if dedupe and self.find_similar(who, text):
            return None
        return self._append({"op": "add", "lid": self.next_id(), "kind": kind, "who": who, "text": text,
                             "refs": refs or [], "origin": origin})

    def settle(self, lid: str, how: str = "", refs: list[str] | None = None) -> dict:
        if lid not in {i["lid"] for i in self.items()}:
            raise KeyError(f"no ledger item {lid}")
        return self._append({"op": "settle", "lid": lid, "how": how, "refs": refs or []})

    def reopen(self, lid: str, why: str = "", refs: list[str] | None = None) -> dict:
        if lid not in {i["lid"] for i in self.items()}:
            raise KeyError(f"no ledger item {lid}")
        return self._append({"op": "reopen", "lid": lid, "why": why, "refs": refs or []})

    def match(self, query: str, include_settled: bool = False) -> list[dict]:
        words = _words(query)
        out = []
        for it in self.items() if include_settled else self.open_items():
            hay = _words(it.get("text", "") + " " + it.get("who", ""))
            if words & hay:
                out.append((len(words & hay), it))
        return [it for _, it in sorted(out, key=lambda x: -x[0])]

    @staticmethod
    def fmt(it: dict) -> str:
        refs = ", ".join(it.get("refs") or [])
        s = f"{it['lid']} [{it.get('kind')}] {it.get('who') + ': ' if it.get('who') else ''}{it.get('text')}"
        if refs:
            s += f" ({refs})"
        if it.get("status") == "settled":
            s += f" — SETTLED: {it.get('how', '')}" + (f" ({', '.join(it.get('settle_refs') or [])})"
                                                        if it.get("settle_refs") else "")
        return s

    def render(self, include_settled: bool = False) -> str:
        its = self.items() if include_settled else self.open_items()
        if not its:
            return "Open business: none recorded."
        return "Open business:\n" + "\n".join("- " + self.fmt(i) for i in its)


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9']+", (text or "").lower()) if len(w) > 2 and w not in STOP}
