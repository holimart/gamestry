"""Reminders (ranked game-state nudges) and hooks (relevant fiction snippets).

Both are cheap heuristics meant to save the GM a get_state call:
- reminders: what the rules or the bookkeeping say deserves attention now.
- hooks: NPC facts, threads, clocks and assets whose words overlap the
  names/text involved in the current call, so the GM can connect threads.
"""
from __future__ import annotations

import re
from typing import Iterable

from . import data as gamedata
from .engine import Engine, is_decision_thread, thread_names

STOP = set("""the and for with from that this into onto over under about after before then than when what where which while
who whom whose will would could should can cant not but are was were has have had been being its it's his her hers their
them they she him you your our out off all any one two three per via also just only very more most some such each other
now new old get got let make made take took give gave use used still yet back down upon near next last first like crew
does did done doing very much many few lot lots bit""".split())

RECENT_WINDOW = 3          # hooks: skip a hook shown in the last N responses
REMINDER_COOLDOWN = 6      # reminders: same key not repeated within N responses (12 for low priority)
WORD = re.compile(r"[a-zà-ž][a-zà-ž']+", re.I)


def tokens(text: str) -> set[str]:
    out = set()
    for w in WORD.findall(text or ""):
        w = w.lower().removesuffix("'s").strip("'")
        if len(w) >= 3 and w not in STOP:
            out.add(w)
    return out


# ------------------------------------------------------------------ reminders
def _reminder_items(eng: Engine, context: str) -> list[tuple[int, str, str]]:
    """(priority, stable key, text). The key is type + subject, so small text changes don't defeat dedupe."""
    st = eng.state
    cfg = eng.cfg
    items: list[tuple[int, str, str]] = []
    ctx = tokens(context) | {t for n in eng.touched for t in tokens(n)}

    for i, n in enumerate(eng.notes_for_gm):
        items.append((0, f"note:{i}:{n}", n))

    for ch in st["characters"].values():
        for p in ch.get("pending", []):
            what = {"trauma": "choose a trauma condition", "overindulge": "pick the overindulge result",
                    "advance": f"choose a {p.get('track')} advance"}.get(p["type"], p["type"])
            items.append((1, f"pending:{ch['id']}:{p['type']}:{p.get('track', '')}",
                          f"PENDING {ch['name']}: {what} (advance op=choose)."))
        if ch.get("status") == "must_retire":
            items.append((1, f"retire:{ch['id']}", f"{ch['name']} has 4 trauma: retire them."))
    for p in st.get("pending_consequences", []):
        items.append((1, f"consequence:{p['id']}", f"PENDING consequence {p['id']} for {p['character']}: '{p['text']}'"
                      + (f" (harm L{p['harm']})" if p.get("harm") else "") + " - the player chooses resist / armor / accept "
                      "(consequence op=resist|accept)."))
    crew = st.get("crew") or {}
    for p in crew.get("pending", []):
        items.append((1, "pending:crew_advance", "PENDING crew advance: 'upgrades' or a crew ability (advance op=crew_advance)."))
    if crew.get("upgrade_boxes"):
        items.append((4, f"boxes:{crew['upgrade_boxes']}", f"{crew['upgrade_boxes']} unspent upgrade box(es) (cohort costs 2)."))

    for ch in st["characters"].values():
        if ch["status"] == "active" and ch["stress"] >= cfg.get("reminder_stress_at", 7):
            items.append((2, f"stress:{ch['id']}:{ch['stress']}",
                          f"{ch['name']} at {ch['stress']}/{cfg['stress_max']} stress: trauma risk on the next push/resist; "
                          "consider another PC acts or a devil's bargain instead of a push."))

    sess = st.get("session") or {}
    if sess.get("score_done") and sess.get("downtime_done") and st.get("phase") == "free_play":
        items.append((1, f"session_end:{sess.get('n', 1)}",
                      "Score and downtime are done: close the session now (advance op=session_end with each PC's XP); "
                      "if play stops before that, this session's XP is lost."))

    sc = st.get("score")
    if sc:
        armor, load = [], []
        for cid in sc["participants"]:
            ch = st["characters"].get(cid)
            if not ch:
                continue
            ab = eng.special_armor_ability(ch)
            if ab and not ch["armor"]["special_used"]:
                armor.append(f"{ch['name']}'s {ab}")
            lo = sc["loadout"].get(cid)
            if lo:
                used = sum(i["load"] for i in lo["items"])
                load.append(f"{ch['name']} {used}/{lo['capacity']} {lo['load']}")
        if armor:
            items.append((3, "armor_ready:" + sc["name"], "Special armor ready: " + ", ".join(armor)
                          + " (resist a fitting consequence for 0 stress, or push with it)."))
        if load:
            items.append((5, "load:" + sc["name"], "Load used: " + "; ".join(load) + ". Declare items as they come up."))
        items.append((6, f"position:{sc['position']}:{sc['effect']}", f"Score position {sc['position']}, effect {sc['effect']}."))

    for cid, c in st["clocks"].items():
        if c.get("completed"):
            continue
        if c.get("frozen"):
            why = c.get("frozen_reason") or ""
            hit = tokens(why) & ctx
            if hit:
                items.append((2, f"frozen_hit:{cid}", f"Frozen clock '{c['name']}' ({why}): {', '.join(sorted(hit))} is in play - "
                                                        "is the freeze still valid? (clock op=unfreeze)"))
            elif st["phase"] == "downtime":
                items.append((8, f"frozen:{cid}", f"Frozen clock '{c['name']}' ({why}): still frozen?"))
            continue
        if c["size"] - c["filled"] == 1:
            items.append((3, f"near_full:{cid}", f"Clock '{c['name']}' is one tick from full ({c['filled']}/{c['size']})"
                          + (f" -> {c['on_complete']}" if c.get("on_complete") else "") + "."))

    for u in crew.get("upkeep", []):
        if u.get("owed"):
            items.append((3, f"owed:{u['to']}:{u['owed']}", f"Owed: {u['owed']} coin to {u['to']} (unpaid upkeep)."))
        elif st["phase"] != "downtime":
            items.append((7, f"upkeep:{u['to']}", f"Upkeep: {u['coin']} coin/{u['per']} to {u['to']} - charged automatically "
                                                  "at the next downtime start."))

    if crew:
        heat = crew.get("heat", 0)
        if heat >= 6:
            items.append((4, "heat:6+", f"Heat {heat}/{cfg['heat_max']}: {cfg['heat_max'] - heat} more raises Wanted; "
                                        "entanglements use the heat 6+ column."))
        elif heat >= 4:
            items.append((6, "heat:4-5", f"Heat {heat}: entanglements use the heat 4-5 column."))
        if crew.get("wanted", 0) >= 1:
            items.append((5, f"wanted:{crew['wanted']}", f"Wanted level {crew['wanted']}: entanglement dice = {crew['wanted']}; "
                                                         "serious attention from the Bluecoats."))
        cap = cfg["rep_track"] - crew.get("turf", 0)
        if crew.get("rep", 0) >= cap:
            items.append((5, "rep_full", f"Rep {crew['rep']}/{cap} full: develop (advance op=strengthen_hold / buy_tier); "
                                         "further rep is lost."))

    sess = st.get("session") or {}
    pbooks = gamedata.load("playbooks")["playbooks"]
    for cid, ch in st["characters"].items():
        acts = sess.get("actions", {}).get(cid, {})
        desp = sess.get("desperate", {}).get(cid, 0)
        trig = pbooks.get(ch["playbook"], {}).get("xp_trigger_actions", [])
        used = {a: n for a, n in acts.items() if a in trig}
        if used or desp:
            parts = []
            if used:
                parts.append(f"{ch['playbook']} XP trigger likely ({', '.join(f'{a} x{n}' for a, n in used.items())})")
            if desp:
                parts.append(f"{desp} desperate roll(s) already gave attribute XP")
            prio = 4 if st["phase"] == "downtime" else 7
            items.append((prio, f"session_xp:{cid}", f"Session XP for {ch['name']}: " + "; ".join(parts)
                          + ". Award at advance op=session_end."))

    for cid, moved in ((sess.get("clock_ticks") or {}) if eng.feat.get("clock_pacing_hint", True) else {}).items():
        c = st["clocks"].get(cid)
        if c and c["size"] >= 6 and moved >= c["size"] / 2:
            items.append((3, f"pacing:{cid}", f"Pacing: '{c['name']}' moved +{moved}/{c['size']} this session (half or more "
                                              "of a long clock). Consider smaller ticks, a faction counter-move, or a "
                                              "complication before it fills."))

    if crew and eng.feat.get("cohort_hint", True) and (crew.get("pending") or crew.get("upgrade_boxes", 0) >= 2):
        cands = [a["name"] for a in st.get("assets", []) if "cohort" in (a.get("notes", "") + a["name"]).lower()]
        cands += [f["name"] for f in st.get("factions", {}).values() if "cohort" in (f.get("notes") or "").lower()]
        if cands:
            items.append((1, "cohorts", "Cohort candidates (2 upgrade boxes): " + ", ".join(dict.fromkeys(cands)) + "."))
    recent_toks = tokens(getattr(eng, "recent_text", "") or "")
    for t in st.get("threads", []):
        if t.get("status") != "open" or not is_decision_thread(t):
            continue
        names = [n for n in thread_names(t["text"]) if n.lower() in (ctx | recent_toks)]
        if names:
            items.append((2, f"decision:{t['id']}", f"Decision thread {t['id']} ('{t['text'][:60]}') is still open and "
                                                    f"{', '.join(names)} was just in play: resolved? note thread close "
                                                    f"{t['id']} \"<what was decided>\""))
    items.sort(key=lambda x: x[0])
    return items


def pronoun_map(state: dict) -> dict[str, str]:
    """{name: pronouns} from faction entries ('she/her', or 'Pell he/him; Sister Ines she/her')."""
    out: dict[str, str] = {}
    pr = re.compile(r"\b(?:he/him|she/her|they/them|it/its|[a-z]+/[a-z]+)\b", re.I)
    for n in state.get("npcs", {}).values():
        if n.get("pronouns"):
            out[n["name"]] = n["pronouns"]
    for f in state.get("factions", {}).values():
        raw = f.get("pronouns")
        if not raw:
            continue
        for part in re.split(r"\s*;\s*", raw):
            m = pr.search(part)
            if not m:
                continue
            who = part[: m.start()].strip(" :,-")
            if not who:
                who = re.split(r"\s*[(/+,]\s*", f["name"])[0].strip()
            out[who] = m.group(0)
    return out


def pronouns_in(state: dict, text: str, limit: int = 8) -> str:
    """'Pell he/him; Ines she/her' for the named NPCs that appear in text."""
    low = (text or "").lower()
    hits = []
    for who, p in pronoun_map(state).items():
        keys = [w for w in re.findall(r"[A-Za-z][A-Za-z'-]+", who) if len(w) >= 3 and w.lower() not in
                ("the", "old", "sister", "master", "captain", "mother", "councilman", "lt")]
        if keys and any(re.search(rf"\b{re.escape(k.lower())}\b", low) for k in keys):
            hits.append(f"{who} {p}")
    return "; ".join(hits[:limit])


def reminders(eng: Engine, context: str = "", limit: int | None = None, recent: dict | None = None) -> list[str]:
    """Ranked reminders (max ``max_reminders``).

    With ``recent`` (persisted per campaign) a reminder whose stable key (type + subject) was shown within the
    last REMINDER_COOLDOWN responses is skipped (low priority: twice as long). Keys include the value only where
    a change matters (e.g. stress 7 -> 8, owed amount), so counts/wording changes don't re-trigger it.
    Call-specific notes (priority 0) always show.
    """
    f = eng.feat
    if not f.get("reminders", True):
        return []
    limit = limit or f.get("reminders_max") or eng.cfg.get("max_reminders", 6)
    window = f.get("reminder_dedupe_window", REMINDER_COOLDOWN)
    if not f.get("reminder_dedupe", True):
        recent = None
    items = _reminder_items(eng, context)
    if recent is not None and recent.get("pending_notes"):
        # notes queued by out-of-band checks (Claude Code hooks reading the session); shown once
        items = [(0, f"queued:{n}", n) for n in recent.pop("pending_notes")] + items
    out, keys, seen = [], [], set()
    shown_at = recent.setdefault("reminder_last", {}) if recent is not None else {}
    n = recent.get("reminder_n", 0) if recent is not None else 0
    for prio, key, text in items:
        if key in seen:
            continue
        seen.add(key)
        cooldown = window * (2 if prio >= 6 else 1)
        if recent is not None and prio > 0 and key in shown_at and n - shown_at[key] < cooldown:
            continue
        out.append(text)
        keys.append(key)
        if len(out) >= limit:
            break
    if recent is not None:
        for k in keys:
            shown_at[k] = n
        recent["reminder_n"] = n + 1
    return out


def _pr(entry: dict) -> str:
    return f" [{entry['pronouns']}]" if entry.get("pronouns") else ""


def _index(st: dict) -> list[dict]:
    idx = []
    for fid, f in st.get("factions", {}).items():
        rel = f"{f['status']:+d}" if isinstance(f.get("status"), int) else (f.get("label") or "")
        notes = (f.get("notes") or "").strip()
        if rel or notes:  # an entry with neither would be an empty hook like "Old Marr ():"
            text = f"{f['name']}{_pr(f)}" + (f" ({rel})" if rel else "") + (f": {notes}" if notes else "")
            idx.append({"kind": "npc", "key": f"npc:{fid}", "name": f["name"], "text": text})
        for i, fact in enumerate(f.get("facts", [])):
            if not (fact or "").strip():
                continue
            idx.append({"kind": "fact", "key": f"fact:{fid}:{i}", "name": f["name"], "text": f"{f['name']}{_pr(f)}: {fact}"})
    for cid, ch in st.get("characters", {}).items():
        for i, fact in enumerate(ch.get("facts", [])):
            idx.append({"kind": "fact", "key": f"fact:{cid}:{i}", "name": ch["name"], "text": f"{ch['name']}{_pr(ch)}: {fact}"})
    for t in st.get("threads", []):
        if t.get("status") == "open":
            idx.append({"kind": "thread", "key": f"thread:{t['id']}", "name": "", "text": f"[thread {t['id']}] {t['text']}",
                        "tags": t.get("tags", [])})
    for cid, c in st.get("clocks", {}).items():
        if c.get("completed"):
            continue
        extra = f" (frozen: {c['frozen_reason']})" if c.get("frozen") else ""
        extra += f" -> {c['on_complete']}" if c.get("on_complete") else ""
        idx.append({"kind": "clock", "key": f"clock:{cid}", "name": c["name"],
                    "text": f"[clock] {c['name']} {c['filled']}/{c['size']}{extra}"})
    for i, a in enumerate(st.get("assets", [])):
        idx.append({"kind": "asset", "key": f"asset:{i}", "name": a["name"],
                    "text": f"[asset] {a['name']}" + (f" - {a['notes']}" if a.get("notes") else ""), "tags": a.get("tags", [])})
    for i, n in enumerate(st.get("notes", [])):
        idx.append({"kind": "note", "key": f"note:{i}", "name": n.get("subject") or "", "text": f"[note] {n['text']}",
                    "tags": n.get("tags", [])})
    return idx


def _clip(text: str) -> str:
    return text if len(text) <= 220 else text[:217] + "..."


def _recent_window(recent: dict | None, key: str) -> set[str]:
    if not recent:
        return set()
    return {t for batch in recent.get(key, [])[-RECENT_WINDOW:] for t in batch}


def _remember(recent: dict | None, key: str, shown: list[str]) -> None:
    if recent is None:
        return
    win = recent.setdefault(key, [])
    win.append(shown)
    del win[:-RECENT_WINDOW]


ROTATE_PHASES = ("free_play", "downtime")


def dedupe_warnings(eng: Engine, lines: list[str], recent: dict | None) -> list[str]:
    """⚠ pre-action lines go through the same memory as reminders: one key per warning kind + subject (numbers
    stripped), quiet for reminder_dedupe_window responses."""
    if recent is None or not eng.feat.get("reminder_dedupe", True):
        return lines
    window = eng.feat.get("reminder_dedupe_window", REMINDER_COOLDOWN)
    last = recent.setdefault("warn_last", {})
    n = recent.get("warn_n", 0)
    out = []
    for line in lines:
        if not line.startswith("\u26a0"):
            out.append(line)
            continue
        key = re.sub(r"\d+", "#", line.split(" -> ")[0])[:60]
        if key in last and n - last[key] < window:
            continue
        last[key] = n
        out.append(line)
    recent["warn_n"] = n + 1
    return out


def hooks(eng: Engine, context: str = "", exclude: Iterable[str] = (), limit: int | None = None,
          recent: dict | None = None) -> list[str]:
    """Relevant fiction for this call. With ``recent`` (persisted per campaign) hooks shown in the last
    RECENT_WINDOW responses are skipped unless their text changed, and one neglected NPC/thread rotates in."""
    st = eng.state
    if not eng.feat.get("hooks", True):
        return []
    limit = limit or eng.feat.get("hooks_max") or eng.cfg.get("max_hooks", 4)
    rotate = eng.feat.get("hook_rotation", True)
    ctx_text = " ".join([context] + sorted(eng.touched))
    if st.get("score"):
        ctx_text += " " + (st["score"].get("target") or "") + " " + (st["score"].get("name") or "")
    ctx = tokens(ctx_text)
    if not ctx and recent is None:
        return []
    idx = _index(st)
    # proper-noun tokens: from entity names (weight 3); common tokens in many items weigh less
    name_tokens = set()
    for it in idx:
        name_tokens |= tokens(it["name"])
    pc_tokens: set[str] = set()
    for ch in st.get("characters", {}).values():
        pc_tokens |= tokens(ch["name"]) | tokens(ch.get("alias") or "")
    name_tokens |= pc_tokens
    df: dict[str, int] = {}
    for it in idx:
        it["tags_tok"] = {t.lower() for t in it.get("tags", [])}
        it["tok"] = tokens(it["text"]) | it["tags_tok"]
        for t in it["tok"]:
            df[t] = df.get(t, 0) + 1
    excl = [e for e in exclude if e]
    seen_recently = _recent_window(recent, "hook_keys")

    def sig(it: dict) -> str:  # stable key + content, so an edited thread/fact may show again
        return f"{it['key']}|{it['text']}"

    def relevance(it: dict, skip: set[str] = frozenset()) -> float:
        hit = (it["tok"] & ctx) - skip
        return sum((3 if t in name_tokens else 2 if t in it["tags_tok"] else 1) * (0.5 if df.get(t, 0) > 6 else 1)
                   for t in hit)

    scored = []
    for it in idx:
        if any(e in it["text"] for e in excl) or sig(it) in seen_recently:
            continue
        score = relevance(it)
        it["rel"] = relevance(it, pc_tokens)  # for mid-score rotation: PC names alone are not relevance
        if score >= 2:
            scored.append((score, it))
    scored.sort(key=lambda x: -x[0])
    budget = limit - 1 if (recent is not None and rotate) else limit  # keep a slot for rotation
    chosen, per_kind = [], {}
    for _, it in scored:
        k = it["kind"]
        if per_kind.get(k, 0) >= 2:
            continue
        per_kind[k] = per_kind.get(k, 0) + 1
        chosen.append(it)
        if len(chosen) >= budget:
            break
    out = [_clip(it["text"]) for it in chosen]
    if recent is not None:
        last = recent.setdefault("hook_last", {})
        n = recent.get("n", 0)
        keys = {it["key"] for it in chosen}
        pool = [it for it in idx if it["kind"] in ("npc", "thread") and it["key"] not in keys
                and sig(it) not in seen_recently and not any(e in it["text"] for e in excl)]
        every = max(1, int(eng.feat.get("rotation_every", 1)))
        if not rotate or st["phase"] not in eng.feat.get("rotation_phases", ROTATE_PHASES) \
                or n - recent.get("last_rotation", -10**6) < every:
            pool = []
        if pool:
            recent["last_rotation"] = n
            pick = min(enumerate(pool), key=lambda p: (last.get(p[1]["key"], -1), p[0]))[1]
            out.append("[rotate: not seen lately] " + _clip(pick["text"]))
            chosen.append(pick)
        for it in chosen:
            last[it["key"]] = n
        recent["n"] = n + 1
        _remember(recent, "hook_keys", [sig(it) for it in chosen])
    return out
