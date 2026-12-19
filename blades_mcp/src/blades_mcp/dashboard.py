"""Live read-only dashboard: a companion browser page beside the chat (round 13).

    blades dashboard [--port 8777] [--host 127.0.0.1] [--open] [-c CAMPAIGN]

Stdlib HTTP server. GET / = one static page (inline CSS/JS, no CDN); GET /api/snapshot = everything the page shows,
read live from the campaign files (state.json, log.jsonl, transcript.md, recent.json, lore/), with an ETag built
from their mtimes (304 when nothing changed); GET /api/lore?q= = read-only lore search. Characters: GET /api/characters?q=
(PCs + NPCs with their approved portrait / voice), GET /api/character?id=|name= (card: facts, assets, sounds) and
GET /media/<path> (the campaign media dir, read-only: no traversal, no dotfiles, image/audio/video types only, Range
for audio). No write endpoints.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .store import PLACEHOLDER_PREFIX, CampaignStore

OUTCOME = {"crit": "critical", "success": "success", "partial": "partial", "fail": "failure"}
FEED_N = 25
SKIP_EVENTS = {"journal", "journal_fill", "campaign_created", "overwrite", "narration_skipped"}


# ------------------------------------------------------------------ change detection
def watched_files(store: CampaignStore, name: str) -> list[str]:
    """Campaign files (paths relative to the campaign) whose change refreshes the dashboard."""
    sp = store.space(name)
    files = ["state.json", "log.jsonl", "transcript.md", "recent.json"]
    files += [r for r in sp.files("lore/") if r.count("/") == 1]
    files += ["narration/HEAD", "canon/ledger.jsonl"]  # round 14: canon panels
    return files


def version(store: CampaignStore, name: str) -> str:
    """Cheap change token: mtimes + sizes (files) or versions (SQLite) of the campaign files (no content read)."""
    h = hashlib.sha1(name.encode())
    sp = store.space(name)
    for rel in watched_files(store, name):
        h.update(f"{rel.rsplit('/', 1)[-1]}:{sp.stamp(rel)};".encode())
    return h.hexdigest()[:16]


# ------------------------------------------------------------------ snapshot pieces
def _d(dice: Any) -> str:
    return "[" + ",".join(str(x) for x in (dice or [])) + "]"


def event_line(e: dict, chars: dict) -> str | None:
    """One human line per log event (rolls in the 🎲 player-line style)."""
    t = e.get("type")
    if t in SKIP_EVENTS:
        return None

    def nm(cid: Any) -> str:
        c = chars.get(cid) if isinstance(cid, str) else None
        return c["name"] if c else str(cid or "").replace("_", " ").title()
    r = e.get("reason") or ""
    dice = e.get("dice")
    if t == "action_roll":
        res = max(dice) if dice and e.get("pool", 1) > 0 else (min(dice) if dice else "?")
        return (f"\U0001F3B2 {nm(e.get('character'))} · {str(e.get('action')).title()} {e.get('pool')}d "
                f"({e.get('position')}/{e.get('effect')}) {_d(dice)} → {res} {OUTCOME.get(e.get('outcome'), e.get('outcome'))}"
                + (f" — {r}" if r else ""))
    if t == "scene":  # voice table: a scene opened (art / music requested)
        return "\u2767 Scene: " + str(e.get("title") or "") + ("".join(
            f" · {k} {e[k]!r}" for k in ("art", "music") if e.get(k)))
    if t == "amend_roll":
        return f"\U0001F3B2 {nm(e.get('character'))} {e.get('mode', '').replace('_', ' ')} → {_d(dice)} {OUTCOME.get(e.get('outcome'), '')}"
    if t == "resist_roll":
        return (f"\U0001F3B2 {nm(e.get('character'))} resists with {str(e.get('attribute')).title()} {_d(dice)} → "
                f"{e.get('stress_cost')} stress — {r}")
    if t == "resist":
        return f"\U0001F6E1 {nm(e.get('character'))} resists with {e.get('ability') or e.get('armor')} armor — {r}"
    if t == "fortune_roll":
        return f"\U0001F3B2 Fortune {e.get('pool')}d {_d(dice)} → {OUTCOME.get(e.get('outcome'), '')} — {r}"
    if t == "engagement_roll":
        return f"\U0001F3B2 Engagement {e.get('pool')}d {_d(dice)} → {e.get('position')} start — {r}"
    if t == "entanglement":
        return f"\U0001F3B2 Entanglement {_d(dice)} → {' / '.join(e.get('options') or [])}"
    if t in ("indulge", "project", "acquire", "recover", "reduce_heat", "train", "long_term_project"):
        bits = f" {_d(dice)}" if dice else ""
        extra = f" cleared {e['cleared']}" if "cleared" in e else f" +{e['ticks']} ticks" if "ticks" in e else ""
        return f"\U0001F3B2 {nm(e.get('character'))} · {t.replace('_', ' ')}{bits}{extra}"
    if t == "stress":
        return f"{nm(e.get('character'))} stress {e.get('old')} → {e.get('new')} ({r})"
    if t == "trauma":
        return f"⚠ {nm(e.get('character'))} takes trauma ({e.get('trauma')})"
    if t == "harm":
        return f"⚔ {nm(e.get('character'))} harm L{e.get('level')}: {e.get('description') or r}"
    if t == "consequence_pending":
        return f"⏳ Consequence {e.get('id')} for {nm(e.get('character'))}: {r}"
    if t == "consequence_accepted":
        return f"{nm(e.get('character'))} accepts {e.get('id')}"
    if t == "consequence_protect":
        return f"\U0001F6E1 {nm(e.get('to'))} protects {e.get('frm')} ({e.get('id')})"
    if t == "clock_tick":
        return f"◔ Clock {str(e.get('clock')).replace('_', ' ')} +{e.get('delta')} → {e.get('filled')} ({r})"
    if t == "clock_created":
        return (f"○ New clock {str(e.get('clock')).replace('_', ' ')} {e.get('filled') or 0}/{e.get('size')}"
                + (f" ({e['scope']})" if e.get("scope") else ""))
    if t == "clock_archived":
        return f"▣ Clock {str(e.get('clock')).replace('_', ' ')} archived ({e.get('why') or r})"
    if t == "clock_restored":
        return f"◔ Clock {str(e.get('clock')).replace('_', ' ')} restored"
    if t == "scene_end":
        return "— Scene ends" + (f": {e.get('summary')}" if e.get("summary") else "")
    if t == "payoff":
        return f"\U0001F4B0 Payoff: +{e.get('coin')} coin, +{e.get('rep')} rep, heat {e.get('heat')} — {r}"
    if t == "xp":
        return f"★ {nm(e.get('character'))} +{e.get('delta')} {e.get('track')} XP ({e.get('now')})"
    if t == "crew_xp":
        return f"★ Crew +{e.get('delta')} XP ({e.get('now')})"
    if t == "flashback":
        return f"↺ Flashback ({nm(e.get('character'))}, {e.get('stress')} stress): {r}"
    if t == "declare_item":
        return f"{nm(e.get('character'))} carries {e.get('item')} ({e.get('load')})"
    if t == "adjust":
        return f"{e.get('target')} {e.get('field')} {e.get('old')} → {e.get('new')} ({r})"
    if t in ("fact", "npc", "place"):
        return f"✎ {e.get('subject')}: {e.get('text')}"
    if t == "faction":
        if e.get("old") != e.get("new"):
            return f"⚑ {e.get('name')} status {e.get('old')} → {e.get('new')}"
        return None
    if t == "thread":
        return f"☰ Thread {e.get('id')} {e.get('op')}: {e.get('text')}"
    if t == "advance_choice":
        return f"{nm(e.get('character'))} chooses {e.get('choice')} ({e.get('pending')})"
    if t == "session_end":
        return "✦ Session closed"
    return f"{t.replace('_', ' ')}" + (f": {r}" if r else "")


def _text(src: str | Path | None) -> str | None:
    """A file's text (a campaign file through the storage backend, else a plain file), or the text itself."""
    if isinstance(src, Path):
        from .storage import read_path

        t = read_path(src)
        return t.encode("utf-8", "replace").decode("utf-8") if t is not None else None
    return src


def _clocks(st: dict) -> dict:
    """Active clocks (with scope + readable link chips) and the finished ones: completed live + archived (newest
    first). Clocks made before scopes existed count as long."""
    live = st.get("clocks") or {}
    arch = st.get("archived_clocks") or {}
    threads = {t["id"]: t for t in st.get("threads", [])}

    def chip(lid: str) -> str:
        if lid in threads:
            return f"{lid}: {threads[lid].get('text', '')[:40]}"
        c = live.get(lid) or arch.get(lid)
        return c["name"] if c else lid

    def row(c: dict, why: str | None = None) -> dict:
        return {**c, "scope": c.get("scope") or "long", "link_names": [chip(x) for x in c.get("links") or []],
                **({"why": why} if why else {})}
    done = [row(c, "completed") for c in live.values() if c.get("completed")]
    done += [row(c, (c.get("archived") or {}).get("why")) for c in reversed(list(arch.values()))]
    return {"clocks": [row(c) for c in live.values() if not c.get("completed")], "clocks_done": done[:30]}


def events(text: str | Path | None, chars: dict, n: int = FEED_N) -> list[dict]:
    text = _text(text)
    if text is None:
        return []
    lines = text.splitlines()
    out: list[dict] = []
    for i in range(len(lines) - 1, -1, -1):
        try:
            e = json.loads(lines[i])
        except ValueError:
            continue
        text = event_line(e, chars)
        if not text:
            continue
        out.append({"id": i, "seq": e.get("seq"), "ts": e.get("ts"), "type": e.get("type"), "text": text,
                    "auto": list(e.get("auto_applied") or []), "warnings": list(e.get("warnings") or [])})
        if len(out) >= n:
            break
    return out


def story(text: str | Path | None, n: int = 3) -> list[dict]:
    """The last n transcript entries that carry prose (placeholders and dice-only entries skipped)."""
    text = _text(text)
    if text is None:
        return []
    entries, cur = [], None
    for line in text.split("\n"):
        if line.startswith("###"):
            if cur:
                entries.append(cur)
            cur = {"title": re.sub(r"\s*<sub>.*", "", line.lstrip("# ")).strip() or "Scene",
                   "tag": (re.search(r"<sub>\((.*?)\)</sub>", line) or [None, ""])[1], "dice": "", "lines": []}
        elif cur is not None:
            if line.startswith("> "):
                cur["dice"] = line[2:].strip()
            elif line.startswith(PLACEHOLDER_PREFIX) or line.startswith("_("):
                continue
            else:
                cur["lines"].append(line)
    if cur:
        entries.append(cur)
    out = []
    for e in reversed(entries):
        text = "\n".join(e.pop("lines")).strip()
        if text:
            out.append({**e, "text": text})
        if len(out) >= n:
            break
    return out


def _pc(ch: dict, eng: Any, sc: dict | None, dt: dict | None) -> dict:
    cfg = eng.cfg
    ab = eng.special_armor_ability(ch)
    lo = (sc or {}).get("loadout", {}).get(ch["id"]) if sc else None
    items = (lo or {}).get("items", [])
    slot = (dt or {}).get("actions", {}).get(ch["id"]) if dt else None
    return {
        "id": ch["id"], "name": ch["name"], "alias": ch.get("alias"), "playbook": ch.get("playbook"),
        "pronouns": ch.get("pronouns"), "status": ch.get("status"),
        "stress": ch["stress"], "stress_max": cfg["stress_max"], "trauma": ch["trauma"], "trauma_max": cfg["trauma_max"],
        "traumas": ch.get("traumas", []), "harm": ch.get("harm", {}), "healing": ch.get("healing", 0),
        "armor": ch.get("armor", {}), "special": ab, "xp": ch.get("xp", {}), "xp_max": cfg["xp_track"],
        "vice": ch.get("vice"), "actions": ch.get("actions", {}), "abilities": [a.get("name") for a in ch.get("abilities", [])],
        "friend": ch.get("friend"), "rival": ch.get("rival"), "stash": ch.get("stash", 0),
        "load": ({"load": lo.get("load"), "capacity": lo.get("capacity"), "used": sum(i["load"] for i in items),
                  "items": [f"{i['name']} ({i['load']})" for i in items]} if lo else None),
        "downtime": ({"used": slot["used"], "free": cfg["downtime_free_actions"], "paid": slot.get("paid", 0),
                      "extra_cost": cfg["downtime_extra_action_cost"], "log": slot.get("log", [])} if slot else None),
        "pending": ch.get("pending", []),
        "attrs": [{"name": attr, "rating": sum(1 for a in acts if ch.get("actions", {}).get(a, 0) > 0),
                   "actions": [[a, ch.get("actions", {}).get(a, 0)] for a in acts]}
                  for attr, acts in cfg["attributes"].items()],
    }


def snapshot(store: CampaignStore, name: str) -> dict:
    from .engine import Engine, is_decision_thread
    from .reminders import hooks, reminders

    st = store.load(name)
    eng = Engine(st)
    st = eng.state
    cfg = eng.cfg
    chars = st.get("characters", {})
    sc, dt = st.get("score"), st.get("downtime")
    crew = dict(st.get("crew") or {})
    crew.update(rep_max=cfg.get("rep_track", 12) - crew.get("turf", 0), heat_max=cfg["heat_max"],
                wanted_max=cfg["wanted_max"], xp_max=cfg["crew_xp_track"])
    try:
        rem = reminders(eng, "", limit=8, recent=None)
    except Exception as ex:  # a reminder heuristic must never take the page down
        rem = [f"(reminders unavailable: {ex})"]
    try:
        hk = hooks(eng, "", limit=4, recent=None)
    except Exception:
        hk = []
    waiting = [{"kind": "consequence", "id": p["id"], "who": chars.get(p["character"], {}).get("name", p["character"]),
                "text": p["text"], "harm": p.get("harm"), "types": p.get("types", []),
                "options": [o for o in p.get("options", []) if not o.startswith("If the player's answer")]}
               for p in st.get("pending_consequences", [])]
    for ch in chars.values():
        for p in ch.get("pending", []):
            waiting.append({"kind": p["type"], "who": ch["name"], "text": {
                "trauma": "choose a trauma condition", "overindulge": "pick the overindulge result",
                "advance": f"choose a {p.get('track')} advance"}.get(p["type"], p["type"]),
                "options": p.get("options") or []})
    for p in crew.get("pending", []):
        waiting.append({"kind": "crew_advance", "who": crew.get("name", "Crew"),
                        "text": "crew advance: upgrades or a crew ability", "options": []})
    return {
        "campaign": name, "crew_name": crew.get("name") or name, "phase": st.get("phase"),
        "session": (st.get("session") or {}).get("n", 1), "seq": (st.get("meta") or {}).get("seq", 0),
        "features": {"dashboard_mode": bool(eng.feat.get("dashboard_mode"))},
        "score": ({k: sc.get(k) for k in ("name", "target", "target_tier", "plan_type", "detail", "position", "effect",
                                           "engagement_position", "rolls")} if sc else None),
        "downtime": ({"entanglement_pending": dt.get("entanglement_pending")} if dt else None),
        "pcs": [_pc(ch, eng, sc, dt) for ch in chars.values()],
        "crew": crew,
        **_clocks(st),
        "waiting": waiting,
        "events": events(store.space(name).read_text("log.jsonl", errors="replace"), chars),
        "story": story(store.space(name).read_text("transcript.md", errors="replace")),
        "reminders": rem, "hooks": hk,
        "threads": [{**t, "decision": bool(is_decision_thread(t))} for t in st.get("threads", [])
                    if t.get("status") == "open"],
        "factions": [{"id": k, "name": f["name"], "status": f.get("status", 0), "label": f.get("label"),
                      "pronouns": f.get("pronouns"), "notes": f.get("notes"),
                      "facts": [x.get("text") if isinstance(x, dict) else str(x) for x in f.get("facts", [])]}
                     for k, f in (st.get("factions") or {}).items()],
        "npcs": [{"id": k, "name": n["name"], "pronouns": n.get("pronouns"), "notes": n.get("notes"),
                  "facts": [x.get("text") if isinstance(x, dict) else str(x) for x in n.get("facts", [])]}
                 for k, n in (st.get("npcs") or {}).items()],
        "assets": [a.get("name") for a in st.get("assets", [])],
        "lore": store.space(name).exists("lore/entities.json"),
        "canon": canon_summary(store, name),
        "characters": characters(store, name),
    }


# ------------------------------------------------------------------ round 14: canon (narration log) panels
def _canon(store: CampaignStore, name: str):
    from .canon.ops import Canon

    c = Canon(store.dir(name))
    return c if c.enabled else None


def canon_summary(store: CampaignStore, name: str) -> dict:
    c = _canon(store, name)
    if c is None:
        return {"enabled": False}
    corr = [{"id": e["id"], "kind": e.get("kind"), "text": e.get("text", "")[:400], "refs": e.get("refs") or []}
            for e in c.log.entries if e.get("kind") in ("retcon", "errata")][-30:][::-1]
    return {"enabled": True, "entries": len(c.log.entries), "sessions": len(c.log.sessions()),
            "open_business": [{"lid": i["lid"], "kind": i.get("kind"), "who": i.get("who"), "text": i.get("text"),
                               "refs": i.get("refs") or []} for i in c.ledger.open_items()],
            "corrections": corr}


def _entry(e: dict) -> dict:
    return {"id": e.get("id"), "speaker": e.get("speaker"), "kind": e.get("kind"), "ts": e.get("ts"),
            "text": e.get("text", ""), "refs": e.get("refs") or []}


def canon_recall(store: CampaignStore, name: str, q: str, context: int = 0) -> dict:
    c = _canon(store, name)
    q = (q or "").strip()[:200]
    if c is None or not q:
        return {"q": q, "enabled": c is not None, "hits": [], "corrections": []}
    from .canon.index import Index, _retcon_matches

    hits = Index(c.log).search(q, k=8)
    corr = _retcon_matches(c.log, q, {h["id"] for h in hits})
    out = []
    for h in hits:
        win = c.log.window(h["id"], context, context) if context else []
        out.append({"id": h["id"], "speaker": h["speaker"], "text": h["text"],
                    "corrected_by": [x["id"] for x in c.log.corrections_for(h["id"])],
                    "context": [_entry(w) for w in win if w["id"] != h["id"]]})
    return {"q": q, "enabled": True, "hits": out, "corrections": [_entry(e) for e in corr[:6]]}


def canon_narr(store: CampaignStore, name: str, eid: str, before: int = 2, after: int = 2) -> dict:
    c = _canon(store, name)
    if c is None:
        return {"enabled": False, "entries": []}
    return {"enabled": True, "id": eid, "entries": [{**_entry(e), "corrected_by": [x["id"] for x in
                                                     c.log.corrections_for(e["id"])]}
                                                    for e in c.log.window(eid, max(0, min(before, 20)), max(0, min(after, 20)))]}


def canon_dossier(store: CampaignStore, name: str, who: str) -> dict:
    c = _canon(store, name)
    if c is None:
        return {"enabled": False, "text": ""}
    return {"enabled": True, "name": who, "text": c.dossier((who or "")[:120], budget=5000)}


def lore_search(store: CampaignStore, name: str, q: str) -> dict:
    lore_dir = store.dir(name) / "lore"
    if not store.space(name).exists("lore/entities.json"):
        return {"q": q, "enabled": False, "results": []}
    from .lore import query
    from .lore.store import LoreStore

    st = LoreStore(str(lore_dir))
    q = (q or "").strip()[:200]
    if not q:
        return {"q": q, "enabled": True, "results": []}
    eid = st.resolve(q)
    who = query.dossier(st, eid, 2500, events=8) if eid else ""
    return {"q": q, "enabled": True, "who": who, "results": query.search_facts(st, q, 15)}


# ------------------------------------------------------------------ characters (one face and one voice each)
MEDIA_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
               ".gif": "image/gif", ".wav": "audio/wav", ".mp3": "audio/mpeg", ".ogg": "audio/ogg",
               ".flac": "audio/flac", ".m4a": "audio/mp4", ".mp4": "video/mp4", ".webm": "video/webm"}


def characters(store: CampaignStore, name: str, q: str = "") -> list[dict]:
    from .characters import Cast

    try:
        return Cast(store, name).roster(q)
    except Exception:  # noqa: BLE001 - a broken lore file must not take the page down
        return []


def character_card(store: CampaignStore, name: str, cid: str = "", who: str = "") -> dict:
    from .characters import Cast

    cast = Cast(store, name)
    eid = cid if cid and (cid in cast.lore.entities or any(r["id"] == cid for r in cast.roster())) else \
        cast.resolve(who or cid)
    if not eid:
        return {"found": False, "q": who or cid}
    return {"found": True, **cast.card(eid)}


def media_file(store: CampaignStore, name: str, rel: str) -> Path | None:
    """A file under the campaign media dir, or None (traversal, dotfiles, unknown types, missing)."""
    rel = unquote(rel or "")
    parts = rel.split("/")
    if not rel or "\x00" in rel or "\\" in rel or any(p in ("", ".", "..") or p.startswith(".") for p in parts):
        return None
    root = (store.dir(name) / "media").resolve()
    p = (root / rel).resolve()
    try:
        p.relative_to(root)
    except ValueError:
        return None
    if p.suffix.lower() not in MEDIA_TYPES:
        return None
    if not p.is_file():  # raw-io: media bytes (read-only)
        p = store.space(name).media_file(p.relative_to(root).as_posix())  # SQLite: materialized from the DB
    return p


# ------------------------------------------------------------------ HTTP
def make_handler(store: CampaignStore, name: str):
    class H(BaseHTTPRequestHandler):
        server_version = "blades-dashboard"

        def log_message(self, *a: Any) -> None:  # quiet
            pass

        def _frame_policy(self) -> None:
            fa = os.environ.get("BLADES_DASHBOARD_FRAME_ANCESTORS", "").strip()
            if fa:  # who may frame the dashboard (the voice table's side panel); unset = no header (any)
                self.send_header("Content-Security-Policy", f"frame-ancestors {fa}")

        def _send(self, code: int, body: bytes = b"", ctype: str = "application/json", etag: str | None = None) -> None:
            self.send_response(code)
            self._frame_policy()
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            if etag:
                self.send_header("ETag", f'"{etag}"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body and self.command != "HEAD":
                self.wfile.write(body)

        def do_HEAD(self) -> None:
            self.do_GET()

        def _media(self, rel: str) -> None:
            p = media_file(store, name, rel)
            if p is None:
                return self._send(404, b'{"error": "not found"}')
            data = p.read_bytes()  # raw-io: media bytes (read-only)
            total, code, start, end = len(data), 200, 0, len(data) - 1
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip())
            if m and (m.group(1) or m.group(2)) and total:
                if m.group(1):
                    start, end = int(m.group(1)), min(int(m.group(2) or total - 1), total - 1)
                else:
                    start, end = max(0, total - int(m.group(2))), total - 1
                if start > end or start >= total:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{total}")
                    self.end_headers()
                    return
                code = 206
            body = data[start:end + 1]
            self.send_response(code)
            self.send_header("Content-Type", MEDIA_TYPES[p.suffix.lower()])
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def do_GET(self) -> None:
            u = urlparse(self.path)
            try:
                if u.path in ("/", "/index.html"):
                    return self._send(200, PAGE.encode(), "text/html")
                if u.path == "/api/version":
                    return self._send(200, json.dumps({"version": version(store, name)}).encode())
                if u.path == "/api/snapshot":
                    v = version(store, name)
                    if self.headers.get("If-None-Match", "").strip('"') == v:
                        return self._send(304, etag=v)
                    data = {"version": v, **snapshot(store, name)}
                    return self._send(200, json.dumps(data, ensure_ascii=False).encode(), etag=v)
                qs = parse_qs(u.query)
                if u.path == "/api/recall":
                    ctx = int((qs.get("context") or ["0"])[0] or 0)
                    return self._send(200, json.dumps(canon_recall(store, name, (qs.get("q") or [""])[0],
                                                                   max(0, min(ctx, 5))), ensure_ascii=False).encode())
                if u.path == "/api/narr":
                    b = int((qs.get("before") or ["2"])[0] or 2)
                    a = int((qs.get("after") or ["2"])[0] or 2)
                    return self._send(200, json.dumps(canon_narr(store, name, (qs.get("id") or [""])[0], b, a),
                                                      ensure_ascii=False).encode())
                if u.path == "/api/dossier":
                    return self._send(200, json.dumps(canon_dossier(store, name, (qs.get("name") or [""])[0]),
                                                      ensure_ascii=False).encode())
                if u.path.startswith("/media/"):
                    return self._media(u.path[len("/media/"):])
                if u.path == "/api/characters":
                    return self._send(200, json.dumps({"characters": characters(store, name, (qs.get("q") or [""])[0])},
                                                      ensure_ascii=False).encode())
                if u.path == "/api/character":
                    return self._send(200, json.dumps(character_card(store, name, (qs.get("id") or [""])[0][:120],
                                                                     (qs.get("name") or [""])[0][:120]),
                                                      ensure_ascii=False).encode())
                if u.path == "/api/lore":
                    q = (parse_qs(u.query).get("q") or [""])[0]
                    return self._send(200, json.dumps(lore_search(store, name, q), ensure_ascii=False).encode())
                return self._send(404, b'{"error": "not found"}')
            except Exception as ex:  # keep serving; show the error on the page
                return self._send(500, json.dumps({"error": f"{type(ex).__name__}: {ex}"}).encode())

        def do_POST(self) -> None:  # read-only
            self._send(405, b'{"error": "read-only"}')
        do_PUT = do_DELETE = do_PATCH = do_POST
    return H


def make_server(store: CampaignStore, name: str, host: str = "127.0.0.1", port: int = 8777) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), make_handler(store, name))
    srv.daemon_threads = True
    return srv


def serve(store: CampaignStore, name: str, host: str = "127.0.0.1", port: int = 8777, open_browser: bool = False) -> None:
    srv = make_server(store, name, host, port)
    url = f"http://{host}:{srv.server_address[1]}/"
    print(f"blades dashboard for '{name}' at {url}  (read-only; Ctrl-C to stop)", flush=True)
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


def main(argv: list[str], store: CampaignStore, campaign: str | None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="blades dashboard")
    ap.add_argument("--port", type=int, default=8777)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--open", action="store_true", help="open the page in a browser")
    a = ap.parse_args(argv)
    names = store.list()
    name = campaign or (names[0] if len(names) == 1 else None)
    if not name:
        print(f"dashboard needs one campaign: -c NAME or BLADES_CAMPAIGN (have {names})", file=sys.stderr)
        return 2
    if a.host not in ("127.0.0.1", "localhost", "::1"):
        print(f"warning: serving on {a.host} - anyone who can reach it can read the campaign", file=sys.stderr)
    serve(store, name, a.host, a.port, a.open)
    return 0


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Blades dashboard</title>
<style>
:root{--bg:#0e1114;--panel:#161b20;--panel2:#1c232a;--ink:#d8d2c4;--dim:#8a8f94;--line:#2a333c;--brass:#c9a24a;
--blood:#b3392f;--teal:#3f8f8a;--ghost:#7fb2c9;--warn:#d98e2b;--ok:#6a9f5b}
*{box-sizing:border-box}html,body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.4 Georgia,"Iowan Old Style",serif}
header{display:flex;flex-wrap:wrap;gap:.4rem 1.2rem;align-items:baseline;padding:.6rem 1rem;border-bottom:1px solid var(--line);
background:linear-gradient(#141a1f,#0e1114);position:sticky;top:0;z-index:2}
h1{font-size:1.25rem;margin:0;color:var(--brass);letter-spacing:.04em}
h2{font-size:.78rem;margin:0 0 .45rem;text-transform:uppercase;letter-spacing:.14em;color:var(--dim);font-family:system-ui,sans-serif}
.tag{font:12px system-ui,sans-serif;padding:.1rem .5rem;border:1px solid var(--line);border-radius:9px;color:var(--ink);background:var(--panel2)}
.tag.score{border-color:var(--blood);color:#f0b0a8}.tag.downtime{border-color:var(--teal);color:#9fd6d1}
#status{margin-left:auto;font:11px system-ui,sans-serif;color:var(--dim)}
main{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:.7rem;padding:.7rem}
section{background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:.6rem .7rem;min-width:0}
section.wide{grid-column:span 2}@media(max-width:720px){section.wide{grid-column:span 1}}
#waiting{border-color:var(--warn);box-shadow:0 0 0 1px #d98e2b33 inset}#waiting.empty{border-color:var(--line);box-shadow:none}
.pc h3{margin:0;font-size:1.1rem;color:var(--brass)}.pc .sub{color:var(--dim);font-size:12px;margin-bottom:.35rem}
.bar{display:flex;gap:2px;margin:.15rem 0}.bar i{flex:1;height:11px;background:#262d34;border-radius:2px}
.bar i.on{background:var(--blood)}.bar.xp i{height:7px}.bar.xp i.on{background:var(--ghost)}.bar.good i.on{background:var(--brass)}
.row{display:flex;justify-content:space-between;gap:.5rem;font:12px system-ui,sans-serif;color:var(--dim)}
.row b{color:var(--ink);font-weight:600}
.boxes span{display:inline-block;min-width:16px;height:16px;border:1px solid var(--line);margin-right:3px;border-radius:2px;
font:11px system-ui;padding:0 3px;vertical-align:middle}.boxes span.on{background:var(--blood);border-color:var(--blood);color:#fff}
.harm{display:grid;grid-template-columns:28px 1fr 1fr;gap:2px;font:12px system-ui;margin:.3rem 0}
.harm div{background:#20272e;padding:1px 4px;border-radius:2px;min-height:18px}.harm .lv{color:var(--dim);background:none}
.harm .hit{background:#4a2420;color:#f3c9c2}
.attrs{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin:.4rem 0}.attr .row{border-bottom:1px solid #2a323a}
.act{display:grid;grid-template-columns:1fr auto 22px;gap:4px;font:12px system-ui;align-items:center}.act.zero{color:var(--dim)}
.act b{text-align:right}.dots i{display:inline-block;width:7px;height:7px;border-radius:50%;border:1px solid #6b7680;margin-left:2px}
.dots i.on{background:#d9b25c;border-color:#d9b25c}
.chip{display:inline-block;font:11px system-ui;padding:1px 6px;margin:1px;border-radius:8px;background:var(--panel2);border:1px solid var(--line)}
.chip.ready{border-color:var(--ok);color:#b8dca9}.chip.used{color:var(--dim);text-decoration:line-through}
.feed{list-style:none;margin:0;padding:0;max-height:430px;overflow:auto}.feed li{padding:.25rem 0;border-bottom:1px dotted var(--line)}
.feed li .s{color:var(--dim);font:11px system-ui;margin-left:.3rem}.feed .auto{color:var(--dim);font-size:12px;margin-left:1rem}
.feed .warn{color:var(--warn);font-size:12px;margin-left:1rem}
.flash{animation:fl 2.2s ease-out}@keyframes fl{0%{background:#c9a24a55}100%{background:transparent}}
.clocks{display:flex;flex-wrap:wrap;gap:.6rem}.clock{width:96px;text-align:center;font:11px system-ui}
.clock.frozen{opacity:.5}.clock.done .nm{color:var(--ok)}.clock .nm{display:block;margin-top:2px}
.clockgrp h3{font:11px system-ui;color:var(--dim);margin:.4rem 0 .2rem;text-transform:uppercase;letter-spacing:.05em}
details.done summary{cursor:pointer;font:12px system-ui;color:var(--dim);margin-top:.5rem}
.story article{margin-bottom:.6rem}.story h4{margin:0;color:var(--brass);font-size:.9rem}.story .dice{font:12px system-ui;color:var(--ghost)}
.story p{margin:.25rem 0}
.wait{margin-bottom:.5rem}.wait b{color:var(--warn)}.wait ul{margin:.2rem 0 0;padding-left:1.1rem;font:12px system-ui}
ul.plain{margin:0;padding-left:1.1rem}.thread.decision{color:#f2c46b}
.fac{display:flex;justify-content:space-between;align-items:flex-start;gap:.4rem;padding:2px 0;border-bottom:1px dotted var(--line)}
.st{font:12px system-ui;min-width:28px;text-align:center;border-radius:3px;padding:0 4px}
.st.p{background:#24402a;color:#b8dca9}.st.n{background:#4a2420;color:#f3c9c2}.st.z{background:#262d34}
input[type=search]{width:100%;background:#0f1418;color:var(--ink);border:1px solid var(--line);border-radius:4px;padding:.3rem .5rem;margin-bottom:.4rem}
.small{font:12px system-ui;color:var(--dim)}.err{color:var(--blood)}pre{white-space:pre-wrap;font:12px ui-monospace,monospace;margin:0}
.chars{display:grid;grid-template-columns:repeat(auto-fill,minmax(92px,1fr));gap:.45rem;max-height:330px;overflow:auto}
.ch{cursor:pointer;text-align:center;font:12px system-ui;border:1px solid var(--line);border-radius:5px;padding:4px;background:var(--panel2)}
.ch:hover,.ch.sel{border-color:var(--brass)}.ch .face{width:100%;aspect-ratio:3/4;object-fit:cover;border-radius:3px;background:#0f1418;display:flex;
align-items:center;justify-content:center;font:28px Georgia,serif;color:var(--dim)}.ch .nm{display:block;margin-top:3px;line-height:1.15}
.ch .face.draft{outline:1px dashed var(--warn)}
#chdetail{margin-top:.6rem;border-top:1px solid var(--line);padding-top:.6rem}#chdetail:empty{display:none}
.cd{display:grid;grid-template-columns:minmax(140px,220px) 1fr;gap:.8rem}@media(max-width:720px){.cd{grid-template-columns:1fr}}
.cd .main{width:100%;border-radius:4px;cursor:zoom-in;background:#0f1418}.cd .noface{aspect-ratio:3/4;display:flex;align-items:center;
justify-content:center;border:1px dashed var(--line);color:var(--dim);font:12px system-ui;border-radius:4px;text-align:center;padding:.5rem}
.cd h3{margin:0;color:var(--brass)}.gal{display:flex;flex-wrap:wrap;gap:4px;margin:.4rem 0}.gal figure{margin:0;width:64px;text-align:center}
.gal img{width:64px;height:84px;object-fit:cover;border-radius:3px;cursor:zoom-in;border:1px solid var(--line)}
.gal img.approved{border-color:var(--ok)}.gal img.retired{opacity:.4}.gal figcaption{font:10px system-ui;color:var(--dim)}
.snd{display:flex;align-items:center;gap:.5rem;margin:.25rem 0;font:12px system-ui}.snd audio{height:30px;max-width:260px}
#lb{position:fixed;inset:0;background:#000c;display:flex;align-items:center;justify-content:center;z-index:9;cursor:zoom-out}
#lb[hidden]{display:none}#lb img{max-width:94vw;max-height:88vh;border-radius:4px}#lb div{position:absolute;bottom:1rem;color:#ddd;font:13px system-ui}
</style></head><body>
<header><h1 id="crew">Blades</h1><span id="phase" class="tag"></span><span id="sess" class="tag"></span>
<span id="scoreinfo" class="small"></span><span id="status">connecting…</span></header>
<main>
<section id="waiting" class="wide"><h2>Waiting on the player</h2><div id="waitbody"></div></section>
<div id="pcs" style="display:contents"></div>
<section><h2>Crew</h2><div id="crewbody"></div></section>
<section><h2>Clocks</h2><div id="clocks"></div></section>
<section class="wide"><h2>Events</h2><ul id="feed" class="feed"></ul></section>
<section class="wide story"><h2>Story</h2><div id="story"></div></section>
<section><h2>Reminders &amp; hooks</h2><ul id="rem" class="plain"></ul></section>
<section><h2>Threads</h2><ul id="threads" class="plain"></ul></section>
<section id="charbox" class="wide"><h2>Characters</h2><input type="search" id="chq" placeholder="search characters (name, alias, id)…"><div id="chars" class="chars"></div><div id="chdetail"></div></section>
<section><h2>Factions &amp; NPCs</h2><input type="search" id="fq" placeholder="filter names and facts…"><div id="facs"></div></section>
<section id="canonbox" class="wide" hidden><h2>Canon (verbatim narration)</h2><input type="search" id="cq" placeholder="search what was said… (Marr coin, Kestrel bouncers)"><div id="canon"></div></section>
<section id="bizbox" hidden><h2>Open business</h2><ul id="biz" class="plain"></ul></section>
<section id="corrbox" hidden><h2>Corrections</h2><ul id="corr" class="plain"></ul></section>
<section id="dossbox" hidden><h2 id="dossname">Dossier</h2><pre id="doss"></pre></section>
<section id="lorebox" hidden><h2>Lore</h2><input type="search" id="lq" placeholder="search lore (who / what)…"><div id="lore"></div></section>
</main>
<div id="lb" hidden><img alt=""><div></div></div>
<script>
const $=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const md=s=>esc(s).replace(/\*\*(.+?)\*\*/g,"<b>$1</b>").replace(/(^|\W)_(.+?)_(?=\W|$)/g,"$1<i>$2</i>").replace(/\*(.+?)\*/g,"<i>$1</i>");
let etag=null,data=null,seen=new Set(),first=true;
function bar(n,max,cls){let h=`<div class="bar ${cls||""}">`;for(let i=0;i<max;i++)h+=`<i class="${i<n?"on":""}"></i>`;return h+"</div>"}
function pie(c){const n=c.size,f=Math.min(c.filled,n),r=40,cx=44,cy=44;let s=`<svg width="88" height="88" viewBox="0 0 88 88">`;
 for(let i=0;i<n;i++){const a0=2*Math.PI*i/n-Math.PI/2,a1=2*Math.PI*(i+1)/n-Math.PI/2;
  const x0=cx+r*Math.cos(a0),y0=cy+r*Math.sin(a0),x1=cx+r*Math.cos(a1),y1=cy+r*Math.sin(a1);
  s+=`<path d="M${cx},${cy} L${x0.toFixed(1)},${y0.toFixed(1)} A${r},${r} 0 0 1 ${x1.toFixed(1)},${y1.toFixed(1)} Z" fill="${i<f?(c.kind==="danger"?"#b3392f":"#c9a24a"):"#262d34"}" stroke="#0e1114" stroke-width="2"/>`}
 return s+"</svg>"}
function pcCard(p){
 const harm=[4,3,2,1].map(l=>{const h=(p.harm||{})[l]||[];let c=`<div class="lv">L${l}</div>`;
  if(l>2)c+=`<div class="${h[0]?"hit":""}" style="grid-column:span 2">${esc(h.join(", "))}</div>`;
  else for(let i=0;i<2;i++)c+=`<div class="${h[i]?"hit":""}">${esc(h[i]||"")}</div>`;
  return c}).join("");
 const tb=Array.from({length:p.trauma_max},(_,i)=>`<span class="${i<p.trauma?"on":""}">${i<p.traumas.length?esc(p.traumas[i]):""}</span>`).join("");
 const a=p.armor||{};const armor=[`<span class="chip ${a.armor_used?"used":"ready"}">armor</span>`,`<span class="chip ${a.heavy_used?"used":"ready"}">heavy</span>`]
  .concat(p.special?[`<span class="chip ${a.special_used?"used":"ready"}">${esc(p.special)}</span>`]:[]).join("");
 const xp=["insight","prowess","resolve","playbook"].map(k=>`<div class="row"><span>${k}</span><b>${(p.xp||{})[k]||0}/${(p.xp_max||{})[k]||6}</b></div>${bar((p.xp||{})[k]||0,(p.xp_max||{})[k]||6,"xp")}`).join("");
 const vice=p.vice?(typeof p.vice==="object"?`${esc(p.vice.type)}${p.vice.purveyor?" · "+esc(p.vice.purveyor):""}`:esc(p.vice)):"—";
 const load=p.load?`<div class="row"><span>load ${esc(p.load.load)}</span><b>${p.load.used}/${p.load.capacity}</b></div><div class="small">${p.load.items.map(esc).join(", ")||"nothing declared"}</div>`:"";
 const dots=(n,m)=>Array.from({length:m},(_,i)=>`<i class="${i<n?"on":""}"></i>`).join("");
 const acts=(p.attrs||[]).map(g=>`<div class="attr"><div class="row"><span>${esc(g.name)}</span><b>${g.rating}d resist</b></div>${g.actions.map(([a,n])=>`<div class="act${n?"":" zero"}"><span>${esc(a)}</span><span class="dots">${dots(n,4)}</span><b>${n}d</b></div>`).join("")}</div>`).join("");
 const abil=(p.abilities||[]).length?`<div class="small">abilities: ${p.abilities.map(esc).join(", ")}</div>`:"";
 const dt=p.downtime?`<div class="row"><span>downtime</span><b>${p.downtime.used}/${p.downtime.free} free${p.downtime.used>=p.downtime.free?` · next costs ${p.downtime.extra_cost}`:""}</b></div>`:"";
 return `<section class="pc"><h3>${esc(p.name)} <a href="#" class="chr small" data-n="${esc(p.id)}" title="character card">◐ card</a></h3><div class="sub">${esc(p.playbook)}${p.alias?" · "+esc(p.alias):""}${p.pronouns?" · "+esc(p.pronouns):""}${p.status!=="active"?" · "+esc(p.status):""}</div>
 <div class="row"><span>stress</span><b>${p.stress}/${p.stress_max}</b></div>${bar(p.stress,p.stress_max)}
 <div class="row"><span>trauma</span></div><div class="boxes">${tb}</div>
 <div class="harm">${harm}</div><div>${armor}</div><div class="attrs">${acts}</div>${abil}${xp}
 <div class="row"><span>vice</span><b>${vice}</b></div>${load}${dt}</section>`}
function render(d){
 $("crew").textContent=d.crew_name;const ph={free_play:"free play",score:"score",downtime:"downtime"}[d.phase]||d.phase;
 $("phase").textContent=ph;$("phase").className="tag "+d.phase;$("sess").textContent="session "+d.session;
 const s=d.score;$("scoreinfo").innerHTML=s?`<b>${esc(s.name)}</b> · ${esc(s.plan_type||"")}${s.detail?" ("+esc(s.detail)+")":""} · engagement ${esc(s.engagement_position)} · now ${esc(s.position)}/${esc(s.effect)}`:
  (d.downtime?(d.downtime.entanglement_pending?"entanglement pending":""):"");
 // waiting
 const w=d.waiting||[];$("waiting").className=w.length?"wide":"wide empty";
 $("waitbody").innerHTML=w.length?w.map(x=>`<div class="wait"><b>${esc(x.who)}</b> · ${esc(x.kind)}${x.id?" "+esc(x.id):""}: ${esc(x.text)}${x.harm?` (harm L${x.harm})`:""}${x.types&&x.types.length?` <span class="small">reads as ${esc(x.types.join("/"))}</span>`:""}<ul>${(x.options||[]).map(o=>`<li>${esc(o)}</li>`).join("")}</ul></div>`).join(""):'<span class="small">nothing waiting</span>';
 $("pcs").innerHTML=d.pcs.map(pcCard).join("");
 const c=d.crew;$("crewbody").innerHTML=`<div class="row"><span>${esc(c.type||"")} · tier ${c.tier} · hold ${esc(c.hold)}</span><b>coin ${c.coin}</b></div>
  <div class="row"><span>rep</span><b>${c.rep}/${c.rep_max}</b></div>${bar(c.rep,c.rep_max,"good")}
  <div class="row"><span>heat</span><b>${c.heat}/${c.heat_max}</b></div>${bar(c.heat,c.heat_max)}
  <div class="row"><span>wanted</span><b>${c.wanted}/${c.wanted_max}</b></div><div class="row"><span>crew xp</span><b>${c.xp}/${c.xp_max}</b></div>${bar(c.xp,c.xp_max,"xp")}
  <div class="small">upkeep: ${(c.upkeep||[]).map(u=>`${esc(u.to)} ${u.coin}/${esc(u.per)}${u.owed?` <span class="err">owed ${u.owed}</span>`:""}${u.paid_manually?" (paid by hand)":""}`).join("; ")||"none"}</div>
  <div>${(c.upgrades||[]).map(u=>`<span class="chip">${esc(u)}</span>`).join("")}${(c.cohorts||[]).map(u=>`<span class="chip ready">${esc(u.name||u.type||u)}</span>`).join("")}</div>
  <div class="small">${(c.abilities||[]).map(esc).join(", ")}${d.assets.length?" · assets: "+d.assets.map(esc).join(", "):""}</div>`;
 {const ck=k=>`<div class="clock ${k.frozen?"frozen":""} ${k.completed?"done":""}" title="${esc((k.on_complete||"")+(k.frozen_reason?" — frozen: "+k.frozen_reason:"")+(k.why?" — "+k.why:""))}">${pie(k)}<span class="nm">${esc(k.name)} ${k.filled}/${k.size}${k.frozen?" ❄":""}${k.completed?" ✓":""}</span>${(k.link_names||[]).map(l=>`<span class="chip" title="linked">↔ ${esc(l)}</span>`).join("")}</div>`;
  const grp=[["long","Long-term"],["session","This session"],["scene·score","This scene · score"]].map(([g,t])=>{const ks=d.clocks.filter(k=>g==="scene·score"?(k.scope==="scene"||k.scope==="score"):k.scope===g);return ks.length?`<div class="clockgrp"><h3>${t}</h3><div class="clocks">${ks.map(ck).join("")}</div></div>`:""}).join("");
  const done=d.clocks_done||[],wasOpen=!!document.querySelector("#clocks details.done[open]");
  $("clocks").innerHTML=(grp||'<span class="small">no clocks</span>')+(done.length?`<details class="done"><summary>finished (${done.length})</summary><div class="clocks">${done.map(ck).join("")}</div></details>`:"");
  if(wasOpen&&done.length)document.querySelector("#clocks details.done").open=true;}
 $("feed").innerHTML=d.events.map(e=>{const isNew=!first&&!seen.has(e.id);return `<li class="${isNew?"flash":""}">${esc(e.text)}<span class="s">#${e.seq}</span>${e.auto.map(a=>`<div class="auto">↳ ${esc(a)}</div>`).join("")}${e.warnings.map(a=>`<div class="warn">⚠ ${esc(a)}</div>`).join("")}</li>`}).join("");
 d.events.forEach(e=>seen.add(e.id));first=false;
 $("story").innerHTML=d.story.map(s=>`<article><h4>${esc(s.title)} <span class="small">${esc(s.tag)}</span></h4>${s.dice?`<div class="dice">${esc(s.dice)}</div>`:""}${s.text.split(/\n\s*\n/).map(p=>`<p>${md(p)}</p>`).join("")}</article>`).join("")||'<span class="small">no journal yet</span>';
 $("rem").innerHTML=d.reminders.map(r=>`<li>${esc(r)}</li>`).concat(d.hooks.map(h=>`<li class="small">↪ ${esc(h)}</li>`)).join("")||'<li class="small">nothing</li>';
 $("threads").innerHTML=d.threads.map(t=>`<li class="thread ${t.decision?"decision":""}">${t.decision?"★ ":""}<span class="small">${esc(t.id)}</span> ${esc(t.text)}</li>`).join("")||'<li class="small">none open</li>';
 renderFacs();renderChars();refreshChar();$("lorebox").hidden=!d.lore;
 const cn=d.canon||{};["canonbox","bizbox","corrbox"].forEach(i=>$(i).hidden=!cn.enabled);
 if(cn.enabled){$("biz").innerHTML=(cn.open_business||[]).map(b=>`<li><span class="small">${esc(b.lid)} ${esc(b.kind)}</span> ${b.who?`<a href="#" class="who" data-n="${esc(b.who)}">${esc(b.who)}</a>: `:""}${esc(b.text)} ${(b.refs||[]).map(r=>`<a href="#" class="nid small" data-id="${esc(r)}">[${esc(r)}]</a>`).join(" ")}</li>`).join("")||'<li class="small">none recorded</li>';
  $("corr").innerHTML=(cn.corrections||[]).map(x=>`<li><span class="small">${esc(x.id)}</span> ${esc(x.text)} ${(x.refs||[]).map(r=>`<a href="#" class="nid small" data-id="${esc(r)}">[${esc(r)}]</a>`).join(" ")}</li>`).join("")||'<li class="small">none</li>'}}
function ent(e){return `<div class="small"><b>[${esc(e.id)}] ${esc(e.kind!=="say"?e.kind.toUpperCase():e.speaker.toUpperCase())}</b>${(e.corrected_by||[]).length?` <span class="err">⚠ corrected by ${e.corrected_by.map(esc).join(", ")}</span>`:""}</div><div>${esc(e.text).slice(0,1500).replace(/\n/g,"<br>")}</div>`}
async function showNarr(id,el){const r=await (await fetch("/api/narr?id="+encodeURIComponent(id)+"&before=2&after=2")).json();
 const box=document.createElement("div");box.style.cssText="border-left:2px solid var(--brass);padding-left:.5rem;margin:.3rem 0";
 box.innerHTML=(r.entries||[]).map(ent).join("<hr style='border:0;border-top:1px dotted var(--line)'>")||"not found";
 (el||$("canon")).appendChild(box)}
async function dossier(n){const r=await (await fetch("/api/dossier?name="+encodeURIComponent(n))).json();
 if(!r.enabled)return;$("dossbox").hidden=false;$("dossname").innerHTML="Dossier: "+esc(n)+` <a href="#" class="chr" data-n="${esc(n)}">◐ card</a>`;$("doss").textContent=r.text}
document.addEventListener("click",ev=>{const t=ev.target;if(t.classList.contains("nid")){ev.preventDefault();showNarr(t.dataset.id,t.parentElement)}
 else if(t.classList.contains("chr")){ev.preventDefault();openChar({name:t.dataset.n},true)}
 else if(t.closest&&t.closest(".ch")){openChar({id:t.closest(".ch").dataset.id})}
 else if(t.dataset&&t.dataset.big){ev.preventDefault();const lb=$("lb");lb.querySelector("img").src=t.dataset.big;lb.querySelector("div").textContent=t.dataset.cap||"";lb.hidden=false}
 else if(t.classList.contains("who")){ev.preventDefault();dossier(t.dataset.n)}});
let ct=null;$("cq").addEventListener("input",()=>{clearTimeout(ct);ct=setTimeout(async()=>{const q=$("cq").value;if(!q){$("canon").innerHTML="";return}
 const r=await (await fetch("/api/recall?q="+encodeURIComponent(q))).json();
 $("canon").innerHTML=(r.corrections||[]).map(c=>`<div class="err small">⚠ [${esc(c.id)}] ${esc(c.text)}</div>`).join("")+
  (r.hits||[]).map(h=>`<div style="margin:.35rem 0"><a href="#" class="nid small" data-id="${esc(h.id)}">[${esc(h.id)}] ${esc(h.speaker.toUpperCase())} ▸ context</a>${h.corrected_by.length?` <span class="err small">⚠ corrected by ${h.corrected_by.map(esc).join(", ")}</span>`:""}<div>${esc(h.text).slice(0,900)}</div></div>`).join("")||'<span class="small">nothing found: canon is silent</span>'},300)});
function renderFacs(){if(!data)return;const q=$("fq").value.toLowerCase();
 const all=data.factions.map(f=>({...f,k:"faction"})).concat(data.npcs.map(n=>({...n,k:"npc",status:null})));
 const hit=x=>!q||[x.name,x.notes,x.pronouns,...(x.facts||[])].join(" ").toLowerCase().includes(q);
 $("facs").innerHTML=all.filter(hit).map(x=>{const st=x.status;const cls=st>0?"p":st<0?"n":"z";
  const facts=q?(x.facts||[]).filter(f=>f.toLowerCase().includes(q)):[];
  return `<div class="fac"><span><a href="#" class="who" data-n="${esc(String(x.name).replace(/\s*\(.*?\)/,""))}">${esc(x.name)}</a> ${x.pronouns?`<span class="chip">${esc(x.pronouns)}</span>`:""}${x.k==="npc"?'<span class="chip">npc</span>':""} <a href="#" class="chr small" data-n="${esc(String(x.name).replace(/\s*\(.*?\)/,""))}" title="character card">◐</a><br><span class="small">${esc(x.notes||"")}</span>${facts.map(f=>`<div class="small">• ${esc(f)}</div>`).join("")}</span>${st===null?"":`<span class="st ${cls}">${st>0?"+":""}${st}</span>`}</div>`}).join("")}
$("fq").addEventListener("input",renderFacs);
$("lb").addEventListener("click",()=>{$("lb").hidden=true});document.addEventListener("keydown",e=>{if(e.key==="Escape")$("lb").hidden=true});
let curChar=null,curSig="";
const initials=n=>String(n||"?").split(/\s+/).filter(Boolean).slice(0,2).map(w=>w[0]).join("").toUpperCase();
function renderChars(){if(!data)return;const q=$("chq").value.toLowerCase();const cs=(data.characters||[]).filter(c=>!q||
 [c.name,c.id,c.desc,...(c.aliases||[])].join(" ").toLowerCase().includes(q));
 $("chars").innerHTML=cs.map(c=>`<div class="ch ${curChar===c.id?"sel":""}" data-id="${esc(c.id)}" title="${esc(c.desc||"")}">${c.portrait?`<img class="face ${c.portrait_status==="draft"?"draft":""}" src="${esc(c.portrait)}" alt="" loading="lazy">`:`<div class="face">${esc(initials(c.name))}</div>`}<span class="nm">${esc(c.name)}</span><span class="chip">${esc(c.type)}</span>${c.voice?'<span class="chip ready" title="has a voice">♪</span>':""}</div>`).join("")||'<span class="small">no characters</span>'}
$("chq").addEventListener("input",renderChars);
function refreshChar(){if(!curChar||!data)return;const e=(data.characters||[]).find(c=>c.id===curChar);const sig=JSON.stringify(e||{});
 if(sig!==curSig){curSig=sig;openChar({id:curChar})}}
function img(a,cap){return `<figure><img class="${esc(a.status||"")}" src="${esc(a.url)}" data-big="${esc(a.url)}" data-cap="${esc(cap)}" alt="" loading="lazy"><figcaption>${esc(cap)}</figcaption></figure>`}
async function openChar(q,scroll){const qs=q.id?"id="+encodeURIComponent(q.id):"name="+encodeURIComponent(q.name);
 const c=await (await fetch("/api/character?"+qs)).json();const box=$("chdetail");
 if(!c.found){box.innerHTML=`<span class="small">no character card for ${esc(c.q)}</span>`;return}
 curChar=c.id;curSig=JSON.stringify((data&&data.characters||[]).find(x=>x.id===c.id)||{});renderChars();const imgs=(c.assets||[]).filter(a=>a.url&&/\.(png|jpe?g|webp|gif)$/i.test(a.file||""));
 const cur=c.current||{};const main=imgs.find(a=>a.aid===cur.portrait)||imgs.find(a=>a.aid===cur.reference)||imgs.slice().reverse().find(a=>a.status==="draft");
 const ordered=(main?[main]:[]).concat(imgs.filter(a=>a!==main));
 const sounds=[];(c.assets||[]).forEach(a=>{if(a.kind==="voice"&&a.sample_url)sounds.push({label:`voice v${a.version} · ${a.status}${cur.voice===a.aid?" · current":""}`,url:a.sample_url});
  if(a.url&&/\.(wav|mp3|ogg|flac|m4a)$/i.test(a.file||""))sounds.push({label:`${a.kind} v${a.version} · ${a.status}`,url:a.url})});
 (c.scene_media||[]).filter(m=>m.kind==="music").forEach(m=>sounds.push({label:"scene music · "+(m.caption||m.ref),url:m.url}));
 const scenes=(c.scene_media||[]).filter(m=>m.kind==="image");
 box.innerHTML=`<div class="cd"><div>${main?`<img class="main" src="${esc(main.url)}" data-big="${esc(main.url)}" data-cap="${esc(c.name+" · "+main.aid+" ("+main.status+")")}" alt="">${main.status!=="approved"?'<div class="small">draft (not approved yet)</div>':""}`:`<div class="noface">no portrait yet</div>`}</div>
 <div><h3>${esc(c.name)} <span class="chip">${esc(c.type)}</span>${c.pronouns?`<span class="chip">${esc(c.pronouns)}</span>`:""}</h3>
 <div class="small">id ${esc(c.id)}${(c.aliases||[]).length?" · aka "+c.aliases.map(esc).join(", "):""}${c.playbook?" · "+esc(c.playbook):""}</div>
 ${c.desc?`<p>${esc(c.desc)}</p>`:""}${Object.keys(c.facts||{}).length?`<div class="small">${Object.entries(c.facts).map(([k,v])=>`<b>${esc(k)}</b> ${esc(v)}`).join(" · ")}</div>`:""}
 ${c.identity?`<div class="small"><i>look: ${esc(c.identity)}</i></div>`:""}${c.voice_desc?`<div class="small"><i>voice: ${esc(c.voice_desc)}</i></div>`:""}
 <h2 style="margin-top:.6rem">Sounds</h2>${sounds.map(x=>`<div class="snd"><audio controls preload="none" src="${esc(x.url)}"></audio><span>${esc(x.label)}</span></div>`).join("")||'<div class="small">no voice or music yet</div>'}
 ${ordered.length>1||scenes.length?`<h2 style="margin-top:.6rem">Images</h2><div class="gal">${ordered.map(a=>img(a,a.kind+" v"+a.version+" · "+a.status)).join("")}${scenes.map(m=>img({url:m.url,status:"scene"},m.caption||"scene")).join("")}</div>`:""}
 <div class="small"><a href="#" class="who" data-n="${esc(c.name)}">dossier</a></div></div></div>`;
 if(scroll)$("charbox").scrollIntoView({behavior:"smooth",block:"start"})}
let lt=null;$("lq").addEventListener("input",()=>{clearTimeout(lt);lt=setTimeout(async()=>{const q=$("lq").value;if(!q){$("lore").innerHTML="";return}
 const r=await (await fetch("/api/lore?q="+encodeURIComponent(q))).json();
 $("lore").innerHTML=(r.who?`<pre>${esc(r.who)}</pre>`:"")+`<ul class="plain">${(r.results||[]).map(x=>`<li class="small">${esc(x)}</li>`).join("")}</ul>`},300)});
async function poll(){try{const r=await fetch("/api/snapshot",{headers:etag?{"If-None-Match":'"'+etag+'"'}:{}});
 if(r.status===200){data=await r.json();if(data.error)throw new Error(data.error);etag=data.version;render(data)}
 else if(r.status!==304){const t=await r.text();throw new Error(t)}
 $("status").textContent="live · "+new Date().toLocaleTimeString()}catch(e){$("status").innerHTML='<span class="err">'+esc(e.message||e)+"</span>"}
 setTimeout(poll,2000)}
poll();
</script></body></html>
"""
