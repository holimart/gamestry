"""The composer: a small LLM step that writes the music prompt for a cue from what is happening in the story.

    compose(store, campaign, which, mood="", title="", cast=None, llm=None) -> {caption, prompt, motifs, brief} | None

which: 'score' / 'downtime' (automatic cues), 'scene' (blades_scene music=), 'music' (blades_music). The GM's mood
(or the template mood of an automatic cue) is one input, not the whole prompt. The brief: the last ~6 narration
turns (trimmed), the scene title, the score / downtime state (target, plan, engagement, stress, heat), open threads,
the people and factions in the recent story, the last 5 music prompts (to avoid sameness) and the leitmotif registry.

Leitmotifs (music/leitmotifs.json in the campaign store): {entity id: {name, motif, uses, first, last}}. A recurring
person or faction keeps its sound (the Collector = ticking clock + glass harmonica), reused with variation. An
approved character leitmotif asset (characters.py) wins over the registry.

Config (env): BLADES_MUSIC_COMPOSER (unset/0 = off; the voice table sets 1), BLADES_MUSIC_COMPOSER_MODEL
(claude-haiku-5-5), BLADES_MUSIC_COMPOSER_TIMEOUT (seconds, 8). The Anthropic key: ANTHROPIC_API_KEY in the game
service's environment (the voice table passes it). No key, no SDK, an error or a timeout -> None: the caller uses
the template prompt (music never waits on the composer for long and never fails because of it).
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
from typing import Any, Callable

REGISTRY = "music/leitmotifs.json"
MODEL = "claude-haiku-5-5"
PROMPT_MAX = 400
CAPTION_MAX = 80
TURNS = 6
TURN_CHARS = 900

SYSTEM = """You are the composer for a Blades in the Dark table (Doskvol: industrial gothic, haunted, rain, canals,
lightning towers, ghosts, cults, gangs). A text-to-music model (instrumental loops, no vocals) plays your prompt as
background music while the story is read aloud. You get a brief of what is happening right now.

Write ONE music prompt for this moment, specific to THIS story, not generic:
- concrete instruments (2-4), a tempo in bpm, a mode or key, texture and dynamics, and one motif idea;
- draw on what the scene is about: the people present, what is at stake, the place, the score's plan, the stress;
- never repeat the recent prompts: change instrumentation, tempo or mode so this cue sounds new;
- leitmotifs: when a person or faction in the registry is central to this moment, weave their motif in with a
  variation that fits the mood (slower, darker, fragmented, in another instrument). A recurring, important person
  or faction without a motif may get a new one (at most 2 new per cue): a short, distinctive sound idea;
- the GM's mood is a hint about the feel, not the whole prompt;
- no lyrics, no vocals, no names of real artists or songs; the prompt is at most 350 characters.

Answer with JSON only: {"caption": "<short title for the track, 2-6 words>", "prompt": "<the music prompt>",
"motifs": [{"entity": "<entity id from the brief>", "motif": "<its sound, <= 80 chars>"}]}
motifs lists every leitmotif the prompt uses (registry ones with their registered sound, new ones with theirs)."""

SCHEMA = {
    "type": "object",
    "properties": {
        "caption": {"type": "string"},
        "prompt": {"type": "string"},
        "motifs": {"type": "array", "items": {
            "type": "object",
            "properties": {"entity": {"type": "string"}, "motif": {"type": "string"}},
            "required": ["entity", "motif"], "additionalProperties": False}},
    },
    "required": ["caption", "prompt", "motifs"],
    "additionalProperties": False,
}

MEDIA_RE = re.compile(r"!?\[[^\]\n]*\]\(media:[^)]*\)")


def composer_on() -> bool:
    return os.environ.get("BLADES_MUSIC_COMPOSER", "").strip().lower() in ("1", "true", "yes", "on")


def _timeout() -> float:
    try:
        return max(1.0, float(os.environ.get("BLADES_MUSIC_COMPOSER_TIMEOUT", "8") or 8))
    except ValueError:
        return 8.0


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------------------------------ registry
def load_registry(store, campaign: str) -> dict[str, dict]:
    v = store.space(campaign).load_json(REGISTRY, {})
    return v if isinstance(v, dict) else {}


def save_registry(store, campaign: str, reg: dict[str, dict]) -> None:
    store.space(campaign).save_json(REGISTRY, reg)


def set_motif(store, campaign: str, entity: str, motif: str, name: str = "") -> dict:
    """Register (or replace) an entity's leitmotif by hand."""
    reg = load_registry(store, campaign)
    old = reg.get(entity) or {}
    reg[entity] = {"name": name or old.get("name") or entity, "motif": motif.strip()[:120],
                   "uses": old.get("uses", 0), "first": old.get("first") or _now(), "last": old.get("last")}
    save_registry(store, campaign, reg)
    return reg[entity]


def record_motifs(store, campaign: str, motifs: list[dict], entities: dict[str, str]) -> list[str]:
    """Count the motifs a cue used; register new ones (known entities only). -> the entity ids used."""
    reg = load_registry(store, campaign)
    used, new = [], 0
    for m in motifs or []:
        eid = str((m or {}).get("entity") or "").strip()
        sound = str((m or {}).get("motif") or "").strip()
        if not eid or eid in used:
            continue
        if eid in reg:
            reg[eid]["uses"] = int(reg[eid].get("uses") or 0) + 1
            reg[eid]["last"] = _now()
        elif eid in entities and sound and new < 2:
            reg[eid] = {"name": entities[eid], "motif": sound[:120], "uses": 1, "first": _now(), "last": _now()}
            new += 1
        else:
            continue
        used.append(eid)
    if used:
        save_registry(store, campaign, reg)
    return used


# ------------------------------------------------------------------ brief
def _entities(state: dict) -> dict[str, str]:
    """entity id -> display name: PCs, NPCs, factions, places."""
    out: dict[str, str] = {}
    for sec in ("characters", "npcs", "factions", "places"):
        for k, v in (state.get(sec) or {}).items():
            if isinstance(v, dict):
                out[k] = str(v.get("name") or k)
    return out


def _mentioned(entities: dict[str, str], text: str, limit: int = 12) -> list[str]:
    """Entities whose name (or its last word, 4+ letters) appears in the text, most mentioned first."""
    low = text.lower()
    hits = []
    for eid, name in entities.items():
        keys = {name.lower()}
        parts = [p for p in re.split(r"[\s'.]+", name) if len(p) >= 4]
        if parts:
            keys.add(parts[-1].lower())
        n = sum(len(re.findall(r"\b" + re.escape(k) + r"\b", low)) for k in keys if k)
        if n:
            hits.append((n, eid))
    hits.sort(key=lambda x: -x[0])
    return [e for _, e in hits[:limit]]


def recent_turns(store, campaign: str, n: int = TURNS, chars: int = TURN_CHARS) -> list[str]:
    try:
        from .canon import NarrationLog

        log = NarrationLog(store.dir(campaign))
        if not log.exists():
            return []
        ents = log.tail(n)
    except Exception:  # noqa: BLE001 - the brief is best effort
        return []
    out = []
    for e in ents:
        t = MEDIA_RE.sub("", e.get("text") or "")
        t = re.sub(r"\n{3,}", "\n\n", t).strip()
        if len(t) > chars:
            t = t[:chars].rstrip() + " …"
        if t:
            out.append(f"[{'PLAYER' if e.get('speaker') == 'player' else 'GM'}] {t}")
    return out


def recent_prompts(store, campaign: str, n: int = 5) -> list[str]:
    from .media import media_dir, read_index

    recs = [r for r in read_index(media_dir(store, campaign)).values() if r.get("kind") == "music"]
    recs.sort(key=lambda r: str(r.get("ts") or ""))
    return [str(r.get("prompt") or "")[:300] for r in recs[-n:] if r.get("prompt")]


def _score_bits(state: dict) -> dict:
    sc = state.get("score") or {}
    if not sc:
        return {}
    keep = ("name", "target", "target_tier", "plan_type", "detail", "load")
    out = {k: sc[k] for k in keep if sc.get(k) not in (None, "", [], {})}
    eng = (sc.get("engagement") or {}).get("outcome")
    if eng:
        out["engagement"] = eng
    return out


def build_brief(store, campaign: str, state: dict, which: str, mood: str = "", title: str = "",
                cast: list[str] | None = None) -> dict:
    ents = _entities(state)
    turns = recent_turns(store, campaign)
    present = _mentioned(ents, " ".join(turns[-3:]) + " " + title + " " + " ".join(cast or []))
    for c in cast or []:
        cid = re.sub(r"[^a-z0-9]+", "_", c.lower()).strip("_")
        if cid in ents and cid not in present:
            present.insert(0, cid)
    reg = load_registry(store, campaign)
    try:  # approved character leitmotifs (characters.py) win over the registry
        from .characters import cast_info

        for m in cast_info(store, campaign, present)[0]:
            if m.get("motif"):
                reg[m["id"]] = {**reg.get(m["id"], {}), "name": m.get("name") or m["id"], "motif": m["motif"],
                                "approved": True}
    except Exception:  # noqa: BLE001
        pass
    pcs = {k: {"stress": v.get("stress"), "trauma": v.get("trauma")}
           for k, v in (state.get("characters") or {}).items() if isinstance(v, dict)}
    crew = state.get("crew") or {}
    threads = [t.get("text", "")[:160] for t in (state.get("threads") or [])
               if isinstance(t, dict) and t.get("status", "open") == "open"][-6:]
    brief: dict[str, Any] = {
        "cue": which, "gm_mood": mood or None, "scene_title": title or None, "phase": state.get("phase"),
        "score": _score_bits(state) or None,
        "downtime": bool(state.get("downtime")) or state.get("phase") == "downtime",
        "pcs": pcs, "heat": crew.get("heat"), "wanted": crew.get("wanted"),
        "open_threads": threads,
        "present": [{"id": e, "name": ents.get(e, e)} for e in present],
        "leitmotifs": {e: {"name": r.get("name"), "motif": r.get("motif"), "uses": r.get("uses", 0)}
                       for e, r in reg.items() if e in present or len(reg) <= 12},
        "recent_prompts": recent_prompts(store, campaign),
        "story_so_far": turns,
    }
    return {k: v for k, v in brief.items() if v not in (None, "", [], {})}


# ------------------------------------------------------------------ the LLM
def anthropic_llm(system: str, user: str, timeout: float) -> str:
    """One Claude call (structured JSON answer). Raises on any failure."""
    import anthropic

    client = anthropic.Anthropic(timeout=timeout, max_retries=0)
    resp = client.messages.create(
        model=os.environ.get("BLADES_MUSIC_COMPOSER_MODEL", MODEL),
        max_tokens=1024,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("composer refused")
    return next(b.text for b in resp.content if b.type == "text")


def _parse(text: str) -> dict | None:
    try:
        d = json.loads(text)
    except (ValueError, TypeError):
        m = re.search(r"\{.*\}", text or "", re.S)
        if not m:
            return None
        try:
            d = json.loads(m.group(0))
        except ValueError:
            return None
    if not isinstance(d, dict):
        return None
    prompt = " ".join(str(d.get("prompt") or "").split())
    if not prompt:
        return None
    caption = " ".join(re.sub(r"[\[\]()]+", " ", str(d.get("caption") or "")).split())[:CAPTION_MAX]
    motifs = d.get("motifs") or []
    if isinstance(motifs, list):
        motifs = [m if isinstance(m, dict) else {"entity": str(m), "motif": ""} for m in motifs]
    else:
        motifs = []
    return {"prompt": prompt[:PROMPT_MAX], "caption": caption, "motifs": motifs}


def compose(store, campaign: str, which: str, mood: str = "", title: str = "", cast: list[str] | None = None,
            llm: Callable[[str, str, float], str] | None = None, state: dict | None = None) -> dict | None:
    """-> {prompt, caption, motifs (entity ids used), brief} or None (off, no key, error, timeout: use the template)."""
    if llm is None:
        if not composer_on() or not os.environ.get("ANTHROPIC_API_KEY"):
            return None
        llm = anthropic_llm
    try:
        st = state if state is not None else store.load(campaign)
        brief = build_brief(store, campaign, st, which, mood, title, cast)
        out = _parse(llm(SYSTEM, "Brief:\n" + json.dumps(brief, ensure_ascii=False, indent=1), _timeout()))
    except Exception:  # noqa: BLE001 - no key, no SDK, network, timeout, refusal: the template takes over
        return None
    if not out:
        return None
    try:
        out["motifs"] = record_motifs(store, campaign, out["motifs"], _entities(st))
    except Exception:  # noqa: BLE001
        out["motifs"] = []
    out["brief"] = brief
    return out
