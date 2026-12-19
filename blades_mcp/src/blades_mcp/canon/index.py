"""Derived, rebuildable FTS5 index over the narration log + `recall` (verbatim snippets with ids).

index.sqlite (narration/): table para(eid, seq, session, speaker, kind, pno, text) - one row per paragraph of each
entry. `reindex` drops and rebuilds it from narration.jsonl; `ensure` updates it incrementally (new seqs only).
"""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from .log import NarrationLog, fmt_entry, label

STOP = set("""the and for are was were with that this what who where when how did does our we you they them their his
her she him its about from into have has had any anything there here then than just like old back way go get got let
lets can could would should will shall may might must not but all also only one two very much more most some such so
too out off over under again once really still yes ok okay please""".split())
PARA_MAX = 900


def paragraphs(text: str) -> list[str]:
    out = []
    for p in re.split(r"\n\s*\n", text or ""):
        p = p.strip()
        while len(p) > PARA_MAX * 1.5:
            cut = p.rfind(". ", 0, PARA_MAX)
            cut = cut + 1 if cut > PARA_MAX // 3 else PARA_MAX
            out.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            out.append(p)
    return out


class Index:
    def __init__(self, log: NarrationLog):
        self.log = log
        self.path = log.dir / "index.sqlite"

    def db(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path)
        c.execute("create virtual table if not exists para using fts5(eid unindexed, seq unindexed, session unindexed, "
                  "speaker unindexed, kind unindexed, pno unindexed, text, tokenize='porter unicode61')")
        c.execute("create table if not exists meta(k text primary key, v text)")
        return c

    def rebuild(self) -> dict:
        if self.path.exists():
            self.path.unlink()
        return self.ensure()

    def ensure(self) -> dict:
        """Index entries newer than the last indexed seq (and rebuild if the log was replaced)."""
        self.log.dir.mkdir(parents=True, exist_ok=True)
        c = self.db()
        try:
            row = c.execute("select v from meta where k='seq'").fetchone()
            hrow = c.execute("select v from meta where k='h'").fetchone()
            done = int(row[0]) if row else 0
            ents = self.log.entries
            if done and (len(ents) < done or (hrow and ents[done - 1].get("h") != hrow[0])):
                c.close()
                self.path.unlink()
                c = self.db()
                done = 0
            n = 0
            ex = self.log.excluded()
            for e in ents[done:]:
                if "_bad" in e or e.get("id") in ex:
                    continue
                for i, p in enumerate(paragraphs(e.get("text", ""))):
                    c.execute("insert into para values (?,?,?,?,?,?,?)",
                              (e["id"], e["seq"], e.get("session"), e.get("speaker"), e.get("kind"), i, p))
                    n += 1
            if ents:
                c.execute("insert or replace into meta values ('seq', ?)", (str(ents[-1]["seq"]),))
                c.execute("insert or replace into meta values ('h', ?)", (ents[-1].get("h", ""),))
            c.commit()
            return {"indexed_paragraphs": n, "entries": len(ents)}
        finally:
            c.close()

    def search(self, query: str, k: int = 6, speakers: tuple = ("player", "gm", "system"),
               sessions: list[int] | None = None) -> list[dict]:
        words = [w for w in re.findall(r"[A-Za-z0-9']+", query) if len(w) > 2 and w.lower() not in STOP]
        if not words:
            return []
        self.ensure()
        q = " OR ".join('"' + w.replace('"', "") + '"' for w in words)
        c = self.db()
        try:
            rows = c.execute("select eid, seq, session, speaker, kind, pno, text, bm25(para) as r from para "
                             "where para match ? order by r limit ?", (q, k * 6)).fetchall()
        except sqlite3.OperationalError:
            return []
        finally:
            c.close()
        out, seen = [], set()
        names = {w.lower() for w in words if w[0].isupper()}
        ex = self.log.excluded()
        for eid, seq, sess, sp, kind, pno, text, r in rows:
            if eid in ex:
                continue
            if sp not in speakers and kind not in ("retcon", "errata"):
                continue
            if sessions and sess not in sessions:
                continue
            if eid in seen:
                continue
            low = text.lower()
            # how many distinct query words the paragraph has (bm25 favours short paragraphs with one rare word)
            cover = sum(1 for w in {x.lower() for x in words} if re.search(rf"\b{re.escape(w)}", low))
            ncover = sum(1 for w in names if re.search(rf"\b{re.escape(w)}", low))
            out.append({"id": eid, "seq": seq, "session": sess, "speaker": sp, "kind": kind, "pno": pno,
                        "text": text, "score": -r, "cover": cover, "names": ncover})
            seen.add(eid)
        out.sort(key=lambda h: (-h["names"], -h["cover"], -h["score"]))
        return out[:k]


def _retcon_matches(log: NarrationLog, query: str, hit_ids: set[str]) -> list[dict]:
    words = {w.lower() for w in re.findall(r"[A-Za-z0-9']+", query) if len(w) > 2 and w.lower() not in STOP}
    out = []
    for e in log.canon_entries:
        if e.get("kind") not in ("retcon", "errata"):
            continue
        refs = set(e.get("refs") or [])
        blob = (e.get("text", "") + " " + " ".join(str(v) for v in (e.get("extra") or {}).values())).lower()
        hit = sum(1 for w in words if re.search(rf"\b{re.escape(w)}", blob))
        if refs & hit_ids or (words and hit >= max(1, min(2, len(words)))):
            out.append(e)
    return out


def recall(log: NarrationLog, query: str, context: int = 0, k: int = 5, lore=None, ledger=None,
           limit: int = 700) -> str:
    """Verbatim snippets + ids for a query, corrections first, then (optionally) facts and open business."""
    idx = Index(log)
    hits = idx.search(query, k=k)
    ids = {h["id"] for h in hits}
    corr = _retcon_matches(log, query, ids)
    lines = [f'recall "{query}": {len(hits)} passage(s). Expand any id: narr show <id> --before 2 --after 2']
    if corr:
        lines.append("CORRECTIONS (these override the passages they point at):")
        for c in corr[:6]:
            lines.append(f"  ⚠ [{c['id']}] {c.get('text', '')[:400]}")
    retracted = {r for c in log.canon_entries if c.get("kind") == "retcon" for r in (c.get("refs") or [])}
    shown = {c["id"] for c in corr[:6]}
    for h in hits:
        if h["id"] in shown:
            continue
        e = log.get(h["id"]) or {}
        tag = label(e)
        if h["id"] in retracted:
            fix = [c["id"] for c in log.corrections_for(h["id"])]
            tag += f" ⚠ partly retracted, see {', '.join(fix)}"
        text = h["text"] if len(h["text"]) <= limit else h["text"][:limit].rstrip() + " …"
        lines.append(f"[{h['id']}] {tag} ({(e.get('ts') or '')[:10]}): {text}")
        if context:
            for w in log.window(h["id"], context, context):
                if w["id"] == h["id"]:
                    continue
                lines.append("    " + fmt_entry(w, limit=300).replace("\n", "\n    "))
    if lore is not None:
        try:
            from ..lore.query import search_facts

            fs = search_facts(lore, query, k=6)
            if fs:
                lines.append("FACTS (extracted; source ids in brackets):")
                for f in fs:
                    lines.append("  - " + f)
        except Exception:  # noqa: BLE001 - lore is optional
            pass
    if ledger is not None:
        opens = ledger.match(query)
        if opens:
            lines.append("OPEN BUSINESS:")
            for it in opens[:5]:
                lines.append("  - " + ledger.fmt(it))
    if not hits and not corr:
        lines.append("No passage found. Canon is silent: offer options or ask; don't assert.")
    return "\n".join(lines)
