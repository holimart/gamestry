"""The voice table's game service (contract C3): one process with

    /mcp          the blades MCP tools over streamable HTTP (+ media and table extras; roll guard inside the tools)
    /turn         advisory's turn webhook (ADVISORY_TURN_WEBHOOK). {"event":"turn.start", prompt, ...} arrives before
                  the prompt is dispatched: it is the player message the roll guard in the tools checks against.
                  {"event":"turn.end", prompt, answer, ...} (or no event: the older body) after the turn: the answer
                  becomes the "previous GM reply", and in play mode the turn goes into narration.jsonl (OOC skipped)
                  and a reply that praises the player's guess queues a GM-only note (praise.py)
    /health       {ok, campaign, play, dashboard, watcher}
    /entities     GET: the entity index for advisory's book-view portraits (ADVISORY_ENTITY_INDEX_URL): characters with
                  an approved portrait, [{id, name, names, image: /media/campaign/..., type, pronouns}]
    + the media watcher (avis /v1/events -> advisory media events; finished portrait jobs become draft character
      assets) and the dashboard (:8777) in threads; at start the character voice map goes to advisory.

    blades-mcp service [--port 8771] [--dashboard-port 8777|0] [--state-dir DIR] [--dev]
Play mode: BLADES_PLAY=1 (set by `just voice-table`; `--dev` turns it off). ADVISORY_TURN_WEBHOOK_TOKEN is checked
on /turn when set. In play mode the service holds the campaign's table lock (tablelock.py): `just play` / `just resume`
refuse while it runs. BLADES_DASHBOARD_FRAME_ANCESTORS (e.g. "'self' https://glt.artisens.eu") sets the dashboard's
CSP frame-ancestors.
"""
from __future__ import annotations

import datetime
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

VOICE_EXTRAS = ("canon", "lore", "handoff", "oracle", "media", "table", "characters")


def log(msg: str) -> None:
    print(f"[blades service] {msg}", file=sys.stderr, flush=True)


def playing() -> bool:
    return os.environ.get("BLADES_PLAY", "") not in ("", "0", "false", "no")


def _campaign(store, requested: str | None) -> str:
    name = requested or os.environ.get("BLADES_CAMPAIGN")
    names = store.list()
    if not name and len(names) == 1:
        name = names[0]
    if not name or not store.exists(name):
        raise SystemExit(f"blades service needs one campaign: --campaign NAME or BLADES_CAMPAIGN (have {names})")
    return name


def push_voices(store, campaign: str) -> str | None:
    """Send the approved character voices {entity id: preset id} to advisory (POST /api/tts/voice-map)."""
    from .characters import push_voice_map

    try:
        note = push_voice_map(store, campaign)
    except Exception as e:  # noqa: BLE001 - never block the service
        note = f"voice map: {e}"
    if note:
        log(note)
    return note


def praise_check(store, campaign: str, prompt: str, answer: str) -> bool:
    """round 16: a GM reply that praises / confirms the player's guess queues a GM-only note (praise.py); OOC turns
    are table talk and are skipped."""
    from .canon.capture import OOC_RE
    from .praise import queue

    if not answer or OOC_RE.match(prompt or ""):
        return False
    return queue(store, campaign, answer) is not None


def build_app(store, campaign: str, state_dir: Path, watcher: Any = None, dashboard_url: str = "") -> Any:
    """The Starlette app (MCP + webhook routes). Separate from main() so tests can drive it in-process."""
    import hmac

    from starlette.requests import Request
    from starlette.responses import JSONResponse

    from .canon import NarrationLog
    from .canon.capture import capture_turn
    from .features import resolve
    from .playerturns import TurnStore
    from .server import build_server

    os.environ.setdefault("BLADES_CAMPAIGN", campaign)  # the lore tools take no campaign argument: this table's
    turns = TurnStore(state_dir / "turns.json", space=store.space(campaign) if playing() else None)
    mcp = build_server(store, "mcp", player_source=turns, extra_tools=VOICE_EXTRAS)

    def token_ok(req: Request, header: str, env: str) -> bool:
        want = os.environ.get(env, "")
        return not want or hmac.compare_digest(req.headers.get(header, "").encode(), want.encode())

    async def body(req: Request) -> dict:
        try:
            d = await req.json()
        except (ValueError, json.JSONDecodeError):
            return {}
        return d if isinstance(d, dict) else {}

    @mcp.custom_route("/health", methods=["GET"])
    async def health(req: Request) -> JSONResponse:
        return JSONResponse({"ok": True, "campaign": campaign, "play": playing(), "dashboard": dashboard_url,
                             "watcher": bool(watcher and watcher.thread and watcher.thread.is_alive())})

    @mcp.custom_route("/entities", methods=["GET"])
    async def entities(req: Request) -> JSONResponse:
        from .characters import entity_index

        try:
            rows = entity_index(store, campaign)
        except Exception as e:  # noqa: BLE001 - advisory keeps its last good list
            log(f"entity index failed: {e}")
            return JSONResponse({"error": "entity index failed"}, status_code=500)
        return JSONResponse(rows, headers={"cache-control": "no-store"})

    @mcp.custom_route("/turn", methods=["POST"])
    async def turn(req: Request) -> JSONResponse:
        if not token_ok(req, "x-advisory-webhook-token", "ADVISORY_TURN_WEBHOOK_TOKEN"):
            return JSONResponse({"error": "bad token"}, status_code=401)
        d = await body(req)
        event = d.get("event") or "turn.end"
        if event not in ("turn.start", "turn.end"):
            return JSONResponse({"ok": True, "ignored": event})
        if not isinstance(d.get("prompt"), str) or not isinstance(d.get("answer", ""), str):
            return JSONResponse({"error": "prompt (and answer) required"}, status_code=400)
        try:  # speech first: avis holds new GPU jobs while the GM writes and the reply is read aloud
            from .media import turn_hold

            turn_hold(event, d.get("answer") or "")
        except Exception as e:  # noqa: BLE001 - never blocks a turn
            log(f"speech hold failed: {e}")
        if event == "turn.start":
            turns.start(d["prompt"], str(d.get("session_id") or ""), str(d.get("turn_id") or ""))
            return JSONResponse({"ok": True, "event": event})
        started = (turns.cur or {}).get("ts")
        turns.finish(d["prompt"], d.get("answer") or "", str(d.get("session_id") or ""), str(d.get("turn_id") or ""))
        out: dict[str, Any] = {"ok": True, "saved": False}
        if playing() and praise_check(store, campaign, d["prompt"], d.get("answer") or ""):
            out["praise"] = True
        if not playing():
            out["reason"] = "dev table: nothing is saved"
            return JSONResponse(out)
        nlog = NarrationLog(store.dir(campaign))
        if not nlog.exists():
            out["reason"] = "no narration log"
            return JSONResponse(out)
        try:
            from . import data as gamedata

            f = resolve(gamedata.load("rules").get("features"),
                        (store.load(campaign).get("config") or {}).get("features"))
        except Exception:  # noqa: BLE001
            f = resolve()
        if not f.get("narration_capture", True):
            out["reason"] = "narration_capture is off"
            return JSONResponse(out)
        try:  # music placeholders are placed by code: wrong ids repaired, automatic cues written in (the story copy)
            from .media import place_music

            since = None
            if started:
                since = datetime.datetime.fromtimestamp(started - 2, datetime.timezone.utc).isoformat(timespec="seconds")
            fixed, notes = place_music(store, campaign, d.get("answer") or "", since)
            if notes:
                d = {**d, "answer": fixed}
                out["music_fixed"] = notes
                log("music placeholders: " + "; ".join(notes))
        except Exception as e:  # noqa: BLE001 - never blocks a turn
            log(f"music placement failed: {e}")
        r = capture_turn(nlog, d)
        out.update(saved=bool(r.get("added")), **{k: v for k, v in r.items() if k in ("added", "first", "last", "ooc")})
        return JSONResponse(out)

    return mcp.streamable_http_app(host="127.0.0.1")


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="blades-mcp service")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8771)
    ap.add_argument("--dashboard-port", type=int, default=8777, help="0 = no dashboard")
    ap.add_argument("--campaign")
    ap.add_argument("--state-dir", help="runtime state (turns.json); default <repo>/.voice/game")
    ap.add_argument("--dev", action="store_true", help="dev table: nothing is saved to the story")
    ap.add_argument("--no-watcher", action="store_true")
    a = ap.parse_args(argv)
    if a.dev:
        os.environ["BLADES_PLAY"] = "0"
    import uvicorn

    from . import dashboard, media
    from .server import _dice
    from .store import CampaignStore

    store = CampaignStore(dice=_dice())
    name = _campaign(store, a.campaign)
    state = Path(a.state_dir) if a.state_dir else Path(__file__).resolve().parents[3] / ".voice" / "game"
    state.mkdir(parents=True, exist_ok=True)  # raw-io: runtime state dir
    dash_url = ""
    if a.dashboard_port:
        try:
            srv = dashboard.make_server(store, name, a.host, a.dashboard_port)
            threading.Thread(target=srv.serve_forever, name="dashboard", daemon=True).start()
            dash_url = f"http://{a.host}:{a.dashboard_port}"
        except OSError as e:
            log(f"dashboard not started on :{a.dashboard_port} ({e}); an existing one may be serving it")
    try:  # SQLite: the media dir is a cache of the DB; advisory serves it as files
        n = store.space(name).media_materialize()
        if n:
            log(f"media: {n} file(s) written from the DB to the media dir")
    except Exception as e:  # noqa: BLE001 - media is never fatal
        log(f"media: materialize failed ({e})")
    watcher = None
    if not a.no_watcher:
        watcher = media.Watcher(media.media_dir(store, name), log=log).start()
    threading.Thread(target=push_voices, args=(store, name), name="voice-map", daemon=True).start()
    locks = None
    if playing():  # a play table holds the campaign: `just play` / `just resume` refuse while this runs
        from . import tablelock

        locks = tablelock.lock_dir()
        other = tablelock.hold("voice-table", name, os.getpid(), locks)
        if other:
            log(f"WARNING: {tablelock.message(other)}: two tables would write the same story")
    app = build_app(store, name, state, watcher, dash_url)
    log(f"campaign {name} ({'PLAY: saved to the story' if playing() else 'DEV: nothing saved'}); "
        f"MCP http://{a.host}:{a.port}/mcp; webhook /turn; dashboard {dash_url or 'off'}")
    try:
        uvicorn.run(app, host=a.host, port=a.port, log_level="warning")
    finally:
        if watcher:
            watcher.stop()
        if locks is not None:
            from . import tablelock

            tablelock.release(name, os.getpid(), locks)
    return 0


if __name__ == "__main__":
    sys.exit(main())
