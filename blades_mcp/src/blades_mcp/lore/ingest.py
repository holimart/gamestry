"""Ingest campaign files into a LoreStore.

Deterministic pass (always): entities from frontmatter / entity notes / 'NPCs met' lists, `Key: value` bullets,
clock lines, errata/retcon lines, and an FTS5 chunk index of all text (for `lore search`).
LLM pass (optional, --llm): Haiku extracts typed facts (traits, marks, relations, promises, debts, lies, secrets,
claims, events) from every chunk, with source + session provenance. Results are cached by content hash.
"""
from __future__ import annotations

import concurrent.futures as cf
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from .store import LoreStore, slug

TYPE_DIRS = {"npcs": "npc", "factions": "faction", "locations": "location", "items": "item"}


def session_of(path: str, text: str) -> int | None:
    for pat in (r"after-s(\d+)", r"/s(\d{2})[/-]", r"\bs(\d{2})\b"):
        m = re.search(pat, path)
        if m:
            return int(m.group(1))
    m = re.search(r"written: session (\d+)", text) or re.search(r"^# Session (\d+)", text, re.M) or \
        re.search(r"\(\w+ session (\d+)\)", text)
    return int(m.group(1)) if m else None


def frontmatter(text: str) -> dict:
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        return {}
    return {k.strip(): v.strip() for k, v in (l.split(":", 1) for l in m.group(1).splitlines() if ":" in l)}


def chunks_of(text: str, size: int = 1400) -> list[str]:
    parts = re.split(r"\n(?=### |## )", text)
    out = []
    for p in parts:
        while len(p) > size * 1.5:
            cut = p.rfind("\n", 0, size)
            cut = cut if cut > size // 3 else size
            out.append(p[:cut]); p = p[cut:]
        if p.strip():
            out.append(p)
    return out


def iter_files(paths):
    for p in paths:
        p = Path(p)
        if p.is_dir():
            yield from sorted(x for x in p.rglob("*") if x.is_file() and x.suffix in (".md", ".txt"))  # raw-io: source files
        elif p.is_file():
            yield p


def rel(p: Path, base: Path | None) -> str:
    try:
        return str(p.relative_to(base)) if base else str(p)
    except ValueError:
        return str(p)


def deterministic(store: LoreStore, paths, base: Path | None = None, index_chunks: bool = True, facts: bool = True) -> dict:
    files = list(iter_files(paths))
    stats = dict(files=len(files), chunks=0, facts_before=len(store.facts))
    db = store.fts if index_chunks else None
    rows: list[tuple] = []
    if db:
        for f in files:
            db.delete_where("file", rel(f, base))
    # pass 1: entities
    texts = {f: f.read_text(errors="replace") for f in files}  # raw-io: source files
    if facts:
        for f, t in texts.items():
            fm = frontmatter(t)
            typ = TYPE_DIRS.get(f.parent.name)
            title = re.search(r"^# (.+)$", t, re.M)
            if fm.get("name"):
                store.add_entity(fm["name"], typ or "npc", eid=fm.get("id") or None)
            elif typ and title:
                store.add_entity(title.group(1).strip(), typ, aliases=[re.sub(r"^The ", "the ", title.group(1).strip())])
            for m in re.finditer(r"^- ([A-Z][\w']+(?: [A-Z][\w']+)+) \((\w+/\w+)\) — ([^,\n]+)(?:, (.+))?$", t, re.M):
                store.add_entity(m.group(1), "npc")
    # pass 2: facts + chunks
    for f, t in texts.items():
        r = rel(f, base)
        s = session_of(r, t)
        if db:
            for c in chunks_of(t):
                rows.append((r, s, c))
                stats["chunks"] += 1
        if not facts:
            continue
        fm = frontmatter(t)
        typ = TYPE_DIRS.get(f.parent.name)
        title = re.search(r"^# (.+)$", t, re.M)
        ent = store.resolve(fm.get("name") or (title.group(1) if title and typ else "")) if (fm or typ) else None
        if ent and fm.get("pronouns"):
            store.add_fact(ent, "pronouns", fm["pronouns"], session=s, source=r, origin="parse")
        if ent:
            for m in re.finditer(r"^- ([A-Z][\w ]+): (.+)$", t, re.M):
                k, v = m.group(1).strip().lower(), m.group(2).strip()
                if k == "looks":
                    em = re.search(r"(\w+(?: \w+)?) eyes", v)
                    if em:
                        store.add_fact(ent, "eyes", em.group(1).split()[-1], session=s, source=r, origin="parse")
                    store.add_fact(ent, "looks", v, kind="mark", session=s, source=r, origin="parse")
                elif k == "known members":
                    for nm_ in v.split(", "):
                        o = store.resolve(nm_)
                        if o:
                            store.add_fact(o, "faction", store.name(ent), session=s, source=r, origin="parse")
                elif k in ("family",):
                    store.add_fact(ent, "relation", v, kind="relation", session=s, source=r, origin="parse",
                                   obj=(store.find_mentions(v) or [None])[0])
                else:
                    attr = {"from": "hometown", "standing with crew": "standing"}.get(k, k)
                    if attr == "hometown":
                        v = v.split(";")[0]
                    store.add_fact(ent, attr, v, session=s, source=r, origin="parse")
            body = re.sub(r"^---.*?---\n", "", t, flags=re.S)
            m = re.search(r"^# .+\n\n(.+)$", body, re.M)
            if m and typ in ("location", "item", "faction"):
                store.add_fact(ent, "description", m.group(1)[:300], kind="mark", session=s, source=r, origin="parse")
        # NPC lists in logs
        for m in re.finditer(r"^- ([A-Z][\w']+(?: [A-Z][\w']+)+) \((\w+/\w+)\) — ([^,\n]+)(?:, (.+))?$", t, re.M):
            e = store.resolve(m.group(1))
            if e:
                store.add_fact(e, "pronouns", m.group(2), session=s, source=r, origin="parse")
                store.add_fact(e, "role", m.group(3), session=s, source=r, origin="parse")
                if m.group(4):
                    store.add_fact(e, "faction", m.group(4), session=s, source=r, origin="parse")
        # clocks
        for m in re.finditer(r"^- ([^:\n]{4,80}): (\d+)/(\d+)$", t, re.M):
            e = store.add_entity(m.group(1), "clock", eid="clock_" + slug(m.group(1)))
            store.add_fact(e, "value", f"{m.group(2)}/{m.group(3)}", session=s, source=r, origin="parse")
        # errata / retcons: '- **Kind:** text'
        if "retcon" in r.lower() or "errata" in r.lower() or re.search(r"supersede", t[:300], re.I):
            for m in re.finditer(r"^- \*\*([\w ]+):\*\* (.+)$", t, re.M):
                attr = m.group(1).lower()
                ents = store.find_mentions(m.group(2))
                if ents:
                    store.add_fact(ents[0], attr, m.group(2), kind="trait", session=s, source=r, origin="parse",
                                   retcon=True, obj=ents[1] if len(ents) > 1 else None, quote=m.group(2))
    if db:
        db.insert(rows)
    store.save_entities()
    store.recompute(); store.save_facts()
    stats["facts_after"] = len(store.facts)
    return stats


# ---------------- LLM extraction ----------------
EXTRACT_SYS = """You extract world facts from tabletop campaign notes/transcripts for a game master's long-term memory.
Output ONLY JSON objects, one per line (JSONL), no prose. Fields:
 e = entity (full canonical name of the NPC/faction/place/item/clock the fact is about; PCs are Ash, Ilaria, the crew)
 a = attribute (short snake_case: pronouns, role, faction, hair, eyes, build, attire, voice, hometown, status, leader,
     safehouse, holder, property, location, date, value, relation, mark, event, promise, debt, lie, secret, claim)
 v = value (specific, concise, self-contained; include dates/numbers/sides like left/right)
 k = kind: trait | mark | relation | event | promise | debt | lie | secret | claim
 o = other entity involved (name) or null
 r = 1 if the text says this corrects/retcons/supersedes earlier notes, else 0
 q = short exact quote (<=20 words)
Kinds: trait = stable attribute (one value at a time: pronouns, eyes, role, leader, holder, status alive/dead...).
 mark = distinctive look or habit (scars, tattoos, missing fingers, smells, pets, gloves, mannerisms).
 relation = family/partner/member links. promise = who promised whom what (e = the one owed). debt = who owes whom what.
 lie = something a PC told an NPC that is false (e = NPC who was told; v = 'Ash told X that ...'; add truth if known).
 secret = something an NPC confided or hides. claim = an NPC's statement that may be false (v = what they claimed).
 event = something that happened (with date/session if known; who died, what burned, who stole what, who took over).
Ignore dice rolls, small talk, weather and generic flavour. Be exhaustive on specific, checkable details."""


def _claude(prompt: str, system: str, model: str = "haiku", timeout: int = 300) -> tuple[str, float]:
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
    cmd = ["claude", "-p", "--model", model, "--setting-sources", "project,local", "--strict-mcp-config", "--tools", "",
           "--output-format", "json", "--system-prompt", system, "--", prompt]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, stdin=subprocess.DEVNULL,
                       cwd=os.environ.get("LORE_LLM_CWD", "/tmp"))
    try:
        d = json.loads(p.stdout)
        if d.get("is_error"):
            raise RuntimeError(d.get("result", "")[:300])
        return d.get("result", ""), d.get("total_cost_usd", 0) or 0
    except json.JSONDecodeError:
        raise RuntimeError(f"claude failed rc={p.returncode}: {p.stdout[-300:]} {p.stderr[-300:]}")


def parse_jsonl(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        line = line.strip().rstrip(",")
        if not line.startswith("{"):
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def llm_extract(store: LoreStore, paths, base: Path | None = None, model: str = "haiku", workers: int = 4,
                batch_chars: int = 11000, log=print) -> dict:
    files = list(iter_files(paths))
    cache = store.root / "llm_cache"; cache.mkdir(parents=True, exist_ok=True)  # raw-io: LLM cache (scratch)
    # group files into batches (big files alone, small files packed together)
    batches, cur, size = [], [], 0
    for f in files:
        t = f.read_text(errors="replace")  # raw-io: source files
        pieces = chunks_of(t, 9000) if len(t) > batch_chars else [t]
        for piece in pieces:
            if size + len(piece) > batch_chars and cur:
                batches.append(cur); cur, size = [], 0
            cur.append((rel(f, base), piece)); size += len(piece)
    if cur:
        batches.append(cur)
    roster = ", ".join(sorted(e["name"] for e in store.entities.values() if e["type"] != "clock"))[:6000]
    stats = dict(batches=len(batches), cost=0.0, facts=0, errors=0)

    def run(batch):
        body = "\n\n".join(f"=== FILE {r} (session {session_of(r, t) or '?'}) ===\n{t}" for r, t in batch)
        h = hashlib.sha1((model + EXTRACT_SYS + body).encode()).hexdigest()[:16]
        cp = cache / f"{h}.json"
        if cp.exists():
            return batch, json.loads(cp.read_text()), 0.0  # raw-io: LLM cache (scratch)
        prompt = f"Known entity names (use these spellings): {roster}\n\n{body}\n\nExtract the facts as JSONL. Put the FILE name in each object as field f."
        for attempt in range(3):
            try:
                txt, cost = _claude(prompt, EXTRACT_SYS, model)
                items = parse_jsonl(txt)
                cp.write_text(json.dumps(items))  # raw-io: LLM cache (scratch)
                return batch, items, cost
            except Exception as e:  # noqa
                err = str(e)
        return batch, {"error": err}, 0.0

    with cf.ThreadPoolExecutor(workers) as ex:
        for i, (batch, items, cost) in enumerate(ex.map(run, batches)):
            stats["cost"] += cost
            if isinstance(items, dict):
                stats["errors"] += 1; log(f"batch {i} error: {items['error'][:200]}"); continue
            for it in items:
                if not isinstance(it, dict):
                    continue
                src = it.get("f") or batch[0][0]
                e_name = str(it.get("e") or "").strip()
                if not e_name or not it.get("v"):
                    continue
                low = e_name.lower()
                eid = {"ash": "ash", "ilaria": "ilaria", "the crew": "crew", "crew": "crew"}.get(low) or store.resolve(e_name) \
                    or store.add_entity(e_name, "npc")
                o = it.get("o")
                oid = (store.resolve(o) or o) if o else None
                kind = it.get("k") or "trait"
                if kind not in ("trait", "mark", "relation", "event", "promise", "debt", "lie", "secret", "claim"):
                    kind = "trait"
                f = store.add_fact(eid, str(it.get("a") or kind), str(it["v"]), kind=kind, session=session_of(src, ""),
                                   source=src, origin="llm", obj=oid, quote=str(it.get("q") or ""), retcon=bool(it.get("r")))
                stats["facts"] += bool(f)
            if i % 10 == 0:
                log(f"llm batch {i + 1}/{len(batches)} cost so far ${stats['cost']:.3f}")
    store.save_entities()
    store.recompute(); store.save_facts()
    return stats
