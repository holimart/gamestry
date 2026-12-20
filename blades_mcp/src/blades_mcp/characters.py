"""One face and one voice per character (docs/EXPLORE-character-identity.md §3.3, §4).

Unified model: a character is a lore entity (key = the entity id, a stable slug of the full name: `lady_vanna_strell`,
`marisol_teve` for the PC Ash). Names, aliases and pronouns are fields; PCs get an entity too (type `pc`,
`blades_id: characters.<pc id>`, the PC's short name as an alias), so "Ash", "Marisol Teve" and "marisol_teve" all
resolve to the same character. Descriptive facts stay in lore/facts.jsonl (appearance attrs below compose the
identity prompt; the `voice` fact is the voice described in words).

Assets: lore/assets.jsonl, append-only (SQLite: table `character_asset`). Every row is a full record
    {aid, entity, kind, version, status, file, sha256, params{prompt, model, seed, refs, spec, ...}, job_id, ts, supersedes}
kind: portrait | reference | sheet | voice | voice_spec | leitmotif;  status: draft | approved | retired.
A later row of the same aid replaces the earlier one (approve / retire append a row). Current = the most recently
approved asset per (entity, kind). Files live under <campaign>/media/characters/<entity>/<kind>-v<n>.<ext>; `file` is
relative to the campaign media dir.

avis (C5 in docs/CONTRACTS-voice-table.md): portraits are job kind `character`; voices go through POST /v1/voices
{id, spec} (approved preset id = entity id; drafts compile as `<entity>.v<n>`) and POST /v1/voices/preview.
advisory: the voice map {"xtts": {entity id: preset id}} goes to POST /api/tts/voice-map (service token).
Env: BLADES_CHARACTER_MODEL (klein), BLADES_CHARACTER_SIZE (768x1024), BLADES_CHARACTER_N (4),
BLADES_MEDIA_REF_MODEL (klein), BLADES_VOICE_MAP_ENGINE (xtts).
"""
from __future__ import annotations

import base64
import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path
from typing import Any

from . import media as M
from .lore.store import LoreStore, norm, pronoun_for, slug

KINDS = ("portrait", "reference", "sheet", "voice", "voice_spec", "leitmotif")
IMAGE_KINDS = ("portrait", "reference", "sheet")
STATUSES = ("draft", "approved", "retired")
APPEARANCE = ("age", "build", "hair", "eyes", "attire", "mark")
ROSTER_TYPES = ("npc", "pc", "spirit")
# marks an image model misreads: 'one eye' draws a cyclops; say what is missing and that the face is otherwise human
MARK_FIX = [
    (re.compile(r"^\s*(?:has |with |missing |lost )?(?:only )?one[- ]eyed?\s*$|^\s*(?:missing|lost) (?:an|one) eye\s*$", re.I),
     "one eye lost (an empty, scarred eye socket on one side; a normal human face with two eye sockets)"),
    (re.compile(r"^\s*(?:has |with |missing |lost )?(?:only )?one[- ](arm|hand|leg)(?:ed)?\s*$|^\s*(?:missing|lost) (?:an|one|a) (arm|hand|leg)\s*$", re.I),
     None),
]
ASSETS = "lore/assets.jsonl"
MAX_CAST_REFS = 3
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
AUDIO_EXT = {".wav", ".mp3", ".ogg", ".flac", ".m4a"}
AID_RE = re.compile(r"^[a-z0-9_]+\.[a-z_]+\.v\d+$")
PORTRAIT_STYLE = ("character portrait, head and shoulders, plain dark background, Blades in the Dark, Doskvol, "
                  "industrial gothic, oil painting, muted colours, dramatic light: ")
SAMPLE_LINE = "You want something from me, I can tell. In Doskvol, everything has a price. Let's hear yours."


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


class CharacterError(Exception):
    pass


# ====================================================================== the cast of one campaign
class Cast:
    """Characters of one campaign: PCs + NPCs from the state, NPC/PC entities from lore, and their assets."""

    def __init__(self, store, campaign: str):
        from .lore.campaign import lore_dir

        self.store, self.campaign = store, campaign
        self.space = store.space(campaign)
        self.state = store.load(campaign)
        self._lore_dir = lore_dir(store, campaign)
        self._lore: LoreStore | None = None

    # ---------------------------------------------------------------- lore
    @property
    def lore(self) -> LoreStore:
        if self._lore is None:
            self._lore = LoreStore(self._lore_dir)
        return self._lore

    @property
    def media(self) -> Path:
        return self.store.dir(self.campaign) / "media"

    def pcs(self) -> dict:
        return self.state.get("characters") or {}

    @staticmethod
    def pc_full_name(ch: dict) -> str:
        """The PC's full name: the first of alias / name with two or more words, else the name."""
        for n in (ch.get("alias"), ch.get("name")):
            if n and len(str(n).split()) >= 2:
                return str(n).strip()
        return str(ch.get("name") or ch.get("id"))

    def _pc_entity(self, pid: str) -> str | None:
        for eid, e in self.lore.entities.items():
            if e.get("blades_id") == f"characters.{pid}":
                return eid
        return None

    def pc_eid(self, pid: str) -> str:
        return self._pc_entity(pid) or slug(self.pc_full_name(self.pcs()[pid]))

    def _pc_match(self, name: str) -> str | None:
        n = norm(name)
        for pid, ch in self.pcs().items():
            names = {pid, ch.get("name"), ch.get("alias"), self.pc_full_name(ch)}
            if n in {norm(x) for x in names if x} or n == norm(self.pc_eid(pid)):
                return pid
        return None

    def _npc_match(self, name: str) -> str | None:
        n = norm(name)
        for nid, e in (self.state.get("npcs") or {}).items():
            if n in (norm(nid), norm(e.get("name") or ""), norm(slug(e.get("name") or ""))):
                return nid
        return None

    def resolve(self, name: str) -> str | None:
        """Entity id of a character name, alias or id (PCs first, then lore, then state NPCs). No writes."""
        name = (name or "").strip()
        if not name:
            return None
        pid = self._pc_match(name)
        if pid:
            return self.pc_eid(pid)
        eid = self.lore.resolve(name)
        if eid and eid in self.lore.entities:
            return eid
        nid = self._npc_match(name)
        if nid:
            e = (self.state.get("npcs") or {})[nid]
            return self.lore.resolve(e.get("name") or nid) or slug(e.get("name") or nid)
        if slug(name) in self.lore.entities:
            return self.lore.canonical(slug(name))
        return None

    def ensure(self, eid: str) -> str:
        """Make sure the entity exists in lore (a PC or a state NPC gets one on first use)."""
        ents = self.lore.entities
        if eid in ents:
            return self.lore.canonical(eid)
        for pid, ch in self.pcs().items():
            if self.pc_eid(pid) == eid:
                full = self.pc_full_name(ch)
                self.lore.add_entity(full, "pc", aliases=[x for x in (ch.get("name"), ch.get("alias")) if x], eid=eid)
                ents[eid]["blades_id"] = f"characters.{pid}"
                self.lore.save_entities()
                return eid
        for nid, e in (self.state.get("npcs") or {}).items():
            if slug(e.get("name") or nid) == eid:
                self.lore.add_entity(e.get("name") or nid, "npc", eid=eid)
                ents[eid]["blades_id"] = f"npcs.{nid}"
                self.lore.save_entities()
                return eid
        raise CharacterError(f"no character '{eid}'")

    def need(self, name: str) -> str:
        eid = self.resolve(name)
        if not eid:
            raise CharacterError(f"no character named '{name}' (a PC, an NPC in the state, or a lore entity)")
        return eid

    # ---------------------------------------------------------------- facts / identity
    def _state_entry(self, eid: str) -> tuple[str, dict]:
        """('pc'|'npc'|'faction'|'', state record) of an entity (else of an entity merged into it)."""
        got = self._state_entry1(eid)
        if not got[0]:
            for m in sorted(self.lore.members(eid) - {eid}):
                got = self._state_entry1(m)
                if got[0]:
                    break
        return got

    def _state_entry1(self, eid: str) -> tuple[str, dict]:
        bid = (self.lore.entities.get(eid) or {}).get("blades_id") or ""
        for pid, ch in self.pcs().items():
            if bid == f"characters.{pid}" or self.pc_eid(pid) == eid:
                return "pc", ch
        npcs = self.state.get("npcs") or {}
        for nid, e in npcs.items():
            if bid in (f"npcs.{nid}", nid) or slug(e.get("name") or nid) == eid:
                return "npc", e
        facs = self.state.get("factions") or {}
        if bid in facs:
            return "faction", facs[bid]
        return "", {}

    def facts(self, eid: str) -> dict[str, str]:
        """Current single-valued facts of an entity (attr -> value); later facts win."""
        out: dict[str, str] = {}
        for f in self.lore.about(eid):
            if f.get("entity") == eid and f.get("kind") in ("trait", "mark", "status") and f.get("status") == "current":
                if f["attr"] == "mark" and "mark" in out:
                    out["mark"] += "; " + f["value"]
                else:
                    out[f["attr"]] = f["value"]
        return out

    def name_of(self, eid: str) -> str:
        e = self.lore.entities.get(eid)
        if e:
            return e.get("name") or eid
        kind, rec = self._state_entry(eid)
        if kind == "pc":
            return self.pc_full_name(rec)
        return rec.get("name") or eid.replace("_", " ").title()

    def identity(self, eid: str) -> str:
        """The identity prompt: appearance facts (+ role, pronouns, the state's description)."""
        f = self.facts(eid)
        kind, rec = self._state_entry(eid)
        bits = []
        pron = self.pronouns(eid, f, rec) or ""
        who = {"she/her": "a woman", "he/him": "a man", "they/them": "a person"}.get(pron.split(",")[0].strip(), "")
        role = f.get("role") or (rec.get("playbook") and f"{rec.get('heritage') or ''} {rec['playbook']}".strip()) or ""
        lead = ", ".join(x for x in (who, role) if x)
        if lead:
            bits.append(lead)
        for a in APPEARANCE:
            v = f.get(a)
            if not v:
                continue
            if a in ("hair", "eyes") and a not in v.lower():
                v = f"{v} {a}"
            elif a == "age" and re.fullmatch(r"\d+", v):
                v = f"{v} years old"
            elif a == "mark":
                v = "; ".join(clarify_mark(m) for m in v.split("; "))
            bits.append(v)
        desc = rec.get("desc") or ""
        if desc and len(bits) < 3:
            bits.append(re.sub(r"\s*\((?:she|he|they)/\w+\)", "", desc)[:200])
        if f.get("portrait_extra"):  # `lore add <id> portrait_extra "an eyepatch over the missing eye"`
            bits.append(f["portrait_extra"])
        return ", ".join(b for b in bits if b)

    def pronouns(self, eid: str, f: dict | None = None, rec: dict | None = None) -> str | None:
        """The entity's own pronouns: its lore fact, else its part of the state's pronoun string
        ('Pell he/him; Sister Ines she/her' -> she/her for Ines, 'Darmot he/him' -> he/him for Darmot)."""
        f = self.facts(eid) if f is None else f
        if rec is None:
            rec = self._state_entry(eid)[1]
        e = self.lore.entities.get(eid) or {}
        names = [self.name_of(eid), e.get("name"), rec.get("name"), re.sub(r"\s*\(.*?\)", "", rec.get("name") or ""),
                 *(e.get("aliases") or [])]
        for raw in (f.get("pronouns"), rec.get("pronouns")):
            p = pronoun_for(raw, names)
            if p:
                return p
        return None

    # ---------------------------------------------------------------- assets
    def asset_rows(self) -> list[dict]:
        return self.space.asset_rows()

    def assets(self, eid: str | None = None) -> list[dict]:
        """Merged assets (one per aid, the latest row wins) in the order of their latest row; `_order` = that row."""
        merged: dict[str, dict] = {}
        for i, r in enumerate(self.asset_rows()):
            aid = r.get("aid")
            if aid:
                merged[aid] = {**merged.get(aid, {}), **r, "_order": i}
        out = sorted(merged.values(), key=lambda r: r["_order"])
        if eid is None:
            return out
        group = self.lore.members(eid)  # assets of an entity merged into this one are its assets now
        return [r for r in out if r.get("entity") in group]

    def asset(self, aid: str) -> dict:
        for r in self.assets():
            if r["aid"] == aid:
                return r
        raise CharacterError(f"no asset '{aid}'")

    def current(self, eid: str, kind: str) -> dict | None:
        best = None
        for r in self.assets(eid):
            if r.get("kind") == kind and r.get("status") == "approved":
                best = r
        return best

    def next_version(self, eid: str, kind: str) -> int:
        vs = [int(r.get("version") or 0) for r in self.assets(eid) if r.get("kind") == kind]
        return max(vs or [0]) + 1

    def add_asset(self, eid: str, kind: str, file: str | None = None, params: dict | None = None,
                  job_id: str | None = None, status: str = "draft", version: int | None = None) -> dict:
        if kind not in KINDS:
            raise CharacterError(f"asset kind must be one of {', '.join(KINDS)}")
        self.ensure(eid)
        v = version or self.next_version(eid, kind)
        rec = {"aid": f"{eid}.{kind}.v{v}", "entity": eid, "kind": kind, "version": v, "status": status,
               "file": file, "sha256": _sha(self.media / file) if file else None, "params": params or {},
               "job_id": job_id, "ts": _now(), "supersedes": None}
        if status == "approved":
            prev = self.current(eid, kind)
            rec["supersedes"] = prev["aid"] if prev else None
        self.space.append_asset(rec)
        return rec

    def set_status(self, aid: str, status: str) -> dict:
        if status not in STATUSES:
            raise CharacterError(f"status must be one of {STATUSES}")
        r = {k: v for k, v in self.asset(aid).items() if k != "_order"}
        prev = self.current(r["entity"], r["kind"]) if status == "approved" else None
        r.update(status=status, ts=_now(), supersedes=prev["aid"] if prev and prev["aid"] != aid else r.get("supersedes"))
        if r.get("file") and not r.get("sha256"):
            r["sha256"] = _sha(self.media / r["file"])
        self.space.append_asset(r)
        return r

    def char_dir(self, eid: str) -> Path:
        return self.media / "characters" / eid

    def portrait_file(self, eid: str) -> Path | None:
        """Absolute path of the approved portrait (else an approved reference), for reference conditioning."""
        for kind in ("portrait", "reference", "sheet"):
            r = self.current(eid, kind)
            if r and r.get("file") and Path(r["file"]).suffix.lower() in IMAGE_EXT:
                p = self.space.media_file(r["file"])  # materialized from the DB when the cache lacks it
                if p:
                    return p
        return None

    def voice_map(self) -> dict[str, str]:
        """entity id -> preset id of every character with an approved (current) voice."""
        out = {}
        canon = self.lore.canonical
        for eid in sorted({canon(r["entity"]) for r in self.assets() if r.get("kind") == "voice" and r.get("entity")}):
            cur = self.current(eid, "voice")
            if cur:
                preset = (cur.get("params") or {}).get("preset") or cur.get("entity") or eid
                out[eid] = preset
                for m in sorted(self.lore.members(eid) - {eid}):  # an old [[voice:<merged id>]] tag still speaks
                    out[m] = preset
        return out

    # ---------------------------------------------------------------- views
    def entry(self, eid: str) -> dict:
        """One character for lists: id, name, type, pronouns, short desc, portrait + voice availability."""
        eid = self.lore.canonical(eid)
        e = self.lore.entities.get(eid) or {}
        kind, rec = self._state_entry(eid)
        f = self.facts(eid)
        assets = self.assets(eid)
        portrait = self.current(eid, "portrait") or self.current(eid, "reference")
        if not portrait:
            portrait = next((a for a in reversed(assets) if a.get("kind") in IMAGE_KINDS and a.get("status") == "draft"
                             and a.get("file")), None)
        voice = self.current(eid, "voice")
        aliases = list(e.get("aliases") or [])
        if kind == "pc":
            aliases += [x for x in (rec.get("name"), rec.get("alias")) if x and x not in aliases and x != self.name_of(eid)]
        return {"id": eid, "name": self.name_of(eid), "type": "pc" if kind == "pc" else (e.get("type") or kind or "npc"),
                "aliases": aliases, "pronouns": self.pronouns(eid, f, rec), "hidden": bool(e.get("hidden")),
                "desc": rec.get("desc") or rec.get("notes") or f.get("role") or (rec.get("playbook") or ""),
                "portrait": _url(portrait.get("file")) if portrait and portrait.get("file") else None,
                "portrait_status": portrait.get("status") if portrait else None,
                "voice": bool(voice), "assets": len(assets)}

    def roster(self, q: str = "", include_hidden: bool = False) -> list[dict]:
        """PCs, then NPCs (state + lore entities of type npc/pc), then factions that have assets."""
        ids: list[str] = [self.pc_eid(p) for p in self.pcs()]
        for nid, e in (self.state.get("npcs") or {}).items():
            ids.append(self.lore.resolve(e.get("name") or nid) or slug(e.get("name") or nid))
        for eid, e in sorted(self.lore.entities.items(), key=lambda x: x[1].get("name") or x[0]):
            if e.get("type") in ROSTER_TYPES:
                ids.append(eid)
        have = {r.get("entity") for r in self.asset_rows()}
        ids += sorted(e for e in have if e)
        seen, out = set(), []
        qn = norm(q) if q else ""
        for eid in ids:
            eid = self.lore.canonical(eid)  # merged ids show as the entity they became
            if eid in seen:
                continue
            seen.add(eid)
            if (self.lore.entities.get(eid) or {}).get("hidden") and not include_hidden:
                continue
            row = self.entry(eid)
            if qn and qn not in norm(" ".join([row["name"], eid, row["desc"] or ""] + row["aliases"])):
                continue
            out.append(row)
        return out

    def card(self, eid: str) -> dict:
        """Everything about one character: facts, identity prompt, assets (current first), voice, scene media."""
        eid = self.lore.canonical(eid)
        base = self.entry(eid)
        kind, rec = self._state_entry(eid)
        facts = self.facts(eid)
        assets = [{k: v for k, v in a.items() if k != "_order"} for a in self.assets(eid)]
        for a in assets:
            a["url"] = _url(a["file"]) if a.get("file") else None
            sample = (a.get("params") or {}).get("sample")
            a["sample_url"] = _url(sample) if sample and self.space.media_file(sample) else None
        current = {k: self.current(eid, k) for k in KINDS}
        current = {k: v["aid"] for k, v in current.items() if v}
        voice = self.current(eid, "voice")
        scene_media = []
        group = self.lore.members(eid)
        for ref, m in M.read_index(self.media).items():
            if group & set(m.get("cast") or []) and m.get("status") == "ready" and m.get("file"):
                scene_media.append({"ref": ref, "kind": m.get("kind"), "caption": m.get("caption"),
                                    "url": _url(m["file"])})
        return {**base, "facts": facts, "identity": self.identity(eid), "voice_desc": facts.get("voice"),
                "playbook": rec.get("playbook") if kind == "pc" else None, "assets": assets, "current": current,
                "voice_preset": ((voice.get("params") or {}).get("preset") or eid) if voice else None,
                "scene_media": scene_media}


# ====================================================================== entity index (advisory page decorators)
# advisory serves the campaign media dir as /media/campaign/ (voicetable.py ADVISORY_MEDIA_DIRS "campaign=...")
ADVISORY_MEDIA_URL = "/media/campaign/"


def _index_names(names: list[str]) -> list[str]:
    """Names the book view may match: whole words, case-sensitive, so each needs a capital letter (a lowercase
    alias would hit ordinary words) and two or more characters."""
    out: list[str] = []
    for n in names:
        n = re.sub(r"\s+", " ", str(n or "")).strip()
        if len(n) >= 2 and any(ch.isupper() for ch in n) and n not in out:
            out.append(n)
    return out


def entity_index(store, campaign: str, url_prefix: str = ADVISORY_MEDIA_URL) -> list[dict]:
    """The characters with an APPROVED portrait (else an approved reference image), for advisory's book view:
    [{id, name, names, image, type, pronouns}]. Hidden characters and drafts are left out; a name two characters
    share is dropped from both (the page would guess). The image file is materialized from the DB if needed,
    so advisory's /media/campaign/ route can serve it."""
    cast = Cast(store, campaign)
    rows: list[dict] = []
    for c in cast.roster():
        eid = c["id"]
        cur = next((r for r in (cast.current(eid, "portrait"), cast.current(eid, "reference"))
                    if r and r.get("file") and Path(r["file"]).suffix.lower() in IMAGE_EXT), None)
        if not cur or not cast.space.media_file(cur["file"]):
            continue
        rows.append({"id": eid, "name": c["name"], "names": _index_names([c["name"], *c.get("aliases", [])]),
                     "image": url_prefix + "/".join(urllib.parse.quote(x) for x in cur["file"].split("/")),
                     "type": c["type"], "pronouns": c.get("pronouns")})
    owners: dict[str, set[str]] = {}
    for r in rows:
        for n in r["names"]:
            owners.setdefault(n, set()).add(r["id"])
    for r in rows:
        r["names"] = [n for n in r["names"] if len(owners[n]) == 1]
    return rows


def clarify_mark(mark: str) -> str:
    """A mark fact as an image prompt reads it unambiguously ('one eye' -> one eye lost, a normal two-eyed face)."""
    for rx, fixed in MARK_FIX:
        m = rx.match(mark or "")
        if m:
            if fixed:
                return fixed
            limb = next(g for g in m.groups() if g)
            return f"missing one {limb.lower()} (an amputee; the other {limb.lower()} normal)"
    return mark


def _sha(p: Path) -> str | None:
    try:
        return hashlib.sha256(p.read_bytes()).hexdigest()  # raw-io: media bytes
    except OSError:
        return None


def _url(rel: str) -> str:
    return "/media/" + "/".join(urllib.parse.quote(x) for x in rel.split("/"))


def render_card(c: dict) -> str:
    lines = [f"{c['name']} ({c['type']}, id {c['id']})" + (f" · {c['pronouns']}" if c.get("pronouns") else "")
             + (" · hidden" if c.get("hidden") else "")]
    if c.get("aliases"):
        lines.append("aka: " + ", ".join(c["aliases"]))
    if c.get("desc"):
        lines.append(c["desc"])
    if c.get("facts"):
        lines.append("facts: " + "; ".join(f"{k}: {v}" for k, v in c["facts"].items()))
    lines.append("identity prompt: " + (c.get("identity") or "(no appearance facts yet: add hair/eyes/build/attire/age"
                                                              "/mark with `lore` facts)"))
    if c.get("voice_desc"):
        lines.append("voice (described): " + c["voice_desc"])
    lines.append("voice: " + (f"preset {c['voice_preset']}" if c.get("voice_preset") else "none approved"))
    if c.get("assets"):
        lines.append("assets:")
        for a in c["assets"]:
            mark = " *current*" if c["current"].get(a["kind"]) == a["aid"] else ""
            lines.append(f"  {a['aid']}  {a['status']}{mark}  {a.get('file') or ''}")
    else:
        lines.append("assets: none (character portrait <name> / character voice <name> --like ...)")
    return "\n".join(lines)


# ====================================================================== portraits
def portrait_prompt(cast: Cast, eid: str, extra: str = "") -> str:
    style = (cast.state.get("config") or {}).get("portrait_style") or PORTRAIT_STYLE
    ident = cast.identity(eid)
    who = cast.name_of(eid)
    return (style + who + (f", {ident}" if ident else "") + (f", {extra.strip()}" if extra and extra.strip() else ""))


def request_portrait(store, campaign: str, name: str, n: int | None = None, extra: str = "",
                     avis: M.Avis | None = None) -> dict:
    """Post an avis `character` job (N portrait candidates). The watcher records the results as draft assets."""
    try:
        cast = Cast(store, campaign)
        eid = cast.ensure(cast.need(name))
    except CharacterError as e:
        return {"error": str(e)}
    n = max(1, min(int(n or os.environ.get("BLADES_CHARACTER_N", "4")), 8))
    prompt = portrait_prompt(cast, eid, extra)
    out = cast.char_dir(eid)
    out.mkdir(parents=True, exist_ok=True)  # raw-io: media bytes dir
    model = os.environ.get("BLADES_CHARACTER_MODEL", "klein")
    params = {"prompt": prompt, "n": n, "size": os.environ.get("BLADES_CHARACTER_SIZE", "768x1024"),
              "negative": "text, watermark, signature, modern clothing, multiple people",
              "seed": zlib.crc32(eid.encode()) % 100000}
    avis = avis or M.Avis()
    try:
        job = avis.submit("character", params, str(out.resolve()), model=model, group=f"character-{eid}")
    except M.MediaError as e:
        return {"error": f"portrait unavailable: avis serve at {avis.url} {e}"}
    ref = str(job.get("id") or "")
    if not M.REF_RE.match(ref):
        return {"error": f"portrait unavailable: avis returned no usable job id ({job})"}
    caption = f"{cast.name_of(eid)}: portrait candidates"
    M.append_index(store, campaign, {"ref": ref, "kind": "character", "status": "pending", "caption": caption,
                                     "prompt": prompt, "model": model, "entity": eid, "asset_kind": "portrait",
                                     "seed": params["seed"], "n": n})
    note = M.post_event({"ref": ref, "kind": "image", "status": "pending", "caption": caption})
    r = {"entity": eid, "ref": ref, "n": n, "prompt": prompt, "markdown": M.placeholder("image", ref, caption)}
    if note:
        r["note"] = note
    return r


def record_job(media: Path, known: dict, job: dict) -> list[dict]:
    """A finished `character` job: move its files to characters/<entity>/<kind>-v<n>.<ext> and record draft assets.
    -> the asset rows written (empty when no file is under the media dir)."""
    from .storage import space_for_dir

    eid = known.get("entity")
    kind = known.get("asset_kind") or "portrait"
    if not eid:
        return []
    sp = space_for_dir(Path(media).parent)
    rows = [r for r in sp.asset_rows() if r.get("entity") == eid and r.get("kind") == kind]
    if any(r.get("job_id") == known.get("ref") for r in rows):
        return []  # recorded already
    v = max([int(r.get("version") or 0) for r in rows] or [0])
    out = []
    root = Path(media).resolve()
    dest_dir = root / "characters" / eid
    for i, f in enumerate(job.get("files") or []):
        src = Path(f).resolve()
        try:
            src.relative_to(root)
        except ValueError:
            continue
        if not src.is_file() or src.suffix.lower() not in IMAGE_EXT:  # raw-io: media bytes
            continue
        v += 1
        dest_dir.mkdir(parents=True, exist_ok=True)  # raw-io: media bytes dir
        dest = dest_dir / f"{kind}-v{v}{src.suffix.lower()}"
        if src != dest:
            os.replace(src, dest)  # raw-io: media bytes (rename the avis output)
        rel = dest.relative_to(root).as_posix()
        sp.media_ingest(rel)  # the bytes into the campaign store (SQLite: the DB; files: the file is the store)
        rec = {"aid": f"{eid}.{kind}.v{v}", "entity": eid, "kind": kind, "version": v, "status": "draft",
               "file": rel, "sha256": _sha(dest),
               "params": {"prompt": known.get("prompt"), "model": known.get("model") or job.get("model"),
                          "seed": (known.get("seed") + i) if isinstance(known.get("seed"), int) else None,
                          "refs": known.get("refs") or []},
               "job_id": known.get("ref"), "ts": _now(), "supersedes": None}
        sp.append_asset(rec)
        out.append(rec)
    return out


def upload(store, campaign: str, name: str, file: str, kind: str = "reference", approve: bool = False) -> dict:
    """Copy a file (an image, a reference wav, a leitmotif clip) into media/characters/<entity>/ as an asset."""
    cast = Cast(store, campaign)
    eid = cast.ensure(cast.need(name))
    if kind not in KINDS or kind == "voice":
        raise CharacterError(f"upload kind must be one of {', '.join(k for k in KINDS if k != 'voice')}")
    src = Path(file).expanduser()
    if not src.is_file():  # raw-io: an uploaded file
        raise CharacterError(f"no file {file}")
    ext = src.suffix.lower()
    if ext not in IMAGE_EXT | AUDIO_EXT | {".json"}:
        raise CharacterError(f"unsupported file type {ext or '(none)'}")
    v = cast.next_version(eid, kind)
    d = cast.char_dir(eid)
    d.mkdir(parents=True, exist_ok=True)  # raw-io: media bytes dir
    dest = d / f"{kind}-v{v}{ext}"
    shutil.copyfile(src, dest)  # raw-io: media bytes (upload)
    rel = dest.relative_to(cast.media).as_posix()
    cast.space.media_ingest(rel)
    rec = cast.add_asset(eid, kind, rel, {"source": src.name}, status="approved" if approve else "draft", version=v)
    return rec


# ====================================================================== voices
# avis voice effects (avis/voices.py fx_chain, contract C5): exactly these keys, validated here with avis's ranges so
# a bad knob fails at the table, not at compile time. CLI: --fx pitch_st=-2,room=small,filters=ghost+radio,
# eq=200:-3:1+3000:2 (bands f:g[:q]), bass_db=3, treble_db=-2, reverb=60:0.3 (delay_ms:decay), volume_db=-1.
FX_KEYS = {"pitch_st": "pitch_st", "pitch": "pitch_st", "eq": "eq", "bass_db": "bass_db", "bass": "bass_db",
           "treble_db": "treble_db", "treble": "treble_db", "filters": "filters", "filter": "filters", "room": "room",
           "reverb": "reverb", "volume_db": "volume_db", "volume": "volume_db"}
FX_FILTERS = ("radio", "telephone", "megaphone", "ghost", "giant", "uncanny")
FX_ROOMS = ("none", "small", "medium", "hall", "cave")
FX_RANGES = {"pitch_st": (-12, 12), "bass_db": (-24, 24), "treble_db": (-24, 24), "volume_db": (-30, 20)}
GEN_KEYS = {"temperature": "temperature", "temp": "temperature", "top_k": "top_k", "topk": "top_k", "top_p": "top_p",
            "topp": "top_p", "repetition_penalty": "repetition_penalty", "rep": "repetition_penalty",
            "length_penalty": "length_penalty", "speed": "speed"}
GEN_RANGES = {"temperature": (0.05, 2.0), "top_k": (1, 1000), "top_p": (0.01, 1.0), "repetition_penalty": (0.5, 50.0),
              "length_penalty": (0.1, 10.0), "speed": (0.5, 2.0)}


def _num(v: Any, lo: float, hi: float, what: str) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise CharacterError(f"{what} must be a number (got {v!r})") from None
    if not (lo <= x <= hi) or x != x:
        raise CharacterError(f"{what} must be in {lo:g}..{hi:g} (got {v})")
    return int(x) if x == int(x) and not isinstance(v, float) and "." not in str(v) else x


def _items(text: str | dict | None) -> list[tuple[str, Any]]:
    if not text:
        return []
    if isinstance(text, dict):
        return list(text.items())
    out = []
    for p in str(text).split(","):
        if not p.strip():
            continue
        if "=" not in p:
            raise CharacterError(f"bad knob '{p.strip()}' (use key=value)")
        k, v = p.split("=", 1)
        out.append((k, v.strip()))
    return out


def parse_fx(text: str | dict | None) -> dict:
    """--fx text (or a spec's fx object) -> an avis fx object, validated like avis/voices.py fx_chain."""
    out: dict[str, Any] = {}
    for k, v in _items(text):
        k = str(k).strip().lower()
        if k not in FX_KEYS:
            raise CharacterError(f"unknown knob '{k}' for fx (avis fx: pitch_st, eq, bass_db, treble_db, filters, room, "
                                 "reverb, volume_db)")
        key = FX_KEYS[k]
        if key in FX_RANGES:
            out[key] = _num(v, *FX_RANGES[key], f"fx.{key}")
        elif key == "room":
            r = str(v).strip().lower()
            if r not in FX_ROOMS:
                raise CharacterError(f"fx.room must be one of {', '.join(FX_ROOMS)} (got {v})")
            out["room"] = r
        elif key == "filters":
            names = v if isinstance(v, list) else [x for x in re.split(r"[+|/ ]+", str(v).strip().lower()) if x]
            bad = [n for n in names if n not in FX_FILTERS]
            if bad or not names:
                raise CharacterError(f"unknown fx filter {', '.join(map(str, bad)) or '(none)'} "
                                     f"(have: {', '.join(FX_FILTERS)})")
            out["filters"] = list(dict.fromkeys(out.get("filters", []) + list(names)))
        elif key == "eq":
            bands = v if isinstance(v, list) else [b for b in re.split(r"[+|]", str(v)) if b.strip()]
            parsed = []
            for b in bands:
                if isinstance(b, dict):
                    f, g, q = b.get("f"), b.get("g", 0), b.get("q", 1.0)
                else:
                    bits = [x for x in str(b).split(":")]
                    if len(bits) not in (2, 3):
                        raise CharacterError(f"fx.eq band '{b}' must be f:g or f:g:q (e.g. eq=200:-3:1+3000:2)")
                    f, g, q = bits[0], bits[1], bits[2] if len(bits) == 3 else 1.0
                parsed.append({"f": _num(f, 20, 20000, "fx.eq.f"), "g": _num(g, -24, 24, "fx.eq.g"),
                               "q": _num(q, 0.1, 20, "fx.eq.q")})
            if not parsed or len(parsed) > 10:
                raise CharacterError("fx.eq takes 1..10 bands")
            out["eq"] = parsed
        elif key == "reverb":
            if isinstance(v, dict):
                d, dk = v.get("delay_ms", 60), v.get("decay", 0.3)
            else:
                bits = str(v).split(":")
                if len(bits) != 2:
                    raise CharacterError("fx.reverb is delay_ms:decay (e.g. reverb=60:0.3)")
                d, dk = bits
            out["reverb"] = {"delay_ms": _num(d, 1, 1000, "fx.reverb.delay_ms"),
                             "decay": _num(dk, 0.01, 0.9, "fx.reverb.decay")}
    return out


def parse_gen(text: str | dict | None) -> dict:
    """--gen text (or a spec's gen object) -> XTTS sampling defaults, validated like avis/voices.py GEN."""
    out: dict[str, Any] = {}
    for k, v in _items(text):
        k = str(k).strip().lower()
        if k not in GEN_KEYS:
            raise CharacterError(f"unknown knob '{k}' for gen (known: {', '.join(GEN_RANGES)})")
        key = GEN_KEYS[k]
        x = _num(v, *GEN_RANGES[key], f"gen.{key}")
        out[key] = int(x) if key == "top_k" else float(x)
    return out


def _ref(entry: str, w: float) -> dict:
    e = entry.strip()
    return {"wav": e, "w": w} if e.lower().endswith(".wav") else {"speaker": e, "w": w}


def build_spec(eid: str, like: str | None = None, mix: str | None = None, spec: Any = None, fx: Any = None,
               gen: Any = None, sigma: float | None = None) -> dict:
    """A voice spec (the avis /v1/voices body minus id) from one of --like / --mix / --spec, plus fx and gen."""
    if sum(bool(x) for x in (like, mix, spec)) != 1:
        raise CharacterError("give exactly one of --like \"<speaker>\", --mix \"a:0.6,b:0.4\" or --spec file.json")
    if spec:
        if isinstance(spec, dict):
            out = dict(spec)
        else:
            s = str(spec).strip()
            try:
                out = json.loads(s) if s.startswith("{") else json.loads(Path(s).expanduser().read_text())  # raw-io: a spec file
            except (OSError, ValueError) as e:
                raise CharacterError(f"bad --spec: {e}") from None
        out.pop("id", None)
    elif like:
        out = {"refs": [_ref(like, 1.0)]}
        s = 0.02 if sigma is None else float(sigma)
        if s > 0:  # "like X": a seeded cousin of X, stable per character
            out["noise"] = {"sigma": s, "seed": zlib.crc32(eid.encode()) % 10000}
    else:
        refs = []
        for part in str(mix).split(","):
            if not part.strip():
                continue
            nm, _, w = part.rpartition(":")
            if not nm:
                nm, w = w, "1"
            try:
                wf = float(w)
            except ValueError:
                raise CharacterError(f"bad --mix weight in '{part}' (use name:0.6)") from None
            if wf <= 0:
                raise CharacterError("--mix weights must be > 0")
            refs.append(_ref(nm, wf))
        if len(refs) < 1:
            raise CharacterError("--mix needs at least one speaker")
        out = {"refs": refs}
        if sigma:
            out["noise"] = {"sigma": float(sigma), "seed": zlib.crc32(eid.encode()) % 10000}
    if not (out.get("refs") or (out.get("timbre_refs") and out.get("delivery_refs"))):
        raise CharacterError("a voice spec needs refs (or timbre_refs + delivery_refs)")
    out["fx"] = {**parse_fx(out.get("fx")), **parse_fx(fx)}
    out["gen"] = {**parse_gen(out.get("gen")), **parse_gen(gen)}
    for k in ("fx", "gen"):
        if not out[k]:
            out.pop(k)
    return out


def _http_raw(method: str, url: str, body: Any, headers: dict, timeout: float = 120.0) -> tuple[str, bytes]:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method=method,
                                 headers={"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.headers.get("Content-Type", ""), r.read()
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read() or b"{}").get("error") or e.reason
        except (ValueError, AttributeError):
            msg = e.reason
        raise M.MediaError(f"HTTP {e.code}: {msg}") from None
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise M.MediaError(f"unreachable ({getattr(e, 'reason', e)})") from None


def compile_voice(avis: M.Avis, preset: str, spec: dict) -> None:
    M._http("POST", avis.url + "/v1/voices", {"id": preset, "spec": spec}, avis._h(), timeout=120.0)


def preview(avis: M.Avis, preset: str, text: str, dest: Path) -> None:
    """POST /v1/voices/preview {id, text, lang} -> audio bytes (or JSON {file} / {audio_b64}) written to dest."""
    ctype, raw = _http_raw("POST", avis.url + "/v1/voices/preview", {"id": preset, "text": text, "lang": "en"},
                           avis._h())
    data = raw
    if "json" in ctype or raw[:1] == b"{":
        try:
            d = json.loads(raw)
        except ValueError:
            raise M.MediaError("preview: bad JSON") from None
        if d.get("audio_b64"):
            data = base64.b64decode(d["audio_b64"])
        elif d.get("file"):
            data = Path(d["file"]).read_bytes()  # raw-io: avis preview output
        else:
            raise M.MediaError(f"preview: no audio ({d.get('error') or d})")
    if not data:
        raise M.MediaError("preview: empty audio")
    dest.parent.mkdir(parents=True, exist_ok=True)  # raw-io: media bytes dir
    tmp = dest.with_suffix(".tmp")
    tmp.write_bytes(data)  # raw-io: media bytes (voice sample)
    os.replace(tmp, dest)  # raw-io: media bytes


def set_voice(store, campaign: str, name: str, like: str | None = None, mix: str | None = None, spec: Any = None,
              fx: Any = None, gen: Any = None, sigma: float | None = None, line: str | None = None,
              approve: bool = False, avis: M.Avis | None = None) -> dict:
    """Make a voice for a character: a draft `voice` asset with its spec, compiled by avis as `<entity>.v<n>`, and a
    preview sample (voice-v<n>-sample.wav) to audition before `character approve`."""
    cast = Cast(store, campaign)
    eid = cast.ensure(cast.need(name))
    spec_d = build_spec(eid, like, mix, spec, fx, gen, sigma)
    v = cast.next_version(eid, "voice")
    d = cast.char_dir(eid)
    d.mkdir(parents=True, exist_ok=True)  # raw-io: media bytes dir
    spec_rel = f"characters/{eid}/voice-v{v}.json"
    cast.space.media_put(spec_rel, (json.dumps(spec_d, indent=1) + "\n").encode("utf-8"))
    sample_rel = f"characters/{eid}/voice-v{v}-sample.wav"
    draft = f"{eid}.v{v}"
    params = {"spec": spec_d, "preset": eid, "draft_preset": draft, "sample": sample_rel,
              "line": line or SAMPLE_LINE, "desc": cast.facts(eid).get("voice")}
    out: dict[str, Any] = {"entity": eid, "notes": []}
    avis = avis or M.Avis()
    try:
        compile_voice(avis, draft, spec_d)
        try:
            preview(avis, draft, params["line"], cast.media / sample_rel)
            cast.space.media_ingest(sample_rel)
        except M.MediaError as e:
            out["notes"].append(f"no preview sample: {e}")
    except M.MediaError as e:
        out["notes"].append(f"voice not compiled yet (avis serve at {avis.url} {e}); approve compiles it again")
    rec = cast.add_asset(eid, "voice", spec_rel, params, version=v)
    out["asset"] = rec
    if approve:
        out.update(approve_asset(store, campaign, rec["aid"], avis=avis))
        out["asset"] = cast.asset(rec["aid"])
    return out


def approve_asset(store, campaign: str, aid: str, avis: M.Avis | None = None, advisory: str | None = None) -> dict:
    """Approve an asset (it becomes current for its entity and kind). A voice is compiled as the entity's preset,
    its sample made if missing, and the voice map is pushed to advisory."""
    cast = Cast(store, campaign)
    a = cast.asset(aid)
    notes: list[str] = []
    if a["kind"] == "voice":
        avis = avis or M.Avis()
        p = a.get("params") or {}
        preset = p.get("preset") or a["entity"]
        try:
            compile_voice(avis, preset, p.get("spec") or {})
            sample = p.get("sample")
            if sample and not cast.space.media_file(sample):
                try:
                    preview(avis, preset, p.get("line") or SAMPLE_LINE, cast.media / sample)
                    cast.space.media_ingest(sample)
                except M.MediaError as e:
                    notes.append(f"no preview sample: {e}")
            if p.get("draft_preset") and p["draft_preset"] != preset:
                try:
                    M._http("DELETE", f"{avis.url}/v1/voices/{p['draft_preset']}", headers=avis._h())
                except M.MediaError:
                    pass
        except M.MediaError as e:
            notes.append(f"voice preset not compiled (avis serve at {avis.url} {e}); it is approved here; "
                         "approve it again once avis is up")
    rec = cast.set_status(aid, "approved")
    out: dict[str, Any] = {"approved": aid, "supersedes": rec.get("supersedes"), "notes": notes}
    if a["kind"] == "voice":
        note = push_voice_map(store, campaign, url=advisory)
        if note:
            notes.append(note)
        out["voice_map"] = Cast(store, campaign).voice_map()
    return out


def retire_asset(store, campaign: str, aid: str) -> dict:
    cast = Cast(store, campaign)
    rec = cast.set_status(aid, "retired")
    out = {"retired": aid, "notes": []}
    if rec["kind"] == "voice":
        note = push_voice_map(store, campaign)
        if note:
            out["notes"].append(note)
    return out


def push_voice_map(store, campaign: str, url: str | None = None, token: str | None = None) -> str | None:
    """POST /api/tts/voice-map {"<engine>": {entity id: preset id}} to advisory. -> an error string, or None (sent, or
    no advisory configured)."""
    url = (url if url is not None else M.advisory_url()).rstrip("/")
    if not url:
        return None
    vm = Cast(store, campaign).voice_map()
    token = token if token is not None else os.environ.get("ADVISORY_SERVICE_TOKEN", "")
    engine = os.environ.get("BLADES_VOICE_MAP_ENGINE", "xtts")
    try:
        M._http("POST", url + "/api/tts/voice-map", {engine: vm},
                {"x-advisory-service-token": token} if token else {})
    except M.MediaError as e:
        return f"advisory voice map not delivered: {e}"
    return None


# ====================================================================== cast in scenes
def cast_info(store, campaign: str, names: list[str]) -> tuple[list[dict], list[str]]:
    """([{id, name, identity, portrait (abs path or None), motif}], unknown names)"""
    cast = Cast(store, campaign)
    out, unknown = [], []
    for n in names:
        eid = cast.resolve(n)
        if not eid:
            unknown.append(n)
            continue
        if any(o["id"] == eid for o in out):
            continue
        motif = cast.current(eid, "leitmotif")
        out.append({"id": eid, "name": cast.name_of(eid), "identity": cast.identity(eid),
                    "portrait": cast.portrait_file(eid),
                    "motif": ((motif.get("params") or {}).get("prompt") if motif else None)})
    return out, unknown


def split_cast(cast: Any) -> list[str]:
    if not cast:
        return []
    if isinstance(cast, (list, tuple)):
        return [str(x).strip() for x in cast if str(x).strip()]
    return [x.strip() for x in str(cast).split(",") if x.strip()]
