"""Scene art and music for the voice table (contracts C1-C3 in docs/CONTRACTS-voice-table.md).

    request(store, campaign, kind, prompt, caption)   post an avis job (image: sdxl 768x512; music: sa3 instrumental
                                                      90 s loop), record it in campaigns/<c>/media/index.jsonl, post a
                                                      `pending` media event to advisory, return the placeholder markdown
    Watcher                                           follows avis /v1/events and posts `ready` / `failed` to advisory

Everything degrades: avis down -> {"error": ...} with a clear message and no placeholder; advisory down -> the
pending/ready event is skipped (the page attaches media late or not at all; the story never waits).
Config (env): BLADES_AVIS_URL (http://127.0.0.1:8760), AVIS_SERVE_TOKEN_FILE ($XDG_RUNTIME_DIR/avis-serve.token),
BLADES_ADVISORY_URL (unset = no media events), ADVISORY_SERVICE_TOKEN, BLADES_MEDIA_IMAGE_MODEL (sdxl),
BLADES_MEDIA_IMAGE_SIZE (768x512), BLADES_MEDIA_MUSIC_MODEL (sa3), BLADES_MEDIA_MUSIC_SECONDS (90),
BLADES_AUTO_MUSIC (unset = off; the voice table sets 1): auto_cue() queues a music track when a score or a downtime
starts, once per score / downtime. BLADES_SPEECH_HOLD (seconds; the voice table sets 180; unset = off): turn_hold()
asks avis to hold GPU jobs during a turn and while its reply is read aloud (speech first); BLADES_SPEECH_HOLD_END=synth
(the voice table, with advisory TTS_LOOKAHEAD) releases 5 s after the turn ends instead, so pictures render while it is read.
BLADES_MUSIC_COMPOSER (the voice table sets 1): every music cue's prompt is written by composer.py from the story
(the mood is an input), with leitmotifs per person / faction; the template prompt when it is off or fails.
Music placeholders are placed by code: automatic cues write no link for the GM; place_music() (the turn webhook)
repairs a ♪ link that points at a picture or an unknown id and writes this turn's unlinked music into the story copy.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Iterator

REF_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,80}$")
KIND_EVENT = {"image": "image", "music": "audio", "video": "video", "character": "image"}
TIMEOUT = 4.0


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def avis_url() -> str:
    return os.environ.get("BLADES_AVIS_URL", "http://127.0.0.1:8760").rstrip("/")


def avis_token_file() -> Path:
    f = os.environ.get("AVIS_SERVE_TOKEN_FILE")
    if f:
        return Path(f)
    return Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / "avis-serve.token"


def avis_token() -> str:
    try:
        return avis_token_file().read_text(encoding="utf-8").strip()  # raw-io: avis token
    except OSError:
        return ""


def advisory_url() -> str:
    return os.environ.get("BLADES_ADVISORY_URL", "").rstrip("/")


class MediaError(Exception):
    pass


def _http(method: str, url: str, body: Any = None, headers: dict | None = None, timeout: float = TIMEOUT) -> Any:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read() or b"{}").get("error") or e.reason
        except (ValueError, AttributeError):
            msg = e.reason
        raise MediaError(f"HTTP {e.code}: {msg}") from None
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise MediaError(f"unreachable ({getattr(e, 'reason', e)})") from None
    return json.loads(raw) if raw.strip() else {}


# ------------------------------------------------------------------ avis (C1)
class Avis:
    def __init__(self, url: str | None = None, token: str | None = None):
        self.url = (url or avis_url()).rstrip("/")
        self._token = token

    @property
    def token(self) -> str:
        return self._token if self._token is not None else avis_token()

    def _h(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}

    def health(self) -> dict:
        return _http("GET", self.url + "/health")

    def submit(self, kind: str, params: dict, out_dir: str, model: str | None = None, name: str | None = None,
               group: str | None = None, priority: int = 0) -> dict:
        body: dict[str, Any] = {"kind": kind, "params": params, "out_dir": out_dir, "priority": priority}
        for k, v in (("model", model), ("name", name), ("group", group)):
            if v:
                body[k] = v
        return _http("POST", self.url + "/v1/jobs", body, self._h())

    def speech_hold(self, seconds: float, reason: str = "") -> dict:
        """avis speech-first window: keep GPU jobs from starting (and XTTS resident) for `seconds` (0 = release)."""
        return _http("POST", self.url + "/v1/speech/hold", {"seconds": seconds, "reason": reason}, self._h())

    def job(self, jid: str) -> dict:
        return _http("GET", f"{self.url}/v1/jobs/{jid}", headers=self._h())

    def events(self, timeout: float = 60.0) -> Iterator[dict]:
        """Job bodies from the SSE stream (`event: job`); returns when the stream ends."""
        req = urllib.request.Request(self.url + "/v1/events", headers={**self._h(), "Accept": "text/event-stream"})
        try:
            resp = urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            raise MediaError(f"HTTP {e.code}") from None
        except (urllib.error.URLError, OSError) as e:
            raise MediaError(f"unreachable ({getattr(e, 'reason', e)})") from None
        with resp:
            event, data = "", []
            for raw in resp:
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if not line:
                    if event in ("", "job") and data:
                        try:
                            yield json.loads("\n".join(data))
                        except ValueError:
                            pass
                    event, data = "", []
                    continue
                if line.startswith(":"):
                    continue
                k, _, v = line.partition(":")
                v = v[1:] if v.startswith(" ") else v
                if k == "event":
                    event = v
                elif k == "data":
                    data.append(v)


# ------------------------------------------------------------------ advisory (C2)
def post_event(ev: dict, url: str | None = None, token: str | None = None) -> str | None:
    """POST /api/media/events. Returns an error string, or None on success (or when no advisory is configured)."""
    url = (url if url is not None else advisory_url()).rstrip("/")
    if not url:
        return None
    token = token if token is not None else os.environ.get("ADVISORY_SERVICE_TOKEN", "")
    try:
        _http("POST", url + "/api/media/events", ev, {"x-advisory-service-token": token} if token else {})
    except MediaError as e:
        return f"advisory media event not delivered: {e}"
    return None


# ------------------------------------------------------------------ index (campaigns/<c>/media/index.jsonl)
def media_dir(store, campaign: str) -> Path:
    return store.dir(campaign) / "media"


def _space(media: Path):
    """The campaign storage of a campaign's media dir (<campaign dir>/media): the index and (SQLite) the bytes live
    there; the media dir holds the files (on SQLite a cache of the DB)."""
    from .storage import space_for_dir

    return space_for_dir(Path(media).parent)


def append_index(store, campaign: str, rec: dict) -> None:
    store.space(campaign).append_media({"ts": _now(), **rec})


def read_index(media: Path) -> dict[str, dict]:
    """ref -> merged record (later lines update earlier ones)."""
    out: dict[str, dict] = {}
    text = _space(media).read_text("media/index.jsonl")
    if text is None:
        return out
    for l in text.splitlines():
        try:
            r = json.loads(l)
        except ValueError:
            continue
        if r.get("ref"):
            out[r["ref"]] = {**out.get(r["ref"], {}), **r}
    return out


def placeholder(kind: str, ref: str, caption: str) -> str:
    cap = re.sub(r"[\[\]\n]+", " ", caption or "").strip() or ("scene" if kind == "image" else "music")
    return f"![{cap}](media:{ref})" if kind == "image" else f"[♪ {cap}](media:{ref})"


def params_for(kind: str, prompt: str) -> tuple[str, dict]:
    if kind == "image":
        return (os.environ.get("BLADES_MEDIA_IMAGE_MODEL", "sdxl"),
                {"prompt": prompt, "size": os.environ.get("BLADES_MEDIA_IMAGE_SIZE", "768x512"),
                 "negative": "text, watermark, signature, modern clothing"})
    if kind == "music":
        return (os.environ.get("BLADES_MEDIA_MUSIC_MODEL", "sa3"),
                {"caption": prompt, "duration": int(os.environ.get("BLADES_MEDIA_MUSIC_SECONDS", "90")),
                 "instrumental": True})
    raise ValueError("video is not available yet (it takes ~13 min per clip)")


IMAGE_STYLE = "Blades in the Dark, Doskvol, industrial gothic city, oil painting, muted colours, dramatic light: "
MUSIC_STYLE = "instrumental ambient loop, dark victorian fantasy, no vocals: "


def _with_cast(store, campaign: str, kind: str, model: str, params: dict, cast: list[str]) -> tuple[str, dict, dict]:
    """Add the cast to a job: their identity prompts (always), their approved portraits as subject references (images,
    <= 3 cast with a portrait: the reference model, klein), a lead's leitmotif (music). -> (model, params, info)."""
    from .characters import MAX_CAST_REFS, cast_info

    members, unknown = cast_info(store, campaign, cast)
    info: dict[str, Any] = {"cast": [m["id"] for m in members]}
    if unknown:
        info["note_cast"] = f"unknown cast (text only): {', '.join(unknown)}"
    key = "prompt" if kind == "image" else "caption"
    if kind == "image":
        who = "; ".join(f"{m['name']}: {m['identity']}" if m["identity"] else m["name"] for m in members)
        if who:
            params[key] = params[key] + "; " + who
        refs = [m["portrait"] for m in members if m["portrait"]]
        if refs and len(members) <= MAX_CAST_REFS:
            model = os.environ.get("BLADES_MEDIA_REF_MODEL", "klein")
            params["refs"] = [{"image": str(Path(p).resolve()), "weight": 1.0, "kind": "subject"} for p in refs]
            info["refs"] = len(refs)
    elif kind == "music":
        motif = next((m["motif"] for m in members if m.get("motif")), None)
        if motif:
            params[key] = params[key] + "; motif: " + motif
    return model, params, info


def compose_music(store, campaign: str, which: str, mood: str, title: str = "", cast: Any = None,
                  state: dict | None = None) -> dict | None:
    """The composer's prompt for a music cue (composer.py; BLADES_MUSIC_COMPOSER), or None (off / failed: the caller
    keeps its own mood prompt). which: score | downtime | scene | music."""
    from .characters import split_cast
    from .composer import compose, composer_on

    if not composer_on():
        return None
    try:
        return compose(store, campaign, which, mood=mood, title=title, cast=split_cast(cast), state=state)
    except Exception:  # noqa: BLE001 - music never breaks a call
        return None


def request(store, campaign: str, kind: str, prompt: str, caption: str = "", group: str | None = None,
            scene: str | None = None, avis: Avis | None = None, cast: Any = None, cue: str | None = None,
            composed: dict | None = None) -> dict:
    """Post one art/music job. -> {ref, kind, markdown} or {error}. cast: character names/ids (images use their
    approved portraits as references when there are at most 3). cue: an automatic music cue's key (index field).
    composed: the composer's result (compose_music): its prompt goes to avis, `prompt` is kept as the mood."""
    from .characters import split_cast

    prompt = (prompt or "").strip()
    mood = prompt
    if composed and composed.get("prompt"):
        prompt = composed["prompt"].strip()
    if not prompt:
        return {"error": f"{kind}: empty prompt"}
    try:
        model, params = params_for(kind, (IMAGE_STYLE if kind == "image" else MUSIC_STYLE) + prompt)
    except ValueError as e:
        return {"error": str(e)}
    cast_names = split_cast(cast)
    info: dict[str, Any] = {}
    if cast_names and not (composed and kind == "music"):  # the composer already wove the cast's leitmotifs in
        model, params, info = _with_cast(store, campaign, kind, model, params, cast_names)
    elif cast_names:
        from .characters import cast_info

        info = {"cast": [m["id"] for m in cast_info(store, campaign, cast_names)[0]]}
    out = media_dir(store, campaign)
    out.mkdir(parents=True, exist_ok=True)  # raw-io: media bytes dir
    avis = avis or Avis()
    try:
        job = avis.submit(kind, params, str(out.resolve()), model=model, group=group,
                          priority=1 if kind == "music" else 0)
    except MediaError as e:
        hint = ""
        if "out_dir" in str(e):
            hint = f" (avis serve must allow {out.resolve()} in AVIS_SERVE_OUT_ROOTS)"
        return {"error": f"{kind} unavailable: avis serve at {avis.url} {e}{hint}"}
    ref = str(job.get("id") or "")
    if not REF_RE.match(ref):
        return {"error": f"{kind} unavailable: avis returned no usable job id ({job})"}
    caption = (caption or prompt)[:120]
    rec = {"ref": ref, "kind": kind, "status": "pending", "caption": caption,
           "prompt": prompt, "model": model, "group": group, "scene": scene}
    if info.get("cast"):
        rec["cast"] = info["cast"]
    if cue:
        rec["cue"] = cue
    if composed:
        rec.update(composer=True, mood=mood, motifs=composed.get("motifs") or [])
    append_index(store, campaign, rec)
    ev = {"ref": ref, "kind": KIND_EVENT[kind], "status": "pending", "caption": caption}
    if kind == "music":
        ev["loop"] = True
    note = post_event(ev)
    r = {"ref": ref, "kind": kind, "markdown": placeholder(kind, ref, caption)}
    if note:
        r["note"] = note
    if info.get("note_cast"):
        r["cast_note"] = info["note_cast"]
    if info.get("cast"):
        r["cast"] = info["cast"]
    return r


def open_scene(store, campaign: str, title: str, art: str | None = None, music: str | None = None,
               avis: Avis | None = None, cast: Any = None) -> dict:
    """Log a scene start; post its art and music jobs (groups scene-art / scene-music: a new scene supersedes the
    old scene's still-queued jobs). -> {scene, markdown, art?, music?, errors?}"""
    from .store import now

    title = (title or "").strip()
    if not title:
        return {"error": "scene needs a title"}
    st = store.load(campaign)
    seq = (st.get("meta") or {}).get("seq", 0)
    store.append_log(campaign, [{"ts": now(), "seq": seq, "tool": "scene", "type": "scene", "title": title,
                                 "art": art or None, "music": music or None}])
    out: dict[str, Any] = {"scene": title}
    md, errors = [], []
    for kind, prompt, group in (("image", art, "scene-art"), ("music", music, "scene-music")):
        if not prompt:
            continue
        comp = compose_music(store, campaign, "scene", prompt, title, cast) if kind == "music" else None
        cap = title if kind == "image" else f"{title}: {(comp or {}).get('caption') or prompt}"
        r = request(store, campaign, kind, prompt, caption=cap, group=group, scene=title, avis=avis, cast=cast,
                    composed=comp)
        out["art" if kind == "image" else "music"] = r
        if r.get("markdown"):
            md.append(r["markdown"])
        if r.get("error"):
            errors.append(r["error"])
        if r.get("cast_note"):
            errors.append(r["cast_note"])
    out["markdown"] = "\n\n".join(md)
    if errors:
        out["errors"] = errors
    return out


# ------------------------------------------------------------------ music placeholders, placed by code
MUSIC_LINK = re.compile(r"\[♪\s*([^\]\n]*)\]\(media:([A-Za-z0-9_.:-]{1,80})\)")
ANY_LINK = re.compile(r"\]\(media:([A-Za-z0-9_.:-]{1,80})\)")
_TOP = re.compile(r"\s*(#{1,6} .*|!\[[^\]\n]*\]\(media:[^)]*\)|\[♪[^\]\n]*\]\(media:[^)]*\))\s*")


def _recently_placed(store, campaign: str, n: int = 30) -> set[str]:
    """media refs already in the last GM replies of the story (placed once, never again)."""
    try:
        from .canon import NarrationLog

        log = NarrationLog(store.dir(campaign))
        ents = log.entries[-n:] if log.exists() else []
    except Exception:  # noqa: BLE001
        return set()
    return {m.group(1) for e in ents if e.get("speaker") == "gm" for m in ANY_LINK.finditer(e.get("text") or "")}


def place_music(store, campaign: str, answer: str, since: str | None = None) -> tuple[str, list[str]]:
    """A finished GM reply -> (reply with correct music placeholders, notes). The music jobs of this turn (media
    index records since `since`, an ISO time; default the last 15 minutes) that the reply does not link: a `[♪ ..]`
    link whose id is a picture or unknown is pointed at such a job (the real failure: the GM pasted the scene picture's
    id into the music link, so the track never played), and the ones still unlinked (automatic cues place themselves)
    go in under the reply's heading / picture. A ♪ link to a picture with no music to take its place is dropped."""
    if (answer or "").strip() in ("", "[[quiet]]"):
        return answer, []
    idx = read_index(media_dir(store, campaign))
    born: dict[str, str] = {}  # ref -> when it was requested (later index lines carry the ready time)
    for r in store.space(campaign).media_index():
        if r.get("ref"):
            born.setdefault(r["ref"], str(r.get("ts") or ""))
    if since is None:
        since = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(minutes=15)).isoformat(timespec="seconds")
    linked = {m.group(1) for m in ANY_LINK.finditer(answer or "")}
    placed = _recently_placed(store, campaign)
    todo = sorted((r for r in idx.values() if r.get("kind") == "music" and r.get("status") != "failed"
                   and born.get(r["ref"], "") >= since and r["ref"] not in linked and r["ref"] not in placed),
                  key=lambda r: born.get(r["ref"], ""))
    notes: list[str] = []

    def fix(m: re.Match) -> str:
        cap, ref = m.group(1), m.group(2)
        if (idx.get(ref) or {}).get("kind") == "music":
            return m.group(0)
        if todo:
            r = todo.pop(0)
            notes.append(f"music link {ref} ({(idx.get(ref) or {}).get('kind') or 'unknown'}) -> {r['ref']}")
            return placeholder("music", r["ref"], cap.strip() or r.get("caption") or "music")
        notes.append(f"music link {ref} ({(idx.get(ref) or {}).get('kind') or 'unknown'}) dropped: no music")
        return ""
    text = MUSIC_LINK.sub(fix, answer or "")
    if text != (answer or ""):
        text = re.sub(r"\n{3,}", "\n\n", text).strip("\n")
    if todo and text.strip():
        lines = text.split("\n")
        at = 0
        for i, l in enumerate(lines[:8]):  # under the leading heading / picture lines
            if l.strip() and not _TOP.fullmatch(l):
                break
            if l.strip():
                at = i + 1
        ins = "\n\n".join(placeholder("music", r["ref"], r.get("caption") or "music") for r in todo)
        head, tail = "\n".join(lines[:at]).rstrip("\n"), "\n".join(lines[at:]).lstrip("\n")
        text = "\n\n".join(x for x in (head, ins, tail) if x)
        notes += [f"music {r['ref']} placed" for r in todo]
    return text, notes


# ------------------------------------------------------------------ automatic music cues
PLAN_MOOD = {
    "assault": "driving war drums and low brass, a violent push forward",
    "deception": "sly plucked strings and a sneaking bass line, masks and lies",
    "infiltration": "tense quiet pulse, muted strings, held breath in the dark",
    "stealth": "tense quiet pulse, muted strings, held breath in the dark",
    "occult": "eerie drones, ghostly choir pads without words, the veil thin",
    "social": "candlelit intrigue, a slow waltz with a dangerous undertone",
    "transport": "rolling momentum, rattling percussion, wheels and water",
}
ENGAGEMENT_MOOD = {"crit": "confident", "success": "steady", "partial": "uneasy", "fail": "urgent, desperate"}


def auto_music_on() -> bool:
    """BLADES_AUTO_MUSIC (the voice table sets 1; unset/0 = off, e.g. plain Claude Code play)."""
    return os.environ.get("BLADES_AUTO_MUSIC", "").strip().lower() in ("1", "true", "yes", "on")


def _cue_slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:60] or "x"


def score_cue(state: dict) -> tuple[str, str, str] | None:
    """(cue key, mood prompt, caption) for the running score, or None."""
    sc = state.get("score")
    if not sc:
        return None
    n = (state.get("session") or {}).get("n", 1)
    key = f"score:s{n}:{_cue_slug(sc.get('name', ''))}"
    plan = str(sc.get("plan_type") or "").strip().lower()
    mood = PLAN_MOOD.get(plan, "tense heist underscore, ticking rhythm, shadows and lamplight")
    eng = ENGAGEMENT_MOOD.get((sc.get("engagement") or {}).get("outcome", ""), "")
    bits = [f"a score begins: {mood}"]
    if eng:
        bits.append(f"{eng} mood")
    if sc.get("target"):
        bits.append(f"against {sc['target']}")
    if sc.get("detail"):
        bits.append(f"by way of {sc['detail']}")
    return key, ", ".join(bits) + ", loopable", f"{sc.get('name') or 'The score'}"


def downtime_cue(state: dict, index: dict[str, dict]) -> tuple[str, str, str] | None:
    """(cue key, mood prompt, caption) for the open downtime: keyed by the score cue it follows (stable under undo
    and repeated calls), else by the session (a downtime without a score)."""
    if state.get("phase") != "downtime":
        return None
    n = (state.get("session") or {}).get("n", 1)
    after = [r.get("cue") for r in index.values() if str(r.get("cue") or "").startswith(f"score:s{n}:")]
    key = f"downtime:after:{after[-1]}" if after else f"downtime:s{n}"
    heat = ((state.get("crew") or {}).get("heat") or 0)
    tone = "uneasy calm, distant bells, someone may be watching" if heat >= 5 else \
        "warm and weary, rain on tavern windows, a slow reflective melody"
    return key, f"downtime after the job: {tone}, loopable", "Downtime"


def auto_cue(store, campaign: str, state: dict, which: str, avis: Avis | None = None) -> dict | None:
    """Queue the automatic music for a score start ('score') or a downtime start ('downtime'), at most once per
    score / downtime (key in the media index). -> request()'s result, or None (off, nothing to cue, already cued)."""
    index = read_index(media_dir(store, campaign))
    cue = score_cue(state) if which == "score" else downtime_cue(state, index)
    if not cue:
        return None
    key, prompt, caption = cue
    if any(r.get("cue") == key for r in index.values()):
        return None
    comp = compose_music(store, campaign, which, prompt, caption, state=state)
    if comp and comp.get("caption"):
        caption = f"{caption}: {comp['caption']}"
    return request(store, campaign, "music", prompt, caption, group="scene-music", avis=avis, cue=key,
                   composed=comp)


# ------------------------------------------------------------------ speech first (avis speech window)
def speech_hold_max() -> float:
    """BLADES_SPEECH_HOLD: the longest hold in seconds (the voice table sets 180; unset/0 = off)."""
    try:
        return max(0.0, float(os.environ.get("BLADES_SPEECH_HOLD", "0") or 0))
    except ValueError:
        return 0.0


def spoken_seconds(text: str) -> float:
    """About how long advisory takes to read `text` aloud (~15 characters a second; markup and media left out)."""
    t = re.sub(r"!?\[[^\]]*\]\(media:[^)]*\)", " ", text or "")
    t = re.sub(r"\[\[/?voice[^\]]*\]\]|[*_#>|`-]+", " ", t)
    return len(" ".join(t.split())) / 15.0


def turn_hold(event: str, answer: str = "", avis: Avis | None = None, wait: bool = False) -> float | None:
    """Turn webhook -> avis: turn.start holds GPU jobs for the whole turn (speech comes first, pictures and music
    after); turn.end shortens the hold to the reply's estimated reading time (+5 s), so the jobs run once the
    reply has been spoken. Best effort, in a thread (the webhook never waits). -> the seconds asked, or None (off)."""
    cap = speech_hold_max()
    if not cap:
        return None
    if event == "turn.start":
        secs = cap
    elif os.environ.get("BLADES_SPEECH_HOLD_END", "reading") == "synth":
        # advisory buffers the whole reply ahead (TTS_LOOKAHEAD): the speech engine is done long before the reading
        # is, and avis keeps its own speech window open while lines still stream: release soon, render while read
        secs = min(cap, 5.0)
    else:
        secs = min(cap, spoken_seconds(answer) + 5.0)
    av = avis or Avis()

    def go() -> None:
        try:
            av.speech_hold(round(secs, 1), event)
        except MediaError:
            pass
    if wait:
        go()
    else:
        threading.Thread(target=go, daemon=True).start()
    return secs


# ------------------------------------------------------------------ watcher
class Watcher:
    """Follow avis job events; for jobs in the campaign's media index post ready/failed to advisory and record them.
    Runs in a daemon thread; reconnects with backoff; catches up on pending jobs at every (re)connect."""

    def __init__(self, media: Path, url_prefix: str = "/media/campaign", avis: Avis | None = None,
                 post: Callable[[dict], str | None] | None = None, log: Callable[[str], None] | None = None):
        self.media = Path(media)
        self.prefix = url_prefix.rstrip("/")
        self.avis = avis or Avis()
        self.post = post or post_event
        self.log = log or (lambda m: None)
        self._stop = threading.Event()
        self.thread: threading.Thread | None = None

    def _record(self, rec: dict) -> None:
        _space(self.media).append_media({"ts": _now(), **rec})

    def handle(self, job: dict) -> dict | None:
        """One avis job body -> the media event posted (None when it is not ours or not final)."""
        ref = str(job.get("id") or "")
        status = job.get("status")
        known = read_index(self.media).get(ref)
        if not known or status not in ("done", "failed", "cancelled") or known.get("status") in ("ready", "failed"):
            return None
        kind = known.get("kind") or job.get("kind") or "image"
        ev: dict[str, Any] = {"ref": ref, "kind": KIND_EVENT.get(kind, "image"), "caption": known.get("caption", "")}
        if kind == "music":
            ev["loop"] = True
        files = [Path(f) for f in job.get("files") or []]
        if kind == "music":  # prefer mp3 for the browser
            files.sort(key=lambda p: p.suffix != ".mp3")
        rel = None
        for f in files:
            try:
                rel = f.resolve().relative_to(self.media.resolve()).as_posix()
                break
            except ValueError:
                continue
        if status == "done" and kind == "character":  # portrait candidates -> draft character assets
            from .characters import record_job

            rows = record_job(self.media, known, job)
            rel = rows[0]["file"] if rows else None
            if rel:
                ev.update(status="ready", url=f"{self.prefix}/{rel}")
                self._record({"ref": ref, "status": "ready", "file": rel, "files": [r["file"] for r in rows],
                              "assets": [r["aid"] for r in rows], "seconds": job.get("seconds")})
        elif status == "done" and rel:
            sp = _space(self.media)
            for f in files:  # the bytes into the campaign store (SQLite: the DB; the media dir is its cache)
                try:
                    sp.media_ingest(f.resolve().relative_to(self.media.resolve()).as_posix())
                except ValueError:
                    continue
            ev.update(status="ready", url=f"{self.prefix}/{rel}")
            self._record({"ref": ref, "status": "ready", "file": rel, "seconds": job.get("seconds")})
        if ev.get("status") != "ready":
            ev["status"] = "failed"
            err = job.get("error") or (status if status != "done" else "no file under the campaign media dir")
            self._record({"ref": ref, "status": "failed", "error": err})
        note = self.post(ev)
        if note:
            self.log(note)
        return ev

    def catch_up(self) -> int:
        n = 0
        for ref, rec in read_index(self.media).items():
            if rec.get("status") != "pending":
                continue
            try:
                if self.handle(self.avis.job(ref)):
                    n += 1
            except MediaError:
                continue
        return n

    def run(self) -> None:
        delay = 2.0
        while not self._stop.is_set():
            try:
                self.catch_up()
                for job in self.avis.events():
                    delay = 2.0
                    if self._stop.is_set():
                        return
                    self.handle(job)
            except MediaError as e:
                self.log(f"media watcher: avis {e}; retrying in {int(delay)} s")
            except Exception as e:  # noqa: BLE001 - never die
                self.log(f"media watcher: {e}")
            self._stop.wait(delay)
            delay = min(delay * 2, 60.0)

    def start(self) -> "Watcher":
        self.thread = threading.Thread(target=self.run, name="media-watcher", daemon=True)
        self.thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
