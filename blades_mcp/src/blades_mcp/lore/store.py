"""LoreStore: narrative facts about a big campaign, with provenance and supersession.

Layout of a lore dir (default $LORE_DIR or ./lore):
  entities.json   {id: {name, type, aliases[], blades_id?}}
  facts.jsonl     one fact per line (see Fact fields below)
  pending.jsonl   facts captured from GM replies, awaiting `lore accept`
  chunks.sqlite   FTS5 index of raw text chunks (file, session, text) for `lore search`

Fact fields: id, entity, attr, value, kind, obj, session, source, origin, quote,
             status (current|superseded|claim|conflict), superseded_by, retcon (bool)
kinds: trait | mark | relation | event | promise | debt | lie | secret | claim | status | mention
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path

# attributes that hold one value at a time: a newer fact supersedes an older one
SINGLE = {"pronouns", "eyes", "hair", "build", "role", "faction", "hometown", "status", "leader", "safehouse",
          "holder", "property", "date", "value", "location", "owner", "attire", "voice", "age", "district", "real_name",
          "portrait_extra"}
ATTR_ALIASES = {"pronoun": "pronouns", "eye_color": "eyes", "eye colour": "eyes", "eye_colour": "eyes", "eye color": "eyes",
                "leadership": "leader", "origin": "hometown", "from": "hometown", "alive": "status", "clock": "value",
                "home": "location", "where": "location", "occupation": "role", "job": "role", "affiliation": "faction",
                "family": "relation", "sibling": "relation", "appearance": "mark", "feature": "mark"}
PCS = {"ash": "Ash", "ilaria": "Ilaria", "crew": "the crew"}
# lore retype: friendly names -> stored entity types (link_state stores places as `location`)
TYPE_ALIASES = {"person": "npc", "character": "npc", "people": "npc", "place": "location", "org": "faction",
                "organization": "faction", "group": "faction", "thing": "item", "object": "item"}
PRONOUN = re.compile(r"\b(?:he/him|she/her|they/them|it/its|[a-z]+/[a-z]+)\b", re.I)


def pronoun_parts(raw: str | None) -> list[tuple[str, str]]:
    """'Pell he/him; Sister Ines she/her' -> [('Pell', 'he/him'), ('Sister Ines', 'she/her')]; 'she/her' -> [('', 'she/her')]"""
    out = []
    parts = [p for p in re.split(r"\s*;\s*", (raw or "").strip()) if p.strip()]
    for part in parts:
        m = PRONOUN.search(part)
        if not m:
            continue
        who = part[: m.start()].strip(" :,-")
        out.append((who, part.strip() if not who and len(parts) == 1 else m.group(0)))
    return out


def pronoun_for(raw: str | None, names=()) -> str | None:
    """The pronouns of one person in a blades pronoun string. 'she/her' -> 'she/her' (whoever asks);
    'Pell he/him; Sister Ines she/her' -> 'she/her' for names ['Sister Ines'] or ['Ines'], None for a name not in it."""
    parts = pronoun_parts(raw)
    if len(parts) == 1 and not parts[0][0]:
        return parts[0][1]
    keys = {norm(n) for n in names if n}
    named = [(w, p) for w, p in parts if w]
    for who, p in named:  # exact name first, then a word overlap ('Ines' ~ 'Sister Ines', 'Old Marr' ~ 'Marr')
        if norm(who) in keys:
            return p
    hits = set()
    for who, p in named:
        w = set(norm(who).split()) - TITLE_WORDS
        for k in keys:
            kw = set(k.split()) - TITLE_WORDS
            if w and kw and (w <= kw or kw <= w):
                hits.add(p)
    return hits.pop() if len(hits) == 1 else None  # 'Pell + Sister Ines' names two people: no single answer


TITLE_WORDS = {"the", "old", "sister", "brother", "master", "mistress", "mother", "father", "lady", "lord", "baron",
               "captain", "lt", "lieutenant", "councilman", "inspector", "dr", "doctor", "saint", "young"}


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9/ ]+", "", re.sub(r"'s\b", "", str(s).lower()))).strip()


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")


class LoreStore:
    def __init__(self, root: str | os.PathLike | None = None):
        from ..storage import lore_space

        self.root = Path(root or os.environ.get("LORE_DIR", "lore"))
        self.space, self.pre = lore_space(self.root)
        if self.pre:
            self.space.mkdir(self.pre.rstrip("/"))
        else:
            self.root.mkdir(parents=True, exist_ok=True)  # raw-io: a plain lore dir outside the campaign store
        self._entities = None
        self._facts = None

    # ---------- files (through the campaign storage when this is a campaign's lore dir) ----------
    def read(self, rel: str) -> str | None:
        return self.space.read_text(self.pre + rel)

    def write(self, rel: str, text: str) -> None:
        self.space.write_text(self.pre + rel, text)

    def append(self, rel: str, text: str) -> None:
        self.space.append_text(self.pre + rel, text)

    # ---------- entities ----------
    @property
    def entities(self) -> dict:
        if self._entities is None:
            t = self.read("entities.json")
            self._entities = json.loads(t) if t is not None else {}
        return self._entities

    def save_entities(self):
        self.write("entities.json", json.dumps(self.entities, indent=0, sort_keys=True))

    def add_entity(self, name: str, type_: str = "npc", aliases=(), eid: str | None = None) -> str:
        eid = eid or slug(name)
        e = self.entities.setdefault(eid, {"name": name, "type": type_, "aliases": []})
        if type_ != "npc" and e.get("type") == "npc":
            e["type"] = type_
        for a in aliases:
            if a and a not in e["aliases"] and a != e["name"]:
                e["aliases"].append(a)
        self._index = None
        return eid

    def _name_index(self):
        if getattr(self, "_index", None) is None:
            idx, firsts, lasts = {}, {}, {}
            merged = {eid: self.canonical(eid) for eid, e in self.entities.items() if e.get("merged_into")}
            for eid, e in self.entities.items():
                if eid in merged:  # its names live on as aliases of the entity it was merged into
                    continue
                names = [e["name"]] + e.get("aliases", [])
                for n in names:
                    idx[norm(n)] = eid
                    idx[norm(re.sub(r"^the ", "", n, flags=re.I))] = eid
                parts = re.sub(r"^(the|inspector|captain|lt\.?|sister|brother|old|mother|father) ", "", e["name"], flags=re.I).split()
                if e.get("type") == "npc" and len(parts) >= 2:
                    firsts.setdefault(norm(parts[0]), set()).add(eid)
                    lasts.setdefault(norm(parts[-1]), set()).add(eid)
                idx[eid] = eid
            for d in (firsts, lasts):
                for k, v in d.items():
                    if len(v) == 1 and k not in idx and len(k) > 2:
                        idx[k] = next(iter(v))
            for eid, into in merged.items():
                idx[eid] = into
            pc_ents = {str(e.get("blades_id"))[11:]: eid for eid, e in self.entities.items()
                       if str(e.get("blades_id") or "").startswith("characters.")}
            for pc in PCS:  # PC names never resolve to an NPC entity (a PC's own entity, if it has one, wins)
                idx[pc] = pc_ents.get(pc, pc)
            self._index = idx
        return self._index

    def resolve(self, name: str) -> str | None:
        if not name:
            return None
        n = norm(name)
        idx = self._name_index()
        if n in idx:
            return idx[n]
        n2 = norm(re.sub(r"^(the|inspector|captain) ", "", name, flags=re.I))
        if n2 in idx:
            return idx[n2]
        s = slug(name)
        return self.canonical(s) if s in self.entities else None

    # ---------- curation: merge / hide / retype / rename (each also appends a `lore_edit` event fact) ----------
    def canonical(self, eid: str) -> str:
        """The entity an id stands for now: follows `merged_into` (marr -> old_marr)."""
        seen = set()
        while eid in self.entities and self.entities[eid].get("merged_into") and eid not in seen:
            seen.add(eid)
            eid = self.entities[eid]["merged_into"]
        return eid

    def members(self, eid: str) -> set[str]:
        """eid and every entity merged into it (directly or through a chain)."""
        eid = self.canonical(eid)
        return {eid} | {x for x, e in self.entities.items() if e.get("merged_into") and self.canonical(x) == eid}

    def _need(self, eid: str) -> str:
        if eid not in self.entities:
            hit = self.resolve(eid)
            if not hit or hit not in self.entities:
                raise KeyError(f"no lore entity '{eid}'")
            eid = hit
        return eid

    def _edit(self, eid: str, what: str, source: str = "") -> dict | None:
        return self.add_fact(eid, "lore_edit", what, kind="event", origin="manual", source=source or "lore",
                             dedupe=False)

    def merge(self, src: str, dst: str, source: str = "") -> dict:
        """src becomes an alias of dst: its name and aliases join dst's, its facts point at dst (each keeps
        `merged_from`), src stays in entities.json with `merged_into` so old ids and assets still resolve."""
        src, dst = self._need(src), self._need(dst)
        src, dst = self.canonical(src), self.canonical(dst)
        if src == dst:
            raise ValueError(f"'{src}' is already '{dst}'")
        es, ed = self.entities[src], self.entities[dst]
        added = []
        for n in [es.get("name")] + list(es.get("aliases") or []):
            if n and n != ed.get("name") and n not in ed.setdefault("aliases", []):
                ed["aliases"].append(n)
                added.append(n)
        if es.get("blades_id") and not ed.get("blades_id"):
            ed["blades_id"] = es["blades_id"]
        es["merged_into"] = dst
        moved = 0
        for f in self.facts:
            if f.get("entity") == src:
                f["merged_from"] = f.get("merged_from") or src
                f["entity"] = dst
                moved += 1
            if f.get("obj") == src:
                f["obj"] = dst
        self._edit(dst, f"merged {src} ({es.get('name')}) into {dst}", source)
        self._index = None
        return {"from": src, "into": dst, "aliases_added": added, "facts_moved": moved}

    def hide(self, eid: str, reason: str = "", source: str = "", hidden: bool = True) -> str:
        """Hidden entities drop out of character lists and the dashboard; they still resolve (recall, lore who)."""
        eid = self.canonical(self._need(eid))
        e = self.entities[eid]
        if hidden:
            e["hidden"] = True
            if reason:
                e["hidden_reason"] = reason
        else:
            e.pop("hidden", None)
            e.pop("hidden_reason", None)
        self._edit(eid, ("hidden" + (f": {reason}" if reason else "")) if hidden else "unhidden", source)
        return eid

    def retype(self, eid: str, type_: str, source: str = "") -> tuple[str, str, str]:
        eid = self.canonical(self._need(eid))
        t = slug(type_)
        t = TYPE_ALIASES.get(t, t)
        if not t:
            raise ValueError("retype needs a type (person, faction, place, spirit, ...)")
        old = self.entities[eid].get("type") or ""
        self.entities[eid]["type"] = t
        self._edit(eid, f"retyped {old or '?'} -> {t}", source)
        self._index = None
        return eid, old, t

    def rename(self, eid: str, name: str, source: str = "") -> tuple[str, str, str]:
        """New display name; the id stays and the old name becomes an alias."""
        eid = self.canonical(self._need(eid))
        name = (name or "").strip()
        if not name:
            raise ValueError("rename needs a name")
        e = self.entities[eid]
        old = e.get("name") or eid
        al = e.setdefault("aliases", [])
        if old != name and old not in al:
            al.append(old)
        if name in al:
            al.remove(name)
        e["name"] = name
        self._edit(eid, f"renamed {old} -> {name}", source)
        self._index = None
        return eid, old, name

    def find_mentions(self, text: str, limit: int = 30) -> list[str]:
        """entity ids named in free text, in order of first mention"""
        idx = self._name_index()
        low = " " + re.sub(r"[^a-z0-9' ]+", " ", re.sub(r"'s\b", "", text.lower())).replace("'", "") + " "
        spans = []
        for key, eid in idx.items():
            if len(key) < 3 or key == eid and "_" in key:
                continue
            k = " " + key + " "
            start = low.find(k)
            while start >= 0:
                spans.append((start + 1, start + len(k) - 1, eid))
                start = low.find(k, start + 1)
        # longest match wins; shorter matches inside a taken span are dropped ("Tallow Mill" is not "Hilde Tallow")
        spans.sort(key=lambda x: (-(x[1] - x[0]), x[0]))
        taken, hits = [], {}
        for a_, b_, eid in spans:
            if any(a_ < tb and ta < b_ for ta, tb in taken):
                continue
            taken.append((a_, b_))
            if eid not in hits or a_ < hits[eid]:
                hits[eid] = a_
        return [e for e, _ in sorted(hits.items(), key=lambda x: x[1])][:limit]

    def name(self, eid: str) -> str:
        if eid in PCS:
            return PCS[eid]
        return self.entities.get(eid, {}).get("name", eid)

    # ---------- facts ----------
    @property
    def facts(self) -> list[dict]:
        if self._facts is None:
            t = self.read("facts.jsonl")
            self._facts = [json.loads(l) for l in t.splitlines() if l.strip()] if t is not None else []
        return self._facts

    def save_facts(self):
        self.write("facts.jsonl", "".join(json.dumps(f, ensure_ascii=False) + "\n" for f in self.facts))

    def next_id(self) -> str:
        n = max([int(f["id"][1:]) for f in self.facts if f["id"][1:].isdigit()] or [0]) + 1
        return f"F{n}"

    def add_fact(self, entity: str, attr: str, value: str, kind: str = "trait", session: int | None = None,
                 source: str = "", origin: str = "manual", obj: str | None = None, quote: str = "",
                 retcon: bool = False, dedupe: bool = True) -> dict | None:
        attr = ATTR_ALIASES.get(attr.lower().strip(), attr.lower().strip().replace(" ", "_"))
        entity = self.canonical(entity) if entity else entity  # a merged id writes to the entity it became
        if kind == "trait" and attr == "mark":
            kind = "mark"
        f = dict(id=self.next_id(), entity=entity, attr=attr, value=str(value).strip(), kind=kind, obj=obj,
                 session=session, source=source, origin=origin, quote=quote[:300], retcon=bool(retcon),
                 status="claim" if kind == "claim" else "current", superseded_by=None)
        if dedupe:
            for g in self.facts:
                if g["entity"] == entity and g["attr"] == attr and norm(g["value"]) == norm(f["value"]) and g["kind"] == kind:
                    if session and (g.get("session") or 0) < session and attr in SINGLE:
                        g["session"] = session  # restated later: still current
                    return None
        self.facts.append(f)
        return f

    def recompute(self) -> list[dict]:
        """Apply supersession for single-valued attributes; return conflicts."""
        groups = {}
        for f in self.facts:
            if f["kind"] in ("trait", "status") and f["attr"] in SINGLE and f["status"] != "rejected":
                groups.setdefault((f["entity"], f["attr"]), []).append(f)
        conflicts = []
        for (ent, attr), fs in groups.items():
            fs.sort(key=lambda f: (f.get("retcon", False) and 1 or 0, f.get("session") or 0, int(f["id"][1:]) if f["id"][1:].isdigit() else 0))
            # retcons always win; then later session wins
            fs.sort(key=lambda f: (f.get("session") or 0) + (1000 if f.get("retcon") else 0) + (2000 if f.get("origin") == "blades" else 0)
                    + (4000 if attr == "pronouns" and f.get("origin") == "manual" else 0))  # `lore add X pronouns` wins
            top = fs[-1]
            for f in fs:
                if f is top:
                    f["status"] = "current"; f["superseded_by"] = None
                elif norm(f["value"]) != norm(top["value"]):
                    f["status"] = "superseded"; f["superseded_by"] = top["id"]
                else:
                    f["status"] = "current"
            same = [f for f in fs if f is not top and (f.get("session") or 0) == (top.get("session") or 0)
                    and not top.get("retcon") and norm(f["value"]) != norm(top["value"])]
            if same:
                conflicts.append(dict(entity=ent, attr=attr, values=[(g["value"], g["source"]) for g in same + [top]],
                                      why="same session, different values"))
        # claims vs current facts on the same attribute
        cur = {(f["entity"], f["attr"]): f for f in self.facts if f["status"] == "current" and f["kind"] in ("trait", "status")}
        for f in self.facts:
            if f["kind"] == "claim" and (f["entity"], f["attr"]) in cur and norm(cur[(f["entity"], f["attr"])]["value"]) != norm(f["value"]):
                conflicts.append(dict(entity=f["entity"], attr=f["attr"], values=[(f["value"], f["source"] + " (claim)"),
                                      (cur[(f["entity"], f["attr"])]["value"], cur[(f["entity"], f["attr"])]["source"])],
                                      why="an NPC's claim contradicts the record (possible lie)"))
            if f["kind"] == "claim":
                f["status"] = "claim"
        for f in self.facts:
            if f.get("retcon") and f["status"] == "current":
                old = [g for g in groups.get((f["entity"], f["attr"]), []) if g["superseded_by"] == f["id"]]
                for g in old:
                    conflicts.append(dict(entity=f["entity"], attr=f["attr"], values=[(g["value"], g["source"]), (f["value"], f["source"])],
                                          why="retconned (resolved: newest wins)", resolved=True))
        self.write("conflicts.json", json.dumps(conflicts, indent=0))
        return conflicts

    def about(self, eid: str, include_superseded=False) -> list[dict]:
        return [f for f in self.facts if (f["entity"] == eid or f.get("obj") == eid)
                and (include_superseded or f["status"] not in ("superseded", "rejected"))]

    # ---------- pending ----------
    def pending(self) -> list[dict]:
        t = self.read("pending.jsonl")
        return [json.loads(l) for l in t.splitlines() if l.strip()] if t is not None else []

    def save_pending(self, items: list[dict]):
        self.write("pending.jsonl", "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items))

    # ---------- chunks / FTS ----------
    @property
    def fts(self):
        """chunks(file, session, text): lore/chunks.sqlite, or the lore_chunks_fts table of gamestry.db."""
        return self.space.fts("lore_chunks", self.pre)

    def search_chunks(self, query: str, k: int = 6) -> list[tuple]:
        words = [w for w in re.findall(r"[A-Za-z0-9']+", query) if len(w) > 2 and w.lower() not in STOP]
        if not words:
            return []
        q = " OR ".join(f'"{w}"' for w in words)
        return self.fts.query("file, session, snippet({t}, 2, '[', ']', ' … ', 40), text, bm25({t}) as r",
                              q, "r", k)


STOP = set("the and for are was were with that this what who where when how did does our we you they them their his her she "
           "him its about from into have has had any anything there here then than just like old back way go get got let".split())
