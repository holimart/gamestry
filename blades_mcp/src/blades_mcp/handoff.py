"""`blades handoff`: a compact "previously on..." (about 1.5k chars) so a fresh GM session can pick up a scene.

State in a few lines, open threads, pending choices, and the last scene's prose from the journal tail (dice lines,
placeholders and struck entries skipped). Written to campaigns/<name>/handoff.md and printed.
"""
from __future__ import annotations

import re

from .engine import Engine, is_decision_thread
from .reminders import pronouns_in
from .store import CampaignStore, atomic_write_text

LIMIT = 1500


def _sentences(text: str, max_chars: int) -> str:
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    out = ""
    for p in parts:
        if len(out) + len(p) + 1 > max_chars:
            break
        out = (out + " " + p).strip()
    return out or text[:max_chars].rstrip() + "..."


def last_scene(store: CampaignStore, name: str, entries: int = 3, max_chars: int = 520) -> str:
    p = store.transcript_path(name)
    if not p.exists():
        return ""
    sections = re.split(r"^### ", p.read_text(encoding="utf-8"), flags=re.M)[1:]
    prose: list[str] = []
    for sec in reversed(sections):
        head, _, body = sec.partition("\n")
        if "undone" in head:
            continue
        lines = [l for l in body.splitlines() if l.strip() and not l.startswith(">") and not l.startswith("_(")]
        text = " ".join(lines).strip()
        if text:
            prose.insert(0, text)
        if len(prose) >= entries:
            break
    if not prose:
        return ""
    per = max_chars // len(prose)
    return " / ".join(_sentences(t, per) for t in prose)


def build_handoff(store: CampaignStore, name: str, limit: int = LIMIT) -> str:
    eng = Engine(store.load(name), store.dice)
    st, cfg = eng.state, eng.cfg
    crew = st.get("crew") or {}
    sess = st.get("session") or {}
    L = [f"# Previously on {crew.get('name') or name} (session {sess.get('n', 1)}, {st['phase']})"]
    if crew:
        L.append(f"Crew T{crew.get('tier')} coin {crew.get('coin')} rep {crew.get('rep')} heat {crew.get('heat')} "
                 f"wanted {crew.get('wanted')}")
    for c in st["characters"].values():
        harm = ",".join(h for k in ("4", "3", "2", "1") for h in c["harm"][k])
        sa = eng.special_armor_ability(c)
        bits = [f"stress {c['stress']}/{cfg['stress_max']}"]
        if c["trauma"]:
            bits.append(f"trauma {c['trauma']} {','.join(c['traumas'])}".strip())
        if harm:
            bits.append(f"harm {harm}")
        if sa:
            bits.append(f"{sa} {'spent' if c['armor']['special_used'] else 'ready'}")
        if c.get("pending"):
            bits.append("PENDING " + ",".join(p["type"] for p in c["pending"]))
        L.append(f"- {c['name']}: " + ", ".join(bits))
    live = [c for c in st["clocks"].values() if not c.get("completed")]
    if live:
        L.append("Clocks: " + "; ".join(f"{c['name']} {c['filled']}/{c['size']}" + (" frozen" if c.get("frozen") else "")
                                       for c in live))
    if st.get("score"):
        sc = st["score"]
        L.append(f"In a score: {sc['name']} vs {sc.get('target')}, {sc['position']}/{sc['effect']}")
    threads = [t for t in st["threads"] if t.get("status") == "open"]
    if threads:
        L.append("Open threads: " + " | ".join(f"{t['id']}{' [decision]' if is_decision_thread(t) else ''} {t['text'][:60]}"
                                               for t in threads[-6:]))
    if st.get("pending_consequences"):
        L.append("PENDING consequences: " + "; ".join(f"{p['id']} {p['character']} '{p['text']}'"
                                                     for p in st["pending_consequences"]))
    scene_probe = last_scene(store, name, max_chars=600)
    prn = pronouns_in(st, "\n".join(L) + "\n" + scene_probe)
    if prn:
        L.append("Pronouns: " + prn)
    head = "\n".join(L)
    room = max(200, limit - len(head) - 40)
    scene = last_scene(store, name, max_chars=min(600, room))
    text = head + (f"\nLast scene: {scene}" if scene else "")
    if len(text) > limit:
        text = text[: limit - 3].rstrip() + "..."
    return text


def write_handoff(store: CampaignStore, name: str) -> str:
    text = build_handoff(store, name)
    atomic_write_text(store.dir(name) / "handoff.md", text + "\n")
    return text
