"""Pure rules engine for Blades in the Dark.

No I/O here. An ``Engine`` wraps a state dict (mutated in place), a ``Dice``
and the merged rules config.

Philosophy: a bookkeeping *helper*, not a gatekeeper.
- ``RuleError`` is raised only for nonsense input (unknown character, bad enum,
  non-numeric values, missing required arguments).
- Rules-as-written violations go through ``self.check()``: by default the
  action is applied anyway and a warning is recorded in ``self.warnings``.
  With config ``strict: true`` they raise, unless ``override=True``.
  Overrides are recorded in ``self.overrides`` and logged.
- Everything the engine does automatically is announced in ``self.auto``.
"""
from __future__ import annotations

import copy
import json
import re
from typing import Any, Sequence

from . import consequence as cq
from . import data as gamedata
from . import features as feats
from .dice import Dice, roll_pool
from .errors import RuleError

PHASES = ("free_play", "score", "downtime")
ALL_ACTIONS = [
    "hunt", "study", "survey", "tinker",
    "finesse", "prowl", "skirmish", "wreck",
    "attune", "command", "consort", "sway",
]


def slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")
    return s or "x"


def split_top(text: str, seps: str = ",;") -> list[str]:
    """Split on separators outside (), [] and {} (round 12: 'vial (second dose, for Pip)' stays one item)."""
    out, cur, depth = [], [], 0
    for c in str(text or ""):
        if c in "([{":
            depth += 1
        elif c in ")]}" and depth:
            depth -= 1
        if c in seps and depth == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(c)
    out.append("".join(cur))
    return [x.strip() for x in out if x.strip()]


CLOCK_SCOPES = ("scene", "score", "session", "long")


def new_session(n: int = 1) -> dict:
    return {"n": n, "desperate": {}, "actions": {}, "rolls": 0, "clock_ticks": {}}


def new_state(name: str) -> dict:
    """An empty campaign state with every top-level key present."""
    return {
        "meta": {"schema_version": 3, "campaign": name, "seq": 0},
        "config": {},
        "phase": "free_play",
        "characters": {},
        "crew": None,
        "factions": {},
        "clocks": {},
        "archived_clocks": {},
        "assets": [],
        "threads": [],
        "notes": [],
        "sections": [],
        "session_log": [],
        "score": None,
        "downtime": None,
        "last_roll": None,
        "pending_consequences": [], "npcs": {}, "places": {},
        "history": [],
        "session": new_session(),
    }


GENERIC_WORDS = {"the", "old", "sister", "brother", "master", "captain", "mother", "father", "councilman", "lt",
                 "lieutenant", "sergeant", "city", "watch", "spirit", "wardens", "house", "rival", "smugglers", "dealer",
                 "trader", "lady", "lord", "doctor", "the"}
# actions that often do the same job (Sway 0 at a negotiation when Consort 1 is there): the 0d guard keys on these
ACTION_SIBLINGS = {"sway": ["consort", "command"], "consort": ["sway"], "command": ["sway", "skirmish"],
                   "study": ["survey", "tinker"], "survey": ["study", "hunt"], "hunt": ["survey"],
                   "tinker": ["study", "finesse"], "finesse": ["prowl", "tinker"], "prowl": ["finesse"],
                   "skirmish": ["wreck", "command"], "wreck": ["skirmish"], "attune": ["study"]}
MENU_TEXT = re.compile(r"(?:,|;)\s*or\b|\bor\b.*\bor\b|^\s*either\b|\bor\s+(?:take|lose|suffer|tick|mark)\b|"
                       r"\b(?:option|choose)\b|\?\s*$|"
                       # round 12: two outcomes as clauses: 'the guard stirs or someone below spots her'
                       r"\b[a-z]{3,}s\s+or\s+(?:someone|somebody|something|another|(?:the|a|an)\s+\w+(?:\s+\w+)?\s+[a-z]{3,}s\b)",
                       re.I)
DECISION_TEXT = re.compile(r"^\s*(PENDING|DECISION)\b|\bdecision\b|\bdecide\b|^\s*(Tell|Ask|Choose|Decide|Confront)\b", re.I)


UI_WORDS = {"resist", "accept", "both", "how", "push", "option", "options", "cost", "result", "roll", "yes", "no",
            "either", "neither", "pay", "skip", "take", "the", "this", "that", "what", "when", "then", "your", "you",
            "and", "but", "she", "her", "his", "they", "with", "from", "into", "after", "before", "where", "which",
            "while", "now", "still", "just", "every", "each", "one", "two", "three", "who", "why", "here", "there"}
KNOWN_PLACES = {"doskvol", "duskwall", "barrowcleft", "brightstone", "charhollow", "charterhall", "coalridge",
                "crow's foot", "crows foot", "dunslough", "nightmarket", "silkshore", "six towers", "whitecrown",
                "the docks", "docks", "ironhook", "lockport", "iruvia", "iruvian", "skovlan", "skovlander", "severos",
                "tycheros", "akoros", "dagger isles", "towers", "void sea", "lost district", "gaddoc rail"}
MULTI_NAME = re.compile(r"\b([A-Z][a-z'][a-z'-]+(?:\s+(?:of\s+|de\s+)?[A-Z][a-z'][a-z'-]+)+)\b")


TITLES = (r"Master|Mistress|Mother|Father|Brother|Sister|Old|Lady|Lord|Baron|Baroness|Captain|Capt\.|Lt\.|"
          r"Lieutenant|Sergeant|Sgt\.|Sgt|Clerk|Inspector|Doctor|Dr\.|Councilman|Councillor|Madam|Matron|Steward|"
          r"Warden|Widow|Deacon|Magistrate|Constable|Officer|Bosun|Foreman")
TITLE_NAME = re.compile(rf"\b((?:{TITLES})\s+[A-Z][a-z'][a-z'-]+(?:\s+[A-Z][a-z'][a-z'-]+)?)")


def build_aliases(state: dict) -> dict[str, dict]:
    """{alias: {kind, id}}: leader / member names found in faction pronouns, notes and upkeep lines
    ('Old Marr' -> rival_smugglers, 'Master Oswin Crane' -> ledger_house)."""
    out: dict[str, dict] = {}
    facs = state.get("factions") or {}
    fac_names = {f["name"].lower() for f in facs.values()}
    blocked = {str(a).lower() for a in state.get("alias_blocked") or []}  # `alias drop` keeps them out
    pcs = {c["name"].lower() for c in (state.get("characters") or {}).values()}
    pr = re.compile(r"\b(?:he/him|she/her|they/them|it/its)\b", re.I)

    def add(name: str, fid: str) -> None:
        name = name.strip(" :,-.;")
        if len(name) < 3 or name.lower() in fac_names or name.lower() in pcs or name.lower() in blocked:
            return
        out.setdefault(name, {"kind": "faction", "id": fid})
    for fid, f in facs.items():
        for part in re.split(r"\s*;\s*", f.get("pronouns") or ""):
            m = pr.search(part)
            if m and part[: m.start()].strip(" :,-"):
                add(part[: m.start()], fid)
        for m in TITLE_NAME.finditer(f.get("notes") or ""):
            add(m.group(1), fid)
    for u in (state.get("crew") or {}).get("upkeep", []):
        m = re.match(r"\s*(.+?)\s*\((.+?)\)\s*$", u.get("to") or "")
        if m:
            fid = next((k for k, f in facs.items() if f["name"].lower() == m.group(1).lower()), None)
            if fid:
                add(m.group(2), fid)
    # round 12: short forms - 'Master Oswin Crane' -> 'Master Crane', 'Crane'; 'Old Marr' -> 'Marr'
    title = re.compile(rf"^(?:{TITLES})$")
    short: dict[str, set[str]] = {}
    for full, v in list(out.items()):
        words = full.split()
        if len(words) < 2:
            continue
        sur = words[-1]
        forms = []
        if len(sur) >= 4 and sur[0].isupper() and sur.lower() not in GENERIC_WORDS:
            forms.append(sur)
            if title.match(words[0]) and len(words) > 2:
                forms.append(f"{words[0]} {sur}")
        for f in forms:
            short.setdefault(f, set()).add(v["id"])
    for f, ids in short.items():
        if len(ids) == 1 and f not in out:  # a surname two factions share is ambiguous: skip it
            add(f, next(iter(ids)))
    # 'Pell' and 'Sister Ines' already resolve as parts of 'Pell + Sister Ines'
    return {a: v for a, v in out.items()
            if not any(a.lower() == p.strip().lower() for f in facs.values()
                       for p in re.split(r"\s*[+/(),;]\s*|\s+and\s+", f["name"]))}


def new_session_names(state: dict, text: str, known: Sequence[str] = (), min_count: int = 2) -> list[str]:
    """New NPC names in the session's journal the campaign doesn't know, seen >= min_count times: capitalized
    MULTIWORD names mid-sentence (sentence-start words, UI words, possessives like "Ilaria's Fortitude" and known
    places excluded), and role-titled names anywhere ("Sgt. Hale", "Clerk Dunmore"; later bare "Hale" counts)."""
    blob = json.dumps(state, ensure_ascii=False).lower()
    known_low = {k.lower() for k in known}
    counts: dict[str, int] = {}
    for m in MULTI_NAME.finditer(text or ""):
        words = m.group(1).split()
        before = text[: m.start()].rstrip()
        if not before or before[-1] in '.!?:"\u201c\n*#>-|(':
            words = words[1:]  # the first word is a sentence start, not evidence of a name
        while words and words[0].lower() in UI_WORDS:
            words = words[1:]
        if len(words) < 2 or any("'s" in w or "\u2019s" in w for w in words):
            continue
        name = " ".join(words)
        low = name.lower()
        if low in KNOWN_PLACES or any(w.lower() in UI_WORDS for w in words) or low in known_low or low in blob:
            continue
        if TITLE_NAME.fullmatch(name):
            continue  # counted below
        counts[name] = counts.get(name, 0) + 1
    titled: dict[str, str] = {}
    for m in TITLE_NAME.finditer(text or ""):
        name = m.group(1)
        if "'s" in name or name.lower() in known_low or name.lower() in blob:
            continue
        surname = name.split()[-1]
        if surname.lower() in UI_WORDS or surname.lower() in KNOWN_PLACES or surname.lower() in known_low:
            continue
        titled.setdefault(surname, name)
    for surname, name in titled.items():
        counts[name] = max(counts.get(name, 0), len(re.findall(rf"\b{re.escape(surname)}\b", text)))
    return [n for n, c in sorted(counts.items(), key=lambda x: -x[1]) if c >= min_count][:6]


def is_decision_thread(t: dict) -> bool:
    tags = [str(x).lower() for x in t.get("tags") or []]
    return "decision" in tags or "pending" in tags or str(t.get("text", "")).upper().startswith("PENDING")


def thread_names(text: str) -> list[str]:
    """Proper names in a thread text (Title-case words, not the first word, not ALL CAPS)."""
    words = re.findall(r"[A-Za-z][A-Za-z'.]+", text or "")
    out = []
    for i, w in enumerate(words):
        w = w.rstrip(".'")
        if i == 0 or len(w) < 3 or w.isupper() or not w[0].isupper():
            continue
        if w.lower() in ("the", "and", "but", "tell", "about", "pending", "decision", "keep", "stop"):
            continue
        out.append(w)
    return list(dict.fromkeys(out))


def normalize(state: dict) -> dict:
    """Bring older states up to the current schema (idempotent)."""
    state.setdefault("session", new_session())
    state.setdefault("history", [])
    state.setdefault("last_roll", None)
    state.setdefault("pending_consequences", [])
    state.setdefault("npcs", {})
    state.setdefault("places", {})
    if "aliases" not in state:
        state["aliases"] = build_aliases(state)
    meta = state.setdefault("meta", {})
    if meta.get("schema_version", 2) < 3:
        # round 9 migration: seed threads with decision semantics get the 'decision' tag
        for t in state.get("threads", []):
            if t.get("status") == "open" and DECISION_TEXT.search(t.get("text", "")):
                tags = t.setdefault("tags", [])
                if "decision" not in tags:
                    tags.append("decision")
        meta["schema_version"] = 3
    crew = state.get("crew")
    if crew:
        if "obligations" in crew and "upkeep" not in crew:
            crew["upkeep"] = crew.pop("obligations")
        crew.setdefault("upkeep", [])
        for u in crew["upkeep"]:
            u.setdefault("auto", True)
            u.setdefault("owed", 0)
        crew.setdefault("pending", [])
    for ch in state.get("characters", {}).values():
        ch.setdefault("pending", [])
        ch.setdefault("facts", [])
    return state


def blank_character(cid: str, name: str, playbook: str) -> dict:
    return {
        "id": cid,
        "name": name,
        "alias": None,
        "playbook": playbook,
        "player": None,
        "heritage": None,
        "background": None,
        "abilities": [],
        "friend": None,
        "rival": None,
        "vice": {"type": None, "purveyor": None},
        "actions": {a: 0 for a in ALL_ACTIONS},
        "stress": 0,
        "trauma": 0,
        "traumas": [],
        "harm": {"1": [], "2": [], "3": [], "4": []},
        "healing": 0,
        "armor": {"armor_used": False, "heavy_used": False, "special_used": False},
        "xp": {"insight": 0, "prowess": 0, "resolve": 0, "playbook": 0},
        "pending": [],
        "stash": 0,
        "owes": None,
        "joined": None,
        "status": "active",
        "pronouns": None,
        "facts": [],
    }


def _int(v: Any, what: str) -> int:
    try:
        if isinstance(v, bool):
            raise ValueError
        return int(v)
    except (TypeError, ValueError):
        raise RuleError(f"{what} must be a number, got {v!r}.", rule="input") from None


_SOFT_TAIL = re.compile(r"(?:[;.]\s*|\s+)[^.;]*\b(anyway|applied|clamped|counted|ignored|noted only|recorded|"
                        r"nothing changed|nothing cleared|unpaid|not spent|charged \d+)\b[^.;]*\.?\s*$", re.I)


def _strip_soft(msg: str) -> str:
    """Drop the 'applied anyway' tail of a soft-rule message (used in strict mode)."""
    out = _SOFT_TAIL.sub(".", msg).strip()
    return out if out != "." else msg


class Engine:
    def __init__(self, state: dict, dice: Dice | None = None, config: dict | None = None,
                 override: bool = False, override_reason: str = "", features: Any = None):
        self.state = normalize(state)
        self.dice = dice or Dice()
        self.cfg = gamedata.rules_config(state.get("config"))
        if config:
            self.cfg.update(config)
        self.feat = feats.resolve(gamedata.load("rules").get("features"),
                                  (state.get("config") or {}).get("features"), features)
        self.override = bool(override)
        self.override_reason = override_reason
        self.events: list[dict] = []
        self.warnings: list[str] = []
        self.overrides: list[str] = []
        self.auto: list[str] = []
        self.notes_for_gm: list[str] = []  # contextual reminders produced by this call
        self.next_notes: list[str] = []    # '⚠ ...' lines for the response's `next` (think first)
        self.narrations: list[dict] = []   # per-item prose (batched downtime) for the journal
        self.touched: set[str] = set()     # names of entities involved (for hooks)
        self.recent_text = ""              # recent journal prose (set by the server; for reminders)
        self._playbooks = None
        self._crews = None

    # ------------------------------------------------------------------ data
    @property
    def playbooks(self) -> dict:
        if self._playbooks is None:
            self._playbooks = gamedata.load("playbooks")
        return self._playbooks

    @property
    def crews(self) -> dict:
        if self._crews is None:
            self._crews = gamedata.load("crews")
        return self._crews

    @property
    def strict(self) -> bool:
        return bool(self.cfg.get("strict")) or not self.feat.get("soft_rules", True)

    def auto_on(self, flag: str) -> bool:
        """An auto-apply rule is on when the master switch and its own flag are on."""
        return bool(self.feat.get("auto_apply", True) and self.feat.get(flag, True))

    # --------------------------------------------------------------- helpers
    def event(self, etype: str, reason: str = "", **kw) -> dict:
        ev = {"type": etype, "reason": reason, **kw}
        self.events.append(ev)
        return ev

    def check(self, ok: bool, msg: str, rule: str) -> bool:
        """Soft rule check. True if satisfied. Violations warn (default), raise (strict) or are overridden."""
        if ok:
            return True
        if self.override:
            self.overrides.append(f"{rule}: {msg}")
            self.event("override", self.override_reason, rule=rule, message=msg)
            return False
        if self.strict:
            raise RuleError(_strip_soft(msg) + " (strict mode: not applied; pass override=true with a reason to apply anyway)", rule=rule)
        self.warnings.append(f"RAW ({rule}): {msg}")
        return False

    def announce(self, text: str) -> None:
        self.auto.append(text)

    def char(self, ref: str) -> dict:
        chars = self.state["characters"]
        c = chars.get(ref)
        if c is None:
            low = str(ref).lower()
            for cand in chars.values():
                names = {cand["id"].lower(), (cand.get("name") or "").lower(), (cand.get("alias") or "").lower()}
                if low in names:
                    c = cand
                    break
        if c is None:
            raise RuleError(f"No character '{ref}'. Known: {', '.join(chars) or 'none'}.", rule="character")
        self.touched.add(c["name"])
        return c

    def is_char(self, ref: str) -> bool:
        chars = self.state["characters"]
        low = str(ref).lower()
        return any(low in {c["id"].lower(), (c.get("name") or "").lower(), (c.get("alias") or "").lower()}
                   for c in chars.values())

    @property
    def crew(self) -> dict:
        if not self.state.get("crew"):
            raise RuleError("This campaign has no crew yet. Create one first (create_campaign with crew_*).", rule="crew")
        return self.state["crew"]

    def attr_of(self, action: str) -> str:
        for attr, acts in self.cfg["attributes"].items():
            if action in acts:
                return attr
        raise RuleError(f"Unknown action '{action}'. Actions: {', '.join(ALL_ACTIONS)}.", rule="actions")

    def attribute_rating(self, ch: dict, attr: str) -> int:
        if attr not in self.cfg["attributes"]:
            raise RuleError(f"Unknown attribute '{attr}'. Use insight, prowess or resolve.", rule="attributes")
        return sum(1 for a in self.cfg["attributes"][attr] if ch["actions"].get(a, 0) > 0)

    def attributes(self, ch: dict) -> dict:
        return {a: self.attribute_rating(ch, a) for a in self.cfg["attributes"]}

    def has_ability(self, ch: dict, name: str) -> bool:
        return any(ab["name"].lower() == name.lower() for ab in ch.get("abilities", []))

    def crew_has(self, name: str) -> bool:
        crew = self.state.get("crew") or {}
        low = name.lower()
        return any(x.lower() == low for x in crew.get("abilities", []) + crew.get("upgrades", []))

    def special_armor_ability(self, ch: dict) -> str | None:
        flagged = {ab["name"].lower() for book in self.playbooks["playbooks"].values()
                   for ab in book["abilities"] if ab.get("special_armor")}
        for ab in ch.get("abilities", []):
            if ab["name"].lower() in flagged:
                return ab["name"]
        return None

    def special_armor_text(self, name: str) -> str:
        for book in self.playbooks["playbooks"].values():
            for ab in book["abilities"]:
                if ab["name"] == name:
                    return ab["text"]
        return ""

    def special_armor_def(self, name: str) -> dict:
        for book in self.playbooks["playbooks"].values():
            for ab in book["abilities"]:
                if ab["name"] == name:
                    return ab
        return {}

    # ------------------------------------------------------- consequences (round 9)
    # round 12: vapour/drug words type a consequence as poison only when the PC is the one exposed
    POISON_STRONG = re.compile(r"\b(poison|toxin|venom|acid)", re.I)
    POISON_EXPOSED = re.compile(r"\b(breath|breathe|inhal|swallow|cough|chok|lungs?|gag|woozy|dizzy|retch|sicken|"
                                r"back(?:draft|drafts|fire|fires)|blow(?:s)?back|blows back|gusts? back|"
                                r"in (?:her|his|their|your) (?:face|eyes|mouth|lungs|throat)|on (?:her|his|their|your) skin|"
                                r"(?:she|he|they|you) (?:is|are|gets?|got) dosed)", re.I)

    def _exposed(self, text: str, pc_names: Sequence[str] = ()) -> bool:
        t = text or ""
        if self.POISON_STRONG.search(t) or self.POISON_EXPOSED.search(t):
            return True
        return any(n and re.search(rf"\b{re.escape(n)}\b[^.;]*\b(dosed|drugged|breathes|inhales)", t, re.I) for n in pc_names)

    def consequence_types(self, text: str, harm: int | None = None, harm_type: str | None = None,
                          pc_names: Sequence[str] = ()) -> list[str]:
        types = self._consequence_types(text, harm, harm_type)
        explicit = [t.strip().lower() for t in re.split(r"[,/ ]+", harm_type or "") if t.strip()]
        if "poison" in types and "poison" not in explicit and not self._exposed(text, pc_names):
            types = [t for t in types if t != "poison"]
            if harm and not types:
                types = ["physical"]
        return types

    def _consequence_types(self, text: str, harm: int | None = None, harm_type: str | None = None) -> list[str]:
        if harm_type:
            types = [t.strip().lower() for t in re.split(r"[,/ ]+", harm_type) if t.strip()]
            known = self.cfg.get("resist_attribute_by_type", {})
            bad = [t for t in types if t not in known]
            if bad:
                raise RuleError(f"Unknown consequence type {bad}. Types: {', '.join(sorted(known))}.", rule="input")
            # the text can add a type the GM missed: sleep vapour typed 'physical' is still poison (Fortitude)
            extra = [t for t in cq.classify(text, None, self.cfg.get("consequence_keywords", {}))
                     if t in ("poison", "fatigue", "detection", "supernatural") and t not in types]
            return types + extra
        return cq.classify(text, harm, self.cfg.get("consequence_keywords", {}))

    def resist_attributes(self, types: list[str]) -> list[str]:
        return cq.attributes_for(types, self.cfg.get("resist_attribute_by_type", {}))

    def consequence_options(self, ch: dict, types: list[str], harm: int | None, text: str) -> list[str]:
        """Player-facing choices for a pending consequence: fitting armor first, then the resist attribute(s) with
        the real pool and exact stress odds, then accept."""
        opts: list[str] = []
        smax = self.cfg["stress_max"]
        ab = self.special_armor_ability(ch)
        if ab and not ch["armor"]["special_used"]:
            scope = self.special_armor_def(ab).get("resist_scope", [])
            if cq.armor_fits(scope, types):
                opts.append(f"{ab} special armor: 0 stress (fits {'/'.join(scope)})")
        sc = self.state.get("score") or {}
        items = [i["name"].lower() for i in sc.get("loadout", {}).get(ch["id"], {}).get("items", [])]
        if "physical" in types and "armor" in items and not ch["armor"]["armor_used"]:
            opts.append("normal Armor (declared): 0 stress, physical harm")
        attrs = self.resist_attributes(types) or (["prowess"] if harm else ["insight", "prowess", "resolve"])
        if not types:
            opts.append("(type unclear: pass type=physical|social|mental|detection|supernatural|deception to pin it)")
        for a in attrs:
            opts.append(cq.odds_text(a, self.attribute_rating(ch, a), ch["stress"], smax))
        if ab and not ch["armor"]["special_used"] and not any(o.startswith(ab) for o in opts):
            scope = self.special_armor_def(ab).get("resist_scope", [])
            if types:
                opts.append(f"({ab} covers {'/'.join(scope) or 'its own scope'} only - not this, unless the fiction says so)")
            else:  # untyped: don't steer away from armor that may well fit (being spotted IS detection)
                opts.append(f"({ab} special armor covers {'/'.join(scope) or 'its own scope'}: if this consequence is "
                            f"that, it's an option - re-add with type={scope[0] if scope else 'detection'} to list it)")
        opts.append(f"accept: harm L{harm} '{text}'" if harm else f"accept: '{text}' as stated")
        opts.append("If the player's answer doesn't name ONE of these (e.g. just 'resist', or an armor that isn't "
                    "listed), ask which: never pick for them, never roll the worse pool.")
        return opts

    def record_consequence(self, roll: dict, consequence: str, harm: int | None, harm_type: str | None = None,
                           resist_hint: str | None = None) -> dict:
        """A consequence on a partial/fail waits for the player's choice (consequence_consent)."""
        cid = roll.get("character") or roll.get("leader")
        ch = self.char(cid)
        if harm is not None:
            harm = _int(harm, "harm")
            if harm not in (1, 2, 3, 4):
                raise RuleError("Harm level is 1 (lesser), 2 (moderate), 3 (severe) or 4 (fatal).", rule="input")
        text = consequence or (f"harm level {harm}" if harm else "the consequence")
        if MENU_TEXT.search(text) and self.feat.get("roll_guard", True) and not self.override:
            raise RuleError(f"'{text}' reads like a menu of options. Record the ONE consequence that happens (it becomes "
                            "the harm/consequence label), or override=true.", rule="consequence")
        types = self.consequence_types(text, harm, harm_type, pc_names=self._pc_names(ch))
        meta = self.state.setdefault("meta", {})
        meta["cons_n"] = meta.get("cons_n", 0) + 1
        pend = {"id": f"c{meta['cons_n']}", "character": ch["id"], "text": text, "harm": harm, "types": types,
                "attribute": (self.resist_attributes(types) or ["prowess" if harm else "resolve"])[0],
                "from": f"{roll.get('action')} {roll.get('outcome')} ({roll.get('position')})",
                "log": meta.get("seq", 0) + 1}
        pend["options"] = self.consequence_options(ch, types, harm, text)
        self.state.setdefault("pending_consequences", []).append(pend)
        self.state["session"].setdefault("consequences", []).append(pend["id"])
        if resist_hint:
            self.notes_for_gm.append(f"resist='{resist_hint}' was NOT rolled: the player chooses. Ask, then roll it "
                                     "(resist tool) or pass player_chose_resist=true when they already chose.")
        self.event("consequence_pending", consequence, character=ch["id"], id=pend["id"], harm=harm, types=types)
        return pend

    def _pc_names(self, ch: dict) -> list[str]:
        nm = ch.get("name") or ""
        return [nm, nm.split()[0] if nm else ""]

    def add_consequence(self, character: str, text: str, harm: int | None = None, harm_type: str | None = None) -> dict:
        """Record a consequence after the roll (the GM states it; the player then chooses)."""
        ch = self.char(character)
        lr = self.state.get("last_roll") or {}
        roll = lr if lr.get("character") == ch["id"] else {"character": ch["id"], "action": "-", "outcome": "-",
                                                             "position": "-"}
        return self.record_consequence(roll, text, harm, harm_type)

    RESIST_POLICIES = ("ask", "special_if_in_scope_else_ask", "accept_if_no_harm_else_ask")

    def resist_policy(self, cid: str) -> str:
        pol = (self.state.get("config") or {}).get("resist_policy") or {}
        return pol.get(cid) or pol.get("*") or "ask"

    def apply_resist_policy(self, pend: dict) -> dict | None:
        """The player's standing choice (config.resist_policy) settles the pending consequence, or None = ask."""
        pol = self.resist_policy(pend["character"])
        ch = self.char(pend["character"])
        if pol == "special_if_in_scope_else_ask":
            ab = self.special_armor_ability(ch)
            if ab and not ch["armor"]["special_used"] and \
                    cq.armor_fits(self.special_armor_def(ab).get("resist_scope", []), pend["types"]):
                self.announce(f"{ch['name']}'s standing choice: {ab} special armor when it fits.")
                return self.resolve_consequence(ref=pend["id"], choice="special", reason="resist policy")
        elif pol == "accept_if_no_harm_else_ask" and not pend.get("harm"):
            self.announce(f"{ch['name']}'s standing choice: accept non-harm consequences.")
            return self.resolve_consequence(ref=pend["id"], choice="accept", reason="resist policy")
        return None

    def protect_consequence(self, ref: str | None, character: str | None, by: str, reason: str = "") -> dict:
        """Protect a teammate: the pending consequence moves to another PC (who then resists or accepts it)."""
        pend_list = self.state.setdefault("pending_consequences", [])
        cid = self.char(character)["id"] if character else None
        p = next((x for x in pend_list if (ref and x["id"] == ref) or (not ref and x["character"] == cid)), None)
        if p is None:
            raise RuleError(f"No pending consequence to protect from. Pending: {[x['id'] for x in pend_list] or 'none'}.",
                            rule="input")
        new = self.char(by)
        if new["id"] == p["character"]:
            raise RuleError(f"{new['name']} already faces {p['id']}.", rule="input")
        old = self.char(p["character"])["name"]
        p["character"] = new["id"]
        p["protected"] = old
        prot = self.state["session"].setdefault("protected", [])
        if new["id"] not in prot:
            prot.append(new["id"])
        p["options"] = self.consequence_options(new, p["types"], p.get("harm"), p["text"])
        self.announce(f"{new['name']} protects {old}: {p['id']} '{p['text']}' lands on {new['name']} instead.")
        self.event("consequence_protect", reason, id=p["id"], frm=old, to=new["id"])
        return p

    def _pop_consequence(self, cid: str, ref: str | None = None) -> dict | None:
        pend = self.state.setdefault("pending_consequences", [])
        idx = next((i for i, p in enumerate(pend) if (ref and p["id"] == ref) or (not ref and p["character"] == cid)), None)
        return pend.pop(idx) if idx is not None else None

    def resolve_consequence(self, character: str | None = None, choice: str = "accept", ref: str | None = None,
                            manual: Sequence[int] | None = None, reason: str = "") -> dict:
        """Resolve a pending consequence: choice = accept | insight/prowess/resolve | special/normal/heavy."""
        pend_list = self.state.setdefault("pending_consequences", [])
        if not ref:
            cid = self.char(character)["id"] if character else None
            mine = [x for x in pend_list if cid is None or x["character"] == cid]
            if len(mine) > 1:
                who = self.char(character)["name"] if character else "The PCs"
                raise RuleError(f"{who} has {len(mine)} pending consequences: "
                                + "; ".join(f"{x['id']} '{x['text']}'" for x in mine)
                                + ". Name the one the player is answering: ref=<id> (CLI: consequence <pc> <choice> <id>).",
                                rule="input")
        p = next((x for x in pend_list if (ref and x["id"] == ref) or
                  (not ref and (character is None or x["character"] == self.char(character)["id"]))), None)
        if p is None:
            raise RuleError("No pending consequence" + (f" '{ref}'" if ref else f" for {character}" if character else "")
                            + f". Pending: {[x['id'] for x in pend_list] or 'none'}.", rule="input")
        choice = (choice or "accept").lower()
        if choice == "accept":
            pend_list.remove(p)
            res: dict[str, Any] = {"consequence": p["id"], "accepted": p["text"]}
            if p.get("harm"):
                res["harm"] = self.take_harm(p["character"], p["harm"], p["text"], reason, _accepted=True)
            else:
                self.announce(f"{self.char(p['character'])['name']} accepts '{p['text']}' (apply it: clock / position / adjust).")
            self.event("consequence_accepted", reason, id=p["id"], character=p["character"])
            return res
        if choice in ("special", "normal", "heavy"):
            return self.resist(p["character"], None, p["text"], armor=choice, manual=manual, reason=reason, ref=p["id"])
        return self.resist(p["character"], choice, p["text"], manual=manual, reason=reason, ref=p["id"])

    def check_resist_fit(self, ch: dict, types: list[str], attribute: str | None, armor: str | None) -> None:
        if not types:
            return
        if armor == "special":
            ab = self.special_armor_ability(ch)
            scope = self.special_armor_def(ab).get("resist_scope", []) if ab else []
            if ab and scope and not cq.armor_fits(scope, types):
                self.check(False, f"{ab} covers {'/'.join(scope)}; this consequence reads as {'/'.join(types)}. "
                                  "Applied anyway (GM's call).", "special_armor")
        elif attribute:
            want = self.resist_attributes(types)
            if want and attribute not in want:
                alt = ", ".join(f"{a.capitalize()} {self.attribute_rating(ch, a)}d" for a in want)
                self.check(False, f"{attribute.capitalize()} vs a {'/'.join(types)} consequence: usually {alt}. "
                                  "Rolled as given.", "resist")

    def check_position(self, position: str) -> None:
        if position not in self.cfg["positions"]:
            raise RuleError(f"Position must be one of {self.cfg['positions']}.", rule="position")

    def check_effect(self, effect: str) -> None:
        if effect not in self.cfg["effects"]:
            raise RuleError(f"Effect must be one of {self.cfg['effects']}.", rule="effect")

    def step_effect(self, effect: str, steps: int) -> str:
        effects = self.cfg["effects"]
        i = max(0, min(len(effects) - 1, effects.index(effect) + steps))
        return effects[i]

    def spend_coin(self, n: int, what: str) -> int:
        """Spend up to n coin. Never goes negative; shortfall is a warning. Returns amount spent."""
        crew = self.crew
        if n <= 0:
            return 0
        if crew["coin"] < n:
            self.check(False, f"{what} costs {n} coin but the crew has {crew['coin']}; charged {crew['coin']}.", "coin")
            n = crew["coin"]
        crew["coin"] -= n
        return n

    # ---------------------------------------------------------------- stress
    def add_stress(self, ch: dict, n: int, reason: str) -> dict:
        """Mark stress; at stress_max the PC takes a trauma and stress clears."""
        n = _int(n, "stress")
        old = ch["stress"]
        new = max(0, old + n)
        info: dict[str, Any] = {"character": ch["id"], "old": old, "delta": n}
        smax = self.cfg["stress_max"]
        if new >= smax and not self.auto_on("auto_trauma"):
            ch["stress"] = smax
            info.update(new=smax, trauma=False, trauma_due=True)
            self.notes_for_gm.append(f"{ch['name']} is at {smax} stress: trauma is due (auto_trauma is off) - "
                                     "adjust trauma +1, stress 0, and pick a condition.")
        elif new >= smax:
            ch["stress"] = 0
            ch["trauma"] += 1
            info.update(new=0, trauma=True, trauma_total=ch["trauma"], overflow=new - smax)
            ch["pending"].append({"type": "trauma", "options": self.cfg["trauma_conditions"]})
            self.announce(f"TRAUMA: {ch['name']} hit {smax} stress ({reason}) -> trauma {ch['trauma']}/{self.cfg['trauma_max']}, "
                          "stress cleared, out of the scene. Pick a condition (advance op=choose).")
            if ch["trauma"] >= self.cfg["trauma_max"]:
                ch["status"] = "must_retire"
                info["must_retire"] = True
                self.announce(f"{ch['name']} has {ch['trauma']} trauma and must retire.")
            self.event("trauma", reason, character=ch["id"], trauma=ch["trauma"])
        else:
            ch["stress"] = new
            info.update(new=new, trauma=False)
        self.event("stress", reason, **info)
        return info

    # ------------------------------------------------------------------- xp
    def mark_xp(self, ch: dict, track: str, n: int, reason: str) -> dict:
        if track not in self.cfg["xp_track"]:
            raise RuleError(f"Unknown XP track '{track}'. Use insight, prowess, resolve or playbook.", rule="xp")
        n = _int(n, "xp")
        size = self.cfg["xp_track"][track]
        ch["xp"][track] += n
        advances = 0
        while ch["xp"][track] >= size:
            ch["xp"][track] = ch["xp"][track] - size if self.cfg["xp_overflow_carries"] else 0
            advances += 1
            ch["pending"].append({"type": "advance", "track": track})
        if advances:
            what = "a new special ability" if track == "playbook" else f"+1 dot in a {track} action"
            self.announce(f"{ch['name']}: {track} XP track filled -> advance pending ({what}; advance op=choose).")
        self.event("xp", reason, character=ch["id"], track=track, delta=n, now=ch["xp"][track], advances=advances)
        return {"track": track, "delta": n, "now": ch["xp"][track], "size": size, "advances": advances}

    def _track_session(self, ch: dict, action: str, desperate: bool) -> None:
        s = self.state["session"]
        s["rolls"] = s.get("rolls", 0) + 1
        acts = s.setdefault("actions", {}).setdefault(ch["id"], {})
        acts[action] = acts.get(action, 0) + 1
        if desperate:
            d = s.setdefault("desperate", {})
            d[ch["id"]] = d.get(ch["id"], 0) + 1
            da = s.setdefault("desperate_attr", {}).setdefault(ch["id"], {})
            attr = self.attr_of(action)
            da[attr] = da.get(attr, 0) + 1

    # ============================================================ ACTION ROLL
    def action_roll(
        self,
        character: str,
        action: str,
        position: str = "risky",
        effect: str = "standard",
        push: str | None = None,
        devils_bargain: str | None = None,
        assists: Sequence[str] = (),
        bonus_dice: int = 0,
        penalty_dice: int = 0,
        setup_for: str | None = None,
        push_with_special_armor: bool = False,
        manual: Sequence[int] | None = None,
        reason: str = "",
        intent: str = "",
        expected_dice: int | None = None,
        harm_applies: bool = True,
        confirm: bool = False,
    ) -> dict:
        ch = self.char(character)
        action = action.lower()
        attr = self.attr_of(action)
        self.check_position(position)
        self.check_effect(effect)
        if push not in (None, "dice", "effect", "both"):
            raise RuleError("push must be 'dice' (+1d), 'effect' (+1 effect), 'both' or omitted.", rule="push")
        bonus_dice, penalty_dice = _int(bonus_dice, "bonus_dice"), _int(penalty_dice, "penalty_dice")
        self.check(ch["status"] == "active", f"{ch['name']} is '{ch['status']}' and normally cannot act.", "character")
        push_dice = push in ("dice", "both")
        push_eff = push in ("effect", "both")
        if push_dice and devils_bargain and not self.cfg["allow_push_and_bargain_dice"]:
            self.check(False, "+1d comes from a push OR a devil's bargain, not both; applied both.", "push")

        score = self.state.get("score")
        setup_used = None
        if score and score.get("setups", {}).get(ch["id"]):
            setup_used = score["setups"].pop(ch["id"])
            if setup_used == "effect":
                effect = self.step_effect(effect, 1)
            elif setup_used == "position":
                i = self.cfg["positions"].index(position)
                position = self.cfg["positions"][max(0, i - 1)]
            self.announce(f"Setup from a teammate used: {ch['name']} gets improved {setup_used} on this roll.")

        rating = ch["actions"].get(action, 0)
        intent_text = " ".join(x for x in (intent, reason, devils_bargain or "") if x)
        self._pre_roll_checks(ch, action, rating, effect, push_eff, setup_used, intent_text, confirm)
        pool = rating + bonus_dice - penalty_dice
        parts: dict[str, int] = {"rating": rating}
        harm_notes: list[str] = []
        if harm_applies and self.auto_on("auto_harm_penalties"):
            if ch["harm"]["2"]:
                pool -= 1
                parts["harm"] = -1
                harm_notes.append(f"-1d (level 2 harm: {', '.join(ch['harm']['2'])})")
            if ch["harm"]["1"] and effect != "zero":
                effect = self.step_effect(effect, -1)
                harm_notes.append(f"less effect (level 1 harm: {', '.join(ch['harm']['1'])})")
            if harm_notes:
                self.announce(f"Harm penalty on {ch['name']}'s {action}: " + "; ".join(harm_notes)
                              + " (harm_applies=false if the harm doesn't matter for this roll).")
        if ch["harm"]["3"] and not assists:
            self.check(False, f"{ch['name']} has level 3 harm ({', '.join(ch['harm']['3'])}): needs help (an assist) "
                              "to act. Rolled anyway.", "harm")
        if ch["harm"]["4"]:
            self.check(False, f"{ch['name']} has level 4 harm: catastrophic; acting is the GM's call.", "harm")
        if bonus_dice:
            parts["bonus"] = bonus_dice
        if penalty_dice:
            parts["penalty"] = -penalty_dice
        if push_dice:
            pool += 1
            parts["push"] = 1
        if devils_bargain:
            pool += 1
            parts["devils_bargain"] = 1
        helpers: list[dict] = []
        for h in assists:
            if self.is_char(h):
                hc = self.char(h)
                if hc["id"] == ch["id"]:
                    self.check(False, "A character cannot assist their own roll; ignored.", "assist")
                    continue
                if any(x["id"] == hc["id"] for x in helpers):
                    self.check(False, f"{hc['name']} already assists this roll; counted once.", "assist")
                    continue
                helpers.append({"id": hc["id"], "pc": True})
            else:
                helpers.append({"id": h, "pc": False})
                self.touched.add(h)
            pool += 1
        if helpers:
            parts["assists"] = len(helpers)

        stress_costs = []
        armor_spent = False
        n_push = int(push_dice) + int(push_eff)
        if n_push and push_with_special_armor:
            ab = self.special_armor_ability(ch)
            if ab is None:
                self.check(False, f"{ch['name']} has no special-armor ability to push with; paid stress instead.", "special_armor")
            else:
                adef = self.special_armor_def(ab)
                if adef.get("push_actions") and not cq.push_fits(adef, action, intent_text):
                    self.check(False, f"{ab} pushes only for {'/'.join(adef['push_actions'])} "
                                      f"({', '.join(adef.get('push_keywords', [])[:4])}...), not {action}. Used anyway.",
                               "special_armor")
                self.check(not ch["armor"]["special_used"], f"{ch['name']}'s {ab} is already spent this score; used again anyway.", "special_armor")
                ch["armor"]["special_used"] = True
                armor_spent = True
                n_push -= 1
                self.announce(f"{ch['name']} pushed with {ab} special armor instead of 2 stress.")
        if n_push:
            stress_costs.append(self.add_stress(ch, self.cfg["push_stress"] * n_push, f"push ({push}) on {action}"))
        for h in helpers:
            if h["pc"]:
                stress_costs.append(self.add_stress(self.char(h["id"]), self.cfg["assist_stress"], f"assist {ch['name']}"))

        if expected_dice is not None and _int(expected_dice, "expected_dice") != pool:
            self.check(False, f"expected {expected_dice}d, rolling {pool}d ("
                              + " ".join(f"{k} {v:+d}" if k != "rating" else f"{action} {v}" for k, v in parts.items())
                              + ").", "pool")
        roll = roll_pool(self.dice, pool, manual)
        if push_eff:
            effect = self.step_effect(effect, 1)
        final_effect = self.step_effect(effect, 1) if roll["crit"] else effect

        xp = None
        if position == "desperate" and self.auto_on("auto_desperate_xp"):
            xp = self.mark_xp(ch, attr, 1, f"desperate {action} roll")
            self.announce(f"Desperate roll: {ch['name']} marked 1 {attr} XP ({action} is a {attr} action).")
        self._track_session(ch, action, position == "desperate")

        setup_granted = None
        if setup_for:
            target = self.char(setup_for)
            if roll["outcome"] in ("crit", "success", "partial"):
                if self.state.get("score") is None:
                    setup_granted = {"note": "Setup succeeded; outside a score it is narrative only."}
                else:
                    self.state["score"].setdefault("setups", {})[target["id"]] = "effect"
                    setup_granted = {"for": target["id"], "bonus": "+1 effect on their next roll"}
                    self.announce(f"Setup stored: {target['name']} gets +1 effect on their next roll.")

        result = {
            "roll_type": "action",
            "character": ch["id"],
            "action": action,
            "attribute": attr,
            "position": position,
            "effect": final_effect,
            "pool_parts": parts,
            **roll,
            "devils_bargain": devils_bargain,
            "assists": [h["id"] for h in helpers],
            "stress": stress_costs,
            "special_armor_spent": armor_spent,
            "setup_used": setup_used,
            "setup_granted": setup_granted,
            "desperate_xp": xp,
            "consequence_guide": self.consequence_guide(position, roll["outcome"]),
        }
        self.state["last_roll"] = {k: result[k] for k in ("roll_type", "character", "action", "attribute", "position",
                                                           "effect", "pool", "dice", "zero_d", "result", "crit", "outcome")}
        self.state["last_roll"]["amended"] = []
        self.state["last_roll"]["seq"] = self.state.get("meta", {}).get("seq", 0) + 1
        if self.state.get("score") is not None:
            self.state["score"]["rolls"] = self.state["score"].get("rolls", 0) + 1
        self.event("action_roll", reason, character=ch["id"], action=action, position=position,
                   effect=final_effect, dice=roll["dice"], pool=pool, outcome=roll["outcome"],
                   manual=roll["manual"], devils_bargain=devils_bargain)
        return result

    def guard(self, kind: str, msg: str, confirm: Any = False, strict: bool = False) -> None:
        """Roll guard: raise unless confirmed. strict kinds (crit) only accept a confirm that names the kind
        (confirm='crit') or a confirm re-sent after this guard fired (round 11: no pre-emptive confirm)."""
        if not self.feat.get("roll_guard", True):
            self.warnings.append(msg)
            return
        ok = bool(confirm)
        if strict and ok:
            ok = (isinstance(confirm, str) and kind in confirm.lower()) or kind in getattr(self, "guards_seen", set())
        if ok:
            self.warnings.append(msg + " (confirmed)")
            return
        err = RuleError(msg + f" Confirm only if the table agrees: confirm='{kind}' (CLI --confirm {kind}).", rule="roll_guard")
        err.guard = kind
        self.guards_seen = getattr(self, "guards_seen", set()) | {kind}
        raise err

    def _pre_roll_checks(self, ch: dict, action: str, rating: int, effect: str, push_eff: bool, setup_used: Any,
                         intent: str, confirm: Any = False) -> None:
        """Soft pre-roll checks: 0-rated action, crit effect carried over, unresolved consequence."""
        if rating == 0:
            rated = {a: v for a, v in ch["actions"].items() if v > 0}
            fits = [a for a in cq.intent_alternatives(intent, action) if rated.get(a)]
            # keyed on the action itself: a rated sibling under the same attribute (Sway 0 -> Consort 1)
            sibs = [a for a in ACTION_SIBLINGS.get(action, []) if rated.get(a)]
            alts = list(dict.fromkeys(fits + sibs))
            if alts:
                self.guard("zero_d", f"{ch['name']} has 0 {action} (0d = 2d keep lowest), but "
                                     f"{', '.join(f'{a} {rated[a]}' for a in alts)} could do this. Roll that instead "
                                     f"if it fits the fiction.", confirm, strict=True)
            else:
                self.warnings.append(f"{ch['name']} has 0 {action}: 0d = 2d keep lowest; rated: "
                                     f"{', '.join(f'{a} {v}' for a, v in sorted(rated.items(), key=lambda x: -x[1])[:4])}. "
                                     "Does a rated action fit?")
        lr = self.state.get("last_roll") or {}
        base = (self.state.get("score") or {}).get("effect", "standard")
        effs = self.cfg["effects"]
        if lr.get("crit") and (lr.get("character") == ch["id"] or self.state.get("score") is not None) and not push_eff and setup_used != "effect" \
                and effs.index(effect) > effs.index(base):
            self.guard("crit", f"The last crit's +1 effect belonged to that roll only; this roll would be at {effect} "
                               f"(score effect {base}). Roll at {base} unless this roll's own factors give more.",
                       confirm, strict=True)
        for p in self.state.get("pending_consequences", []):
            if p["character"] == ch["id"]:
                self.warnings.append(f"{ch['name']} still has pending consequence {p['id']} ('{p['text']}'): "
                                     "resolve it first (player picks resist / armor / accept).")

    def amend_last_roll(self, mode: str, devils_bargain: str | None = None, manual: Sequence[int] | None = None,
                        reason: str = "", push_with_special_armor: bool = False, confirm: bool = False) -> dict:
        """Push or take a devil's bargain AFTER seeing the roll (RAW: declared before). Rejected by the roll guard
        unless confirm; then applied with a warning."""
        lr = self.state.get("last_roll")
        if not lr or lr.get("roll_type") != "action":
            raise RuleError("There is no action roll to amend.", rule="push")
        if mode not in ("push_dice", "push_effect", "devils_bargain"):
            raise RuleError("amend mode must be push_dice, push_effect or devils_bargain.", rule="push")
        self.guard("late_push", f"A push or devil's bargain is declared BEFORE the roll; this one would come after "
                                f"seeing {lr['dice']} ({lr['outcome']}). Narrate the result as rolled; ask the player "
                                f"before applying it after the fact.", confirm, strict=True)
        ch = self.char(lr["character"])
        label = "push" if mode.startswith("push") else "devil's bargain"
        self.check(False, f"a {label} is declared before rolling; applied to the last roll anyway.", "push")
        old = {k: lr[k] for k in ("dice", "result", "outcome", "effect")}
        stress = None
        armor_paid = False
        if mode.startswith("push") and push_with_special_armor:
            ab = self.special_armor_ability(ch)
            if ab is None:
                self.check(False, f"{ch['name']} has no special-armor ability to push with; paid stress instead.", "special_armor")
            else:
                self.check(not ch["armor"]["special_used"], f"{ch['name']}'s {ab} is already spent this score; used again anyway.", "special_armor")
                ch["armor"]["special_used"] = True
                armor_paid = True
                self.announce(f"{ch['name']} pushed with {ab} special armor instead of 2 stress.")
        if mode == "push_effect":
            if not armor_paid:
                stress = self.add_stress(ch, self.cfg["push_stress"], f"late push (effect) on {lr['action']}")
            lr["effect"] = self.step_effect(lr["effect"], 1)
        else:
            if mode == "push_dice" and not armor_paid:
                stress = self.add_stress(ch, self.cfg["push_stress"], f"late push (dice) on {lr['action']}")
            die = roll_pool(self.dice, 1, manual)["dice"]
            new_pool = lr["pool"] + 1
            if lr["zero_d"] and new_pool <= 0:
                dice, res, crit = lr["dice"], lr["result"], False  # still 0d or less: the 2d-keep-lowest roll stands
                self.announce("Pool is still 0d or less after +1d; the 2d-keep-lowest result stands.")
            elif lr["zero_d"]:
                dice, res, crit = die, die[0], False   # 0d became 1d: the new die alone counts
            else:
                dice = lr["dice"] + die
                res, crit = max(dice), dice.count(6) >= 2
            from .dice import outcome_of
            lr.update(dice=dice, result=res, crit=crit, outcome=outcome_of(res, crit), pool=new_pool,
                      zero_d=new_pool <= 0)
            if crit and not old["outcome"] == "crit":
                lr["effect"] = self.step_effect(lr["effect"], 1)
        lr.setdefault("amended", []).append(mode if mode != "devils_bargain" else f"devils_bargain: {devils_bargain or ''}")
        voided = []
        if lr["outcome"] in ("success", "crit") and old["outcome"] in ("partial", "fail"):
            # the roll now succeeds: its pending consequence no longer happens
            pend = self.state.setdefault("pending_consequences", [])
            since = lr.get("seq")
            for p in list(pend):
                if p["character"] == ch["id"] and (since is None or p.get("log", 0) >= since):
                    pend.remove(p)
                    voided.append(p["id"])
            if voided:
                self.announce(f"The roll now succeeds: pending consequence {', '.join(voided)} is void.")
        self.announce(f"Last roll amended ({mode}): {old['dice']} -> {lr['dice']}, {old['outcome']} -> {lr['outcome']}.")
        self.event("amend_roll", reason, character=ch["id"], mode=mode, dice=lr["dice"], outcome=lr["outcome"],
                   devils_bargain=devils_bargain)
        return {"roll_type": "action", "amended": mode, "character": ch["id"], "action": lr["action"],
                "attribute": lr["attribute"], "position": lr["position"], "effect": lr["effect"],
                "before": old, "dice": lr["dice"], "result": lr["result"], "crit": lr["crit"],
                "outcome": lr["outcome"], "stress": stress, "voided_consequences": voided,
                "consequence_guide": self.consequence_guide(lr["position"], lr["outcome"])}

    @staticmethod
    def consequence_guide(position: str, outcome: str) -> str:
        if outcome == "crit":
            return "Critical: you do it with increased effect (+1 effect, already applied)."
        if outcome == "success":
            return "Full success: you do it."
        guides = {
            ("controlled", "partial"): "You hesitate: withdraw and try a different approach, or do it with a minor consequence (complication, reduced effect, lesser harm, or worse position).",
            ("controlled", "fail"): "You falter: press on by seizing a risky opportunity, or withdraw and try a different approach.",
            ("risky", "partial"): "You do it, but there's a consequence: harm, complication, reduced effect, or end up desperate.",
            ("risky", "fail"): "Things go badly: harm, complication, end up desperate, or lose this opportunity.",
            ("desperate", "partial"): "You do it, but there's a severe consequence: severe harm, serious complication, or reduced effect.",
            ("desperate", "fail"): "It's the worst outcome: severe harm, serious complication, or lose this opportunity for action.",
        }
        return guides[(position, outcome)] + " (Consequences are not stress; stress comes from push/assist/resist/flashback.)"

    # =========================================================== GROUP ACTION
    def group_action(self, leader: str, action: str, participants: Sequence[str], position: str = "risky",
                     effect: str = "standard", manual: dict | None = None, reason: str = "") -> dict:
        ld = self.char(leader)
        action = action.lower()
        attr = self.attr_of(action)
        self.check_position(position)
        self.check_effect(effect)
        ids = [ld["id"]] + [self.char(p)["id"] for p in participants if self.char(p)["id"] != ld["id"]]
        self.check(len(ids) >= 2, "A group action needs a leader plus at least one other participant.", "group_action")
        manual = manual or {}
        rolls = {cid: roll_pool(self.dice, self.char(cid)["actions"].get(action, 0), manual.get(cid)) for cid in ids}
        order = {"fail": 0, "partial": 1, "success": 2, "crit": 3}
        best_id = max(rolls, key=lambda k: (order[rolls[k]["outcome"]], rolls[k]["result"]))
        best = rolls[best_id]
        fails = sum(1 for r in rolls.values() if r["outcome"] == "fail")
        stress = None
        if fails:
            n = min(fails, 1) if self.has_ability(ld, "Expertise") else fails
            stress = self.add_stress(ld, n, f"group action: {fails} participant(s) failed")
            self.announce(f"Group action: leader {ld['name']} takes {n} stress for {fails} failed roll(s).")
        xps = []
        for cid in ids:
            c = self.char(cid)
            if position == "desperate":
                xps.append(self.mark_xp(c, attr, 1, f"desperate group {action}"))
            self._track_session(c, action, position == "desperate")
        if xps:
            self.announce(f"Desperate group action: each participant marked 1 {attr} XP.")
        final_effect = self.step_effect(effect, 1) if best["crit"] else effect
        self.state["last_roll"] = {"roll_type": "group", "character": ld["id"], "action": action, "attribute": attr,
                                   "position": position, "effect": final_effect, "pool": best["pool"], "dice": best["dice"],
                                   "zero_d": best["zero_d"], "result": best["result"], "crit": best["crit"],
                                   "outcome": best["outcome"], "amended": []}
        self.event("group_action", reason, leader=ld["id"], action=action,
                   dice={k: v["dice"] for k, v in rolls.items()}, outcome=best["outcome"], failed=fails)
        return {"roll_type": "group", "leader": ld["id"], "character": ld["id"], "action": action, "attribute": attr,
                "position": position, "effect": final_effect, "rolls": rolls, "best": best_id,
                "outcome": best["outcome"], "result": best["result"], "dice": best["dice"],
                "failed_participants": fails, "leader_stress": stress, "desperate_xp": xps,
                "consequence_guide": self.consequence_guide(position, best["outcome"])}

    # ============================================================ RESISTANCE
    def resist(self, character: str, attribute: str | None, consequence: str = "", armor: str | None = None,
               bonus_dice: int = 0, manual: Sequence[int] | None = None, reason: str = "", ref: str | None = None,
               _from_harm: bool = False, harm_type: str | None = None) -> dict:
        ch = self.char(character)
        attribute = (attribute or "").lower()
        if armor not in (None, "special", "normal", "heavy"):
            raise RuleError("armor must be 'special', 'normal', 'heavy' or omitted.", rule="armor")
        if not armor and not attribute:
            raise RuleError("Give attribute (insight/prowess/resolve) for a resistance roll, or armor.", rule="input")
        if attribute and attribute not in self.cfg["attributes"]:
            raise RuleError(f"Unknown attribute '{attribute}'. Use insight, prowess or resolve.", rule="attributes")
        pend = None if _from_harm else self._pop_consequence(ch["id"], ref)
        if pend:
            consequence = consequence or pend["text"]
            types = pend["types"]
        else:
            types = self.consequence_types(consequence, None, harm_type) if (consequence or harm_type) else []
        if not _from_harm:
            self.check_resist_fit(ch, types, attribute, armor)
        res = self._resist(ch, attribute, consequence, armor, bonus_dice, manual, reason)
        if pend:
            res["consequence"] = pend["id"]
            if pend.get("harm"):
                lvl = pend["harm"] - 1
                if lvl:
                    res["harm"] = self.take_harm(ch["id"], lvl, pend["text"], reason, _accepted=True)
                    self.announce(f"{ch['name']} resisted '{pend['text']}': harm level {pend['harm']} -> {lvl}.")
                else:
                    self.announce(f"{ch['name']} resisted '{pend['text']}': level 1 harm avoided entirely.")
                    res["harm"] = {"level": 0, "avoided": True}
            else:
                self.announce(f"{ch['name']} resisted '{pend['text']}': reduce or avoid it (GM's call).")
        return res

    def _resist(self, ch: dict, attribute: str, consequence: str, armor: str | None, bonus_dice: int,
                manual: Sequence[int] | None, reason: str) -> dict:
        if armor == "special":
            ab = self.special_armor_ability(ch)
            if ab is None:
                self.check(False, f"{ch['name']} has no special-armor ability (e.g. Shadow, Fortitude); resisted for free anyway.", "special_armor")
                ab = "special armor"
            else:
                self.check(not ch["armor"]["special_used"], f"{ch['name']}'s {ab} is already spent; it recharges at the next score. Used anyway.", "special_armor")
            ch["armor"]["special_used"] = True
            self.event("resist", reason or consequence, character=ch["id"], armor="special", ability=ab, stress=0)
            return {"roll_type": "resist", "character": ch["id"], "armor": "special", "ability": ab, "stress_cost": 0,
                    "xp": "none (resisting never gives XP)",
                    "note": f"{ab} spent: consequence resisted with no stress (if it fits: {self.special_armor_text(ab)[:90]})."}
        if armor in ("normal", "heavy"):
            key = "armor_used" if armor == "normal" else "heavy_used"
            score = self.state.get("score")
            items = [i["name"].lower() for i in (score or {}).get("loadout", {}).get(ch["id"], {}).get("items", [])]
            need = "armor" if armor == "normal" else "+heavy"
            self.check(bool(score) and need in items,
                       f"{ch['name']} has not declared '{'Armor' if armor == 'normal' else '+Heavy'}' in a score loadout; applied anyway.", "armor")
            if armor == "heavy":
                self.check(ch["armor"]["armor_used"], "Normal armor is marked before heavy armor.", "armor")
            self.check(not ch["armor"][key], f"{ch['name']}'s {armor} armor is already used this score; applied anyway.", "armor")
            ch["armor"][key] = True
            self.event("resist", reason or consequence, character=ch["id"], armor=armor, stress=0)
            return {"roll_type": "resist", "character": ch["id"], "armor": armor, "stress_cost": 0,
                    "xp": "none (resisting never gives XP)", "note": f"{armor} armor marked: physical harm reduced/avoided."}

        rating = self.attribute_rating(ch, attribute) + _int(bonus_dice, "bonus_dice")
        roll = roll_pool(self.dice, rating, manual)
        cost = -1 if roll["crit"] else 6 - roll["result"]
        sa = self.special_armor_ability(ch)
        if sa and not ch["armor"]["special_used"] and cost > 0:
            self.notes_for_gm.append(f"{ch['name']}'s {sa} special armor is unused: it could resist a fitting consequence for 0 stress (undo_last + resist armor='special').")
        stress = self.add_stress(ch, cost, f"resist {consequence}".strip())
        self.event("resist_roll", reason or consequence, character=ch["id"], attribute=attribute,
                   dice=roll["dice"], stress_cost=cost, manual=roll["manual"])
        return {
            "roll_type": "resist", "character": ch["id"], "attribute": attribute, **roll,
            "stress_cost": cost, "stress": stress, "xp": "none (resisting never gives XP)",
            "note": ("Critical: resisted and cleared 1 stress." if roll["crit"] else
                     f"Resisted: stress cost 6 - {roll['result']} = {cost}. The consequence is reduced (e.g. harm -1 level) or avoided, GM's call."),
        }

    # ========================================================== FORTUNE ROLL
    def fortune_roll(self, dice_count: int, reason: str = "", manual: Sequence[int] | None = None) -> dict:
        roll = roll_pool(self.dice, _int(dice_count, "dice"), manual)
        self.event("fortune_roll", reason, dice=roll["dice"], pool=dice_count, outcome=roll["outcome"], manual=roll["manual"])
        return {"roll_type": "fortune", **roll,
                "guide": {"crit": "exceptional result", "success": "good result", "partial": "mixed result", "fail": "bad result"}[roll["outcome"]]}

    # ================================================================== SCORE
    def load_capacity(self, ch: dict, level: str) -> int:
        if level not in self.cfg["load_levels"]:
            raise RuleError(f"Load must be one of {list(self.cfg['load_levels'])} (light 3, normal 5, heavy 6).", rule="load")
        return self.cfg["load_levels"][level] + (2 if self.has_ability(ch, "Mule") else 0)

    def start_score(self, name: str, target: str = "", target_tier: int | None = None, plan_type: str = "",
                    detail: str = "", loads: dict | None = None, engagement_mods: int = 0,
                    participants: Sequence[str] | None = None, manual: Sequence[int] | None = None,
                    reason: str = "", detail_bonus: int = 0, intel_bonus: int = 0, help_bonus: int = 0) -> dict:
        phase = self.state["phase"]
        if phase == "score":
            self.check(False, f"A score ('{self.state['score']['name']}') is already running; it was replaced.", "phase")
        elif phase == "downtime":
            self.check(False, "Downtime was still open; it was closed to start the score.", "phase")
            self.state["downtime"] = None
        self._phase_boundary(phase, "score", "score replaced" if phase == "score" else "score started")
        ids = [self.char(p)["id"] for p in participants] if participants else [
            c["id"] for c in self.state["characters"].values() if c["status"] == "active"]
        for cid in ids:
            self.touched.add(self.char(cid)["name"])
        if target:
            self.touched.add(target)
        loads = {self.char(k)["id"]: v for k, v in (loads or {}).items()}
        loadout = {}
        recharged = []
        for cid in ids:
            ch = self.char(cid)
            lvl = self.LOAD_ALIASES.get(str(loads.get(cid, "normal")).lower(), str(loads.get(cid, "normal")).lower())
            loadout[cid] = {"load": lvl, "capacity": self.load_capacity(ch, lvl), "items": []}
            if ch["armor"].get("special_used") and self.special_armor_ability(ch):
                recharged.append(f"{ch['name']} ({self.special_armor_ability(ch)})")
            ch["armor"] = {"armor_used": False, "heavy_used": False, "special_used": False}
        if recharged:
            self.announce("Special armor recharged for the score: " + ", ".join(recharged) + ".")
        mods = {"base": 1}
        user_mods = _int(engagement_mods, "engagement_mods")
        if user_mods:
            mods["plan/detail/advantages"] = user_mods
        for key, v in (("detail", detail_bonus), ("intel", intel_bonus), ("friends/help", help_bonus)):
            v = _int(v, f"{key}_bonus")
            if v:
                mods[key] = v
        if target_tier is not None and self.cfg.get("engagement_tier_delta", True) \
                and self.auto_on("auto_engagement_tier_gap") and self.state.get("crew"):
            delta = self.crew["tier"] - _int(target_tier, "target_tier")
            if delta:
                mods["tier gap"] = delta
                self.announce(f"Engagement {delta:+d}d: target tier {target_tier} vs crew tier {self.crew['tier']}.")
        pool = sum(mods.values())
        # round 15: say how the pool was built and what was NOT counted (a missed +1d was a real table complaint)
        self.announce("Engagement pool: " + " ".join(f"{k} {v:+d}" if i else f"{k} {v}" for i, (k, v) in
                                                      enumerate(mods.items())) + f" = {pool}d (a fortune roll: no "
                      "action ratings).")
        missing = [label for key, label in (("detail", "a plan detail that hits a weak spot (--detail-bonus 1)"),
                                            ("intel", "gathered information / scouting (--intel 1)"),
                                            ("friends/help", "help from friends or contacts, e.g. an ally's house "
                                                             "(--friends 1)")) if key not in mods]
        if missing:
            self.announce("Not counted (each +1d if the fiction has it). Missed one? Before the first action roll: "
                          "score bonus 1 \"<why>\" rolls the extra die and keeps the best. Unclaimed: "
                          + "; ".join(missing) + ".")
        roll = roll_pool(self.dice, pool, manual)
        start_pos = {"crit": "controlled", "success": "controlled", "partial": "risky", "fail": "desperate"}[roll["outcome"]]
        self.state["score"] = {
            "name": name, "target": target, "target_tier": target_tier, "plan_type": plan_type, "detail": detail,
            "participants": ids, "loadout": loadout,
            "engagement": {"pool": pool, "modifiers": mods, "dice": roll["dice"], "result": roll["result"], "outcome": roll["outcome"]},
            "position": start_pos, "effect": "standard", "flashbacks": [], "setups": {}, "rolls": 0,
            "engagement_position": start_pos, "clocks": [],
        }
        self.state["phase"] = "score"
        self.event("engagement_roll", reason or name, dice=roll["dice"], pool=pool, modifiers=mods,
                   outcome=roll["outcome"], position=start_pos, manual=roll["manual"])
        note = {"crit": "Exceptional: start controlled, already past the first obstacle.",
                "success": "Good: start in a controlled position.",
                "partial": "Mixed: start in a risky position.",
                "fail": "Bad: start in a desperate position."}[roll["outcome"]]
        return {"roll_type": "engagement", **roll, "modifiers": mods, "position": start_pos, "note": note,
                "loadout": {k: f"{v['load']} ({v['capacity']})" for k, v in loadout.items()}}

    def engagement_bonus(self, n: int = 1, reason: str = "", manual: Sequence[int] | None = None) -> dict:
        """round 15: a +1d the engagement roll missed (friends' help, a detail...), claimed before the first action
        roll: roll the extra dice, keep the best of all, and reset the start position from the new result."""
        sc = self.state.get("score")
        if not sc or self.state["phase"] != "score":
            raise RuleError("No score running: the engagement bonus belongs to a score's engagement roll.", rule="phase")
        if sc.get("rolls"):
            raise RuleError("Action rolls were already made in this score; the start position can't change now "
                            "(a flashback can still improve the position).", rule="score")
        n = _int(n, "bonus dice")
        if n < 1:
            raise RuleError("score bonus adds 1 or more dice.", rule="input")
        eng = sc["engagement"]
        if eng.get("pool", 1) <= 0:
            raise RuleError("The engagement was a 0d roll (2 dice, lowest); re-roll it as a new score start instead.",
                            rule="score")
        extra = roll_pool(self.dice, n, manual)
        dice = list(eng["dice"]) + list(extra["dice"])
        result = max(dice)
        outcome = "crit" if dice.count(6) >= 2 else ("success" if result == 6 else "partial" if result >= 4 else "fail")
        old = sc["position"]
        start_pos = {"crit": "controlled", "success": "controlled", "partial": "risky", "fail": "desperate"}[outcome]
        eng.update(pool=eng.get("pool", 1) + n, dice=dice, result=result, outcome=outcome)
        eng.setdefault("modifiers", {})[f"late +{n}d"] = n
        sc["position"] = sc["engagement_position"] = start_pos
        self.event("engagement_bonus", reason, dice=extra["dice"], all_dice=dice, outcome=outcome, position=start_pos,
                   manual=extra["manual"])
        self.announce(f"Engagement +{n}d ({reason or 'claimed late'}): {extra['dice']} with the earlier dice -> {dice} "
                      f"-> {result}: start {old} -> {start_pos}.")
        return {"roll_type": "engagement_bonus", "pool": n, "dice": extra["dice"], "all_dice": dice, "result": result,
                "outcome": outcome, "position": start_pos, "manual": extra["manual"]}

    def declare_item(self, character: str, item: str, load: int | None = None, reason: str = "") -> dict:
        ch = self.char(character)
        if not item:
            raise RuleError("Name the item.", rule="input")
        parts = split_top(item)
        if len(parts) > 1 and load is None and self.item_load(ch, item) is None:
            # 'lockpicks, rope, a pistol' is three items, each with its own load
            res = [self.declare_item(character, p, None, reason) for p in parts]
            last = res[-1]
            return {"character": ch["id"], "items": [{"item": r["item"], "load": r.get("load")} for r in res],
                    **{k: last[k] for k in ("used", "capacity", "left") if k in last}}
        sc = self.state.get("score")
        if not self.check(sc is not None, "Load items are declared during a score; noted only.", "phase"):
            self.event("declare_item", reason, character=ch["id"], item=item, load=load, outside_score=True)
            return {"character": ch["id"], "item": item, "note": "no score running; not tracked as load"}
        lo = sc["loadout"].get(ch["id"])
        if lo is None:
            self.check(False, f"{ch['name']} was not in this score's participants; added with normal load.", "load")
            lo = sc["loadout"][ch["id"]] = {"load": "normal", "capacity": self.load_capacity(ch, "normal"), "items": []}
        if load is None:
            load = self.item_load(ch, item)
            if load is None:
                load = 1
                self.announce(f"'{item}' is not a listed item; counted as 1 load (pass item_load to change).")
        load = _int(load, "item_load")
        used = sum(i["load"] for i in lo["items"])
        if used + load > lo["capacity"] and self.feat.get("enforce_load", True) and not self.override:
            raise RuleError(f"{ch['name']} carries {lo['load']} load ({used}/{lo['capacity']} used): '{item}' ({load}) "
                            "doesn't fit. Drop something, or pass override=true (CLI --override) to carry it anyway "
                            "(logged).", rule="load")
        self.check(used + load <= lo["capacity"],
                   f"{ch['name']} carries {lo['load']} load (capacity {lo['capacity']}); {used} used + {load} for '{item}' exceeds it.", "load")
        lo["items"].append({"name": item, "load": load})
        self.event("declare_item", reason, character=ch["id"], item=item, load=load)
        return {"character": ch["id"], "item": item, "load": load, "used": used + load, "capacity": lo["capacity"],
                "left": lo["capacity"] - used - load}

    def drop_item(self, character: str, item: str, reason: str = "") -> dict:
        """Take a declared item back out of the score loadout (round 12: undo a bad split or a wrong item)."""
        ch = self.char(character)
        sc = self.state.get("score")
        if sc is None:
            raise RuleError("No score is running: there is no loadout to drop from.", rule="phase")
        lo = sc["loadout"].get(ch["id"]) or {"items": []}
        low = (item or "").strip().lower()
        hit = next((i for i in lo["items"] if i["name"].lower() == low), None) or \
            next((i for i in lo["items"] if low and low in i["name"].lower()), None)
        if hit is None:
            raise RuleError(f"{ch['name']} has no declared item '{item}'. Declared: "
                            f"{[i['name'] for i in lo['items']] or 'none'}.", rule="input")
        lo["items"].remove(hit)
        used = sum(i["load"] for i in lo["items"])
        self.event("drop_item", reason, character=ch["id"], item=hit["name"], load=hit["load"])
        return {"character": ch["id"], "dropped": hit["name"], "used": used, "capacity": lo.get("capacity"),
                "left": (lo.get("capacity") or 0) - used}

    def item_load(self, ch: dict, item: str) -> int | None:
        pb = self.playbooks
        pool = list(pb["standard_items"]) + pb["playbooks"].get(ch["playbook"], {}).get("items", [])
        for it in pool:
            if it["name"].lower() == item.lower():
                return it["load"]
        return None

    def flashback(self, character: str, description: str, stress: int, position: str | None = None,
                  reason: str = "") -> dict:
        ch = self.char(character)
        stress = _int(stress, "stress")
        sc = self.state.get("score")
        self.check(sc is not None, "Flashbacks are a score mechanic; stress applied anyway.", "phase")
        self.check(stress in self.cfg["flashback_costs"],
                   f"Flashback stress is usually 0 (ordinary), 1 (complex) or 2 (elaborate); applied {stress}.", "flashback")
        s = self.add_stress(ch, stress, f"flashback: {description}")
        entry = {"character": ch["id"], "description": description, "stress": stress}
        if position:
            self.check_position(position)
            if sc is not None:
                old = sc["position"]
                pos = self.cfg["positions"]
                if stress == 0 and pos.index(position) < pos.index(old):
                    self.warnings.append(f"A 0-stress flashback improved the position {old} -> {position}: "
                                         "an elaborate setup usually costs 1-2 stress.")
                sc["position"] = position
                entry["position"] = [old, position]
                self.announce(f"Flashback changed the score position {old} -> {position}.")
        if sc is not None:
            sc["flashbacks"].append(entry)
        self.event("flashback", reason or description, character=ch["id"], stress=stress, position=position)
        return {**entry, "stress": s, "note": "If the flashback needs an action to work, roll it now (often at the position it set up)."}

    def set_position(self, position: str | None = None, effect: str | None = None, reason: str = "",
                     confirm: Any = False) -> dict:
        sc = self.state.get("score")
        if position:
            self.check_position(position)
        if effect:
            self.check_effect(effect)
        if not self.check(sc is not None, "No score running; position/effect are set per roll in free play.", "phase"):
            return {"position": position, "effect": effect, "note": "not stored (no score)"}
        if position and position != sc["position"] and not sc.get("rolls") \
                and sc.get("engagement_position") and sc["position"] == sc["engagement_position"]:
            self.guard("engagement", f"The engagement roll set the start at {sc['engagement_position']}; changing it "
                                     f"to {position} overrides the dice. Keep it, or buy the change with a flashback "
                                     "(score flashback <pc> <stress> ...).", confirm)
        if position:
            sc["position"] = position
        if effect:
            sc["effect"] = effect
        self.event("score_position", reason, position=sc["position"], effect=sc["effect"])
        return {"position": sc["position"], "effect": sc["effect"]}

    def payoff(self, coin: int, heat_profile: str = "standard", heat_extras: Sequence[str] = (),
               target_tier: int | None = None, rep: int | None = None, reason: str = "",
               entanglement: bool = True, entanglement_manual: Sequence[int] | None = None,
               loot: Sequence[str] = (), retire_clocks: bool = False) -> dict:
        coin = _int(coin, "coin")
        if coin < 0:
            raise RuleError("Payoff coin cannot be negative.", rule="input")
        if heat_profile not in self.cfg["payoff_heat"]:
            raise RuleError(f"heat_profile must be one of {list(self.cfg['payoff_heat'])}.", rule="heat")
        for x in heat_extras:
            if x not in self.cfg["payoff_heat_extras"]:
                raise RuleError(f"Unknown heat extra '{x}'. Use {list(self.cfg['payoff_heat_extras'])}.", rule="heat")
        crew = self.crew
        sc = self.state.get("score")
        self.check(sc is not None, "Payoff normally ends a score; none was running. Applied anyway.", "phase")
        sc = sc or {"name": reason or "unnamed job", "target_tier": None}
        tt = target_tier if target_tier is not None else sc.get("target_tier")
        if rep is None:
            if tt is None:
                tt = crew["tier"]
                self.announce(f"No target tier given: assumed crew tier {tt} for rep.")
            rep = max(0, 2 + _int(tt, "target_tier") - crew["tier"])
            if self.crew_has("Leverage"):
                rep += 1
            self.announce(f"Rep {rep} = 2 + target tier {tt} - crew tier {crew['tier']}" + (" +1 Leverage" if self.crew_has("Leverage") else "") + ".")
        elif tt is not None:
            formula = max(0, 2 + _int(tt, "target_tier") - crew["tier"]) + (1 if self.crew_has("Leverage") else 0)
            if _int(rep, "rep") != formula:
                self.check(False, f"rep {rep} differs from 2 + target tier {tt} - crew tier {crew['tier']} = {formula}. "
                                  "Applied as given.", "rep")
        hints = self.state["session"].setdefault("crew_xp_hints", {})
        if tt is not None and _int(tt, "target_tier") > crew["tier"]:
            hints["above_station"] = f"target tier {tt} > crew tier {crew['tier']} ({sc['name']})"
        if _int(rep, "rep") > 0:
            hints["reputation"] = f"+{rep} rep from {sc['name']}"
        if hints:
            self.announce("Crew XP at session end: " + "; ".join(f"{k} ({v})" for k, v in hints.items())
                          + " + the crew-type trigger if it fits.")
        heat = self.cfg["payoff_heat"][heat_profile] + sum(self.cfg["payoff_heat_extras"][x] for x in heat_extras)
        old_coin = crew["coin"]
        crew["coin"] += coin
        rep_info = self.add_rep(_int(rep, "rep"))
        heat_info = self.add_heat(heat)
        self.announce(f"Payoff: coin {old_coin}->{crew['coin']}, rep {rep_info['old']}->{rep_info['new']}/{rep_info['track']}, "
                      f"heat +{heat} ({heat_profile}{'+' + '+'.join(heat_extras) if heat_extras else ''}) {heat_info['old']}->{heat_info['new']}.")
        self.state["history"].append({"type": "score", "name": sc["name"], "coin": coin, "rep": rep, "heat": heat})
        loot_added = []
        for item in loot or []:
            if item:
                self.state["assets"].append({"name": item, "notes": f"loot from {sc['name']}", "tags": ["loot"]})
                loot_added.append(item)
        if loot_added:
            self.announce("Loot saved as assets: " + ", ".join(loot_added) + ".")
        live = [cid for cid in sc.get("clocks", []) if cid in self.state["clocks"]
                and not self.state["clocks"][cid].get("completed")]
        live += [cid for cid, c in self.state["clocks"].items() if c.get("kind") == "score" and not c.get("completed")
                 and cid not in live]
        if live and retire_clocks:
            for cid in live:
                self.archive_clock(cid, why="score retired (retire_clocks)")
            self.announce("Score clocks retired: " + ", ".join(live) + ".")
            live = []
        self._phase_boundary("score", "downtime", "score ended")
        live = [cid for cid in live if cid in self.state["clocks"] and "scope" not in self.state["clocks"][cid]]
        if live:  # only clocks made before scopes existed: scoped ones went (score/scene) or carry on (session/long)
            self.announce("Score clocks still open: " + ", ".join(
                f"{self.state['clocks'][c]['name']} {self.state['clocks'][c]['filled']}/{self.state['clocks'][c]['size']}"
                for c in live) + " - retire them (payoff retire_clocks=true, or clock op=remove) unless they carry on.")
        self.state["score"] = None
        for ch in self.state["characters"].values():
            ch["armor"]["armor_used"] = False
            ch["armor"]["heavy_used"] = False
        self.state["session"]["score_done"] = True
        self.event("payoff", reason or sc["name"], coin=coin, rep=rep, heat=heat, wanted=crew["wanted"])
        if not self.auto_on("auto_downtime_start"):
            self.state["phase"] = "free_play"
            return {"coin": coin, "crew_coin": crew["coin"], "rep": rep_info, "heat": heat_info,
                    "note": "Downtime not opened (auto_downtime_start off): downtime op=start entanglement=true."}
        dt = self.begin_downtime(entanglement=True)
        out = {"coin": coin, "crew_coin": crew["coin"], "rep": rep_info, "heat": heat_info, "downtime": dt}
        if entanglement and self.auto_on("auto_entanglement"):
            out["entanglement"] = self.roll_entanglement(entanglement_manual, reason="after payoff")
        return out

    def abort_score(self, reason: str = "") -> dict:
        if not self.check(self.state.get("score") is not None, "No score is running.", "phase"):
            return {"aborted": None}
        name = self.state["score"]["name"]
        self._phase_boundary("score", "free_play", "score aborted")
        self.state["score"] = None
        self.state["phase"] = "free_play"
        self.event("score_aborted", reason, name=name)
        return {"aborted": name}

    def add_rep(self, n: int) -> dict:
        crew = self.crew
        cap = self.cfg["rep_track"] - crew.get("turf", 0)
        old = crew["rep"]
        crew["rep"] = max(0, min(cap, old + n))
        lost = max(0, old + n - crew["rep"])
        if lost:
            self.announce(f"Rep track full ({cap}): {lost} rep lost. Develop: strengthen hold or buy tier (advance op).")
        return {"old": old, "new": crew["rep"], "track": cap, "lost": lost, "full": crew["rep"] >= cap}

    def add_heat(self, n: int) -> dict:
        crew = self.crew
        old_h, old_w = crew["heat"], crew["wanted"]
        h, w = old_h + n, old_w
        while h >= self.cfg["heat_max"]:
            h -= self.cfg["heat_max"]
            w += 1
        crew["heat"] = max(0, h)
        crew["wanted"] = min(self.cfg["wanted_max"], w)
        if crew["wanted"] > old_w:
            self.announce(f"Heat track filled: Wanted {old_w} -> {crew['wanted']}, heat now {crew['heat']}.")
            self.event("wanted", "heat track filled", old=old_w, new=crew["wanted"])
        return {"old": old_h, "new": crew["heat"], "wanted_old": old_w, "wanted": crew["wanted"]}

    # =============================================================== DOWNTIME
    def begin_downtime(self, entanglement: bool, upkeep: bool = True) -> dict:
        self.state["phase"] = "downtime"
        self.state["downtime"] = {
            "entanglement_pending": bool(entanglement),
            "passive_heat_applied": False,
            "actions": {cid: {"used": 0, "paid": 0, "log": [], "trained": []}
                        for cid, c in self.state["characters"].items() if c["status"] == "active"},
        }
        out = {"phase": "downtime", "entanglement_pending": bool(entanglement)}
        if upkeep and self.state.get("crew") and self.auto_on("auto_upkeep"):
            out["upkeep"] = self.charge_upkeep()
        # round 14 fix: a downtime without a score (no entanglement roll) still gets the passive heat reduction,
        # once per downtime; with an entanglement pending it is applied when that is rolled (as before)
        if not entanglement and self.state.get("crew") and self.auto_on("auto_passive_heat"):
            out["passive_heat"] = self.apply_passive_heat()
        if self.cfg.get("xp_at_downtime"):  # round 16: table house rule
            out["xp_now"] = ("House rule: XP at each downtime. Award the session XP triggers for the stretch since "
                             "the last award now (advance session_end ... --dry-run first); the player picks tracks.")
        return out

    def _note_manual_upkeep(self, coin: int, reason: str) -> None:
        """A manual coin payment whose reason names an upkeep recipient counts as this week's upkeep."""
        low = (reason or "").lower()
        # round 12: only a payment called upkeep (weekly / upkeep / hush money) counts; an entanglement fee or a bribe
        # to the same person doesn't, and a week's upkeep is counted once
        if not re.search(r"\b(week|weekly|upkeep|hush)\b", low) or \
                re.search(r"\b(entanglement|fee|bribe|fine|toll|extra|gift)\b", low):
            return
        for u in self.crew.get("upkeep", []):
            words = [w for w in re.findall(r"[a-z][a-z'-]+", u["to"].lower()) if len(w) >= 3 and w not in GENERIC_WORDS]
            if words and any(re.search(rf"\b{re.escape(w)}\b", low) for w in words):
                if u.get("paid_manually"):
                    self.warnings.append(f"Upkeep to {u['to']} was already paid by hand this week; this payment is "
                                         "not counted as upkeep again.")
                    return
                u["paid_manually"] = u.get("paid_manually", 0) + coin
                self.announce(f"Counted as this week's upkeep to {u['to']} ({coin} coin): downtime won't charge it again.")
                return

    def charge_upkeep(self) -> list[dict]:
        crew = self.crew
        out = []
        for u in crew.get("upkeep", []):
            if not u.get("auto", True) or u.get("per") not in ("week", "downtime"):
                continue
            manual = u.pop("paid_manually", 0)
            if manual:
                due = u.get("coin", 0) + u.get("owed", 0)
                u["owed"] = max(0, due - manual)
                self.announce(f"Upkeep to {u['to']}: already paid {manual} by hand this week; not charged again"
                              + (f" (still owed {u['owed']})." if u["owed"] else "."))
                self.event("upkeep", u["to"], paid=0, manual=manual, owed=u["owed"])
                out.append({"to": u["to"], "paid": 0, "paid_manually": manual, "owed": u["owed"]})
                continue
            due = u.get("coin", 0) + u.get("owed", 0)
            paid = min(due, crew["coin"])
            crew["coin"] -= paid
            u["owed"] = due - paid
            msg = f"Upkeep: paid {paid} coin to {u['to']} (coin now {crew['coin']})."
            if u["owed"]:
                msg += f" Still owed: {u['owed']}."
            self.announce(msg)
            self.event("upkeep", u["to"], paid=paid, owed=u["owed"])
            self.touched.add(u["to"])
            out.append({"to": u["to"], "paid": paid, "owed": u["owed"]})
        return out

    def start_downtime(self, entanglement: bool = False, upkeep: bool = True, reason: str = "") -> dict:
        phase = self.state["phase"]
        if phase == "downtime":
            self.check(False, "Downtime is already open; nothing restarted.", "phase")
            self._show_passive_heat(self.state.get("downtime") or {})
            return {"phase": "downtime", "note": "already in downtime"}
        if phase == "score":
            self.check(False, "A score was running with no payoff; it was closed.", "phase")
            self.state["score"] = None
        self._phase_boundary(phase, "downtime", "score ended" if phase == "score" else "downtime started")
        res = self.begin_downtime(entanglement, upkeep)
        self.event("downtime_start", reason, entanglement=entanglement)
        if not entanglement:
            res["note"] = "No score, so no entanglement. Activities still follow the 2-free rule."
        return res

    def entanglement_dice(self) -> int:
        wanted = self.crew["wanted"]
        mode = self.cfg["entanglement_dice"]
        if mode == "raw":
            return wanted
        if mode == "min_1":
            return max(1, wanted)
        if mode == "wanted_plus_1":
            return wanted + 1
        raise RuleError(f"Unknown entanglement_dice config '{mode}'. Use raw, min_1 or wanted_plus_1.", rule="config")

    def roll_entanglement(self, manual: Sequence[int] | None = None, reason: str = "") -> dict:
        dt = self.state.get("downtime")
        self.check(dt is not None, "Entanglements are rolled in downtime; rolled anyway.", "phase")
        if dt is not None:
            self.check(dt["entanglement_pending"], "No entanglement was pending (one per score); rolled anyway.", "entanglement")
        crew = self.crew
        pool = self.entanglement_dice()
        roll = roll_pool(self.dice, pool, manual)
        table = gamedata.load("entanglements")
        heat = crew["heat"]
        band = next(b["name"] for b in table["heat_bands"] if b["min"] <= heat <= b["max"])
        row = "6" if roll["result"] == 6 else ("4-5" if roll["result"] >= 4 else "1-3")
        options = table["table"][band][row]
        passive = {"applied": False}
        if dt is not None:
            dt["entanglement_pending"] = False
            dt["entanglement"] = {"dice": roll["dice"], "result": roll["result"], "band": band, "row": row, "options": options}
            if self.auto_on("auto_passive_heat"):
                passive = self.apply_passive_heat()
        self.event("entanglement", reason, dice=roll["dice"], pool=pool, band=band, row=row, options=options,
                   manual=roll["manual"], rule=self.cfg["entanglement_dice"])
        opts = [self.entanglement_option(o, table) for o in options]
        self.announce(f"Entanglement ({'0d: 2d keep lowest' if pool <= 0 else f'{pool}d'}, {band}): {roll['dice']} -> "
                      f"{roll['result']} -> {' or '.join(options)}. GM picks one, applies one choice, narrates.")
        for o in opts:
            self.announce(f"  {o['name']}" + (f" ({', '.join(o['who'])})" if o.get("who") else "") + ": "
                          + " | ".join(o["choices"]))
        return {"roll_type": "entanglement", "rule": self.cfg["entanglement_dice"], **roll, "heat": heat, "band": band,
                "row": row, "options": opts,
                "passive_heat": passive}

    def entanglement_option(self, name: str, table: dict) -> dict:
        """Table text + concrete mechanical choices + who in this campaign it most likely involves."""
        mech = table.get("mechanics", {}).get(name, {})
        facs = list(self.state.get("factions", {}).values())

        def st(f: dict) -> int:
            return f.get("status") if isinstance(f.get("status"), int) else 0
        kind = mech.get("who")
        if kind == "ally3":
            who = [f["name"] for f in facs if st(f) >= 3] or [f["name"] for f in facs if st(f) >= 2]
        elif kind == "ally":
            who = [f["name"] for f in facs if st(f) >= 1 or f.get("label") in ("ally", "friend")]
        elif kind in ("enemy", "rival"):
            who = [f["name"] for f in sorted(facs, key=st) if st(f) < 0 or f.get("label") in ("enemy", "rival")]
        elif kind == "friend":
            who = [c.get("friend") for c in self.state["characters"].values() if c.get("friend")] + \
                  [f["name"] for f in facs if st(f) >= 1][:2]
        elif kind == "cohort_or_friend":
            who = [a["name"] for a in self.state.get("assets", []) if "cohort" in (a.get("notes", "") + a["name"]).lower()] \
                  or [f["name"] for f in facs if st(f) >= 1][:2]
        elif kind == "pc":
            who = [c["name"] for c in self.state["characters"].values() if c["status"] == "active"]
        else:
            who = []
        out = {"name": name, "text": table["descriptions"].get(name, ""), "choices": mech.get("choices", [])}
        if who:
            out["who"] = list(dict.fromkeys(w for w in who if w))[:3]
        return out

    def apply_passive_heat(self) -> dict:
        dt = self.state["downtime"]
        if dt.get("passive_heat_applied"):
            return {"applied": False}
        total, sources = 0, []
        for src in self.cfg["passive_heat_reduction"]:
            if self.crew_has(src["name"]):
                total += src["amount"]
                sources.append(src["name"])
        dt["passive_heat_applied"] = True
        if total:
            info = self.add_heat(-total)
            self.announce(f"Passive heat -{total} ({', '.join(sources)}): heat {info['old']} -> {info['new']}.")
            self.event("passive_heat", ", ".join(sources), delta=-total, now=self.crew["heat"])
            dt["passive_heat"] = {"reduction": total, "sources": sources, "old": info["old"], "new": info["new"]}
            dt["passive_heat_shown"] = True  # the line above already said it
            return {"applied": True, "reduction": total, "sources": sources, **info}
        dt["passive_heat"] = {"reduction": 0, "sources": []}
        return {"applied": True, "reduction": 0, "sources": []}

    def _show_passive_heat(self, dt: dict) -> None:
        """round 15: the passive reduction is applied once (at payoff / downtime start); say so again at the first
        activity, so 'heat should go down' is answered by the numbers."""
        if dt.get("passive_heat_shown") or not dt.get("passive_heat_applied"):
            return
        dt["passive_heat_shown"] = True
        ph = dt.get("passive_heat") or {}
        if ph.get("reduction"):
            self.announce(f"Heat this downtime: passive -{ph['reduction']} ({', '.join(ph['sources'])}) already applied "
                          f"({ph['old']} -> {ph['new']}); heat now {self.crew['heat']}. Heat added later this downtime "
                          "(brag, entanglement) stays until the next downtime.")

    def _ticks(self, roll: dict) -> int:
        t = self.cfg["downtime_ticks"]
        return {"crit": t["crit"], "success": t["6"], "partial": t["4-5"], "fail": t["1-3"]}[roll["outcome"]]

    def downtime_activity(self, character: str, activity: str, pay_with: str | None = None, coin_spent: int = 0,
                          manual: Sequence[int] | None = None, reason: str = "", track: str | None = None,
                          action: str | None = None, healer: str | None = None, healer_dice: int | None = None,
                          asset: str | None = None, clock: str | None = None, clock_size: int | None = None,
                          description: str | None = None, bonus_dice: int = 0) -> dict:
        ch = self.char(character)
        activity = self.ACTIVITY_ALIASES.get((activity or "").lower().replace("-", "_").replace(" ", "_"),
                                             (activity or "").lower())
        valid = ("indulge", "train", "recover", "acquire_asset", "long_term_project", "reduce_heat", "other")
        if activity not in valid:
            raise RuleError(f"Unknown downtime activity '{activity}'. Use one of {valid}.", rule="input")
        coin_spent = _int(coin_spent, "coin_spent")
        if coin_spent < 0:
            raise RuleError("coin_spent cannot be negative.", rule="input")
        if pay_with not in (None, "coin", "rep"):
            raise RuleError("pay_with is 'coin' or 'rep'.", rule="input")
        if activity == "train" and track not in self.cfg["xp_track"]:
            raise RuleError("train needs track = insight, prowess, resolve or playbook.", rule="input")
        if activity in ("long_term_project", "reduce_heat"):
            if not action:
                if activity == "long_term_project":
                    c = self.state["clocks"].get(slug(clock or "")) if clock else None
                    cands = ["study", "tinker"] + ([c["action"]] if c and c.get("action") else [])
                else:
                    cands = ["consort", "sway", "command", "prowl"]
                action = max(cands, key=lambda a: (ch["actions"].get(a, 0), -cands.index(a)))
                self.check(False, f"{activity} without action: rolled {ch['name']}'s best of {'/'.join(cands)} "
                                  f"= {action} ({ch['actions'].get(action, 0)}d).", "input")
            self.attr_of(action.lower())
        if activity == "long_term_project" and not clock:
            raise RuleError("long_term_project needs clock=<clock id or a new clock name> (+clock_size if new).", rule="input")
        if activity == "acquire_asset" and not asset:
            raise RuleError("acquire_asset needs asset=<what>.", rule="input")
        if activity == "other" and not description:
            raise RuleError("activity 'other' needs a description.", rule="input")

        if self.state["phase"] != "downtime" or not self.state.get("downtime"):
            self.begin_downtime(entanglement=False, upkeep=False)
            self.announce("Downtime opened automatically (no entanglement, no upkeep) for this activity.")
        dt = self.state["downtime"]
        if activity == "train" and self.cfg["train_same_track_once_per_downtime"] and not self.override:
            done = (dt["actions"].get(ch["id"]) or {}).get("trained") or []
            if track in done:  # round 16: a hard rule (not a soft warning); override=true with a reason still applies
                raise RuleError(
                    f"{ch['name']} already trained {track} this downtime: by the book a track is trained once per "
                    f"downtime. Offer another track ({', '.join(t for t in self.cfg['xp_track'] if t not in done)}) or "
                    "another activity. (A table house rule can allow it: configure --house "
                    "train_same_track_once_per_downtime=false.)", rule="train")
        if dt["entanglement_pending"] and self.cfg["entanglement_before_downtime"]:
            self.check(False, "The entanglement is rolled before downtime activities (still pending).", "entanglement")
        if not dt["entanglement_pending"] and not dt.get("passive_heat_applied") and self.state.get("crew") \
                and self.auto_on("auto_passive_heat"):
            self.apply_passive_heat()  # round 14: first activity of a downtime opened before the fix
        self._show_passive_heat(dt)
        slot = dt["actions"].setdefault(ch["id"], {"used": 0, "paid": 0, "log": [], "trained": []})
        free = self.cfg["downtime_free_actions"]
        cost = None
        crew = self.crew
        coin_before, rep_before = crew["coin"], crew["rep"]
        if slot["used"] >= free:
            n = self.cfg["downtime_extra_action_cost"]
            if pay_with is None:
                pay_with = "coin" if crew["coin"] >= n else ("rep" if crew["rep"] >= n else None)
            if pay_with and crew[pay_with] >= n:
                crew[pay_with] -= n
                slot["paid"] += 1
                cost = {pay_with: n}
            else:
                self.check(False, f"{ch['name']}'s extra activity costs {n} coin or rep and the crew can't pay; done unpaid.", "downtime")
        if activity in ("train", "other") and coin_spent:
            self.check(False, f"Coin boosts rolls; '{activity}' has no roll. Coin not spent.", "downtime")
            coin_spent = 0
        coin_spent = self.spend_coin(coin_spent, f"{activity} boost") if coin_spent else 0
        if cost or coin_spent:
            parts = []
            if cost:
                parts.append(f"extra activity {cost[pay_with]} {pay_with}")
            if coin_spent:
                parts.append(f"+{coin_spent}d for {coin_spent} coin")
            totals = []
            if crew["coin"] != coin_before:
                totals.append(f"coin {coin_before}->{crew['coin']}")
            if crew["rep"] != rep_before:
                totals.append(f"rep {rep_before}->{crew['rep']}")
            self.announce(f"{ch['name']} {activity}: paid " + " and ".join(parts) + " (" + ", ".join(totals) + ").")
        dice_bonus = coin_spent if self.cfg["downtime_coin_bonus"] == "dice" else 0
        bonus_dice = _int(bonus_dice or 0, "bonus_dice")
        if bonus_dice:
            if activity in ("train", "other"):
                self.check(False, f"'{activity}' has no roll; bonus_dice ignored.", "downtime")
            else:
                dice_bonus += bonus_dice
                self.announce(f"{ch['name']} {activity}: {bonus_dice:+d}d bonus" + (f" ({reason})." if reason else "."))
        res: dict[str, Any] = {"character": ch["id"], "activity": activity, "extra_cost": cost, "coin_spent": coin_spent}

        if activity == "indulge":
            attrs = self.attributes(ch)
            low_attr = min(attrs, key=lambda a: attrs[a])
            roll = roll_pool(self.dice, attrs[low_attr] + dice_bonus, manual)
            had = ch["stress"]
            over = roll["result"] > had
            ch["stress"] = max(0, had - roll["result"])
            ind = self.state["session"].setdefault("indulged", [])
            if ch["id"] not in ind:
                ind.append(ch["id"])
            res.update(roll=roll, attribute=low_attr, stress_before=had, stress_after=ch["stress"],
                       cleared=had - ch["stress"], overindulge=over)
            self.announce(f"{ch['name']} indulges: lowest attribute {low_attr} ({attrs[low_attr]}d) -> {roll['dice']} -> "
                          f"stress {had} -> {ch['stress']}" + (" OVERINDULGED (pick: advance op=choose)." if over else "."))
            if over:
                ch["pending"].append({"type": "overindulge", "options": self.cfg["overindulge_options"]})
                oi = self.state["session"].setdefault("overindulged", [])
                if ch["id"] not in oi:
                    oi.append(ch["id"])
                res["overindulge_options"] = self.cfg["overindulge_options"]
            self.event("indulge", reason, character=ch["id"], dice=roll["dice"], cleared=had - ch["stress"],
                       overindulge=over, manual=roll["manual"])

        elif activity == "train":
            n = 1 + sum(1 for up, tr in self.crews["training_upgrades"].items()
                        if tr == track and up in crew.get("upgrades", []))
            res["xp"] = self.mark_xp(ch, track, n, "train")
            slot["trained"].append(track)
            self.announce(f"{ch['name']} trains: +{n} {track} XP ({res['xp']['now']}/{res['xp']['size']}).")

        elif activity == "recover":
            self.check(any(ch["harm"][k] for k in ("1", "2", "3", "4")) or ch["healing"],
                       f"{ch['name']} has no harm to recover from; rolled anyway.", "recover")
            if healer and self.is_char(healer):
                hc = self.char(healer)
                pool, who = hc["actions"]["tinker"], hc["id"]
            elif healer_dice is not None:
                pool, who = _int(healer_dice, "healer_dice"), healer or "NPC healer"
            elif healer in (None, "self"):
                pool, who = ch["actions"]["tinker"], ch["id"]
            else:
                pool, who = crew["tier"], healer
                self.announce(f"NPC healer '{healer}' without healer_dice: rolled crew tier ({pool}d).")
            bonus = 1 if any(self.has_ability(c, "Physicker") for c in self.state["characters"].values()) else 0
            roll = roll_pool(self.dice, pool + bonus + dice_bonus, manual)
            ticks = self._ticks(roll) + (1 if self.has_ability(ch, "Vigorous") else 0)
            heal = self.tick_healing(ch, ticks)
            res.update(roll=roll, healer=who, physicker_bonus=bonus, **heal)
            self.announce(f"{ch['name']} recovers ({who}, {pool + bonus + dice_bonus}d{' incl. Physicker +1d' if bonus else ''}): "
                          f"+{ticks} healing -> {heal['healing_clock']}/{self.cfg['healing_clock_size']}"
                          + (f", {heal['harm_steps_healed']} harm step(s) healed." if heal["harm_steps_healed"] else "."))
            self.event("recover", reason, character=ch["id"], dice=roll["dice"], ticks=ticks, manual=roll["manual"])

        elif activity == "acquire_asset":
            tier = crew["tier"]
            roll = roll_pool(self.dice, tier + dice_bonus, manual)
            q = max(0, {"crit": tier + 2, "success": tier + 1, "partial": tier, "fail": tier - 1}[roll["outcome"]])
            entry = {"name": asset, "quality": q, "temporary": True, "notes": description or "acquired in downtime"}
            self.state["assets"].append(entry)
            res.update(roll=roll, asset=entry)
            self.announce(f"Acquired '{asset}' at quality {q} (crew tier {tier}, {roll['outcome']}).")
            self.event("acquire_asset", reason, character=ch["id"], dice=roll["dice"], asset=asset, quality=q, manual=roll["manual"])

        elif activity == "long_term_project":
            cid = self.find_clock(clock, missing_ok=True)
            if cid is None:
                if not clock_size:
                    raise RuleError(f"No clock '{clock}'. Pass clock_size to start a new project clock.", rule="input")
                cid = self.create_clock(clock, clock_size, kind="project", owner=ch["id"], scope="long")["id"]
            roll = roll_pool(self.dice, ch["actions"][action.lower()] + dice_bonus, manual)
            ticks = self._ticks(roll)
            res.update(roll=roll, clock=self.tick_clock(cid, ticks, f"project: {action}"))
            self.announce(f"Project '{self.state['clocks'][cid]['name']}' +{ticks} ({roll['outcome']}; downtime rolls always tick: "
                          f"1-3=1, 4-5=2, 6=3, crit=5) -> {res['clock']['filled']}/{res['clock']['size']}.")
            self.event("project", reason, character=ch["id"], dice=roll["dice"], ticks=ticks, clock=cid, manual=roll["manual"])

        elif activity == "reduce_heat":
            roll = roll_pool(self.dice, ch["actions"][action.lower()] + dice_bonus, manual)
            ticks = self._ticks(roll)
            res.update(roll=roll, heat=self.add_heat(-ticks))
            self.announce(f"Reduce heat: -{ticks} -> heat {crew['heat']}.")
            self.event("reduce_heat", reason, character=ch["id"], dice=roll["dice"], reduction=ticks, manual=roll["manual"])

        else:
            res["description"] = description
            self.event("downtime_other", reason or description, character=ch["id"], description=description)

        slot["used"] += 1
        slot["log"].append(activity)
        res["activities_used"] = slot["used"]
        res["free_remaining"] = max(0, free - slot["used"])
        return res

    def downtime_batch(self, activities: Sequence[dict], reason: str = "") -> list[dict]:
        allowed = {"character", "activity", "pay_with", "coin_spent", "manual", "manual_dice", "reason", "track", "action", "narration",
                   "healer", "healer_dice", "asset", "clock", "clock_size", "description", "bonus_dice", "bonus"}
        out = []
        for i, a in enumerate(activities):
            a = dict(a)
            bad = set(a) - allowed
            if bad:
                raise RuleError(f"activities[{i}]: unknown keys {sorted(bad)}. Allowed: {sorted(allowed)}.", rule="input")
            if "manual_dice" in a:
                a["manual"] = a.pop("manual_dice")
            if "bonus" in a:
                a["bonus_dice"] = a.pop("bonus")
            a.setdefault("reason", reason)
            narration = a.pop("narration", None)
            try:
                out.append(self.downtime_activity(**a))
                self.narrations.append({"title": f"{out[-1]['character']}: {out[-1]['activity']}", "result": out[-1],
                                        "text": narration})
            except RuleError as e:
                raise RuleError(f"activities[{i}] ({a.get('character')}, {a.get('activity')}): {e.args[0]}", rule=e.rule) from None
        return out

    def tick_healing(self, ch: dict, ticks: int) -> dict:
        size = self.cfg["healing_clock_size"]
        ch["healing"] += ticks
        healed = 0
        while ch["healing"] >= size and any(ch["harm"][k] for k in ("1", "2", "3", "4")):
            ch["healing"] -= size
            self.reduce_harm_one_level(ch)
            healed += 1
        if not any(ch["harm"][k] for k in ("1", "2", "3", "4")):
            ch["healing"] = 0
        return {"healing_ticks": ticks, "healing_clock": ch["healing"], "harm_steps_healed": healed, "harm": ch["harm"]}

    @staticmethod
    def reduce_harm_one_level(ch: dict) -> None:
        h = ch["harm"]
        ch["harm"] = {"1": list(h["2"]), "2": list(h["3"]), "3": list(h["4"]), "4": []}

    def end_downtime(self, reason: str = "") -> dict:
        dt = self.state.get("downtime")
        if not self.check(dt is not None, "Not in downtime.", "phase"):
            self.state["phase"] = "free_play"
            return {"phase": "free_play"}
        self.check(not dt["entanglement_pending"], "The entanglement was never rolled for this downtime.", "entanglement")
        unused = {cid: max(0, self.cfg["downtime_free_actions"] - s["used"]) for cid, s in dt["actions"].items()}
        left = {k: v for k, v in unused.items() if v}
        if left:
            self.announce("Unused free downtime activities forfeited: " + ", ".join(f"{k} {v}" for k, v in left.items()) + ".")
        ph = dt.get("passive_heat") or {}
        if ph.get("reduction"):
            self.announce(f"Downtime over. Passive heat this downtime: -{ph['reduction']} ({', '.join(ph['sources'])}), "
                          f"applied once ({ph['old']} -> {ph['new']}); heat now {self.crew['heat']}.")
        elif self.state.get("crew") and not dt.get("passive_heat_applied"):
            self.announce("Downtime over. No passive heat reduction was applied this downtime.")
        self.state["history"].append({"type": "downtime", "actions": {k: v["log"] for k, v in dt["actions"].items()}})
        self.state["downtime"] = None
        self.state["phase"] = "free_play"
        self.state["session"]["downtime_done"] = True
        self._phase_boundary("downtime", "free_play", "downtime ended")
        self.event("downtime_end", reason, unused=unused)
        return {"phase": "free_play", "unused_free_activities": unused}

    # =================================================================== HARM
    def then_consequence(self, roll: dict, resist: str | None = None, consequence: str = "", harm: int | None = None,
                         manual: Sequence[int] | None = None, reason: str = "") -> dict | None:
        """Chain the consequence of an action roll in the same call: resist it (attribute or armor) and/or take harm.
        Only fires on a partial or failed roll; returns the resist/harm result (also announced)."""
        if roll.get("outcome") not in ("partial", "fail") or not (resist or harm):
            if resist or harm:
                self.announce(f"{roll.get('outcome', '').upper()}: no consequence, resist/harm skipped.")
            return None
        cid = roll.get("character") or roll.get("leader")
        what = consequence or "the consequence"
        if harm:
            return self.take_harm(cid, harm, what, reason, resist=resist, manual=manual)
        if resist in ("special", "normal", "heavy"):
            return self.resist(cid, None, what, armor=resist, manual=manual, reason=reason)
        return self.resist(cid, resist, what, manual=manual, reason=reason)

    def take_harm(self, character: str, level: int, description: str, reason: str = "",
                  resist: str | None = None, manual: Sequence[int] | None = None, _accepted: bool = False,
                  harm_type: str | None = None) -> dict:
        """Apply harm. resist = an attribute or 'special'/'normal'/'heavy' armor: resist FIRST, then the harm
        lands one level lower (level 1 resisted = avoided). Resolves this character's pending consequence."""
        ch = self.char(character)
        level = _int(level, "level")
        if level not in (1, 2, 3, 4):
            raise RuleError("Harm level is 1 (lesser), 2 (moderate), 3 (severe) or 4 (fatal).", rule="input")
        pend = None if _accepted else self._pop_consequence(ch["id"])
        if pend:
            _accepted = True  # the pending consequence is resolved by this harm call (with or without resist)
        resist_res = None
        asked = level
        if resist:
            types = pend["types"] if pend else self.consequence_types(description, level, harm_type)
            armor = resist if resist in ("special", "normal", "heavy") else None
            self.check_resist_fit(ch, types, None if armor else resist, armor)
            if armor:
                resist_res = self.resist(character, None, description, armor=resist, manual=manual, reason=reason,
                                         _from_harm=True)
            else:
                resist_res = self.resist(character, resist, description, manual=manual, reason=reason, _from_harm=True)
            new_level = level - 1
            self.announce(f"{ch['name']} resisted '{description}': harm level {level} -> "
                          + (f"{new_level}." if new_level else "avoided entirely."))
            if new_level == 0:
                self.event("harm_avoided", reason or description, character=ch["id"], level=level, description=description)
                return {"character": ch["id"], "requested_level": level, "level": 0, "description": description,
                        "avoided": True, "resist": resist_res, "harm": ch["harm"]}
            level = new_level
        else:
            lr = self.state.get("last_roll") or {}
            if not _accepted and lr.get("character") == ch["id"] and lr.get("outcome") in ("partial", "fail"):
                self.notes_for_gm.append(f"Harm applied without a resist. Resist first next time: "
                                         f"mcp__blades__harm(..., resist='{lr.get('attribute') or 'prowess'}') rolls the resist "
                                         "and lands the harm one level lower (undo_last to redo this one).")
        lvl = level
        while lvl < 4 and len(ch["harm"][str(lvl)]) >= self.cfg["harm_slots"][str(lvl)]:
            lvl += 1
        ch["harm"][str(lvl)].append(description)
        hd = self.state["session"].setdefault("harmed", [])
        if ch["id"] not in hd:
            hd.append(ch["id"])
        if lvl != level:
            self.announce(f"Harm level {level} slots full: '{description}' bumped to level {lvl}.")
        res = {"character": ch["id"], "requested_level": asked, "level": lvl, "description": description,
               "bumped": lvl != level, "harm": ch["harm"], "penalties": self.harm_penalties(ch), "resist": resist_res}
        if lvl == 4:
            res["fatal"] = "Level 4 harm: catastrophic, permanent, or death."
        sa = self.special_armor_ability(ch)
        if sa and not ch["armor"]["special_used"] and self.state.get("score") and not resist and not _accepted \
                and not any(n.startswith("Harm applied without a resist") for n in self.notes_for_gm):
            self.notes_for_gm.append(f"{ch['name']}'s {sa} is unused this score - could it have resisted this?")
        self.event("harm", reason or description, character=ch["id"], level=lvl, description=description)
        return res

    def clear_harm(self, character: str, description: str | None = None, reason: str = "") -> dict:
        ch = self.char(character)
        if description is None:
            ch["harm"] = {"1": [], "2": [], "3": [], "4": []}
            ch["healing"] = 0
        else:
            found = next((k for k in ch["harm"] if description in ch["harm"][k]), None)
            if found is None:
                self.check(False, f"{ch['name']} has no harm '{description}'; nothing cleared.", "harm")
            else:
                ch["harm"][found].remove(description)
        self.event("harm_cleared", reason, character=ch["id"], description=description)
        return {"character": ch["id"], "harm": ch["harm"]}

    def harm_penalties(self, ch: dict) -> list[str]:
        out = []
        if ch["harm"]["4"]:
            out.append("Level 4: catastrophic.")
        if ch["harm"]["3"]:
            out.append("Level 3: needs help to act.")
        if ch["harm"]["2"]:
            out.append("Level 2: -1d to relevant rolls.")
        if ch["harm"]["1"]:
            out.append("Level 1: less effect on relevant rolls.")
        return out

    # ================================================================= CLOCKS
    def find_clock(self, ref: str, missing_ok: bool = False) -> str | None:
        clocks = self.state["clocks"]
        cid = None
        if ref in clocks:
            cid = ref
        elif slug(ref) in clocks:
            cid = slug(ref)
        else:
            cid = next((k for k, c in clocks.items() if c["name"].lower() == str(ref).lower()), None)
        if cid is None:
            if missing_ok:
                return None
            raise RuleError(f"No clock '{ref}'. Clocks: {', '.join(clocks) or 'none'}.", rule="clock")
        self.touched.add(clocks[cid]["name"])
        return cid

    def create_clock(self, name: str, size: int, filled: int = 0, kind: str = "", owner: str | None = None,
                     on_complete: str = "", links: Sequence[str] = (), reason: str = "", scope: str | None = None,
                     on_link_complete: str | None = None) -> dict:
        size, filled = _int(size, "size"), _int(filled, "filled")
        if not 1 <= size <= 20:
            raise RuleError("Clock size must be between 1 and 20 (usually 4, 6 or 8).", rule="input")
        self.check(size in self.cfg["clock_sizes"], f"Unusual clock size {size} (usual: {self.cfg['clock_sizes']}).", "clock")
        if not 0 <= filled <= size:
            self.check(False, f"Clock fill {filled} is outside 0..{size}; clamped.", "clock")
            filled = max(0, min(size, filled))
        cid = slug(name)
        if cid in self.state["clocks"]:
            raise RuleError(f"A clock '{cid}' already exists (tick it, or pick another name).", rule="input")
        given = self._scope(scope) if scope else None
        olc = self._on_link_complete(on_link_complete)
        link_ids = self._link_ids(links, cid)
        if given is None:
            given, why = self._infer_scope(kind, owner)
            self.next_notes.append(f"\u26a0 clock '{name}' has no scope: assumed {given} ({why}). State it: "
                                   f"clock update \"{name}\" --scope scene|score|session|long [--links tN,<clock>]")
        self.state["clocks"][cid] = {"id": cid, "name": name, "size": size, "filled": filled, "kind": kind,
                                     "owner": owner, "frozen": False, "frozen_reason": None,
                                     "completed": filled >= size, "on_complete": on_complete, "links": link_ids,
                                     "scope": given, "on_link_complete": olc,
                                     "created_session": (self.state.get("session") or {}).get("n", 1)}
        self.touched.add(name)
        if self.state.get("score") is not None:
            self.state["score"].setdefault("clocks", []).append(cid)
        self.event("clock_created", reason, clock=cid, size=size, filled=filled, scope=given, links=link_ids)
        return self.state["clocks"][cid]

    # ---------------------------------------------------- clock lifecycle (round 16)
    SCOPE_ALIASES = {"long_term": "long", "longterm": "long", "long-term": "long", "lt": "long", "faction": "long",
                     "project": "long", "danger": "long", "campaign": "long", "in_session": "session",
                     "in-session": "session", "sess": "session", "in_scene": "scene", "in-scene": "scene",
                     "job": "score", "heist": "score"}
    LONG_KINDS = {"faction", "project", "danger", "long", "long_term", "long_term_project", "campaign"}

    def _scope(self, scope: str) -> str:
        sc = str(scope).strip().lower()
        sc = self.SCOPE_ALIASES.get(sc, sc)
        if sc not in CLOCK_SCOPES:
            raise RuleError(f"Clock scope '{scope}': scene | score | session | long.", rule="input")
        return sc

    @staticmethod
    def _on_link_complete(v: str | None) -> str:
        v = str(v or "remind").strip().lower()
        if v not in ("remind", "archive"):
            raise RuleError("on_link_complete: remind (default) or archive.", rule="input")
        return v

    @staticmethod
    def clock_scope(c: dict) -> str:
        """A clock's scope; clocks made before round 16 have none and count as long (never auto-archived by scope)."""
        return c.get("scope") or "long"

    def _infer_scope(self, kind: str, owner: str | None) -> tuple[str, str]:
        k = (kind or "").strip().lower()
        if k in CLOCK_SCOPES:
            return k, f"kind {k}"
        if k in self.LONG_KINDS:
            return "long", f"kind {k}"
        if owner and (self.is_char(owner) or owner == "crew" or self.find_faction(owner)):
            return "long", f"owner {owner}"
        if self.state.get("score") is not None:
            return "score", "a score is running"
        return "session", "no score, no faction/PC owner"

    def _link_ids(self, links: Sequence[str] | str | None, cid: str | None = None) -> list[str]:
        """Validate links: thread ids (tN) and clock ids/names (live or archived) -> ids."""
        if isinstance(links, str):
            links = [links]
        tids = {t["id"].lower(): t["id"] for t in self.state.get("threads", [])}
        out: list[str] = []
        for raw in links or []:
            for ref in split_top(str(raw), ","):
                ref = ref.strip()
                if not ref:
                    continue
                if cid and slug(ref) == cid:
                    raise RuleError("A clock can't link to itself.", rule="input")
                lid = tids.get(ref.lower()) or self.find_clock(ref, missing_ok=True) or self._find_archived(ref)
                if lid is None:
                    raise RuleError(f"Link '{ref}' is neither a thread ({', '.join(tids.values()) or 'none'}) nor a "
                                    f"clock ({', '.join(self.state['clocks']) or 'none'}).", rule="input")
                if lid == cid:
                    raise RuleError("A clock can't link to itself.", rule="input")
                if lid not in out:
                    out.append(lid)
        return out

    def _find_archived(self, ref: str) -> str | None:
        arch = self.state.get("archived_clocks") or {}
        if ref in arch:
            return ref
        if slug(ref) in arch:
            return slug(ref)
        hits = [k for k, c in arch.items() if c.get("id") == slug(ref) or c["name"].lower() == str(ref).lower()]
        return hits[-1] if hits else None

    def archive_clock(self, ref: str, reason: str = "", why: str = "", auto: bool = False) -> dict:
        """Move a clock to archived_clocks (kept, listed, restorable; undo reverts)."""
        cid = self.find_clock(ref)
        c = self.state["clocks"].pop(cid)
        arch = self.state.setdefault("archived_clocks", {})
        key, n = cid, 2
        while key in arch:
            key, n = f"{cid}~{n}", n + 1
        why = why or reason or "archived by the GM"
        c["archived"] = {"why": why, "session": (self.state.get("session") or {}).get("n", 1),
                         "seq": (self.state.get("meta") or {}).get("seq", 0)}
        arch[key] = c
        if auto:
            self.announce(f"archived clock '{c['name']}' ({why})")
        self.event("clock_archived", reason or why, clock=cid, key=key, why=why, auto=auto,
                   filled=c["filled"], size=c["size"])
        return {"archived": cid, "key": key, "why": why}

    def restore_clock(self, ref: str, reason: str = "") -> dict:
        key = self._find_archived(ref)
        if key is None:
            raise RuleError(f"No archived clock '{ref}'. Archived: "
                            f"{', '.join(self.state.get('archived_clocks') or {}) or 'none'}.", rule="clock")
        c = self.state["archived_clocks"][key]
        if c["id"] in self.state["clocks"]:
            raise RuleError(f"A live clock '{c['id']}' already exists: archive or rename it first.", rule="input")
        self.state["archived_clocks"].pop(key)
        c.pop("archived", None)
        self.state["clocks"][c["id"]] = c
        self.touched.add(c["name"])
        self.event("clock_restored", reason, clock=c["id"], key=key)
        return c

    def list_clocks(self, archived: bool = False) -> dict:
        src = (self.state.get("archived_clocks") or {}) if archived else self.state["clocks"]
        rows = []
        for key, c in src.items():
            row = {"id": key, "name": c["name"], "clock": f"{c['filled']}/{c['size']}", "scope": self.clock_scope(c)}
            for k in ("links", "frozen", "completed", "on_complete"):
                if c.get(k):
                    row[k] = c[k]
            if archived:
                row["why"] = (c.get("archived") or {}).get("why")
            rows.append(row)
        return {"archived" if archived else "clocks": rows}

    def sweep_clocks(self, why: str, scopes: Sequence[str]) -> list[str]:
        """A lifecycle boundary: archive completed clocks and live clocks whose scope ended."""
        if not self.auto_on("auto_clock_archive"):
            return []
        gone = []
        for cid, c in list(self.state["clocks"].items()):
            if c.get("completed"):
                self.archive_clock(cid, why=f"completed; {why}", auto=True)
            elif self.clock_scope(c) in scopes:
                self.archive_clock(cid, why=why, auto=True)
            else:
                continue
            gone.append(cid)
        return gone

    def _phase_boundary(self, old: str, new: str, why: str = "") -> list[str]:
        """A phase change ends the scene (scene clocks go); leaving a score ends its score clocks too."""
        if old == new and old != "score":
            return []
        return self.sweep_clocks(why or f"{old} -> {new}", ["scene"] + (["score"] if old == "score" else []))

    def scene_end(self, summary: str = "", reason: str = "") -> dict:
        gone = self.sweep_clocks("scene ended", ["scene"])
        if not gone:
            self.announce("Scene ended; no scene or completed clocks to clear.")
        self.event("scene_end", reason or summary, summary=summary, archived=gone)
        return {"scene_end": summary or "scene over", "archived": gone}

    def _linked_complete(self, cid: str) -> None:
        """Clock cid just completed: its linked clocks get a reminder, or archive (on_link_complete=archive)."""
        c = self.state["clocks"][cid]
        for oid, o in list(self.state["clocks"].items()):
            if oid == cid or o.get("completed") or not (cid in (o.get("links") or []) or oid in (c.get("links") or [])):
                continue
            if o.get("on_link_complete") == "archive" and self.auto_on("auto_clock_archive"):
                self.archive_clock(oid, why=f"linked clock '{c['name']}' completed", auto=True)
            else:
                self.notes_for_gm.append(f"Linked clock '{o['name']}' {o['filled']}/{o['size']}: '{c['name']}' "
                                         f"completed. Does it carry on? Tick it, complete it, or clock archive "
                                         f"\"{o['name']}\".")

    def _thread_closed(self, tid: str) -> list[str]:
        if not self.auto_on("auto_clock_archive"):
            return []
        th = next((t for t in self.state["threads"] if t["id"] == tid), {})
        gone = []
        for cid, c in list(self.state["clocks"].items()):
            if tid in (c.get("links") or []) or th.get("clock") == cid or cid in (th.get("tags") or []):
                self.archive_clock(cid, why=f"thread {tid} closed", auto=True)
                gone.append(cid)
        return gone

    def tick_clock(self, ref: str, n: int = 1, reason: str = "") -> dict:
        cid = self.find_clock(ref)
        n = _int(n, "n")
        c = self.state["clocks"][cid]
        if c["frozen"]:
            self.check(False, f"Clock '{c['name']}' is frozen ({c.get('frozen_reason') or 'no reason'}); ticked anyway, still frozen.", "clock")
        if c["completed"] and n > 0:
            self.check(False, f"Clock '{c['name']}' is already complete.", "clock")
        old = c["filled"]
        raw = old + n
        c["filled"] = max(0, min(c["size"], raw))
        overflow = max(0, raw - c["size"])
        res = {"id": cid, "name": c["name"], "old": old, "filled": c["filled"], "size": c["size"], "overflow": overflow}
        if c["filled"] >= c["size"]:
            newly = not c["completed"]
            if newly:
                self.announce(f"CLOCK COMPLETE: '{c['name']}'" + (f" -> {c['on_complete']}" if c.get("on_complete") else "")
                              + " (archived at the next scene end / phase change).")
            c["completed"] = True
            if newly:
                self._linked_complete(cid)
            res["completed"] = True
            res["triggered"] = {"on_complete": c.get("on_complete"), "links": c.get("links", [])}
        else:
            c["completed"] = False
        moved = c["filled"] - old
        if moved > 0:
            ct = self.state["session"].setdefault("clock_ticks", {})
            ct[cid] = ct.get(cid, 0) + moved
        self.event("clock_tick", reason, clock=cid, delta=n, filled=c["filled"], overflow=overflow)
        return res

    def freeze_clock(self, ref: str, frozen: bool = True, reason: str = "") -> dict:
        cid = self.find_clock(ref)
        c = self.state["clocks"][cid]
        c["frozen"] = frozen
        c["frozen_reason"] = reason if frozen else None
        self.event("clock_freeze" if frozen else "clock_unfreeze", reason, clock=cid)
        return c

    def complete_clock(self, ref: str, reason: str = "") -> dict:
        cid = self.find_clock(ref)
        c = self.state["clocks"][cid]
        newly = not c.get("completed")
        c.update(filled=c["size"], completed=True, frozen=False)
        self.event("clock_completed", reason, clock=cid)
        if newly:
            self._linked_complete(cid)
        return {"id": cid, "completed": True, "triggered": {"on_complete": c.get("on_complete"), "links": c.get("links", [])}}

    def remove_clock(self, ref: str, reason: str = "") -> dict:
        cid = self.find_clock(ref)
        c = self.state["clocks"].pop(cid)
        self.event("clock_removed", reason, clock=cid)
        return {"removed": c}

    def update_clock(self, ref: str, on_complete: str | None = None, links: Sequence[str] | None = None, reason: str = "",
                     scope: str | None = None, on_link_complete: str | None = None) -> dict:
        cid = self.find_clock(ref)
        c = self.state["clocks"][cid]
        if on_complete is not None:
            c["on_complete"] = on_complete
        if links is not None:
            c["links"] = self._link_ids(links, cid)
        if scope:
            c["scope"] = self._scope(scope)
        if on_link_complete:
            c["on_link_complete"] = self._on_link_complete(on_link_complete)
        self.event("clock_updated", reason, clock=cid, scope=c.get("scope"), links=c.get("links"))
        return c

    # ============================================================ ADVANCEMENT
    def _all_ability_names(self) -> list[str]:
        return [a["name"] for b in self.playbooks["playbooks"].values() for a in b["abilities"]]

    def choose_advance(self, character: str, choice: str, reason: str = "") -> dict:
        """Resolve the character's first pending advance/trauma/overindulge (or apply as GM fiat if none)."""
        ch = self.char(character)
        if not choice:
            raise RuleError("choose needs a choice.", rule="input")
        if not ch["pending"]:
            self.check(False, f"{ch['name']} has nothing pending; applied '{choice}' as a GM-granted change.", "advance")
            choice = re.sub(r"^\s*trauma\s*[:=]?\s+", "", choice, flags=re.I).strip() or choice
            low = choice.lower()
            if low in ALL_ACTIONS:
                p = {"type": "advance", "track": self.attr_of(low)}
            elif choice in self._all_ability_names():
                p = {"type": "advance", "track": "playbook"}
            elif choice.split()[0].strip(".,:;").capitalize() in self.cfg["trauma_conditions"]:
                p = {"type": "trauma", "options": self.cfg["trauma_conditions"]}
            else:
                raise RuleError(f"Can't interpret '{choice}': give an action, an ability or a trauma condition.", rule="input")
            ch["pending"].insert(0, p)
        p = ch["pending"][0]
        if p["type"] == "trauma":
            # round 12: 'trauma Haunted' / 'Haunted (by Aldo)' -> 'Haunted'
            choice = re.sub(r"^\s*(?:trauma|condition)\s*[:=]?\s*", "", choice, flags=re.I).strip() or choice
            match = next((t for t in p["options"] if t.lower() == choice.lower()), None) or \
                next((t for t in p["options"] if re.match(rf"{re.escape(t)}\b", choice, re.I)), None)
            if match is None:
                self.check(False, f"'{choice}' is not a standard trauma ({p['options']}); recorded as given.", "trauma")
                match = choice
            self.check(match not in ch["traumas"], f"{ch['name']} already has {match}.", "trauma")
            ch["traumas"].append(match)
            out: dict[str, Any] = {"trauma": match}
        elif p["type"] == "overindulge":
            out = {"overindulge": choice}
            low = choice.lower()
            if low.startswith("brag"):
                out["heat"] = self.add_heat(2)
                self.announce("Overindulge (brag): +2 heat.")
            elif low.startswith("lost"):
                ch["status"] = "lost"
                ch["harm"] = {"1": [], "2": [], "3": [], "4": []}
                self.announce(f"Overindulge (lost): {ch['name']} vanishes for a while (status lost); harm cleared.")
            elif low.startswith("tapped"):
                ch["vice"]["purveyor"] = None
                self.announce(f"Overindulge (tapped): {ch['name']}'s purveyor cut them off.")
            elif low.startswith("attract"):
                self.announce("Overindulge (attract trouble): roll an extra entanglement (downtime op=entanglement).")
            else:
                self.check(False, "Overindulge results: attract trouble, brag, lost, tapped. Recorded as narrative.", "overindulge")
        else:
            track = p["track"]
            if track == "playbook":
                book = self.playbooks["playbooks"].get(ch["playbook"], {})
                names = [a["name"] for a in book.get("abilities", [])]
                self.check(choice in self._all_ability_names(), f"'{choice}' is not a known ability ({ch['playbook']}: {names}); added anyway.", "advance")
                if self.check(not self.has_ability(ch, choice), f"{ch['name']} already has {choice}.", "advance"):
                    ch["abilities"].append({"name": choice})
                out = {"ability": choice}
            else:
                action = choice.lower()
                if action not in ALL_ACTIONS:
                    raise RuleError(f"'{choice}' is not an action. {track} actions: {self.cfg['attributes'][track]}.", rule="input")
                self.check(action in self.cfg["attributes"][track],
                           f"A {track} advance is +1 dot in a {track} action {self.cfg['attributes'][track]}; applied to {action}.", "advance")
                cap = self.cfg["action_max_with_mastery"] if self.crew_has("Mastery") else self.cfg["action_max"]
                self.check(ch["actions"][action] < cap, f"{action} is already {ch['actions'][action]} (max {cap}; 4 needs Mastery).", "advance")
                ch["actions"][action] += 1
                out = {"action": action, "rating": ch["actions"][action]}
        ch["pending"].pop(0)
        self.event("advance_choice", reason, character=ch["id"], pending=p["type"], choice=choice)
        return {"character": ch["id"], "resolved": p["type"], **out, "still_pending": ch["pending"]}

    def session_closed_already(self) -> bool:
        s = self.state.get("session") or {}
        hist = self.state.get("history") or []
        idle = not s.get("rolls") and not s.get("actions") and not s.get("clock_ticks") and not s.get("desperate")
        return idle and bool(hist) and hist[-1].get("type") == "session"

    WAIVABLE = ("threads", "phase", "crew_xp", "npc_facts", "new_names", "missed_xp")
    NOT_WAIVABLE = ("placeholders", "xp", "pending")
    LOAD_ALIASES = {"medium": "normal", "med": "normal", "mid": "normal", "average": "normal", "standard": "normal",
                    "lite": "light", "low": "light", "high": "heavy", "full": "heavy", "max": "heavy"}
    ACTIVITY_ALIASES = {"destress": "indulge", "de_stress": "indulge", "vice": "indulge", "indulge_vice": "indulge",
                        "heal": "recover", "recovery": "recover", "acquire": "acquire_asset", "asset": "acquire_asset",
                        "project": "long_term_project", "ltp": "long_term_project", "long_term": "long_term_project",
                        "heat": "reduce_heat", "lay_low": "reduce_heat", "lie_low": "reduce_heat",
                        "action": "other", "custom": "other", "scene": "other", "free": "other"}
    TRIGGER_ALIASES = {"heritage": "beliefs", "background": "beliefs", "heritage_background": "beliefs",
                       "belief": "beliefs", "drives": "beliefs", "drive": "beliefs", "vice": "vice_trauma",
                       "trauma": "vice_trauma", "vice_struggle": "vice_trauma", "struggle": "vice_trauma",
                       "trigger": "playbook", "playbook_trigger": "playbook"}

    def session_blockers(self, crew_given: bool, journal_blockers: Sequence[str] = (), session_text: str = "",
                         new_names: Sequence[str] = ()) -> list[tuple[str, str]]:
        """(key, text) items to settle before closing the session. Keys: threads (thread:tN), placeholders
        (never waivable), pending, phase, crew_xp, npc_facts, new_names, xp."""
        st = self.state
        out: list[tuple[str, str]] = []
        for t in st.get("threads", []):
            if t.get("status") == "open" and is_decision_thread(t):
                out.append((f"thread:{t['id']}", f"open decision thread {t['id']} '{t['text'][:70]}': resolved this "
                                                 f"session? note thread close {t['id']} \"<what was decided>\""))
        out += [("placeholders", b) for b in journal_blockers]
        for p in st.get("pending_consequences", []):
            out.append(("pending", f"pending consequence {p['id']} for {p['character']} ('{p['text']}'): resist or accept it"))
        for ch in st["characters"].values():
            for p in ch.get("pending", []):
                if p["type"] in ("trauma", "overindulge"):
                    out.append(("pending", f"{ch['name']}: pending {p['type']} choice (advance choose {ch['id']} <choice>)"))
        if st["phase"] != "free_play" and not (st["phase"] == "downtime" and self.cfg.get("xp_at_downtime")):
            out.append(("phase", f"phase is still {st['phase']}: " + ("downtime end" if st["phase"] == "downtime" else
                                                                      "score payoff / abort") + " first"))
        hints = (st.get("session") or {}).get("crew_xp_hints") or {}
        if hints and not crew_given:
            out.append(("crew_xp", "crew XP not given; this session suggests "
                        + "; ".join(f"{k} 1 ({v})" for k, v in hints.items()) + " (pass crew_xp, or crew_xp=0 for none)"))
        n_now = (st.get("session") or {}).get("n", 1)
        done = [c for c in (st.get("clocks") or {}).values() if c.get("completed")]
        done += [c for c in (st.get("archived_clocks") or {}).values()  # completed + archived this session
                 if c.get("completed") and (c.get("archived") or {}).get("session") == n_now]
        for t in st.get("threads", []):
            if t.get("status") != "open":
                continue
            for c in done:
                if self._thread_has_clock(t, c):
                    out.append((f"thread:{t['id']}", f"thread {t['id']} '{t['text'][:60]}' is open but its clock "
                                                     f"'{c['name']}' completed: note thread close {t['id']} \"<outcome>\""))
                    break
        if session_text:
            saved_keys = set()
            for x in getattr(self, "saved_this_session", set()):
                k = self.resolve_entity(x) if x else None
                if k:
                    saved_keys.add(k)
            seen = set()
            for name, key in self.entities_named(session_text, min_count=2):
                if key in saved_keys or key in seen:
                    continue
                seen.add(key)
                out.append(("npc_facts", f"{name} was in this session's scenes but nothing about them was saved this "
                                         f"session: note fact \"{name}\" \"...\" (what changed?)"))
        out += [("new_names", f"new name '{n}' in this session's scenes: note npc \"{n}\" \"<who>\" "
                              f"(or note place / note asset)") for n in new_names]
        return out

    def _entity_index(self) -> list[tuple[str, str, str]]:
        """(kind, id, name) for every named thing; factions also by their parts ('Pell + Sister Ines')."""
        st = self.state
        out = []
        for eid, n in st.get("npcs", {}).items():
            out.append(("npc", eid, n["name"]))
        for eid, f in st.get("factions", {}).items():
            out.append(("faction", eid, f["name"]))
            for part in re.split(r"\s*[+/(),;]\s*|\s+and\s+", f["name"]):
                if len(part) >= 3 and part.lower() != f["name"].lower():
                    out.append(("faction", eid, part.strip()))
        for eid, pl in st.get("places", {}).items():
            out.append(("place", eid, pl["name"]))
        for i, a in enumerate(st.get("assets", [])):
            out.append(("asset", str(i), a["name"]))
        for alias, ref in (st.get("aliases") or {}).items():
            tbl = {"faction": "factions", "npc": "npcs", "place": "places"}.get(ref.get("kind"))
            if tbl and ref.get("id") in st.get(tbl, {}):
                out.append((ref["kind"], ref["id"], alias))
        return out

    def resolve_entity(self, name: str, kinds: Sequence[str] = ("npc", "faction", "place", "asset")) -> tuple[str, str] | None:
        """Case-insensitive, fuzzy: exact name, then id, then whole-word containment ('Marr' -> 'Old Marr'),
        then a close spelling. Returns (kind, id) or None."""
        import difflib

        low = (name or "").strip().lower()
        if not low:
            return None
        idx = [x for x in self._entity_index() if x[0] in kinds]
        for k, eid, n in idx:
            if n.lower() == low or eid == slug(name):
                return k, eid
        cont = [(k, eid) for k, eid, n in idx
                if re.search(rf"\b{re.escape(low)}\b", n.lower()) or re.search(rf"\b{re.escape(n.lower())}\b", low)]
        if len(set(cont)) == 1:
            return cont[0]
        names = [n.lower() for _, _, n in idx]
        close = difflib.get_close_matches(low, names, n=1, cutoff=0.82)
        if close:
            k, eid, _ = idx[names.index(close[0])]
            return k, eid
        return None

    def near_entities(self, name: str) -> list[str]:
        import difflib

        names = sorted({n for _, _, n in self._entity_index()})
        return difflib.get_close_matches(name, names, n=3, cutoff=0.5)

    @staticmethod
    def _thread_has_clock(t: dict, c: dict) -> bool:
        text = (t.get("text") or "").lower()
        if t["id"] in (c.get("links") or []) or c["id"] in (t.get("tags") or []) or t.get("clock") == c["id"]:
            return True
        if c["name"].lower() in text:
            return True
        words = [w for w in re.findall(r"[a-z']+", c["name"].lower()) if len(w) > 3 and w not in GENERIC_WORDS]
        return len(words) >= 2 and all(re.search(rf"\b{re.escape(w)}", text) for w in words)

    def entity_names(self) -> dict[str, str]:
        """{display name: kind} for every NPC/faction person, place and asset the campaign knows."""
        st = self.state
        out: dict[str, str] = {}
        pcs = {c["name"].lower() for c in st["characters"].values()}
        for f in st.get("factions", {}).values():
            for n in re.split(r"\s*[+/(),;]\s*|\s+and\s+", f["name"]):
                if len(n) >= 3 and n.lower() not in pcs:
                    out.setdefault(n.strip(), "faction")
            from .reminders import pronoun_map  # local import: reminders imports engine
            for who in pronoun_map({"factions": {"x": f}}):
                out.setdefault(who, "npc")
        for n in st.get("npcs", {}).values():
            out[n["name"]] = "npc"
        for alias in (st.get("aliases") or {}):
            out.setdefault(alias, "npc")
        for pl in st.get("places", {}).values():
            out[pl["name"]] = "place"
        for a in st.get("assets", []):
            out.setdefault(a["name"], "asset")
        return out

    def entities_named(self, text: str, min_count: int = 2) -> list[tuple[str, tuple[str, str]]]:
        """Known NPC / faction names (not places or assets) named at least min_count times in text, with the
        entity they resolve to (aliases fold in: 'Old Marr' -> rival_smugglers)."""
        out = []
        for name, kind in self.entity_names().items():
            if kind not in ("npc", "faction"):
                continue
            keys = [w for w in re.findall(r"[A-Za-z][A-Za-z'-]+", name) if len(w) >= 3 and w.lower() not in GENERIC_WORDS]
            if not keys:
                continue
            n = max(len(re.findall(rf"\b{re.escape(k)}\b", text)) for k in keys)
            key = self.resolve_entity(name, kinds=("npc", "faction"))
            if n >= min_count and key:
                out.append((name, key))
        return out

    def _downtime_xp_cap(self) -> int | None:
        """The per-trigger XP cap when XP is awarded at a downtime (house rule xp_at_downtime), else None."""
        if not (self.cfg.get("xp_at_downtime") and self.state.get("phase") == "downtime"):
            return None
        return int(self.cfg.get("xp_downtime_cap", 1))

    def session_end(self, characters: dict | None = None, crew: dict | int | None = None, reason: str = "",
                    force: bool = False, journal_blockers: Sequence[str] = (), session_text: str = "",
                    unsaved_names: Sequence[str] = (), waive: Sequence[str] = (), dry_run: bool = False) -> dict:
        """characters: {id: {...}} in any of these shapes (they can be mixed):
            {trigger: 0..2, ..., 'track': 'playbook'|'insight'|..., 'why': '...'}   triggers onto track (default playbook)
            {'track': 'prowess', 'xp': 2}                              a plain amount onto a track
            {'prowess': 2, 'resolve': 1}                               amounts straight onto attribute tracks
            2                                                          2 playbook XP
        crew: {trigger: 0..2} or a plain number.
        Gate (session_end_gate): blockers are listed and nothing is applied; waive=[keys] settles the waivable ones
        (threads, pending, phase, crew_xp, npc_facts, new_names, xp); placeholders must be filled or skipped."""
        out: dict[str, Any] = {"characters": {}, "crew": None}
        plans: list[tuple[dict, dict[str, int]]] = []
        valid_pc = self.cfg["session_xp_triggers"]
        tracks = self.cfg["xp_track"]
        xp_issues: list[str] = []
        awarded: dict[str, dict[str, int]] = {}
        given: dict[str, dict[str, int]] = {}
        self._sess_text = session_text or ""
        if isinstance(characters, dict) and "why" in characters:
            raise RuleError("'why' belongs inside each PC's entry: characters_xp={'ash': {'vice_trauma': 1, "
                            "'why': '<the struggle>'}} (a top-level why explains nothing).", rule="input")
        for cref, trig in (characters or {}).items():
            ch = self.char(cref)
            if not isinstance(trig, dict):
                trig = {"xp": trig}
            trig = dict(trig)
            track = trig.pop("track", "playbook")
            why = str(trig.pop("why", "") or trig.pop("note", "") or "")
            if track not in tracks:
                raise RuleError(f"track must be playbook, insight, prowess or resolve (got {track}).", rule="input")
            per_track: dict[str, int] = {}
            plain_attr: dict[str, int] = {}
            plain_pb = 0
            triggered = 0
            given_trig = {"playbook": 0, "vice_trauma": 0}
            for k, v in trig.items():
                # round 15: a trigger can go to its own track ('beliefs@insight': 1 or {'beliefs': {'n': 1,
                # 'track': 'insight'}}): by the book each session-end item marks XP "in your playbook or an attribute"
                k_track = None
                if isinstance(v, dict):
                    k_track = v.get("track")
                    v = v.get("n", v.get("xp", 1))
                if "@" in str(k):
                    k, k_track = str(k).split("@", 1)
                k = self.TRIGGER_ALIASES.get(str(k).strip().lower(), str(k).strip().lower())
                if k_track is not None:
                    k_track = str(k_track).strip().lower()
                    if k_track not in tracks:
                        raise RuleError(f"'{k}@{k_track}': the track is playbook, insight, prowess or resolve.",
                                        rule="input")
                    if k not in valid_pc:
                        raise RuleError(f"'{k}@{k_track}': only a trigger ({', '.join(valid_pc)}) takes @track.",
                                        rule="input")
                v = _int(v, f"xp {k}")
                if k in valid_pc and (k_track or track) and k in given_trig:
                    given_trig[k] += v
                if k_track is not None:
                    self.check(0 <= v <= 2, f"Each trigger gives 0-2 XP; {k}={v} applied.", "xp")
                    per_track[k_track] = per_track.get(k_track, 0) + v
                    if v > 0:
                        xp_issues += self._check_xp_trigger(ch, k, why, v)
                    continue
                if k in ("xp", "n", "amount", "total"):
                    per_track[track] = per_track.get(track, 0) + v
                    if track != "playbook":
                        plain_attr[track] = plain_attr.get(track, 0) + v
                    else:
                        plain_pb += v
                elif k in tracks and k != "playbook":
                    per_track[k] = per_track.get(k, 0) + v
                    plain_attr[k] = plain_attr.get(k, 0) + v
                else:
                    if k not in valid_pc:
                        raise RuleError(f"'{k}' is not an XP trigger or track for {ch['name']}. Triggers: "
                                        f"{', '.join(valid_pc)} (aliases: heritage, background, vice, trauma); tracks: "
                                        f"{', '.join(tracks)}; per-PC 'why' explains. A trigger into an attribute: "
                                        "'beliefs@insight' (CLI --xp ash=playbook:2+beliefs:1@insight --why ash='...').",
                                        rule="input")
                    self.check(0 <= v <= 2, f"Each trigger gives 0-2 XP; {k}={v} applied.", "xp")
                    per_track[track] = per_track.get(track, 0) + v
                    triggered += v if track == "playbook" else 0
                    if v > 0:
                        xp_issues += self._check_xp_trigger(ch, k, why, v)
            if plain_pb:
                xp_issues += self._check_plain_playbook_xp(ch, plain_pb, why)
            given[ch["id"]] = {"playbook": given_trig["playbook"], "vice_trauma": given_trig["vice_trauma"],
                               "plain": plain_pb}
            xp_issues += self._check_attribute_xp(ch, plain_attr)
            plans.append((ch, per_track))
            awarded[ch["id"]] = per_track
        cap = self._downtime_xp_cap()
        if cap is not None and not force:
            over = []
            for cid, trig in (characters or {}).items():
                for tr, v in (trig.items() if isinstance(trig, dict) else []):
                    base = str(tr).split("@")[0].strip().lower()
                    if base in ("track", "why", "note", "xp", "n", "amount", "total", *self.cfg["xp_track"]):
                        continue
                    n = v.get("n", v.get("xp", 1)) if isinstance(v, dict) else v
                    if _int(n, f"xp {tr}") > cap:
                        over.append(f"{cid}: {tr}={n}")
            over += [f"crew: {k}={v}" for k, v in (crew.items() if isinstance(crew, dict) else []) if _int(v, k) > cap]
            if over:
                raise RuleError(f"House rule xp_downtime_cap={cap}: XP is awarded at each downtime, so each trigger "
                                f"gives at most {cap} here ({'; '.join(over)}). Lower them, or force=true.", rule="xp")
        if self.session_closed_already() and not force:
            raise RuleError(f"Session {self.state['session'].get('n', 1) - 1} was already closed and nothing happened since. "
                            "Closing again would award XP twice: pass force=true (CLI --force) if you really mean it.",
                            rule="session")
        if dry_run:  # round 15: what would happen, nothing applied
            blockers = self.session_blockers(crew is not None, journal_blockers, session_text, unsaved_names) \
                + [("xp", x) for x in xp_issues] + [("missed_xp", x) for x in self._missed_xp(awarded, given)]
            waived = {str(w).strip().lower() for w in waive or [] if str(w).strip()}
            left = [f"[{k}] {t}" for k, t in blockers
                    if k in self.NOT_WAIVABLE or not (k in waived or k.split(":")[0] in waived)]
            for line in left:
                self.announce("blocker: " + line)
            self.announce("dry run: nothing applied." + (" Ready to close." if not left else
                                                         f" {len(left)} blocker(s) to settle first."))
            return {"dry_run": True, "would_award": awarded, "crew": crew, "blockers": left, "ready": not left}
        if self.feat.get("session_end_gate", True) and not self.session_closed_already():
            blockers = self.session_blockers(crew is not None, journal_blockers, session_text, unsaved_names)
            blockers += [("xp", x) for x in xp_issues]
            blockers += [("missed_xp", x) for x in self._missed_xp(awarded, given)]
            waived = {str(w).strip().lower() for w in waive or [] if str(w).strip()}
            if "xp" in waived:
                raise RuleError("XP checks can't be waived. Change the award to what this session's log shows, or give "
                                "the PC's why='<what happened>' for a trigger the log can't see.", rule="session_gate")

            def is_waived(key: str) -> bool:
                group = key.split(":")[0]
                return key not in self.NOT_WAIVABLE and (key in waived or group in waived or group + "s" in waived)
            left = [(k, t) for k, t in blockers if not is_waived(k)]
            if left:
                keys = sorted({k.split(":")[0] if not k.startswith("thread") else "threads" for k, _ in left}
                              - set(self.NOT_WAIVABLE))
                hint = []
                if keys:
                    hint.append(f"waive what you decided to leave: waive={keys} (CLI --waive {','.join(keys)})")
                if any(k == "xp" for k, _ in left):
                    hint.append("xp items can't be waived: change the award, or add the PC's why='...'")
                if any(k == "pending" for k, _ in left):
                    hint.append("pending items can't be waived: ask the player (resist / armor / accept), or drop one "
                                "the fiction overtook with consequence cancel <id> (MCP consequence op='cancel')")
                if any(k == "placeholders" for k, _ in left):
                    hint.append("placeholders can't be waived: fill them, or skip_narration=['N', ...] "
                                "(CLI --skip-narration N,M) to mark them skipped")
                raise RuleError("Before closing the session (nothing applied yet):\n"
                                + "\n".join(f"{i}. [{k}] {t}" for i, (k, t) in enumerate(left, 1))
                                + "\n" + "; ".join(hint) + ".", rule="session_gate")
            done = [t for k, t in blockers if is_waived(k)]
            if done:
                self.warnings.append(f"Session closed with {len(done)} waived item(s): " + " | ".join(t[:70] for t in done))
                self.event("session_waivers", reason, waived=sorted(waived), items=done)
        for ch, per_track in plans:
            res = {}
            for t, total in per_track.items():
                if not total:
                    continue
                res[t] = self.mark_xp(ch, t, total, "end of session")
                self.announce(f"Session XP: {ch['name']} +{total} {t} -> {ch['xp'][t]}/{tracks[t]}.")
            out["characters"][ch["id"]] = (next(iter(res.values())) if len(res) == 1 else res) or None
        if isinstance(crew, (int, str)) and not isinstance(crew, bool):
            n = _int(crew, "crew xp")
            out["crew"] = self.mark_crew_xp(n, "end of session")
            self.announce(f"Crew XP +{n} -> {self.crew['xp']}/{self.cfg['crew_xp_track']}.")
            crew = None
        if crew:
            valid_crew = self.cfg["crew_xp_triggers"]
            total = 0
            for k, v in crew.items():
                v = _int(v, f"crew trigger {k}")
                self.check(k in valid_crew, f"'{k}' is not a standard crew trigger ({list(valid_crew)}); counted.", "xp")
                self.check(0 <= v <= 2, f"Each crew trigger gives 0-2 XP; {k}={v} applied.", "xp")
                total += v
            out["crew"] = self.mark_crew_xp(total, "end of session")
            self.announce(f"Crew XP +{total} -> {self.crew['xp']}/{self.cfg['crew_xp_track']}.")
        out["archived_clocks"] = self.sweep_clocks("session ended", ["scene", "session"])
        s = self.state["session"]
        out["session_summary"] = {"n": s.get("n", 1), "rolls": s.get("rolls", 0), "desperate": s.get("desperate", {}),
                                  "from_seq": s.get("from_seq"), "consequences": s.get("consequences", []),
                                  "protected": s.get("protected", []),
                                  "actions": s.get("actions", {}), "desperate_attr": s.get("desperate_attr", {}),
                                  "overindulged": s.get("overindulged", []), "harmed": s.get("harmed", []),
                                  "indulged": s.get("indulged", []), "xp_given": awarded}
        self.state["history"].append({"type": "session", **out["session_summary"]})
        self.state["session"] = new_session(s.get("n", 1) + 1)
        self.state["session"]["from_seq"] = self.state.get("meta", {}).get("seq", 0) + 1
        self.announce(f"Session {s.get('n', 1)} closed; session counters reset.")
        self.event("session_end", reason)
        return out

    def _xp_session(self, closed: bool = False) -> dict:
        """The session whose evidence XP is checked against: the running one, or (after session_end with nothing
        played since) the one just closed."""
        if closed:
            hist = [h for h in self.state.get("history") or [] if h.get("type") == "session"]
            return hist[-1] if hist else {}
        return self.state.get("session") or {}

    def _check_attribute_xp(self, ch: dict, plain: dict[str, int], sess: dict | None = None) -> list[str]:
        """Plain attribute XP must come from desperate rolls in that attribute in the session."""
        sess = sess if sess is not None else self._xp_session()
        desp = (sess.get("desperate_attr") or {}).get(ch["id"], {})
        out = []
        for attr, n in plain.items():
            if n <= 0:
                continue
            had = desp.get(attr, 0)
            if not had:
                out.append(f"{ch['name']} +{n} {attr} XP: no desperate {attr} roll this session (attribute XP comes from "
                           "desperate rolls; session triggers go to playbook, or use trigger names with track=)")
            elif self.auto_on("auto_desperate_xp"):
                out.append(f"{ch['name']} +{n} {attr} XP: the {had} desperate {attr} roll(s) already marked their XP "
                           "when rolled; this would count them twice")
            elif n > had:
                out.append(f"{ch['name']} +{n} {attr} XP but only {had} desperate {attr} roll(s) this session")
        return out

    def _pb_evidence(self, ch: dict, sess: dict) -> tuple[int, int]:
        """(trigger-action rolls, struggle evidence) for a PC in a session."""
        book = self.playbooks["playbooks"].get(ch["playbook"], {})
        acts = (sess.get("actions") or {}).get(ch["id"], {})
        rolls = sum(acts.get(a, 0) for a in book.get("xp_trigger_actions", []))
        struggle = 1 if ch["id"] in (sess.get("overindulged") or []) else 0
        return rolls, struggle

    def _check_plain_playbook_xp(self, ch: dict, n: int, why: str, sess: dict | None = None) -> list[str]:
        """A bare playbook amount: allowed up to what the log shows (trigger rolls: 1, or 2 if 2+; overindulge: 1);
        more needs why= naming the trigger (beliefs/heritage, a struggle...)."""
        sess = sess if sess is not None else self._xp_session()
        rolls, struggle = self._pb_evidence(ch, sess)
        allowed = min(2, rolls) + struggle
        if n <= allowed:
            return []
        if self._why_evidence(ch, why, sess):
            return self._why_problems(ch, why, sess)
        book = self.playbooks["playbooks"].get(ch["playbook"], {})
        return [f"{ch['name']} +{n} playbook XP but the log shows {allowed}: {rolls} "
                f"{'/'.join(book.get('xp_trigger_actions', []))} roll(s), {'an' if struggle else 'no'} overindulge. "
                "Name the triggers ({'playbook': 1, 'beliefs': 1}); a why must point at this session's log "
                "(e.g. why='log #12: ...') or a scene in its journal"]

    WHY_STOP = set("""about after again against along also because been before being belief beliefs both could did does
        doing drive during each even every from going have having heritage background into just more most much once only
        other over really same session shown since some still such than that their them then there these they this those
        through twice under until very were what when where which while will with would your playbook trigger triggers
        scene scenes earned point points stress""".split())

    def _cited_logs(self, why: str, sess: dict) -> list[str]:
        """Log ids / consequence ids named in why that belong to this session."""
        out = []
        lo = sess.get("from_seq") or 0
        hi = (self.state.get("meta") or {}).get("seq", 0)
        for m in re.finditer(r"(?:\blog\s*#?|#)\s*(\d+)(?:\.\d+)?", why or "", re.I):
            if lo <= int(m.group(1)) <= hi:
                out.append(m.group(0))
        for m in re.finditer(r"\b(c\d+)\b", why or ""):
            if m.group(1) in (sess.get("consequences") or []):
                out.append(m.group(1))
        return out

    def _journal_overlap(self, ch: dict, why: str) -> list[str]:
        """Content words of why (5+ letters, not stop words or PC names) found in this session's journal."""
        text = (getattr(self, "_sess_text", "") or "").lower()
        if not text:
            return []
        pcs = {w.lower() for c in self.state["characters"].values() for w in (c.get("name") or "").split()}
        words = {w.lower() for w in re.findall(r"[A-Za-z]{5,}", why or "")} - self.WHY_STOP - pcs
        return sorted(w for w in words if re.search(rf"\b{re.escape(w[:max(5, len(w) - 3)])}", text))

    def _claims_ok(self, ch: dict, why: str, sess: dict) -> bool:
        """why claims an event the session log records for this PC (protect, harm, overindulge, desperate)."""
        return any((re.search(pat, why or "", re.I) and ch["id"] in got) for pat, got in (
            (r"\bprotect|took the (?:hit|consequence)|stepp?ed in", sess.get("protected") or []),
            (r"\bharm|wound|injur|hurt|bleed", sess.get("harmed") or []),
            (r"overindulg", sess.get("overindulged") or []),
            (r"\bdesperate\b", list((sess.get("desperate") or {}).keys()))))

    def _why_evidence(self, ch: dict, why: str, sess: dict, journal: bool = False) -> bool:
        """round 12: a why counts only when it points at the session's record: a logged event id, a logged
        protect/harm/overindulge/desperate roll of this PC, or (journal=True) 2+ content words of its journal."""
        if not why or len(why.strip()) < 12:
            return False
        if self._cited_logs(why, sess) or self._claims_ok(ch, why, sess):
            return True
        return journal and len(self._journal_overlap(ch, why)) >= 2

    def _why_problems(self, ch: dict, why: str, sess: dict) -> list[str]:
        out = []
        if re.search(r"\bprotect|took the (?:hit|consequence) for", why, re.I) and \
                ch["id"] not in (sess.get("protected") or []):
            out.append(f"{ch['name']} XP for protecting someone, but no protect was logged for them this session "
                       "(consequence op=protect)")
        if re.search(r"overindulg", why, re.I) and ch["id"] not in (sess.get("overindulged") or []):
            out.append(f"{ch['name']} XP for an overindulge, but none was logged for them this session")
        if re.search(r"\bharm|wound|injur|hurt|bleed", why, re.I) and ch["id"] not in (sess.get("harmed") or []):
            out.append(f"{ch['name']} XP for harm, but no harm was logged for them this session")
        if re.search(r"\bdesperate\b", why, re.I) and not (sess.get("desperate") or {}).get(ch["id"]):
            out.append(f"{ch['name']} XP for desperate rolls, but none were logged this session")
        return out

    def _check_xp_trigger(self, ch: dict, trigger: str, why: str = "", v: int = 1, sess: dict | None = None) -> list[str]:
        """XP-trigger evidence: playbook trigger = rolls of its actions (2 XP = 2+ rolls), vice_trauma = an
        overindulge or a stated struggle, beliefs = a stated why. Returns gate items (never waivable)."""
        sess = sess if sess is not None else self._xp_session()
        issues: list[str] = []
        has_why = bool(why and len(why.strip()) >= 12)
        if trigger == "playbook":
            book = self.playbooks["playbooks"].get(ch["playbook"], {})
            want = book.get("xp_trigger_actions", [])
            rolls, _ = self._pb_evidence(ch, sess)
            if want and rolls < min(v, 2) and not self._why_evidence(ch, why, sess):
                issues.append(f"{ch['name']} playbook XP {v}: '{book.get('xp_trigger')}' - {rolls} {'/'.join(want)} "
                              f"roll(s) this session. If the fiction showed it without a roll, give why naming the "
                              f"logged event: why='log #N: <the scene>'")
        elif trigger == "vice_trauma":
            struggled = ch["id"] in (sess.get("overindulged") or []) or \
                re.search(r"struggl|overindulg|craving|relapse|withdraw|trauma (?:flare|took|made)|lost control", why, re.I)
            if not struggled:
                extra = " (indulging is not struggling)" if ch["id"] in (sess.get("indulged") or []) else ""
                issues.append(f"{ch['name']} vice_trauma XP needs a struggle{extra}: an overindulge this session, or "
                              "why='<how the vice/trauma caused trouble>'")
        elif trigger == "beliefs" and not has_why:
            issues.append(f"{ch['name']} beliefs XP: why='<the belief, drive, heritage or background shown>' is required")
        elif trigger == "beliefs" and self._sess_check_journal() and not self._why_evidence(ch, why, sess, journal=True):
            issues.append(f"{ch['name']} beliefs XP: the why doesn't match anything in this session's journal or log. "
                          "Point at the scene: why='log #N: <what they did>' or words from that scene")
        issues += self._why_problems(ch, f"{trigger} {why}" if trigger != "playbook" else why, sess)
        return issues

    def _sess_check_journal(self) -> bool:
        return bool(getattr(self, "_sess_text", ""))

    def _missed_xp(self, awarded: dict[str, dict[str, int]], given: dict | None = None) -> list[str]:
        """Earned triggers nobody claimed or under-awarded (waivable as missed_xp)."""
        sess = self._xp_session()
        given = given or {}
        out = []
        for ch in self.state["characters"].values():
            got = awarded.get(ch["id"], {})
            g = given.get(ch["id"], {"playbook": 0, "vice_trauma": 0, "plain": got.get("playbook", 0)})
            book = self.playbooks["playbooks"].get(ch["playbook"], {})
            rolls, struggle = self._pb_evidence(ch, sess)
            want = min(2, rolls)
            pb = g.get("playbook", 0) + g.get("plain", 0)
            if rolls and not got.get("playbook"):
                out.append(f"{ch['name']} rolled {'/'.join(book.get('xp_trigger_actions', []))} {rolls}x "
                           f"('{book.get('xp_trigger')}') but gets no playbook XP: add playbook 1 (2 if a lot)")
            elif rolls and pb < want:
                out.append(f"{ch['name']} rolled {'/'.join(book.get('xp_trigger_actions', []))} {rolls}x "
                           f"('{book.get('xp_trigger')}') but gets {pb} for that trigger: the log supports playbook {want}")
            if struggle and not g.get("vice_trauma") and g.get("plain", 0) <= want:
                out.append(f"{ch['name']} overindulged this session: vice_trauma 1 is likely earned")
            if not self.auto_on("auto_desperate_xp"):
                for attr, n in ((sess.get("desperate_attr") or {}).get(ch["id"], {})).items():
                    if n and not got.get(attr):
                        out.append(f"{ch['name']} made {n} desperate {attr} roll(s): +{n} {attr} XP")
        return out

    def award_xp(self, character: str, track: str, n: int, reason: str = "", why: str = "",
                 trigger: str | None = None) -> dict:
        """advance op=xp. After session_end (nothing played since) the same evidence checks as the gate apply.
        round 15: trigger='beliefs'|'vice_trauma'|'playbook' (aliases heritage, background, vice...) marks a
        session-end trigger onto any track, attributes included (by the book: "in your playbook or an attribute")."""
        ch = self.char(character)
        if trigger:
            trigger = self.TRIGGER_ALIASES.get(trigger.strip().lower(), trigger.strip().lower())
            if trigger not in self.cfg["session_xp_triggers"]:
                raise RuleError(f"trigger is one of {list(self.cfg['session_xp_triggers'])} (aliases: heritage, "
                                "background, vice, trauma).", rule="input")
        if self.session_closed_already() and self.feat.get("session_end_gate", True) and n > 0:
            sess = self._xp_session(closed=True)
            if trigger:
                issues = self._check_xp_trigger(ch, trigger, why, n, sess)
            elif track == "playbook":
                issues = self._check_plain_playbook_xp(ch, n + (sess.get("xp_given", {}).get(ch["id"], {})
                                                                .get("playbook", 0)), why, sess)
            else:
                had = (sess.get("desperate_attr") or {}).get(ch["id"], {}).get(track, 0)
                given = (sess.get("xp_given", {}).get(ch["id"], {})).get(track, 0)
                issues = [] if had and not self.auto_on("auto_desperate_xp") and n + given <= had else \
                    self._check_attribute_xp(ch, {track: n}, sess) or \
                    [f"{ch['name']} +{n} {track}: more than the {had} desperate roll(s) of the closed session"]
            if issues:
                raise RuleError("XP after session_end is checked like the session_end gate: " + "; ".join(issues),
                                rule="xp")
        return self.mark_xp(ch, track, n, reason or "xp")

    def mark_crew_xp(self, n: int, reason: str) -> dict:
        crew = self.crew
        crew["xp"] += _int(n, "crew xp")
        adv = 0
        while crew["xp"] >= self.cfg["crew_xp_track"]:
            crew["xp"] -= self.cfg["crew_xp_track"]
            crew["advances"] = crew.get("advances", 0) + 1
            crew.setdefault("pending", []).append({"type": "crew_advance"})
            adv += 1
        if adv:
            self.announce(f"Crew advance! Choose +{self.cfg['crew_advance_upgrade_boxes']} upgrade boxes or a crew ability (advance op=crew_advance).")
        self.event("crew_xp", reason, delta=n, now=crew["xp"], advances=adv)
        return {"delta": n, "now": crew["xp"], "size": self.cfg["crew_xp_track"], "advances": adv}

    def crew_advance_choice(self, choice: str, reason: str = "") -> dict:
        crew = self.crew
        if not choice:
            raise RuleError("crew_advance needs choice='upgrades' or a crew ability.", rule="input")
        pend = [p for p in crew.get("pending", []) if p["type"] == "crew_advance"]
        self.check(bool(pend), "No crew advance pending (crew XP must fill first); applied anyway.", "crew_advance")
        if choice == "upgrades":
            crew["upgrade_boxes"] = crew.get("upgrade_boxes", 0) + self.cfg["crew_advance_upgrade_boxes"]
            out = {"upgrade_boxes": crew["upgrade_boxes"]}
        else:
            names = [a["name"] for a in self.crews["crews"].get(crew["type"], {}).get("abilities", [])]
            self.check(choice in names, f"'{choice}' is not a {crew['type']} ability ({names}); added anyway.", "crew_advance")
            if self.check(choice not in crew["abilities"], f"The crew already has {choice}.", "crew_advance"):
                crew["abilities"].append(choice)
            out = {"ability": choice}
        if pend:
            crew["pending"].remove(pend[0])
        self.event("crew_advance", reason, choice=choice)
        return out

    def buy_upgrade(self, name: str, cohort_type: str | None = None, reason: str = "") -> dict:
        if not name:
            raise RuleError("upgrade needs a name.", rule="input")
        crew = self.crew
        costs = self.cfg["upgrade_costs"]
        is_cohort = cohort_type is not None
        cost = costs["cohort"] if is_cohort else costs.get(name, costs["default"])
        if name.startswith("Elite"):
            cost = costs.get("Elite", cost)
        have = crew.get("upgrade_boxes", 0)
        self.check(have >= cost, f"'{name}' costs {cost} upgrade box(es) (cohort {costs['cohort']}); crew has {have}. Bought anyway.", "upgrade")
        crew["upgrade_boxes"] = max(0, have - cost)
        if is_cohort:
            crew.setdefault("cohorts", []).append({"name": name, "type": cohort_type, "quality": crew["tier"], "harm": None,
                                                   "edges": [], "flaws": []})
        elif self.check(name not in crew["upgrades"], f"The crew already has '{name}'.", "upgrade"):
            crew["upgrades"].append(name)
        self.touched.add(name)
        self.event("upgrade", reason, name=name, cost=cost, cohort=is_cohort)
        return {"bought": name, "cost": cost, "boxes_left": crew["upgrade_boxes"]}

    def buy_tier(self, reason: str = "") -> dict:
        crew = self.crew
        cap = self.cfg["rep_track"] - crew.get("turf", 0)
        self.check(crew["rep"] >= cap, f"Tier advancement needs a full rep track ({crew['rep']}/{cap}).", "tier")
        self.check(crew["hold"] == "strong", "Hold is weak: RAW strengthens hold first, then buys tier.", "tier")
        if not self.check(crew["tier"] < self.cfg["tier_max"], f"Tier {crew['tier']} is the maximum; nothing changed.", "tier"):
            return {"tier": crew["tier"]}
        new = crew["tier"] + 1
        cost = new * self.cfg["tier_up_cost_per_new_tier"]
        paid = self.spend_coin(cost, f"Tier {new}")
        crew.update(tier=new, hold="weak", rep=0)
        self.announce(f"Tier {new}: paid {paid} coin, hold now weak, rep reset to 0.")
        self.event("tier_up", reason, tier=new, cost=cost, paid=paid)
        return {"tier": new, "cost": cost, "paid": paid, "hold": "weak", "rep": 0}

    def strengthen_hold(self, reason: str = "") -> dict:
        crew = self.crew
        cap = self.cfg["rep_track"] - crew.get("turf", 0)
        if not self.check(crew["hold"] != "strong", "Hold is already strong; nothing changed.", "hold"):
            return {"hold": "strong"}
        self.check(crew["rep"] >= cap, f"Strengthening hold needs a full rep track ({crew['rep']}/{cap}).", "hold")
        cost = max(1, crew["tier"]) * self.cfg["hold_strengthen_cost_per_tier"]
        paid = self.spend_coin(cost, "strengthen hold")
        crew.update(hold="strong", rep=0)
        self.announce(f"Hold strong (paid {paid} coin); rep reset to 0.")
        self.event("hold", reason, hold="strong", cost=cost)
        return {"hold": "strong", "cost": cost, "rep": 0}

    # =============================================================== FACTIONS
    def find_faction(self, name: str) -> str | None:
        facs = self.state["factions"]
        if name in facs:
            return name
        if slug(name) in facs:
            return slug(name)
        low = name.lower()
        for k, v in facs.items():
            if v["name"].lower() == low:
                return k
        for k, v in facs.items():  # "Pell" matches "Pell + Sister Ines"
            if re.search(rf"\b{re.escape(low)}\b", v["name"].lower()):
                return k
        hit = self.resolve_entity(name, kinds=("faction",))  # aliases: 'Old Marr' -> rival_smugglers
        return hit[1] if hit else None

    def faction(self, name: str, status: int | None = None, delta: int | None = None, label: str | None = None,
                note: str | None = None, fact: str | None = None, reason: str = "", pronouns: str | None = None,
                create: bool = False) -> dict:
        if not name:
            raise RuleError("faction needs a name.", rule="input")
        facs = self.state["factions"]
        fid = self.find_faction(name)
        created = fid is None
        if created and not create:
            other = self.resolve_entity(name, kinds=("npc", "place", "asset"))
            near = self.near_entities(name)
            hint = (f"'{name}' is a known {other[0]}: note fact \"{name}\" \"...\"" if other else
                    f"for a person use note npc \"{name}\" \"<who>\"")
            raise RuleError(f"No faction '{name}'" + (f" (close: {', '.join(near)})" if near else "") + f". {hint}; "
                            "for a genuinely new faction pass create=true (CLI --create).", rule="input")
        if created:
            fid = slug(name)
            facs[fid] = {"id": fid, "name": name, "status": None, "label": None, "notes": "", "facts": []}
        f = facs[fid]
        self.touched.add(f["name"])
        lo, hi = self.cfg["faction_status_min"], self.cfg["faction_status_max"]
        old = f["status"]
        if status is not None and delta is not None:
            raise RuleError("Give status (absolute) or delta, not both.", rule="input")
        if delta is not None:
            status = (old or 0) + _int(delta, "delta")
        if status is not None:
            status = _int(status, "status")
            if not self.check(lo <= status <= hi, f"Faction status runs {lo} (war) .. +{hi} (allies); {status} clamped.", "faction"):
                status = max(lo, min(hi, status))
            f["status"] = status
            if status == lo:
                self.announce(f"{f['name']} at {lo}: WAR with the crew.")
            elif status == hi and old != hi:
                self.announce(f"{f['name']} at +{hi}: allies (may ask favors: Cooperation).")
        if label is not None:
            f["label"] = label
        if note is not None:
            f["notes"] = note
        if pronouns is not None:
            f["pronouns"] = pronouns
        if fact:
            f.setdefault("facts", []).append(fact)
        if pronouns is not None or created:
            for a, ref in build_aliases(self.state).items():
                self.state.setdefault("aliases", {}).setdefault(a, ref)
        self.event("faction", reason, faction=fid, name=f["name"], old=old, new=f["status"], label=f["label"], fact=fact)
        return {"faction": f, "created": created, "old_status": old}

    # ============================================================= CHARACTERS
    def create_character(self, name: str, playbook: str, extra_dots: dict, ability: str, heritage: str = "",
                         background: str = "", vice: str = "", vice_purveyor: str = "", friend: str = "",
                         rival: str = "", alias: str | None = None, player: str | None = None, reason: str = "") -> dict:
        pb = self.playbooks["playbooks"]
        if playbook not in pb:
            raise RuleError(f"Unknown playbook '{playbook}'. Available: {list(pb)}.", rule="input")
        book = pb[playbook]
        cid = slug(name)
        if cid in self.state["characters"]:
            raise RuleError(f"A character '{cid}' already exists.", rule="input")
        ch = blank_character(cid, name, playbook)
        for a, n in book["starting_actions"].items():
            ch["actions"][a] = n
        total = 0
        for a, n in extra_dots.items():
            a = a.lower()
            self.attr_of(a)
            ch["actions"][a] += _int(n, f"dots for {a}")
            total += _int(n, f"dots for {a}")
        self.check(total == self.cfg["creation_extra_dots"],
                   f"Creation adds exactly {self.cfg['creation_extra_dots']} dots to the playbook's starting dots (got {total}).", "creation")
        over = [a for a, v in ch["actions"].items() if v > self.cfg["action_max_at_creation"]]
        self.check(not over, f"No action starts above {self.cfg['action_max_at_creation']}: {over}.", "creation")
        names = [a["name"] for a in book["abilities"]]
        self.check(ability in names, f"Starting ability normally comes from the {playbook} list {names}.", "creation")
        ch["abilities"] = [{"name": ability}]
        ch.update(heritage=heritage or None, background=background or None, friend=friend or None,
                  rival=rival or None, alias=alias, player=player)
        ch["vice"] = {"type": vice or None, "purveyor": vice_purveyor or None}
        self.state["characters"][cid] = ch
        if self.state.get("downtime"):
            self.state["downtime"]["actions"][cid] = {"used": 0, "paid": 0, "log": [], "trained": []}
        self.touched.add(name)
        self.event("character_created", reason, character=cid, playbook=playbook)
        return {"character": ch, "attributes": self.attributes(ch)}

    def create_crew(self, name: str, crew_type: str, ability: str, lair: str = "", reputation: str = "", reason: str = "") -> dict:
        if self.state.get("crew"):
            raise RuleError("This campaign already has a crew.", rule="input")
        ct = self.crews["crews"].get(crew_type)
        if not ct:
            raise RuleError(f"Unknown crew type '{crew_type}'. Available: {list(self.crews['crews'])}.", rule="input")
        names = [a["name"] for a in ct["abilities"]]
        self.check(ability in names, f"Starting crew ability normally one of {names}.", "crew")
        self.state["crew"] = {
            "name": name, "type": crew_type, "tier": 0, "hold": "strong", "rep": 0, "turf": 0, "heat": 0, "wanted": 0,
            "coin": 2, "xp": 0, "advances": 0, "upgrade_boxes": 0, "abilities": [ability], "reputation": reputation,
            "lair": {"description": lair, "status": None}, "upgrades": [], "vehicle": None, "cohorts": [], "claims": [],
            "upkeep": [], "notes": [], "pending": [],
        }
        self.event("crew_created", reason, name=name, type=crew_type)
        return {"crew": self.state["crew"]}

    # ================================================================= ADJUST
    CHAR_INT = ("stress", "trauma", "healing", "stash") + tuple(f"xp.{t}" for t in ("insight", "prowess", "resolve", "playbook")) \
        + tuple(f"actions.{a}" for a in ALL_ACTIONS)
    CHAR_TEXT = ("status", "owes", "alias", "friend", "rival", "pronouns")
    CREW_INT = ("coin", "rep", "heat", "wanted", "xp", "tier", "turf", "upgrade_boxes")
    CREW_TEXT = ("hold", "reputation", "vehicle")

    def adjust(self, target: str, field: str, delta: int | None = None, value: Any = None, reason: str = "") -> dict:
        if (delta is None) == (value is None):
            raise RuleError("Give exactly one of delta or value.", rule="input")
        self.check(bool(reason), "adjust should carry a reason (it is logged).", "adjust")
        if target == "crew":
            crew = self.crew
            if field not in self.CREW_INT + self.CREW_TEXT:
                return self._adjust_generic(crew, "crew", field, delta, value, reason)
            old = crew.get(field)
            if field in self.CREW_TEXT:
                if delta is not None:
                    raise RuleError(f"{field} is text; use value.", rule="input")
                if field == "hold" and value not in ("weak", "strong"):
                    raise RuleError("Hold is 'weak' or 'strong'.", rule="input")
                crew[field] = value
                self.event("adjust", reason, target="crew", field=field, old=old, new=value)
                return {"target": "crew", "field": field, "old": old, "new": value}
            d = _int(delta, "delta") if delta is not None else _int(value, field) - old
            if field == "heat":
                info = self.add_heat(d)
                self.event("adjust", reason, target="crew", field=field, old=old, new=crew["heat"])
                return {"target": "crew", "field": field, "old": old, "new": crew["heat"], "wanted": info["wanted"]}
            if field == "xp" and d > 0 and self.session_closed_already() and self.feat.get("session_end_gate", True) \
                    and not self.override:
                raise RuleError("Crew XP after session_end skips its checks: crew XP is given in session_end (crew_xp=...). "
                                "override=true only for a ruling you will explain.", rule="xp")
            if field == "xp" and d > 0:
                return {"target": "crew", "field": field, **self.mark_crew_xp(d, reason)}
            if field == "coin" and d < 0:
                self._note_manual_upkeep(-d, reason)
            new = old + d
            limits = {"wanted": self.cfg["wanted_max"], "tier": self.cfg["tier_max"],
                      "rep": self.cfg["rep_track"] - crew.get("turf", 0)}
            if not self.check(new >= 0, f"Crew {field} can't go below 0 ({old} {d:+d}); clamped to 0.", "adjust"):
                new = 0
            if field in limits and not self.check(new <= limits[field], f"Crew {field} max is {limits[field]}; clamped.", "adjust"):
                new = limits[field]
            crew[field] = new
            self.event("adjust", reason, target="crew", field=field, old=old, new=new)
            return {"target": "crew", "field": field, "old": old, "new": new}

        ch = self.char(target)
        if field == "special_armor_used":
            if isinstance(value, str):
                value = value.strip().lower() in ("true", "1", "yes", "on", "used")
            ch["armor"]["special_used"] = bool(value)
            self.event("adjust", reason, target=ch["id"], field=field, new=bool(value))
            return {"target": ch["id"], "field": field, "new": bool(value)}
        if field not in self.CHAR_INT + self.CHAR_TEXT:
            return self._adjust_generic(ch, ch["id"], field, delta, value, reason)
        if field in self.CHAR_TEXT:
            if delta is not None:
                raise RuleError(f"{field} is text; use value.", rule="input")
            old = ch.get(field)
            ch[field] = value
            self.event("adjust", reason, target=ch["id"], field=field, old=old, new=value)
            return {"target": ch["id"], "field": field, "old": old, "new": value}
        container, key = (ch, field)
        if "." in field:
            a, key = field.split(".")
            container = ch[a]
        old = container[key]
        d = _int(delta, "delta") if delta is not None else _int(value, field) - old
        if field == "stress":
            if d > 0:
                self.notes_for_gm.append("RAW: stress comes from push, assist, resist and flashbacks; as a consequence use harm, "
                                         "a complication, worse position or a clock tick instead.")
            return {"target": ch["id"], "field": "stress", **self.add_stress(ch, d, reason)}
        if field.startswith("xp.") and d > 0:
            return {"target": ch["id"], **self.mark_xp(ch, key, d, reason)}
        new = old + d
        if not self.check(new >= 0, f"{field} can't go below 0; clamped.", "adjust"):
            new = 0
        maxes = {"trauma": self.cfg["trauma_max"], "healing": self.cfg.get("healing_clock_size", 4)}
        if field.startswith("actions."):
            maxes[field] = self.cfg["action_max_with_mastery"]
        if field.startswith("xp."):
            maxes[field] = self.cfg["xp_track"][key] - 1
        if field in maxes and not self.check(new <= maxes[field], f"{field} max is {maxes[field]}; clamped.", "adjust"):
            new = maxes[field]
        container[key] = new
        self.event("adjust", reason, target=ch["id"], field=field, old=old, new=new)
        return {"target": ch["id"], "field": field, "old": old, "new": new}

    RANGES = {"stress": "stress_max", "trauma": "trauma_max", "heat": "heat_max", "wanted": "wanted_max",
              "tier": "tier_max", "healing": 4}

    def _adjust_generic(self, obj: dict, tname: str, field: str, delta: Any, value: Any, reason: str) -> dict:
        """Any existing field by dotted path: numbers (range-checked), true/false, or 'pending' cleared.
        e.g. armor.special_used =false, armor.heavy_used =true, pending =clear, healing +1, cohorts.0.quality +1."""
        if field in ("pending", "pending.clear"):
            old = list(obj.get("pending", []))
            if delta is not None or str(value).strip().lower() not in ("[]", "clear", "none", "", "0", "false"):
                raise RuleError("pending can only be cleared: value '[]' (or 'clear'). To drop just the first one: "
                                "advance op=choose ... cancel=true.", rule="input")
            obj["pending"] = []
            self.check(False, f"{tname}: cleared pending {[p.get('type') for p in old]} by GM adjust.", "adjust")
            self.event("adjust", reason, target=tname, field="pending", old=old, new=[])
            return {"target": tname, "field": "pending", "old": old, "new": []}
        cont: Any = obj
        parts = field.split(".")
        for part in parts[:-1]:
            cont = cont[int(part)] if isinstance(cont, list) and part.isdigit() else (cont or {}).get(part)
            if cont is None:
                break
        key = parts[-1]
        if not isinstance(cont, dict) or key not in cont:
            raise RuleError(f"{tname} has no field '{field}'. Use a dotted path to an existing number or true/false "
                            "field (e.g. armor.special_used, healing, xp.prowess), or pending =clear.", rule="input")
        old = cont[key]
        if isinstance(old, bool):
            if delta is not None:
                raise RuleError(f"{field} is true/false; use =true or =false.", rule="input")
            new = value if isinstance(value, bool) else str(value).strip().lower() in ("true", "1", "yes", "on")
        elif isinstance(old, int):
            new = old + _int(delta, "delta") if delta is not None else _int(value, field)
            if not self.check(new >= 0, f"{field} can't go below 0; clamped.", "adjust"):
                new = 0
            lim = self.RANGES.get(key)
            mx = self.cfg.get(lim) if isinstance(lim, str) else lim
            if key == "heat" and mx:
                mx = mx - 1
            if mx is not None and not self.check(new <= mx, f"{field} max is {mx}; clamped.", "adjust"):
                new = mx
        else:
            raise RuleError(f"{field} is {type(old).__name__}; adjust handles numbers and true/false (text: note/faction).",
                            rule="input")
        cont[key] = new
        self.event("adjust", reason, target=tname, field=field, old=old, new=new)
        return {"target": tname, "field": field, "old": old, "new": new}

    def cancel_pending(self, character: str, kind: str | None = None, reason: str = "") -> dict:
        """Drop the first pending choice (of `kind` if given) without applying it - e.g. a trauma left behind by an
        undo or a GM ruling. The trauma count itself is not changed (adjust trauma for that)."""
        if kind == "consequence" and character != "crew":
            p = self._pop_consequence(self.char(character)["id"])
            if p is None:
                raise RuleError(f"{character} has no pending consequence.", rule="input")
            self.event("pending_cancelled", reason, target=character, pending=p)
            return {"cancelled": p, "pending": self.state["pending_consequences"]}
        if character == "crew":
            obj, name = self.crew, "crew"
        else:
            obj = self.char(character)
            name = obj["name"]
        pend = obj.get("pending", [])
        idx = next((i for i, p in enumerate(pend) if kind is None or p.get("type") == kind), None)
        if idx is None:
            raise RuleError(f"{name} has no pending {kind or 'choice'}.", rule="input")
        dropped = pend.pop(idx)
        self.check(False, f"{name}: pending {dropped.get('type')} cancelled without applying it.", "advance")
        self.event("pending_cancelled", reason, target=character, pending=dropped)
        return {"cancelled": dropped, "pending": pend}

    # ================================================================== ALIASES
    def set_alias(self, op: str, alias: str, kind: str | None = None, target: str | None = None,
                  reason: str = "") -> dict:
        """The state alias map {alias: {kind, id}} ('Old Marr' -> faction rival_smugglers). set: map an alias to an
        existing faction / npc / place; drop: remove it and keep it out of the automatic alias builder."""
        st = self.state
        alias = (alias or "").strip()
        if not alias:
            raise RuleError("alias needs the alias text", rule="input")
        aliases = st.setdefault("aliases", {})
        key = next((a for a in aliases if a.lower() == alias.lower()), None)
        blocked = st.setdefault("alias_blocked", [])
        if op == "drop":
            if key is None and alias.lower() in {b.lower() for b in blocked}:
                raise RuleError(f"'{alias}' is not an alias (already dropped)", rule="input")
            old = aliases.pop(key, None) if key is not None else None
            if alias.lower() not in {b.lower() for b in blocked}:
                blocked.append(key or alias)
            self.event("alias", reason, op="drop", alias=key or alias, old=old)
            self.announce(f"alias '{key or alias}' dropped" + (f" (was {old['kind']} {old['id']})" if old else ""))
            return {"dropped": key or alias, "old": old}
        if op != "set":
            raise RuleError("alias op is set or drop", rule="input")
        tables = {"faction": "factions", "npc": "npcs", "place": "places"}
        if kind not in tables:
            raise RuleError("alias set \"<alias>\" <faction|npc|place> <id or name>", rule="input")
        tbl = st.get(tables[kind]) or {}
        tid = target if target in tbl else None
        if tid is None and target:
            hit = self.resolve_entity(target, kinds=(kind,))
            tid = hit[1] if hit else None
        if tid is None:
            raise RuleError(f"no {kind} '{target}' (have: {', '.join(sorted(tbl))})", rule="input")
        old = aliases.pop(key, None) if key is not None else None
        aliases[alias] = {"kind": kind, "id": tid}
        st["alias_blocked"] = [b for b in blocked if b.lower() != alias.lower()]
        if not st["alias_blocked"]:
            st.pop("alias_blocked")
        self.event("alias", reason, op="set", alias=alias, old=old, new=aliases[alias])
        self.announce(f"alias '{alias}' -> {kind} {tid}" + (f" (was {old['kind']} {old['id']})" if old else ""))
        return {"alias": alias, "kind": kind, "id": tid, "old": old}

    # ================================================================== NOTES
    def note(self, kind: str, text: str = "", subject: str | None = None, op: str = "add", ref: str | None = None,
             title: str | None = None, tags: Sequence[str] = (), reason: str = "", pronouns: str | None = None,
             source: str | None = None) -> dict:
        kinds = ("note", "fact", "thread", "log", "asset", "section", "npc", "place")
        if kind not in kinds:
            raise RuleError(f"Note kind must be one of {kinds} (prose goes to the journal tool).", rule="input")
        st = self.state
        tags = list(tags or [])
        if subject:
            self.touched.add(subject)
        if kind in ("npc", "place"):
            name = (subject or "").strip()
            if not name:
                raise RuleError(f"note {kind} needs subject = the {kind}'s name (text = who/what it is).", rule="input")
            table = st.setdefault("npcs" if kind == "npc" else "places", {})
            hit = self.resolve_entity(name, kinds=(kind,))
            if kind == "npc" and not hit:
                exact = next((fid for k, fid, n in self._entity_index() if k == "faction" and n.lower() == name.lower()), None)
                if exact:  # 'Old Marr' is the face of Rival smugglers: no duplicate NPC
                    f = st["factions"][exact]
                    if text:
                        f.setdefault("facts", []).append(text)
                    self.event("fact", reason, subject=name, text=text, tags=tags)
                    self.announce(f"{name} is recorded under {f['name']}; the note was added there.")
                    return {"added": text, "to": f"factions.{exact}"}
            if hit:
                e = table[hit[1]]
                if text:
                    e.setdefault("facts", []).append(text)
                created = False
            else:
                eid = slug(name)
                while eid in table:
                    eid += "_"
                e = table[eid] = {"id": eid, "name": name, "desc": text, "facts": [], "tags": tags}
                created = True
            if pronouns:
                e["pronouns"] = pronouns
            if tags and not created:
                e["tags"] = sorted(set(e.get("tags", [])) | set(tags))
            self.event(kind, reason, subject=e["name"], text=text, created=created)
            return {kind: e, "created": created}
        if kind == "fact":
            if not subject:
                raise RuleError("A fact needs subject = a character, NPC, faction, place or asset name.", rule="input")
            if self.is_char(subject):
                tgt = self.char(subject)
                tgt.setdefault("facts", []).append(text)
                where = f"characters.{tgt['id']}"
            else:
                hit = self.resolve_entity(subject)
                if not hit:
                    near = self.near_entities(subject)
                    raise RuleError(f"No NPC, faction, place or asset called '{subject}'"
                                    + (f" (close: {', '.join(near)})" if near else "")
                                    + f". Create it first: note npc \"{subject}\" \"<who>\" (or note place / note asset, "
                                    "or faction for a real faction).", rule="input")
                k, eid = hit
                if k == "faction":
                    self.faction(st["factions"][eid]["name"], fact=text, reason=reason or "fact")
                    where = f"factions.{eid}"
                elif k == "asset":
                    a = st["assets"][int(eid)]
                    a["notes"] = (a.get("notes", "") + ("; " if a.get("notes") else "") + text)
                    where = f"assets.{a['name']}"
                else:
                    tbl = st["npcs" if k == "npc" else "places"]
                    tbl[eid].setdefault("facts", []).append(text)
                    where = f"{'npcs' if k == 'npc' else 'places'}.{eid}"
                subject = {"faction": lambda: st["factions"][eid]["name"], "asset": lambda: st["assets"][int(eid)]["name"],
                           "npc": lambda: st["npcs"][eid]["name"], "place": lambda: st["places"][eid]["name"]}[k]()
            ev = self.event("fact", reason, subject=subject, text=text, tags=tags)
            if source:  # where the fact comes from ('session 3 recap', 'player correction')
                ev["source"] = source
            return {"added": text, "to": where, **({"source": source} if source else {})}
        if kind == "thread":
            if op == "add":
                n = len(st["threads"]) + 1
                tid = f"t{n}"
                while any(t["id"] == tid for t in st["threads"]):
                    n += 1
                    tid = f"t{n}"
                st["threads"].append({"id": tid, "text": text, "status": "open", "tags": tags})
                self.event("thread", reason, op="add", id=tid, text=text)
                return {"thread": st["threads"][-1]}
            th = next((t for t in st["threads"] if t["id"] == ref), None)
            if not th:
                raise RuleError(f"No thread '{ref}'. Threads: {[t['id'] for t in st['threads']]}.", rule="input")
            self.touched.add(th["text"][:60])
            if op == "close":
                th["status"] = "closed"
                if text:
                    th["resolution"] = text
                self._thread_closed(th["id"])
            elif op == "update":
                th["text"] = text
            else:
                raise RuleError("Thread op: add, close or update.", rule="input")
            if tags:
                th["tags"] = tags
            self.event("thread", reason, op=op, id=ref, text=text)
            return {"thread": th}
        if kind == "log":
            n = len(st["session_log"]) + 1
            st["session_log"].append({"n": n, "text": text})
            self.event("session_log", reason, n=n, text=text)
            return {"log": st["session_log"][-1]}
        if kind == "asset":
            if op == "add":
                st["assets"].append({"name": subject or text, "notes": text if subject else "", "tags": tags})
                self.event("asset", reason, op="add", name=subject or text)
                return {"asset": st["assets"][-1]}
            idx = next((i for i, a in enumerate(st["assets"]) if a["name"].lower() == (subject or "").lower()), None)
            if idx is None:
                raise RuleError(f"No asset '{subject}'. Assets: {[a['name'] for a in st['assets']]}.", rule="input")
            if op == "remove":
                a = st["assets"].pop(idx)
            elif op == "update":
                st["assets"][idx]["notes"] = text
                a = st["assets"][idx]
            else:
                raise RuleError("Asset op: add, update or remove.", rule="input")
            self.event("asset", reason, op=op, name=subject)
            return {"asset": a, "op": op}
        if kind == "section":
            key = title or subject or "Notes"
            sec = next((s for s in st["sections"] if s["title"] == key), None)
            if sec is None:
                st["sections"].append({"title": key, "body": text})
                sec = st["sections"][-1]
            else:
                sec["body"] = text
            self.event("section", reason, title=sec["title"])
            return {"section": sec}
        st["notes"].append({"text": text, "subject": subject, "tags": tags})
        self.event("note", reason, subject=subject, text=text)
        return {"note": st["notes"][-1]}


def snapshot(state: dict) -> dict:
    return copy.deepcopy(state)
