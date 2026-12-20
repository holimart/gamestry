"""Hidden truths: what the GM decides about an NPC, place, mystery or job BEFORE the player guesses (round 16).

The GM commits to motives, secrets, lies and ties first, so the session knows them before the player's guesses
arrive. A guess that matches is confirmed through the fiction; a harmless difference may be adopted (recorded as a
new truth); a guess that contradicts a hidden truth stays wrong, and the truth becomes the surprise. The LLM GM
judges the clash; this module only keeps the record, checks a new truth against canon, and keeps it out of sight.

campaigns/<c>/canon/secrets.jsonl is an append-only event list (SQLite: table gm_secret):
    {"op": "add", "sid": "H3", "subject": "Silas Venn", "kind": "npc", "slot": "want", "text": "...",
     "ref": "s4.t12", "session": 4, "ts", "origin": "gm"}
    {"op": "reveal", "sid": "H3", "how": "Pip found the letters", "ref": "s5.t40", "ts"}
    {"op": "drop", "sid": "H3", "why": "retired: the story went elsewhere", "ts"}
Status is derived: hidden until revealed (public) or dropped. Hidden truths stay hidden across sessions; they never
reach the dashboard, recall or the story log. `just secrets` (OOC) lets the player peek after the campaign.

    prep(cdir, subject, kind)             what canon says + far facts + the slots to fill (GM-only text)
    Secrets(cdir).add/reveal/drop/items   the record;  add_checked(...) validates against canon first
"""
from __future__ import annotations

import re
from pathlib import Path

from .log import now

GM_ONLY = "[GM-only, never mention to the player]"
KINDS = ("npc", "place", "mystery", "job", "scene", "faction")
SLOTS: dict[str, list[tuple[str, str]]] = {
    "npc": [("want", "what they want right now: concrete, their own business (not the crew's plot unless canon "
                     "says so)"),
            ("secret", "one thing they hide, and from whom"),
            ("lie", "one thing they tell (the crew or others) that is not true"),
            ("if_ignored", "what happens if the crew does nothing (suggest a clock: name + size + scope long)"),
            ("tie", "AT MOST one tie to another person or faction: prefer a far one from the list above, or none")],
    "faction": [("want", "the faction's goal this month"), ("secret", "what it hides (weakness, debt, traitor)"),
                ("lie", "its public story"), ("if_ignored", "its next move if nobody interferes (a clock)"),
                ("tie", "at most one tie: prefer a far one, or none")],
    "place": [("holder", "who holds or watches it, and why"), ("secret", "what is hidden there"),
              ("danger", "the danger nobody mentions"), ("if_ignored", "what changes there soon (a clock)"),
              ("tie", "at most one tie: prefer a far one, or none")],
    "mystery": [("truth", "what really happened (one paragraph, settled now)"),
                ("who_knows", "who knows it, and what each would want for it"),
                ("clues", "three fair clues, each findable in a different way"),
                ("misread", "the obvious wrong answer, and why it looks right"),
                ("if_ignored", "what the truth does next if nobody digs (a clock)")],
    "job": [("real_reason", "the client's real reason (not the one they give)"),
            ("unsaid", "what the client does not say about the target"),
            ("opposition", "who stands in the way, their tier and quality (tier gap -> effect/position)"),
            ("complication", "the complication waiting inside the job, unrelated to the main plot"),
            ("if_ignored", "what happens if the crew turns it down")],
    "scene": [("wants", "what each NPC present wants in this scene"),
              ("about_to_happen", "what happens in a minute if nobody acts"),
              ("texture", "one detail from the far facts above, unconnected to the plot")],
}


def _flatten(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


class Secrets:
    REL = "canon/secrets.jsonl"

    def __init__(self, campaign_dir: str | Path, space=None):
        from ..storage import space_for_dir

        self.cdir = Path(campaign_dir)
        self.space = space or space_for_dir(campaign_dir)

    def events(self) -> list[dict]:
        return self.space.read_jsonl(self.REL, errors="replace") if self.space.exists(self.REL) else []

    def _append(self, ev: dict) -> dict:
        ev = {**ev, "ts": ev.get("ts") or now()}
        self.space.append_jsonl(self.REL, [ev])
        return ev

    def items(self) -> list[dict]:
        out: dict[str, dict] = {}
        for ev in self.events():
            sid = ev.get("sid")
            if ev.get("op") == "add":
                out[sid] = {**{k: v for k, v in ev.items() if k != "op"}, "status": "hidden"}
            elif sid in out and ev.get("op") == "reveal":
                out[sid].update(status="revealed", how=ev.get("how", ""), revealed_ref=ev.get("ref", ""))
            elif sid in out and ev.get("op") == "drop":
                out[sid].update(status="dropped", why=ev.get("why", ""))
        return list(out.values())

    def next_id(self) -> str:
        n = max([int(str(e.get("sid", ""))[1:]) for e in self.events()
                 if e.get("op") == "add" and str(e.get("sid", ""))[1:].isdigit()] or [0])
        return f"H{n + 1}"

    def about(self, subject: str, status: tuple = ("hidden",)) -> list[dict]:
        keys = _keys(subject)
        return [i for i in self.items() if i["status"] in status and keys & _keys(i.get("subject", ""))]

    def where_now(self) -> tuple[str, int | None]:
        """(narration id, session) of the latest canon turn: the provenance of a new truth."""
        try:
            from .log import NarrationLog

            log = NarrationLog(self.cdir, space=self.space)
            if log.exists():
                t = log.tail(1)
                if t:
                    return t[-1].get("id", ""), t[-1].get("session")
        except Exception:  # noqa: BLE001
            pass
        return "", None

    def add(self, subject: str, text: str, slot: str = "", kind: str = "npc", origin: str = "gm") -> dict:
        ref, session = self.where_now()
        return self._append({"op": "add", "sid": self.next_id(), "subject": subject.strip(), "kind": kind,
                             "slot": slot, "text": _flatten(text), "ref": ref, "session": session, "origin": origin})

    def reveal(self, sid: str, how: str = "", ref: str = "") -> dict:
        self._need(sid)
        return self._append({"op": "reveal", "sid": sid, "how": how, "ref": ref or self.where_now()[0]})

    def drop(self, sid: str, why: str = "") -> dict:
        self._need(sid)
        return self._append({"op": "drop", "sid": sid, "why": why})

    def _need(self, sid: str) -> None:
        if sid not in {i["sid"] for i in self.items()}:
            raise KeyError(f"no hidden truth {sid}")

    @staticmethod
    def fmt(it: dict) -> str:
        slot = f"{it['slot']}: " if it.get("slot") else ""
        s = f"{it['sid']} [{it.get('subject')}] {slot}{it.get('text')}"
        if it.get("ref"):
            s += f" (set {it['ref']})"
        if it["status"] == "revealed":
            s += f" — REVEALED{': ' + it['how'] if it.get('how') else ''}"
        elif it["status"] == "dropped":
            s += f" — dropped{': ' + it['why'] if it.get('why') else ''}"
        return s

    def render(self, subject: str = "", include_all: bool = False) -> str:
        sts = ("hidden", "revealed", "dropped") if include_all else ("hidden",)
        its = self.about(subject, sts) if subject else [i for i in self.items() if i["status"] in sts]
        if not its:
            return f"No hidden truths{' about ' + subject if subject else ''} yet."
        return "\n".join("- " + self.fmt(i) for i in its)


STOPW = {"the", "old", "mother", "father", "lady", "lord", "sister", "brother", "captain", "master", "of", "and"}


def _keys(name: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9']+", (name or "").lower()) if len(w) > 2 and w not in STOPW}


def gm_block(cdir: str | Path, names: list[str], space=None) -> str:
    """'\\n\\n' + the hidden truths about these names, for a GM-only lookup ('' when none)."""
    try:
        s = Secrets(cdir, space=space)
        if not s.space.exists(Secrets.REL):
            return ""
        seen: dict[str, dict] = {}
        for n in names:
            for it in s.about(n):
                seen[it["sid"]] = it
    except Exception:  # noqa: BLE001 - never breaks a lookup
        return ""
    if not seen:
        return ""
    return (f"\n\n{GM_ONLY} Hidden truths you already set (keep them; a player guess that contradicts one is "
            "wrong, and the truth is your surprise):\n" + "\n".join("- " + Secrets.fmt(i) for i in seen.values()))


# ---------------------------------------------------------------------------------------------- canon check
HARD = ("DEAD", "PRONOUN", "OUTDATED", "SIDE")


def check_truth(cdir: str | Path, subject: str, text: str) -> tuple[list[str], list[str]]:
    """(contradictions, warnings) of a new hidden truth against the lore store (the deterministic lore check:
    dead people, pronouns, superseded values, left/right) and the corrections (NOT TRUE facts)."""
    from .ops import Canon

    c = Canon(cdir)
    st = c.lore
    if st is None:
        return [], []
    from ..lore.check import check

    hard, warn = [], []
    out = check(st, f"{subject}: {text}")
    for line in out.splitlines():
        if line.startswith("OK"):
            continue
        tag = line.split(":", 1)[0]
        if tag in HARD:
            hard.append(line)
        elif tag == "UNKNOWN":
            warn.append(line.split(" is not in the lore")[0] + " is not in the lore yet: fine for a hidden truth; "
                        "record them when they appear in play.")
    low = _keys(text)
    for f in st.facts:  # a truth that restates something canon marked NOT TRUE
        if f.get("attr") == "not_true" and f.get("status") != "superseded":
            m = re.search(r'"(.+?)" is not canon', f.get("value") or "")
            if m and len(_keys(m.group(1)) & low) >= max(3, len(_keys(m.group(1))) * 2 // 3):
                hard.append(f"NOT TRUE: canon corrected this already: {f['value'][:200]}")
    return hard, warn


def llm_contradictions(cdir: str | Path, subject: str, text: str) -> list[str]:
    """The canon draft check (an LLM call against the narration log) on one truth; [] when unavailable."""
    from .ops import Canon

    c = Canon(cdir)
    if not c.enabled:
        return []
    try:
        r = c.check_draft(f"{subject}: {text}")
    except Exception:  # noqa: BLE001
        return []
    if r.get("error") or r.get("ok"):
        return []
    return [f"CANON: \"{i.get('claim', '')}\" vs \"{i.get('canon', '')}\"" + (f" [{i['ref']}]" if i.get("ref") else "")
            for i in r.get("issues") or []]


def add_checked(cdir: str | Path, subject: str, truths: list[str], kind: str = "npc", force: bool = False,
                llm: bool = False) -> str:
    """Record truths ("slot: text" or plain text). A truth that contradicts canon is refused unless force=True.
    llm=True adds the canon draft check (an LLM call over the narration log) to the deterministic lore check."""
    if not subject.strip():
        raise ValueError("secret add needs a subject (who or what the truth is about)")
    truths = [t for t in (truths or []) if t and t.strip()]
    if not truths:
        raise ValueError('secret add needs at least one truth, e.g. "want: to sell the ledger before the Watch finds it"')
    kind = kind if kind in KINDS else "npc"
    s = Secrets(cdir)
    lines, refused = [], []
    for t in truths:
        m = re.match(r"\s*([a-z_]{2,20})\s*:\s*(.+)", t, re.S)
        slot, text = (m.group(1), m.group(2)) if m else ("", t)
        hard, warn = check_truth(cdir, subject, text)
        if llm and not hard:
            hard = llm_contradictions(cdir, subject, text)
        if hard and not force:
            refused.append(f"REFUSED ({slot or 'truth'}): {_flatten(text)[:120]}\n  " + "\n  ".join(hard[:3]))
            continue
        it = s.add(subject, text, slot=slot, kind=kind)
        lines.append(f"recorded {it['sid']} {slot + ': ' if slot else ''}{it['text'][:100]}"
                     + (" (forced past: " + "; ".join(hard[:2]) + ")" if hard else ""))
        lines += ["  note: " + w for w in warn[:2]]
    out = "\n".join(lines + refused)
    if refused:
        out += ("\nA hidden truth must never contradict canon. Change it to fit, or pass force only if canon is wrong "
                "(then record a retcon too).")
    return f"{GM_ONLY} " + out


# ---------------------------------------------------------------------------------------------- prep
def prep(cdir: str | Path, subject: str, kind: str = "npc", budget: int = 1800) -> str:
    """Before an important NPC, place, mystery or job reaches the player: what canon already says (never contradict
    it), the truths already set, far facts and a tactic, then the slots to commit to with secret add."""
    from .ops import Canon

    kind = kind if kind in SLOTS else "npc"
    subject = (subject or "").strip()
    if not subject:
        raise ValueError("prep needs a subject (a name, a place, or a one-line mystery/job)")
    c = Canon(cdir)
    parts = [f"{GM_ONLY} PREP: {subject} ({kind}). Decide before the player guesses; record with secret add."]
    canon = ""
    try:
        if c.enabled and kind in ("npc", "faction", "place"):
            d = c.dossier(subject, budget=budget)
            if len(d.strip().splitlines()) > 1:
                canon = d
        if not canon and c.enabled:
            r = c.recall(subject, k=3, limit=400)
            canon = r if r and (" 0 passage(s)" not in r or "FACTS" in r) else ""
        if not canon and c.lore is not None:
            from ..lore.query import who

            w = who(c.lore, subject, budget)
            canon = "" if w.startswith("No entity") else w
    except Exception as e:  # noqa: BLE001
        canon = f"(canon lookup failed: {e})"
    canon = canon.strip()
    if len(canon) > budget:
        canon = canon[:budget - 15] + "\n…(truncated)"
    parts.append("What canon already says (never contradict it):\n" + (canon or f"Nothing yet about {subject}: it "
                 "is new. Stay inside the city's canon and the campaign's facts."))
    hidden = Secrets(cdir).about(subject)
    if hidden:
        parts.append("Hidden truths already set (build on them, don't replace them):\n"
                     + "\n".join("- " + Secrets.fmt(i) for i in hidden))
    if c.lore is not None:
        from ..lore.far import footer

        far = footer(c.lore, subject).strip()
        if far:
            parts.append(far.replace(f"{GM_ONLY} ", ""))
    slots = SLOTS[kind]
    parts.append("Commit to these now (short, concrete; at most ONE new link to the main antagonist this session; "
                 "most people have their own unrelated agenda):\n"
                 + "\n".join(f"- {k}: {why}" for k, why in slots))
    ex = " ".join(f'"{k}: ..."' for k, _ in slots[:3])
    parts.append(f"Then: secret add \"{subject}\" {ex} --kind {kind}   (MCP: secret(op='add', subject=..., "
                 f"truths=[...], kind='{kind}')). Reveal one in play only through the fiction; mark it with "
                 "secret reveal <id>.")
    return "\n\n".join(parts)


def peek(cdir: str | Path) -> str:
    """OOC: every truth, hidden ones included (the player asked to look behind the screen)."""
    s = Secrets(cdir)
    its = s.items()
    if not its:
        return "No hidden truths recorded."
    hidden = sum(1 for i in its if i["status"] == "hidden")
    return (f"OOC: behind the GM's screen ({hidden} still hidden; spoilers):\n"
            + "\n".join("- " + s.fmt(i) for i in its))
