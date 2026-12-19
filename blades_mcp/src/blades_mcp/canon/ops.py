"""Canon operations over one campaign dir: recall, retcon, dossier, canon pack, draft check (D1/D4), ideate (D2),
post-hoc errata (D3), LLM fact/dossier extraction (C2, E) and the between-session audit (H).

Every derived line cites narration ids ([s1.t42]); the narration log stays the only source.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .index import Index, recall as _recall, STOP
from .ledger import Ledger
from .log import NarrationLog, fmt_entry, label

PCS = {"ash", "ilaria"}
NAME_SKIP = {"the crew", "crew", "lantern tide", "doskvol", "duskwall"}


def clean_name(n: str) -> str:
    return re.sub(r"\s*\(.*?\)", "", n or "").split(" / ")[0].strip()


class Canon:
    def __init__(self, campaign_dir: str | Path):
        self.cdir = Path(campaign_dir)
        self.log = NarrationLog(self.cdir)
        self.space = self.log.space
        self.ledger = Ledger(self.cdir, space=self.space)
        self._lore = None

    # ------------------------------------------------------------------ context
    @property
    def enabled(self) -> bool:
        return self.log.exists()

    def state(self) -> dict:
        try:
            st = json.loads(self.space.read_state_text() or "")
        except (OSError, json.JSONDecodeError):
            return {}
        if not st.get("aliases"):
            try:
                from ..engine import build_aliases

                st["aliases"] = build_aliases(st)
            except Exception:  # noqa: BLE001
                pass
        return st

    @property
    def lore(self):
        if self._lore is None and self.space.is_dir("lore"):
            from ..lore.store import LoreStore

            self._lore = LoreStore(self.cdir / "lore")
        return self._lore

    def lore_store(self):
        """The lore store, created if needed (extraction writes into it)."""
        if self.lore is None:
            from ..lore.store import LoreStore

            self.space.mkdir("lore")
            self._lore = LoreStore(self.cdir / "lore")
            try:
                from ..lore.campaign import link_state

                link_state(self._lore, self.cdir / "state.json")
            except Exception:  # noqa: BLE001
                pass
        return self._lore

    def known_names(self) -> dict[str, str]:
        """lower-case name/alias -> canonical display name, for NPCs, factions, places (never PCs)."""
        st = self.state()
        out: dict[str, str] = {}

        def add(n: str, canon: str) -> None:
            n = clean_name(n)
            if n and len(n) > 2 and n.lower() not in PCS and n.lower() not in NAME_SKIP:
                out.setdefault(n.lower(), canon)

        for sec in ("factions", "npcs", "places"):
            for k, v in (st.get(sec) or {}).items():
                nm = clean_name(v.get("name") or k)
                add(nm, nm)
                parts = nm.split()
                if len(parts) >= 2 and parts[0].lower() in ("old", "mother", "lady", "lord", "captain", "lt.",
                                                           "sergeant", "councilman", "master", "brother", "sister"):
                    add(" ".join(parts[1:]), nm)
        for a, ref in (st.get("aliases") or {}).items():
            tgt = (st.get("factions") or {}).get(ref.get("id")) or (st.get("npcs") or {}).get(ref.get("id")) or {}
            add(a, clean_name(tgt.get("name") or a))
        if self.lore is not None:
            for e in self.lore.entities.values():
                if e.get("type") in ("npc", "faction", "location", "place", "item"):
                    add(e["name"], clean_name(e["name"]))
                    for a in e.get("aliases") or []:
                        add(a, clean_name(e["name"]))
        return out

    def named_in(self, text: str, limit: int = 8) -> list[str]:
        names = self.known_names()
        found: list[tuple[int, str]] = []
        taken: list[tuple[int, int]] = []
        for key in sorted(names, key=len, reverse=True):
            for m in re.finditer(rf"(?<![\w']){re.escape(key)}(?![\w])", text, re.I):
                if any(a < m.end() and m.start() < b for a, b in taken):
                    continue
                taken.append((m.start(), m.end()))
                found.append((m.start(), names[key]))
        out = list(dict.fromkeys(n for _, n in sorted(found)))
        return out[:limit]

    # ------------------------------------------------------------------ recall / retcon
    def recall(self, query: str, context: int = 0, k: int = 5, limit: int = 700) -> str:
        return _recall(self.log, query, context=context, k=k, lore=self.lore, ledger=self.ledger, limit=limit)

    def show(self, eid: str, before: int = 0, after: int = 0) -> str:
        ents = self.log.window(eid, before, after)
        if not ents:
            return f"No narration entry {eid}."
        return "\n\n".join(fmt_entry(e, corrections=self.log.corrections_for(e["id"])) for e in ents)

    def find_refs(self, wrong: str, k: int = 3) -> list[str]:
        """GM entries that most likely contain a retracted statement."""
        words = {w.lower() for w in re.findall(r"[A-Za-z0-9']+", wrong) if len(w) > 2 and w.lower() not in STOP}
        hits = Index(self.log).search(wrong, k=12, speakers=("gm",))
        out = []
        for h in hits:
            if h.get("kind") != "say":
                continue
            low = h["text"].lower()
            cover = sum(1 for w in words if re.search(rf"\b{re.escape(w)}", low))
            if words and cover >= max(2, int(len(words) * 0.5 + 0.5)) or (len(words) <= 2 and cover == len(words)):
                out.append(h["id"])
        return out[:k]

    def retcon(self, wrong: str, right: str, refs: list[str] | None = None, by: str = "player") -> dict:
        self.log.init()
        if refs:
            bad = [r for r in refs if not self.log.get(r)]
            if bad:
                raise ValueError(f"unknown narration id(s): {', '.join(bad)}")
        refs = refs or self.find_refs(wrong)
        text = f'RETCON: "{wrong}" is NOT canon. Canon: {right}'
        e = self.log.append("system", text, kind="retcon", refs=refs, src={"type": "manual", "via": "cli", "by": by},
                            extra={"wrong": wrong, "right": right},
                            key=f"r:{hashlib.sha256((wrong + chr(0) + right).encode()).hexdigest()[:20]}")
        if e is None:
            raise ValueError("that retcon is already recorded")
        self.sync_retcons_to_lore()
        return e

    def sync_retcons_to_lore(self) -> int:
        """Each retcon becomes a 'not_true' fact on the entities it names (derived; idempotent)."""
        if self.lore is None:
            return 0
        lo = self.lore
        n = 0
        for r in self.log.retcons():
            ex = r.get("extra") or {}
            ents = [e for e in lo.find_mentions((ex.get("wrong", "") + " " + ex.get("right", "")), 4)
                    if e not in ("ash", "ilaria", "crew")]
            for eid in ents[:2]:
                f = lo.add_fact(eid, "not_true", f"\"{ex.get('wrong')}\" is not canon; canon: {ex.get('right')}", kind="not_true",
                                source=r["id"], origin="retcon", session=r.get("session"))
                n += bool(f)
        # facts extracted from a retracted turn that repeat the retracted claim are rejected (kept, never shown)
        wrong_by_ref: dict[str, set[str]] = {}
        for r in self.log.retcons():
            ws = set(re.findall(r"[a-z]{4,}", (r.get("extra") or {}).get("wrong", "").lower())) - STOP
            for ref in r.get("refs") or []:
                wrong_by_ref.setdefault(ref, set()).update(ws)
        for f in lo.facts:
            ws = wrong_by_ref.get(f.get("source") or "")
            if ws and f.get("kind") != "not_true" and f.get("status") != "rejected":
                fw = set(re.findall(r"[a-z]{4,}", (f.get("value", "") + " " + f.get("quote", "")).lower()))
                if len(fw & ws) >= 2 or (len(ws) <= 2 and ws <= fw):
                    f["status"] = "rejected"
                    n += 1
        lo.save_facts()
        return n

    def reconcile_ledger(self, model: str = "haiku", batch: int = 12) -> dict:
        """LLM pass: mark open-business items that later narration settled, completed or made obsolete."""
        from .llm import llm

        idx = Index(self.log)
        items = self.ledger.open_items()
        stats = {"checked": len(items), "settled": 0, "cost": 0.0}
        for i in range(0, len(items), batch):
            chunk = items[i:i + batch]
            blocks = []
            for it in chunk:
                ref = self.log.get((it.get("refs") or [""])[0]) or {}
                after = [h for h in idx.search(f"{it.get('who', '')} {it.get('text', '')}", k=12)
                         if h["seq"] > ref.get("seq", 0)][:4]
                ev = "\n".join(f"  [{h['id']}] {h['text'][:450]}" for h in after) or "  (nothing later)"
                blocks.append(f"{it['lid']} ({it.get('kind')}) {it.get('who')}: {it.get('text')} "
                              f"[{', '.join(it.get('refs') or [])}]\nLATER PASSAGES:\n{ev}")
            corr = "\n".join(f"- [{r['id']}] {r['text'][:300]}" for r in self.log.retcons())
            prompt = (("CORRECTIONS (retracted claims; an item built on one is obsolete):\n" + corr + "\n\n" if corr else "")
                      + "\n\n".join(blocks) + "\n\nClassify every item.")
            try:
                text, cost = llm(prompt, RECONCILE_SYS, model=model, timeout=240)
            except Exception:  # noqa: BLE001
                continue
            stats["cost"] += cost
            for line in text.splitlines():
                m = re.match(r"^\s*(L\d+)\s*\|\s*(settled|obsolete|open)\s*\|\s*(.*?)\s*(?:\|\s*(s\d+\.t\d+))?\s*$",
                             line.strip(), re.I)
                if m and m.group(2).lower() != "open" and m.group(1) in {c["lid"] for c in chunk}:
                    self.ledger.settle(m.group(1), f"{m.group(2).lower()}: {m.group(3)}",
                                       refs=[m.group(4)] if m.group(4) else [])
                    stats["settled"] += 1
        return stats

    # ------------------------------------------------------------------ dossier
    def mentions(self, name: str, k: int = 40) -> list[dict]:
        keys = [name] + [a for a, c in self.known_names().items() if c.lower() == name.lower()]
        out = []
        for e in self.log.canon_entries:
            if e.get("speaker") not in ("gm", "player") or e.get("kind") != "say":
                continue
            if any(re.search(rf"(?<![\w']){re.escape(k_)}(?![\w])", e.get("text", ""), re.I) for k_ in keys):
                out.append(e)
        return out[:k] if k else out

    def _para_with(self, e: dict, name: str, limit: int = 500) -> str:
        from .index import paragraphs

        keys = [name] + [a for a, c in self.known_names().items() if c.lower() == name.lower()]
        for p in paragraphs(e.get("text", "")):
            if any(re.search(rf"(?<![\w']){re.escape(k_)}(?![\w])", p, re.I) for k_ in keys):
                return p if len(p) <= limit else p[:limit] + " …"
        return e.get("text", "")[:limit]

    def dossier(self, name: str, budget: int = 3000, mentions: int = 3) -> str:
        known = self.known_names()
        canon_name = known.get(name.lower()) or name
        parts = [f"## {canon_name} (dossier; ids cite the narration log)"]
        if self.lore is not None:
            from ..lore.query import dossier as lore_dossier

            eid = self.lore.resolve(canon_name) or self.lore.resolve(name)
            if eid:
                d = lore_dossier(self.lore, eid, budget=budget // 2, events=6)
                parts.append("\n".join(d.split("\n")[1:]))
        low = canon_name.lower()
        rets = [r for r in self.log.retcons() if low.split()[-1] in r.get("text", "").lower()
                or name.lower() in r.get("text", "").lower()]
        for r in rets:
            parts.append(f"- ⚠ [{r['id']}] {r['text'][:300]}")
        led = [i for i in self.ledger.items() if low in (i.get("who", "") + " " + i.get("text", "")).lower()
               or name.lower() in (i.get("who", "") + " " + i.get("text", "")).lower()]
        for i in led:
            parts.append("- " + ("OPEN " if i["status"] == "open" else "") + Ledger.fmt(i))
        ms = self.mentions(canon_name, k=0)
        if ms:
            first = ms[0]
            parts.append(f"- first appears [{first['id']}] {label(first)}: \"{self._para_with(first, canon_name, 400)}\"")
            for e in ms[-mentions:]:
                if e is first:
                    continue
                parts.append(f"- latest [{e['id']}] {label(e)}: \"{self._para_with(e, canon_name, 350)}\"")
            parts.append(f"- {len(ms)} narration entries mention {canon_name}; more: recall \"{canon_name} ...\"")
        if len(parts) == 1:
            return f"No canon about '{name}'. Canon is silent: offer options or ask; don't assert."
        out = "\n".join(parts)
        return out if len(out) <= budget else out[:budget - 15] + "\n…(truncated)"

    # ------------------------------------------------------------------ canon pack for checkers
    def pack(self, text: str, budget: int = 12000, exclude: set[str] | None = None) -> str:
        exclude = exclude or set()
        names = self.named_in(text, limit=6)
        parts: list[str] = []
        rets = self.log.retcons() + self.log.errata()
        if rets:
            parts.append("CORRECTIONS (authoritative; override older passages):")
            parts += [f"[{r['id']}] {r['text'][:400]}" for r in rets[-25:]]
        for n in names:
            parts.append("")
            parts.append(self.dossier(n, budget=1800, mentions=2))
            hits = Index(self.log).search(n + " " + " ".join(w for w in re.findall(r"[A-Za-z']{5,}", text)[:6]), k=4)
            for h in hits:
                if h["id"] in exclude:
                    continue
                parts.append(f"[{h['id']}] {h['speaker'].upper()}: {h['text'][:500]}")
        opens = self.ledger.open_items()
        if opens:
            parts.append("")
            parts.append("OPEN BUSINESS:")
            parts += ["- " + Ledger.fmt(i) for i in opens[:12]]
        out = "\n".join(parts)
        return out[:budget]

    # ------------------------------------------------------------------ D1/D3/D4: check a draft or a sent reply
    def check_draft(self, draft: str, exclude: set[str] | None = None, model: str | None = None,
                    agentic: bool = False) -> dict:
        from .llm import llm

        names = self.named_in(draft)
        pack = self.pack(draft, exclude=exclude)
        system = CHECK_SYS
        prompt = f"CANON:\n{pack}\n\nDRAFT (by the GM, not yet canon):\n{draft}\n\nList the problems now."
        try:
            text, cost = llm(prompt, system, model=model or "haiku", timeout=180)
        except Exception as e:  # noqa: BLE001
            return {"ok": True, "issues": [], "error": str(e), "names": names, "cost": 0.0, "text": f"(check failed: {e})"}
        issues = parse_issues(text)
        return {"ok": not issues, "issues": issues, "names": names, "cost": cost, "text": text.strip()}

    def gate(self, text: str) -> list[str]:
        """D4: names of known NPCs/factions/places in a reply (empty -> skip the check)."""
        return self.named_in(text)

    def add_errata(self, issues: list[dict], refs: list[str], by: str = "checker") -> dict | None:
        if not issues:
            return None
        body = "; ".join(f"{i['type']}: \"{i['claim'][:160]}\" vs canon \"{i['canon'][:200]}\""
                         + (f" [{i['ref']}]" if i.get("ref") else "") for i in issues[:5])
        return self.log.append("system", f"ERRATA ({by}): {body}", kind="errata", refs=refs,
                               src={"type": by, "via": "hook" if by == "checker" else "cli"},
                               extra={"issues": issues[:5], "by": by})

    # ------------------------------------------------------------------ D2: ideate + ground
    def ideate(self, situation: str, model: str | None = None) -> dict:
        from .llm import llm

        ideas, c1 = llm(f"SITUATION:\n{situation}\n\nGive 3 short, distinct directions this scene could take "
                        "(2-3 sentences each). Name the NPCs and places involved.", IDEATE_SYS, model=model or "haiku")
        pack = self.pack(situation + "\n" + ideas)
        grounded, c2 = llm(f"CANON:\n{pack}\n\nIDEAS:\n{ideas}\n\nGround them.", GROUND_SYS, model=model or "haiku")
        return {"ideas": ideas.strip(), "grounded": grounded.strip(), "cost": c1 + c2}

    # ------------------------------------------------------------------ C2/E: LLM extraction with narration ids
    def batches(self, sessions: list[int] | None = None, since_seq: int = 0, size: int = 10000,
                speakers: tuple = ("player", "gm", "system")) -> list[list[dict]]:
        ents = [e for e in self.log.canon_entries if e.get("seq", 0) > since_seq and e.get("speaker") in speakers
                and (not sessions or e.get("session") in sessions)]
        out, cur, n = [], [], 0
        for e in ents:
            t = len(e.get("text", ""))
            if cur and n + t > size:
                out.append(cur)
                cur, n = [], 0
            cur.append(e)
            n += t
        if cur:
            out.append(cur)
        return out

    def extract(self, sessions: list[int] | None = None, since_seq: int = 0, model: str = "haiku", workers: int = 4,
                origin: str = "llm", gm_only_claims: bool = False, log=print) -> dict:
        """Haiku extraction of facts (with narration ids) into the lore store + open business into the ledger.
        Cached per batch content (lore/llm_cache)."""
        import concurrent.futures as cf

        from .llm import llm

        lo = self.lore_store()
        cache = lo.root / "llm_cache"
        cache.mkdir(exist_ok=True)  # raw-io: LLM cache (scratch)
        roster = ", ".join(sorted({v for v in self.known_names().values()}))[:5000]
        batches = self.batches(sessions, since_seq)
        sysm = CLAIMS_SYS if gm_only_claims else EXTRACT_SYS
        stats = {"batches": len(batches), "facts": 0, "ledger": 0, "cost": 0.0, "errors": 0}

        def run(batch: list[dict]):
            body = "\n\n".join(f"[{e['id']}] {label(e)}: {e['text']}" for e in batch)
            h = hashlib.sha1((model + sysm + body).encode()).hexdigest()[:16]
            cp = cache / f"canon-{h}.json"
            if cp.exists():
                return batch, json.loads(cp.read_text()), 0.0  # raw-io: LLM cache (scratch)
            prompt = (f"Known names (use these spellings): {roster}\n\nNARRATION (ids in brackets):\n{body}\n\n"
                      "Extract now (JSONL only).")
            err = ""
            for _ in range(2):
                try:
                    txt, cost = llm(prompt, sysm, model=model, timeout=300)
                    from ..lore.ingest import parse_jsonl

                    items = parse_jsonl(txt)
                    cp.write_text(json.dumps(items))  # raw-io: LLM cache (scratch)
                    return batch, items, cost
                except Exception as e:  # noqa: BLE001
                    err = str(e)
            return batch, {"error": err}, 0.0

        with cf.ThreadPoolExecutor(workers) as ex:
            for i, (batch, items, cost) in enumerate(ex.map(run, batches)):
                stats["cost"] += cost
                if isinstance(items, dict):
                    stats["errors"] += 1
                    log(f"batch {i}: {items['error'][:200]}")
                    continue
                ids = {e["id"]: e for e in batch}
                for it in items:
                    if not isinstance(it, dict) or not it.get("v") or not it.get("e"):
                        continue
                    nid = str(it.get("n") or "").strip("[] ")
                    if nid not in ids:
                        nid = batch[0]["id"]
                    sess = ids[nid].get("session")
                    name = str(it["e"]).strip()
                    low = name.lower()
                    eid = {"ash": "ash", "ilaria": "ilaria", "the crew": "crew", "crew": "crew"}.get(low) \
                        or lo.resolve(name) or lo.add_entity(clean_name(name), "npc")
                    kind = str(it.get("k") or "trait")
                    if kind not in EXTRACT_KINDS:
                        kind = "trait"
                    o = it.get("o")
                    oid = (lo.resolve(o) or o) if o else None
                    f = lo.add_fact(eid, str(it.get("a") or kind), str(it["v"]), kind=kind, session=sess, source=nid,
                                    origin=origin, obj=oid, quote=str(it.get("q") or ""), retcon=bool(it.get("r")))
                    stats["facts"] += bool(f)
                    if kind in ("offer", "promise", "debt", "favor") and str(it.get("s", "open")).lower() != "settled":
                        added = self.ledger.add(str(it["v"]), who=clean_name(name),
                                                kind="favor" if kind == "favor" else kind, refs=[nid], origin=origin)
                        stats["ledger"] += bool(added)
                if i % 5 == 0:
                    log(f"extract batch {i + 1}/{len(batches)} cost ${stats['cost']:.3f}")
        lo.save_entities()
        lo.recompute()
        lo.save_facts()
        self.sync_retcons_to_lore()
        return stats

    # ------------------------------------------------------------------ H: between-session audit
    def audit_session(self, session: int, model: str = "sonnet") -> dict:
        from .llm import llm

        ents = [e for e in self.log.canon_entries if e.get("session") == session and e.get("speaker") in ("gm", "player")]
        if not ents:
            return {"errata": 0, "text": f"no narration in session {session}"}
        body = "\n\n".join(f"[{e['id']}] {label(e)}: {e['text'][:2500]}" for e in ents)[-60000:]
        prior = [e for e in self.log.canon_entries if (e.get("session") or 0) < session]
        pack_src = " ".join(e["text"] for e in ents)
        pack = self.pack(pack_src, budget=20000, exclude={e["id"] for e in ents})
        prompt = (f"EARLIER CANON (sessions before {session}; corrections override):\n{pack}\n\n"
                  f"SESSION {session} (to audit):\n{body}\n\nAudit now.")
        text, cost = llm(prompt, AUDIT_SYS, model=model, timeout=600)
        issues = parse_issues(text)
        n = 0
        for i in issues:
            e = self.add_errata([i], [i["at"]] if i.get("at") else [], by="auditor")
            n += bool(e)
        return {"errata": n, "issues": issues, "cost": cost, "text": text.strip(), "prior_entries": len(prior)}


EXTRACT_KINDS = ("trait", "mark", "relation", "event", "promise", "debt", "lie", "secret", "claim", "attitude",
                 "voice", "knows", "wants", "offer", "favor", "not_true")

EXTRACT_SYS = """You build a game master's long-term memory from a Blades in the Dark campaign's narration log.
Each passage starts with its id in brackets, e.g. [s1.t42] GM: ... Output ONLY JSON objects, one per line (JSONL).
Fields:
 e = entity (canonical full name of the NPC/faction/place/item the fact is about; PCs are Ash, Ilaria, the crew)
 a = attribute (short snake_case: pronouns, role, faction, relation, motive, attitude, voice, wants, knows, event,
     promise, debt, offer, favor, status, location, owner, mark, not_true ...)
 v = value: specific, self-contained, with numbers/names ("paid 10 coin a month by the Ledger House for eyes on the canals")
 k = kind: trait | mark | relation | event | promise | debt | offer | favor | lie | secret | claim | attitude | voice |
     knows | wants | not_true
 o = other entity involved (name) or null
 n = the id of the passage the fact comes from (exactly as in brackets)
 q = short exact quote (<= 25 words) from that passage
 s = for promise/debt/offer/favor: "open" or "settled"
 r = 1 if the passage corrects earlier text, else 0
Kinds:
 attitude = how an NPC/faction feels about the crew right now AND why (one per change: "furious: Ash brought the
   Ledger House to her door"; later "friendly again (+2): Ilaria treated her bouncers") - this builds a timeline.
 voice = how they talk / their first line, verbatim quote in q.   wants / knows = goals and what they know.
 relation = family, partner, employer, membership (Roslyn is Ash's sister).
 offer/promise/debt/favor = open business: who offered/owes whom what, amount, condition.
 not_true = something the passages show is NOT what it seems (a costume, a cover identity, a lie that was believed,
   a retracted statement): v = "X is not ...; actually ...".
 event = what happened (who did what to whom), with the session id.
Ignore dice mechanics, rules talk, menus of options the GM offered that were not chosen, and out-of-game chat.
Be exhaustive on specific, checkable details about NPCs, factions and the crew's dealings."""

CLAIMS_SYS = EXTRACT_SYS + """
ONLY extract NEW facts the GM asserts in GM passages (new NPC details, motives, backstory, events). Skip what the
player said and generic description."""

CHECK_SYS = """You are a continuity checker for a Blades in the Dark campaign. CANON = verbatim passages from the
campaign's narration log (ids in brackets), CORRECTIONS (retcons/errata: they override what they correct), extracted
facts and open business. Compare the DRAFT (a GM reply) with CANON.
Report:
 CONTRADICTION = the draft states something canon says is false: wrong motive, wrong relationship or family, wrong
   attitude/standing (angry vs friendly), a costume/disguise treated as real, a settled matter reopened or an open
   offer forgotten, a fact given to the wrong person, an event that happened differently.
 UNSUPPORTED = the draft asserts new backstory about a KNOWN NPC (motive, past, family, debts) that canon does not
   support. Not for new scenery, new minor NPCs, or the NPC's in-scene words and actions.
Do not report style, rules or anything canon is silent about unless it is UNSUPPORTED backstory of a known NPC.
One line per problem, exactly:
CONTRADICTION | <draft words> | <canon quote> | <id>
UNSUPPORTED | <draft words> | <what canon says, or "canon silent"> | <id or ->
If there is no problem reply exactly: OK"""

RECONCILE_SYS = """You keep a tabletop campaign's ledger of open business (offers, promises, debts, favors). For each
item you get the passages that come AFTER it in the narration. Decide: settled (paid, done, delivered, accepted and
completed, refused), obsolete (a job offer that was never taken and the story moved on, or a duplicate), or open
(still pending, or recurring like a weekly fee). One line per item, exactly: L3 | settled|obsolete|open | <how, <= 12
words> | <id of the passage that shows it, or nothing>"""

IDEATE_SYS = """You brainstorm for a Blades in the Dark GM. Directions should be grounded in the crew's open business
and the NPCs' known motives; prefer consequences of earlier choices over new villains. Plain text, numbered."""

GROUND_SYS = """You ground a GM's scene ideas in canon. For each idea: keep what fits CANON, strike or fix anything
that contradicts it (cite the id), and add the canon details an NPC would bring (open offers, attitude, what they
know). Output the grounded ideas, numbered, each 2-4 sentences, then one line 'STRUCK: ...' listing what you removed
and why (with ids), or 'STRUCK: nothing'."""

AUDIT_SYS = """You audit one session of a Blades in the Dark campaign against the earlier canon. Find statements the
GM made in this session that contradict earlier canon or corrections (wrong motive, relationship, attitude, a costume
treated as real, forgotten open offers/debts, facts given to the wrong NPC), and invented backstory about known NPCs
that canon does not support. One line per problem, exactly:
CONTRADICTION | <session words> | <canon quote> | <canon id> | <session id where it was said>
UNSUPPORTED | <session words> | <what canon says, or "canon silent"> | - | <session id>
If nothing is wrong reply exactly: OK"""


def parse_issues(text: str) -> list[dict]:
    out = []
    for line in (text or "").splitlines():
        line = line.strip().lstrip("-*• ").strip()
        m = re.match(r"^(CONTRADICTION|UNSUPPORTED)\s*\|\s*(.*)$", line, re.I)
        if not m:
            continue
        cols = [c.strip().strip('"') for c in m.group(2).split("|")]
        ref = cols[2] if len(cols) > 2 else ""
        at = cols[3] if len(cols) > 3 else ""
        ref = (re.search(r"s\d+\.t\d+", ref) or [None])[0] or ""
        at = (re.search(r"s\d+\.t\d+", at) or [None])[0] or ""
        out.append({"type": m.group(1).upper(), "claim": cols[0] if cols else "", "canon": cols[1] if len(cols) > 1 else "",
                    "ref": ref, "at": at})
    return out
