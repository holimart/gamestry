"""Read-side queries. Every function returns compact text for an LLM GM."""
from __future__ import annotations

import re

from .store import LoreStore, norm, STOP

PRIORITY = {"status": 0, "lie": 1, "promise": 2, "debt": 2, "secret": 3, "mark": 4, "claim": 5, "trait": 6,
            "relation": 7, "event": 8, "mention": 9,
            # round 14 (canon extraction from the narration log)
            "not_true": 0, "attitude": 1, "offer": 2, "favor": 2, "wants": 3, "knows": 3, "voice": 4}
# distinguishing features outrank clothing/hair restatements among marks
DISTINCT = re.compile(r"scar|tattoo|missing|limp|brand|glove|earring|tooth|teeth|mismatched|smell|cat\b|spectacle|braid|"
                      r"wooden|hum|carv|count|wrist|finger|burn|blind|stammer|lisp|cane|eye ?patch|mole|birthmark", re.I)
TRAIT_ORDER = ["status", "pronouns", "role", "faction", "leader", "safehouse", "holder", "property", "value",
               "location", "hometown", "eyes", "hair", "build", "attire", "voice"]


def src(f: dict) -> str:
    s = f.get("source") or ""
    s = re.sub(r"sessions/s(\d+)/transcript-(\d)\.md", r"s\1 tx\2", s)
    s = re.sub(r"sessions/s(\d+)/log\.md", r"s\1 log", s)
    s = re.sub(r"errata/retcons-after-s(\d+)\.md", r"errata s\1", s)
    s = re.sub(r"\.md$", "", s)
    return s or (f"s{f['session']}" if f.get("session") else f.get("origin", ""))


def _fmt(st: LoreStore, f: dict, with_src=True, eid=None) -> str:
    v = f["value"]
    if eid and f["entity"] != eid and st.name(f["entity"]).split()[0].lower() not in v.lower():
        v = f"{st.name(f['entity'])}: {v}"
    o = f" [{st.name(f['obj'])}]" if f.get("obj") and st.name(f["obj"]).lower() not in v.lower() else ""
    tag = {"claim": "CLAIM (may be false): ", "lie": "LIE: ", "secret": "SECRET: ", "promise": "PROMISE: ",
           "debt": "DEBT: ", "not_true": "NOT TRUE: ", "attitude": "ATTITUDE: ", "offer": "OFFER: ",
           "favor": "FAVOR: ", "wants": "WANTS: ", "knows": "KNOWS: ", "voice": "VOICE: "}.get(f["kind"], "")
    r = " (retcon)" if f.get("retcon") else ""
    return f"{tag}{v}{o}{r}" + (f" ({src(f)})" if with_src else "")


def dossier(st: LoreStore, eid: str, budget: int = 1800, events: int = 4) -> str:
    e = st.entities.get(eid, {"name": st.name(eid), "type": "?"})
    fs = st.about(eid)
    head = f"## {e['name']} ({e.get('type', '?')})"
    if e.get("aliases"):
        head += f" aka {', '.join(e['aliases'][:3])}"
    if e.get("blades_id"):
        head += f" [blades:{e['blades_id']}]"
    lines = [head]
    traits = {}
    for f in fs:
        if f["entity"] == eid and f["kind"] in ("trait", "status") and f["status"] == "current":
            traits.setdefault(f["attr"], f)
    if traits:
        keys = [k for k in TRAIT_ORDER if k in traits] + [k for k in traits if k not in TRAIT_ORDER]
        dead = traits.get("status") and re.search(r"dead|died|killed", traits["status"]["value"], re.I)
        tl = "; ".join(f"{k}: {traits[k]['value']}" + (" (retcon)" if traits[k].get("retcon") else "") for k in keys)
        lines.append(("⚠ DEAD. " if dead else "") + tl)
    rest = [f for f in fs if not (f["entity"] == eid and f["kind"] in ("trait", "status"))]
    rest.sort(key=lambda f: (PRIORITY.get(f["kind"], 9), -(f.get("session") or 0)))
    # collapse near-duplicates: drop a mark/claim/event whose text is contained in another kept value or a trait
    pool = [norm(t["value"]) for t in traits.values()]
    kept = []
    for f in sorted(rest, key=lambda f: -len(f["value"])):
        v = norm(f["value"])
        if f["kind"] in ("mark", "claim", "event", "relation") and any(v and v in p for p in pool):
            continue
        pool.append(v); kept.append(f)
    rest = sorted(kept, key=lambda f: (PRIORITY.get(f["kind"], 9),
                                       0 if f["kind"] != "mark" or DISTINCT.search(f["value"]) else 1, -(f.get("session") or 0)))
    caps = {"event": events, "mention": events, "claim": 3, "attitude": 4, "voice": 2, "knows": 4, "wants": 3}
    seen = {}
    for f in rest:
        k = f["kind"]
        seen[k] = seen.get(k, 0) + 1
        if k in caps and seen[k] > caps[k]:
            continue
        lines.append("- " + _fmt(st, f, eid=eid))
    sup = [f for f in st.about(eid, include_superseded=True) if f["status"] == "superseded" and f["entity"] == eid]
    if sup:
        lines.append("- outdated (do not use): " + "; ".join(f"{f['attr']}={f['value'][:60]} ({src(f)})" for f in sup[:4]))
    out = "\n".join(lines)
    return out if len(out) <= budget else out[:budget - 15] + "\n…(truncated)"


def who(st, name, budget=3000):
    eid = st.resolve(name)
    if not eid:
        cands = search_facts(st, name, 5)
        return f"No entity '{name}'. Closest facts:\n" + "\n".join("- " + c for c in cands) if cands else f"No entity '{name}'."
    return dossier(st, eid, budget, events=8)


def where(st, place, budget=3000):
    eid = st.resolve(place)
    out = [dossier(st, eid, budget // 2)] if eid else []
    pname = st.name(eid) if eid else place
    key = norm(re.sub(r"^the ", "", pname, flags=re.I))
    hits = [f for f in st.facts if f["status"] != "superseded" and key and key in norm(f["value"]) and f["entity"] != eid]
    if hits:
        out.append(f"Facts that mention {pname}:")
        out += [f"- {st.name(f['entity'])}: {_fmt(st, f)}" for f in hits[:15]]
    return "\n".join(out) or f"Nothing known about '{place}'."


def timeline(st, name):
    eid = st.resolve(name)
    if not eid:
        return f"No entity '{name}'."
    fs = sorted(st.about(eid, include_superseded=True), key=lambda f: (f.get("session") or 0))
    out = [f"Timeline of {st.name(eid)}:"]
    for f in fs:
        mark = " [SUPERSEDED]" if f["status"] == "superseded" else ""
        out.append(f"- s{f.get('session') or '?'} {f['attr']}: {_fmt(st, f, False)}{mark} ({src(f)})")
    return "\n".join(out)


def search_facts(st, text, k=12):
    words = [w for w in re.findall(r"[a-z0-9']+", text.lower()) if len(w) > 2 and w not in STOP]
    if not words:
        return []
    scored = []
    for f in st.facts:
        if f["status"] == "superseded":
            continue
        hay = (st.name(f["entity"]) + " " + f["attr"] + " " + f["value"] + " " + (f.get("quote") or "")).lower()
        sc = sum(1 for w in words if w in hay)
        if sc:
            scored.append((sc + 0.1 * (f.get("session") or 0) / 40, f))
    scored.sort(key=lambda x: -x[0])
    return [f"{st.name(f['entity'])}: {_fmt(st, f)}" for _, f in scored[:k]]


def search(st, text, k=10, chunks=4):
    out = []
    fs = search_facts(st, text, k)
    if fs:
        out.append("Facts:"); out += ["- " + x for x in fs]
    if chunks:
        rows = st.search_chunks(text, chunks)
        if rows:
            out.append("Passages:")
            for file, sess, snip, _full, _r in rows:
                out.append(f"- ({file}) {snip}")
    return "\n".join(out) or "No matches."


def recall(st, text, k=6):
    """raw passages only (BM25 over chunks)"""
    rows = st.search_chunks(text, k)
    return "\n\n".join(f"### {file}\n{full.strip()[:1400]}" for file, sess, snip, full, _r in rows) or "No matches."


def related(st, name):
    eid = st.resolve(name)
    if not eid:
        return f"No entity '{name}'."
    edges = {}
    for f in st.about(eid):
        other = f["obj"] if f["entity"] == eid else f["entity"]
        if other and other != eid:
            edges.setdefault(other, []).append(f"{f['attr']}: {f['value'][:80]}")
        for m in st.find_mentions(f["value"], 5):
            if m != eid:
                edges.setdefault(m, []).append(f"{f['attr']}: {f['value'][:80]}")
    fac = next((f["value"] for f in st.about(eid) if f["attr"] == "faction" and f["entity"] == eid), None)
    if fac:
        mates = [f["entity"] for f in st.facts if f["attr"] == "faction" and f["status"] == "current" and norm(f["value"]) == norm(fac) and f["entity"] != eid]
        if mates:
            edges.setdefault("(same faction)", []).append(", ".join(st.name(m) for m in mates[:10]))
    out = [f"Relations of {st.name(eid)}:"]
    for o, why in list(edges.items())[:25]:
        out.append(f"- {st.name(o) if o in st.entities else o}: " + " | ".join(dict.fromkeys(why))[:240])
    return "\n".join(out)


def by_kind(st, kinds, who_=None):
    fs = [f for f in st.facts if f["kind"] in kinds and f["status"] != "superseded"]
    if who_:
        eid = st.resolve(who_)
        fs = [f for f in fs if eid in (f["entity"], f.get("obj"))]
    fs.sort(key=lambda f: f.get("session") or 0)
    return "\n".join(f"- {st.name(f['entity'])}: {_fmt(st, f)}" for f in fs) or "None recorded."


def conflicts(st, show_resolved=False):
    cs = st.recompute()
    cs = [c for c in cs if show_resolved or not c.get("resolved")]
    if not cs:
        return "No open conflicts."
    return "\n".join(f"- {st.name(c['entity'])}.{c['attr']}: " + " vs ".join(f"'{v[:70]}' ({s})" for v, s in c["values"]) + f" — {c['why']}"
                     for c in cs[:40])


def scene(st, text, budget=3500, pcs=("ash", "ilaria")):
    """compact dossier of the entities named in `text`, most important facts first, capped at `budget` chars"""
    ents = [e for e in st.find_mentions(text, 12) if e not in ("ash", "ilaria", "crew")]
    if not ents:
        return "No known entities named. Try `lore search`."
    per = max(500, budget // max(1, len(ents)))
    parts, used = [], 0
    for e in ents:
        d = dossier(st, e, per, events=2)
        # PC-involving obligations first: lies/promises/debts already prioritised in dossier
        if used + len(d) > budget:
            d = d[:max(0, budget - used - 20)]
            if len(d) < 80:
                break
        parts.append(d); used += len(d)
    return "\n".join(parts)
