"""The voice table's game service (contract C3): one process with

    /mcp          the blades MCP tools over streamable HTTP (+ media and table extras; roll guard inside the tools)
    /turn         advisory's turn webhook: the finished turn goes into narration.jsonl (play mode only, OOC skipped)
                  and becomes the "previous GM reply" for the next agency check
    /turn/start   a player message arrived (table/.opencode/plugin/blades-turns.js): the prompt the agency checks use
    /health       {ok, campaign, play, dashboard, watcher}
    + the media watcher (avis /v1/events -> advisory media events) and the dashboard (:8777) in threads.

    blades-mcp service [--port 8771] [--dashboard-port 8777|0] [--state-dir DIR] [--dev]
Play mode: BLADES_PLAY=1 (set by `just voice-table`; `--dev` turns it off). Tokens: ADVISORY_TURN_WEBHOOK_TOKEN
(checked on /turn when set), BLADES_TURN_TOKEN (checked on /turn/start when set; written to <state-dir>/turn.token).
"""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

VOICE_EXTRAS = ("canon", "handoff", "oracle", "media", "table")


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

    turns = TurnStore(state_dir / "turns.json")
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

    @mcp.custom_route("/turn/start", methods=["POST"])
    async def turn_start(req: Request) -> JSONResponse:
        if not token_ok(req, "x-blades-turn-token", "BLADES_TURN_TOKEN"):
            return JSONResponse({"error": "bad token"}, status_code=401)
        d = await body(req)
        if not isinstance(d.get("prompt"), str):
            return JSONResponse({"error": "prompt required"}, status_code=400)
        turns.start(d["prompt"], str(d.get("session_id") or ""), str(d.get("message_id") or ""))
        return JSONResponse({"ok": True})

    @mcp.custom_route("/turn", methods=["POST"])
    async def turn(req: Request) -> JSONResponse:
        if not token_ok(req, "x-advisory-webhook-token", "ADVISORY_TURN_WEBHOOK_TOKEN"):
            return JSONResponse({"error": "bad token"}, status_code=401)
        d = await body(req)
        if not isinstance(d.get("prompt"), str) or not isinstance(d.get("answer", ""), str):
            return JSONResponse({"error": "prompt and answer required"}, status_code=400)
        turns.finish(d["prompt"], d.get("answer") or "", str(d.get("session_id") or ""), str(d.get("turn_id") or ""))
        out: dict[str, Any] = {"ok": True, "saved": False}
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
        r = capture_turn(nlog, d)
        out.update(saved=bool(r.get("added")), **{k: v for k, v in r.items() if k in ("added", "first", "last", "ooc")})
        return JSONResponse(out)

    return mcp.streamable_http_app(host="127.0.0.1")


def main(argv: list[str] | None = None) -> int:
    import argparse
    import secrets

    ap = argparse.ArgumentParser(prog="blades-mcp service")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8771)
    ap.add_argument("--dashboard-port", type=int, default=8777, help="0 = no dashboard")
    ap.add_argument("--campaign")
    ap.add_argument("--state-dir", help="runtime state (turns.json, turn.token); default <campaigns>/../.voice/game")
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
    state = Path(a.state_dir) if a.state_dir else store.root.parent / ".voice" / "game"
    state.mkdir(parents=True, exist_ok=True)
    if not os.environ.get("BLADES_TURN_TOKEN"):
        os.environ["BLADES_TURN_TOKEN"] = secrets.token_hex(16)
    tf = state / "turn.token"
    tf.write_text(os.environ["BLADES_TURN_TOKEN"], encoding="utf-8")
    os.chmod(tf, 0o600)
    (state / "turn.url").write_text(f"http://127.0.0.1:{a.port}/turn/start", encoding="utf-8")
    dash_url = ""
    if a.dashboard_port:
        try:
            srv = dashboard.make_server(store, name, a.host, a.dashboard_port)
            threading.Thread(target=srv.serve_forever, name="dashboard", daemon=True).start()
            dash_url = f"http://{a.host}:{a.dashboard_port}"
        except OSError as e:
            log(f"dashboard not started on :{a.dashboard_port} ({e}); an existing one may be serving it")
    watcher = None
    if not a.no_watcher:
        watcher = media.Watcher(media.media_dir(store, name), log=log).start()
    app = build_app(store, name, state, watcher, dash_url)
    log(f"campaign {name} ({'PLAY: saved to the story' if playing() else 'DEV: nothing saved'}); "
        f"MCP http://{a.host}:{a.port}/mcp; webhook /turn; dashboard {dash_url or 'off'}")
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")
    if watcher:
        watcher.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
