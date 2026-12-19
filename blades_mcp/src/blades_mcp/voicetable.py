"""`just voice-table [--dev] [--dry-run]`: start the voice table (contract C3).

    game service  blades-mcp service: MCP over HTTP (:8771/mcp) + turn webhook + media watcher + dashboard (:8777)
    advisory      an advisory instance specialised for the game (:8750, opencode :8752, AUTH_MODE=dev,
                  data in <repo>/.voice/advisory (outside the workspace), workspace table/, agent gm, book view, the dashboard as a side panel)

Preflight is warn-only. Ctrl-C stops what this started. --dry-run prints the env and commands, starts nothing.
Paths: ADVISORY_ROOT (default ../advisory next to the repo), AVIS_ROOT (default ../avis).
The Anthropic key: $ANTHROPIC_API_KEY, else ONLY that one line of $ADVISORY_ROOT/.env (never the whole file: it
holds production settings). Its value is never printed.
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

BLADES = Path(__file__).resolve().parents[2]      # blades_mcp/
REPO = BLADES.parent
VOICE = BLADES / "voice"
SECRET_KEYS = ("ANTHROPIC_API_KEY", "ADVISORY_SERVICE_TOKEN", "ADVISORY_TURN_WEBHOOK_TOKEN")
DEFAULT_MODEL = "anthropic/claude-opus-5-5"


def read_env_var(path: Path, name: str) -> str | None:
    """The value of ONE variable in a dotenv file (export prefix, quotes and inline comments handled); nothing else
    of the file is read into the environment."""
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()  # raw-io: env file
    except OSError:
        return None
    val = None
    for line in lines:
        s = line.strip()
        if s.startswith("export "):
            s = s[7:].lstrip()
        if not s.startswith(name + "="):
            continue
        v = s[len(name) + 1:].strip()
        if v[:1] in ("'", '"') and v[1:].find(v[0]) >= 0:
            v = v[1:1 + v[1:].find(v[0])]
        else:
            v = v.split(" #", 1)[0].strip()
        val = v  # the last assignment wins, as in dotenv
    return val or None


def _up(url: str, timeout: float = 1.5) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read() or b"{}")
    except Exception:  # noqa: BLE001
        return None


def port_free(port: int, host: str = "127.0.0.1") -> bool:
    """Nothing listens there (a connect probe: never binds the port)."""
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) != 0


def campaign_of(campaigns: Path, requested: str | None) -> str | None:
    if requested:
        return requested
    from .storage import get_storage

    names = get_storage(campaigns).campaigns()
    return names[0] if len(names) == 1 else None


def plan(args, environ: dict | None = None, probe: bool = True) -> dict:
    """Everything the launcher would do: {env_service, env_advisory, cmd_service, cmd_advisory, warnings, url, ...}."""
    env0 = dict(os.environ if environ is None else environ)
    adv = Path(env0.get("ADVISORY_ROOT") or (REPO.parent / "advisory")).resolve()
    avis = Path(env0.get("AVIS_ROOT") or (REPO.parent / "avis")).resolve()
    table = REPO / "table"
    campaigns = Path(env0.get("BLADES_CAMPAIGNS_DIR") or table / "campaigns")
    camp = campaign_of(campaigns, args.campaign or env0.get("BLADES_CAMPAIGN"))
    data = REPO / ".voice"        # runtime, gitignored, OUTSIDE the agent's workspace (table/)
    run = data / "run"
    warn: list[str] = []

    # ---- preflight (warn only)
    if not (adv / "server" / "index.js").exists():
        warn.append(f"advisory not found at {adv} (set ADVISORY_ROOT)")
    if not shutil.which("node", path=env0.get("PATH")):
        warn.append("node not on PATH (advisory needs Node 20)")
    oc = env0.get("OPENCODE_BIN") or next((str(p) for p in (adv / "vendor" / "opencode" / "opencode",
                                                             Path.home() / ".opencode" / "bin" / "opencode")
                                           if p.exists()), "")
    if not oc:
        warn.append("opencode binary not found (set OPENCODE_BIN)")
    if not avis.exists():
        warn.append(f"avis not found at {avis} (set AVIS_ROOT); no scene art or music")
    if not camp:
        warn.append(f"which campaign? --campaign NAME or BLADES_CAMPAIGN (in {campaigns})")
    key_src = "env"
    key = env0.get("ANTHROPIC_API_KEY")
    if not key:
        key = read_env_var(adv / ".env", "ANTHROPIC_API_KEY")
        key_src = "advisory .env" if key else "missing"
    if not key:
        warn.append(f"ANTHROPIC_API_KEY missing (not in the environment, not in {adv / '.env'}): the GM model "
                    f"{DEFAULT_MODEL} will not answer")
    avis_job = f"http://127.0.0.1:{args.avis_port}"
    tts_up = False
    if probe:
        h = _up(avis_job + "/health")
        if not h:
            warn.append(f"avis serve not answering on {avis_job} (`avis serve`): no scene art or music")
        t = _up(f"http://127.0.0.1:{args.avis_tts_port}/health")
        tts_up = bool(t)
        if not t:
            warn.append(f"avis speech facade not on :{args.avis_tts_port}: speech uses Piper (CPU)")
        for p, who in ((args.port, "advisory"), (args.opencode_port, "opencode"), (args.mcp_port, "game service")):
            if not port_free(p):
                warn.append(f"port {p} ({who}) is in use")
        if not port_free(args.dashboard_port):
            warn.append(f"port {args.dashboard_port} in use: an existing dashboard is reused")

    # ---- env
    svc_tok, hook_tok = env0.get("ADVISORY_SERVICE_TOKEN") or secrets.token_hex(24), secrets.token_hex(24)
    dev_email = env0.get("VOICE_TABLE_EMAIL", "player@table.local")
    mcp_url = f"http://127.0.0.1:{args.mcp_port}"
    env_service = {
        "BLADES_PLAY": "0" if args.dev else "1",
        "BLADES_CAMPAIGNS_DIR": str(campaigns),
        "BLADES_CAMPAIGN": camp or "",
        "BLADES_CLI_PREFIX": "just",
        "BLADES_ADVISORY_URL": f"http://127.0.0.1:{args.port}",
        "BLADES_AVIS_URL": avis_job,
        "ADVISORY_SERVICE_TOKEN": svc_tok,
        "ADVISORY_TURN_WEBHOOK_TOKEN": hook_tok,
    }
    overlay = run / "opencode-overlay-blades.json"
    env_adv = {
        "PORT": str(args.port),
        "OPENCODE_PORT": str(args.opencode_port),
        "AUTH_MODE": "dev",
        "DEV_EMAIL": dev_email,
        "NODE_ENV": "development",
        "DOTENV_CONFIG_PATH": str(run / "empty.env"),  # advisory's own .env (production) must not leak in
        "ADVISORY_DATA_DIR": str(data / "advisory"),
        "ADVISORY_WORKSPACE_DIR": str(table),
        "ADVISORY_AGENT": "gm",
        "ADVISORY_CONFIG_DIR": str(VOICE / "config"),
        "ADVISORY_PROFILES_DIR": str(VOICE / "config" / "profiles"),
        "ADVISORY_PROFILE": "gm",
        "ADVISORY_OPENCODE_OVERLAYS": str(overlay),
        "ADVISORY_UI_OVERLAY_DIR": str(VOICE / "overlay"),
        "ADVISORY_PANELS": json.dumps([{"id": "dashboard", "title": "Dashboard",
                                        "url": f"http://127.0.0.1:{args.dashboard_port}"}]),
        "ADVISORY_MEDIA_DIRS": f"campaign={campaigns / (camp or '_') / 'media'}",
        "ADVISORY_TURN_WEBHOOK": f"{mcp_url}/turn",
        "ADVISORY_TURN_WEBHOOK_TOKEN": hook_tok,
        "ADVISORY_SERVICE_TOKEN": svc_tok,
        "ADVISORY_SERVICE_EMAIL": dev_email,
        "UI_VIEW": "book",
        "ADVISORY_SESSION_IMPORT": "1",  # `just app-history import` seeds a conversation with the story so far (C6)
        "ADVISORY_MODEL": env0.get("VOICE_TABLE_MODEL", DEFAULT_MODEL),
        "OPENCODE_BIN": oc,
    }
    if key:
        env_adv["ANTHROPIC_API_KEY"] = key
    if tts_up:
        env_adv.update({"TTS_ENGINE": "xtts", "TTS_SIDECAR": "external", "TTS_SIDECAR_PORT": str(args.avis_tts_port),
                        "TTS_SIDECAR_TOKEN_FILE": env0.get("AVIS_TTS_TOKEN_FILE") or str(
                            Path(env0.get("XDG_RUNTIME_DIR") or "/tmp") / "avis-tts.token"),
                        "TTS_SIDECAR_START": "http", "TTS_FALLBACK_ENGINE": "piper"})
    else:
        env_adv.update({"TTS_ENGINE": "piper", "TTS_FALLBACK_ENGINE": "browser"})
    overlay_json = {"mcp": {"blades": {"type": "remote", "url": f"{mcp_url}/mcp", "enabled": True}}}
    py = BLADES / ".venv" / "bin" / "python"
    cmd_service = [str(py if py.exists() else sys.executable), "-m", "blades_mcp.cli", "service",
                   "--port", str(args.mcp_port), "--dashboard-port", str(args.dashboard_port),
                   "--state-dir", str(data / "game")] + (["--dev"] if args.dev else [])
    cmd_adv = ["node", str(adv / "server" / "index.js")]
    return {"advisory_root": adv, "avis_root": avis, "campaign": camp, "data": data, "run": run,
            "overlay": overlay, "overlay_json": overlay_json, "env_service": env_service, "env_advisory": env_adv,
            "cmd_service": cmd_service, "cmd_advisory": cmd_adv, "warnings": warn, "key_source": key_src,
            "url": f"http://127.0.0.1:{args.port}/", "mcp_url": mcp_url}


def shown(env: dict, key_source: str = "env") -> dict:
    out = {}
    for k, v in env.items():
        if k == "ANTHROPIC_API_KEY":
            out[k] = "<set from advisory .env>" if key_source == "advisory .env" else "<set from environment>"
        elif k in SECRET_KEYS:
            out[k] = "<random token>"
        else:
            out[k] = v
    if "ANTHROPIC_API_KEY" not in env and "AUTH_MODE" in env:
        out["ANTHROPIC_API_KEY"] = "<missing>"
    return out


def dry_run_text(p: dict) -> str:
    L = ["voice table (dry run: nothing started)",
         f"campaign: {p['campaign'] or '?'}    advisory: {p['advisory_root']}    avis: {p['avis_root']}", ""]
    L += [f"warning: {w}" for w in p["warnings"]]
    L += ["", "# game service (cwd blades_mcp/)"]
    L += [f"{k}={v}" for k, v in shown(p["env_service"]).items()]
    L += [" ".join(p["cmd_service"]), "", f"# advisory (cwd {p['advisory_root']})"]
    L += [f"{k}={v}" for k, v in shown(p["env_advisory"], p["key_source"]).items()]
    L += [" ".join(p["cmd_advisory"]), "", f"# {p['overlay']}", json.dumps(p["overlay_json"]), "",
          f"open: {p['url']}"]
    return "\n".join(L)


def _wait(url: str, secs: float) -> bool:
    t0 = time.time()
    while time.time() - t0 < secs:
        if _up(url, 1.0) is not None:
            return True
        time.sleep(0.5)
    return False


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="just voice-table")
    ap.add_argument("--dev", action="store_true", help="dev table: nothing is saved to the story")
    ap.add_argument("--dry-run", action="store_true", help="print the env and commands; start nothing")
    ap.add_argument("--campaign")
    ap.add_argument("--port", type=int, default=8750)
    ap.add_argument("--opencode-port", type=int, default=8752)
    ap.add_argument("--mcp-port", type=int, default=8771)
    ap.add_argument("--dashboard-port", type=int, default=8777)
    ap.add_argument("--avis-port", type=int, default=8760)
    ap.add_argument("--avis-tts-port", type=int, default=8742)
    ap.add_argument("--open", action="store_true", help="open the browser")
    a = ap.parse_args(argv)
    p = plan(a)
    if a.dry_run:
        print(dry_run_text(p))
        return 0
    for w in p["warnings"]:
        print(f"warning: {w}", file=sys.stderr)
    if not p["campaign"]:
        return 2
    p["run"].mkdir(parents=True, exist_ok=True)  # raw-io: runtime dir
    media = Path(p["env_advisory"]["ADVISORY_MEDIA_DIRS"].split("=", 1)[1])
    media.mkdir(parents=True, exist_ok=True)  # advisory checks that the media dir exists  # raw-io: media bytes dir
    (p["run"] / "empty.env").write_text("", encoding="utf-8")  # raw-io: runtime config
    p["overlay"].write_text(json.dumps(p["overlay_json"], indent=2) + "\n", encoding="utf-8")  # raw-io: runtime config
    procs: list[subprocess.Popen] = []

    def stop(*_a) -> None:
        for pr in reversed(procs):
            if pr.poll() is None:
                try:
                    os.killpg(pr.pid, signal.SIGTERM)
                except OSError:
                    pass
        for pr in procs:
            try:
                pr.wait(timeout=10)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(pr.pid, signal.SIGKILL)
                except OSError:
                    pass

    logs = p["data"] / "logs"
    logs.mkdir(parents=True, exist_ok=True)  # raw-io: runtime logs
    try:
        procs.append(subprocess.Popen(p["cmd_service"], cwd=str(BLADES), env={**os.environ, **p["env_service"]},
                                      stdout=open(logs / "game-service.log", "ab"), stderr=subprocess.STDOUT,  # raw-io: runtime log
                                      start_new_session=True))
        if not _wait(p["mcp_url"] + "/health", 20):
            print(f"game service did not come up; see {logs / 'game-service.log'}", file=sys.stderr)
            stop()
            return 1
        procs.append(subprocess.Popen(p["cmd_advisory"], cwd=str(p["advisory_root"]),
                                      env={**os.environ, **p["env_advisory"]},
                                      stdout=open(logs / "advisory.log", "ab"), stderr=subprocess.STDOUT,  # raw-io: runtime log
                                      start_new_session=True))
        print(f"voice table ({'DEV: nothing saved' if a.dev else 'PLAY: saved to the story'}), campaign "
              f"{p['campaign']}: {p['url']}   (logs: {logs}; Ctrl-C stops it)")
        if a.open:
            import webbrowser

            webbrowser.open(p["url"])
        signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
        while all(pr.poll() is None for pr in procs):
            time.sleep(1)
        dead = [pr for pr in procs if pr.poll() is not None]
        print(f"stopped: {' '.join(map(str, dead[0].args[:3]))} exited ({dead[0].returncode}); see {logs}",
              file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        stop()


if __name__ == "__main__":
    sys.exit(main())
