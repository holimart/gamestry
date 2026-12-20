"""`just voice-table [--dev] [--dry-run]`: start the voice table (contract C3).

    game service  blades-mcp service: MCP over HTTP (:8771/mcp) + turn webhook + media watcher + dashboard (:8777)
    advisory      an advisory instance specialised for the game (:8750, opencode :8752, AUTH_MODE=dev,
                  data in <repo>/.voice/advisory (outside the workspace), workspace table/, agent gm, book view, the dashboard as a side panel)

Preflight is warn-only. Ctrl-C stops what this started. --dry-run prints the env and commands, starts nothing.

--deploy: the production profile (https://glt.artisens.eu behind Cloudflare Access; systemd units from
harness/install-systemd.sh run `--deploy --run service|advisory`, one component each, in the foreground):
AUTH_MODE=cf with CF_ACCESS_TEAM_DOMAIN + ALLOWED_EMAIL(S) read (only those keys) from $ADVISORY_ROOT/.env,
CF_ACCESS_AUD + the persistent ADVISORY_SERVICE_TOKEN / ADVISORY_TURN_WEBHOOK_TOKEN from $GAMESTRY_ENV_FILE
(default ~/.config/gamestry/env, 0600; `--deploy --init-env` writes the tokens once), NODE_ENV=production, BLADES_PLAY=1,
the dashboard panel at https://$GLT_DASH_DOMAIN (default glt-dash.artisens.eu), avis speech (XTTS, Piper fallback).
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
SECRET_KEYS = ("ANTHROPIC_API_KEY", "ADVISORY_SERVICE_TOKEN", "ADVISORY_TURN_WEBHOOK_TOKEN", "CF_ACCESS_AUD")
DEPLOY_TOKENS = ("ADVISORY_SERVICE_TOKEN", "ADVISORY_TURN_WEBHOOK_TOKEN")
GLT_DOMAIN, GLT_DASH_DOMAIN = "glt.artisens.eu", "glt-dash.artisens.eu"
DEFAULT_MODEL = "anthropic/claude-opus-5-5"
# the narrator (spoken progress while the GM works) must use a provider we have a key for: Anthropic only
NARRATOR_MODEL = "anthropic/claude-haiku-5-5"
NARRATOR_FALLBACK_MODEL = "anthropic/claude-sonnet-5-5"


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


def env_file(environ: dict | None = None) -> Path:
    env = os.environ if environ is None else environ
    return Path(env.get("GAMESTRY_ENV_FILE") or Path(env.get("HOME") or Path.home()) / ".config" / "gamestry" / "env")


def upsert_env(path: Path, updates: dict) -> list[str]:
    """Set KEY=value lines in a dotenv file (other lines kept), atomically, mode 0600 (dir 0700). Returns the keys
    written. Values are never printed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)  # raw-io: deploy env file dir
    try:
        lines = path.read_text(encoding="utf-8").splitlines()  # raw-io: deploy env file
    except OSError:
        lines = []
    todo = dict(updates)
    out = []
    for line in lines:
        k = line.strip().removeprefix("export ").split("=", 1)[0].strip()
        if k in todo:
            out.append(f"{k}={todo.pop(k)}")
        else:
            out.append(line)
    out += [f"{k}={v}" for k, v in todo.items()]
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)  # raw-io: deploy env file
    return list(updates)


def init_deploy_env(environ: dict | None = None) -> tuple[Path, list[str]]:
    """Generate the persistent service + webhook tokens once (kept when present). Returns (file, keys written)."""
    path = env_file(environ)
    missing = {k: secrets.token_hex(24) for k in DEPLOY_TOKENS if not read_env_var(path, k)}
    if missing or not path.exists():
        upsert_env(path, missing)
    os.chmod(path, 0o600)
    return path, list(missing)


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
    from . import tablelock

    held = tablelock.conflict("voice-table", camp, tablelock.lock_dir(env0))
    if held:
        warn.append(f"{tablelock.message(held)}: two tables would write the same story")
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

    deploy = bool(getattr(args, "deploy", False))
    dep: dict = {}
    if deploy:
        if args.dev:
            warn.append("--deploy is a play table: --dev is ignored")
            args.dev = False
        gfile = env_file(env0)
        dep = {"file": gfile, "dash": env0.get("GLT_DASH_DOMAIN") or read_env_var(gfile, "GLT_DASH_DOMAIN")
               or GLT_DASH_DOMAIN, "domain": env0.get("GLT_DOMAIN") or read_env_var(gfile, "GLT_DOMAIN") or GLT_DOMAIN}
        team = read_env_var(adv / ".env", "CF_ACCESS_TEAM_DOMAIN")
        emails = read_env_var(adv / ".env", "ALLOWED_EMAILS") or read_env_var(adv / ".env", "ALLOWED_EMAIL") or ""
        emails = ",".join(e.strip() for e in emails.split(",") if e.strip())
        aud = read_env_var(gfile, "CF_ACCESS_AUD")
        toks = {k: read_env_var(gfile, k) for k in DEPLOY_TOKENS}
        if not gfile.exists():
            warn.append(f"{gfile} missing: run `just deploy-cf` (CF_ACCESS_AUD, TUNNEL_TOKEN) and `just deploy-units`")
        if not team:
            warn.append(f"CF_ACCESS_TEAM_DOMAIN missing in {adv / '.env'}")
        if not emails:
            warn.append(f"ALLOWED_EMAILS / ALLOWED_EMAIL missing in {adv / '.env'}")
        if not aud:
            warn.append(f"CF_ACCESS_AUD missing in {gfile}: run `just deploy-cf`")
        for k, v in toks.items():
            if not v:
                warn.append(f"{k} missing in {gfile}: `just deploy-units` (or --deploy --init-env) writes it once")
        dep.update(team=team, emails=emails, aud=aud, toks=toks)

    # ---- env
    if deploy:
        svc_tok, hook_tok = dep["toks"]["ADVISORY_SERVICE_TOKEN"] or "", dep["toks"]["ADVISORY_TURN_WEBHOOK_TOKEN"] or ""
    else:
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
        "BLADES_AUTO_MUSIC": env0.get("BLADES_AUTO_MUSIC", "1"),  # music cue at score / downtime start
        "BLADES_SPEECH_HOLD": env0.get("BLADES_SPEECH_HOLD", "180"),  # avis: GPU jobs wait for the turn's speech
        "BLADES_SPEECH_HOLD_END": env0.get("BLADES_SPEECH_HOLD_END", "synth"),  # with TTS_LOOKAHEAD: release soon after the turn
        "BLADES_MUSIC_COMPOSER": env0.get("BLADES_MUSIC_COMPOSER", "1"),  # music prompts from the story (composer.py)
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
        # book view: a small portrait at a character's first mention on a page (approved portraits only)
        "ADVISORY_ENTITY_INDEX_URL": f"{mcp_url}/entities",
        "ADVISORY_TURN_WEBHOOK": f"{mcp_url}/turn",
        "ADVISORY_TURN_WEBHOOK_TOKEN": hook_tok,
        "ADVISORY_SERVICE_TOKEN": svc_tok,
        "ADVISORY_SERVICE_EMAIL": dev_email,
        "UI_VIEW": "book",
        "ADVISORY_SESSION_IMPORT": "1",  # `just app-history import` seeds a conversation with the story so far (C6)
        "ADVISORY_MODEL": env0.get("VOICE_TABLE_MODEL", DEFAULT_MODEL),
        "NARRATOR_MODEL": env0.get("VOICE_TABLE_NARRATOR_MODEL", NARRATOR_MODEL),
        "NARRATOR_FALLBACK_MODEL": env0.get("VOICE_TABLE_NARRATOR_FALLBACK_MODEL", NARRATOR_FALLBACK_MODEL),
        # read the GM text aloud exactly as printed (paragraph by paragraph), never an LLM summary of it
        "NARRATOR_FINAL": env0.get("VOICE_TABLE_NARRATOR_FINAL", "chunked_full"),
        "NARRATOR_LEVEL": "final_only", "NARRATOR_THINKING": "off", "NARRATOR_TOOLS": "off",
        # the table talks freely: speech is collected as a draft and sent only on "Send now"; talk while the GM works queues
        "FLOW_SEND_MODE": env0.get("VOICE_TABLE_SEND_MODE", "manual"), "FLOW_INTERRUPT": "queue",
        "TTS_LOOKAHEAD": "50",  # synthesise whole replies ahead: XTTS goes idle while the reply plays, pictures render
        # speech text cleanup in avis (avis/speechtext.py): blades_mcp/voice/speech/blades.json extends advisory's
        # default profile; dice lines, n/9 stress, arrows and recaps are said short. Empty = advisory's local cleanup.
        "TTS_TEXT_PROFILE": env0.get("VOICE_TABLE_TEXT_PROFILE", "blades"),
        "TTS_TEXT_PROFILE_DIRS": str(VOICE / "speech"),
        "TTS_TABLES": env0.get("VOICE_TABLE_TABLES", "first_cell"),  # the burger menu changes it live (tts.tables)
        "UI_VOICE_MODES": "onoff",  # speech Off / On only: the advisory mode presets would override the settings above
        "OPENCODE_BIN": oc,
    }
    if deploy:
        svc_email = dep["emails"].split(",")[0].lower() if dep["emails"] else ""
        for k in ("DEV_EMAIL",):
            env_adv.pop(k, None)
        env_adv.update({
            "AUTH_MODE": "cf", "NODE_ENV": "production",
            "CF_ACCESS_TEAM_DOMAIN": dep["team"] or "", "ALLOWED_EMAILS": dep["emails"],
            "CF_ACCESS_AUD": dep["aud"] or "", "ADVISORY_SERVICE_EMAIL": svc_email,
            "ADVISORY_PANELS": json.dumps([{"id": "dashboard", "title": "Dashboard", "url": f"https://{dep['dash']}",
                                            "openInNewTab": True}]),
        })
        env_service["BLADES_DASHBOARD_FRAME_ANCESTORS"] = f"'self' https://{dep['domain']}"
        tts_up = True  # avis speech: started by avis-serve.service (ordered before us); Piper covers a gap
    if key:
        env_adv["ANTHROPIC_API_KEY"] = key
        env_service["ANTHROPIC_API_KEY"] = key  # the music composer (claude-haiku); never printed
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
    node = env0.get("NODE_BIN") or (shutil.which("node", path=env0.get("PATH")) if deploy else None) or "node"
    cmd_adv = [node, str(adv / "server" / "index.js")]
    return {"advisory_root": adv, "avis_root": avis, "campaign": camp, "data": data, "run": run,
            "overlay": overlay, "overlay_json": overlay_json, "env_service": env_service, "env_advisory": env_adv,
            "cmd_service": cmd_service, "cmd_advisory": cmd_adv, "warnings": warn, "key_source": key_src,
            "url": f"https://{dep['domain']}/" if deploy else f"http://127.0.0.1:{args.port}/", "mcp_url": mcp_url,
            "deploy": deploy, "env_file": dep.get("file")}


def shown(env: dict, key_source: str = "env", deploy: bool = False) -> dict:
    out = {}
    for k, v in env.items():
        if k == "ANTHROPIC_API_KEY":
            out[k] = "<set from advisory .env>" if key_source == "advisory .env" else "<set from environment>"
        elif k in SECRET_KEYS:
            out[k] = ("<set>" if v else "<missing>") if deploy else "<random token>"
        else:
            out[k] = v
    if "ANTHROPIC_API_KEY" not in env and "AUTH_MODE" in env:
        out["ANTHROPIC_API_KEY"] = "<missing>"
    return out


def dry_run_text(p: dict) -> str:
    dep = p.get("deploy", False)
    L = ["voice table" + (" DEPLOY profile" if dep else "") + " (dry run: nothing started)",
         f"campaign: {p['campaign'] or '?'}    advisory: {p['advisory_root']}    avis: {p['avis_root']}", ""]
    L += [f"warning: {w}" for w in p["warnings"]]
    L += ["", "# game service (cwd blades_mcp/)"]
    if dep:
        L.append(f"env file: {p['env_file']}")
    L += [f"{k}={v}" for k, v in shown(p["env_service"], p["key_source"], deploy=dep).items()]
    L += [" ".join(p["cmd_service"]), "", f"# advisory (cwd {p['advisory_root']})"]
    L += [f"{k}={v}" for k, v in shown(p["env_advisory"], p["key_source"], deploy=dep).items()]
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
    ap.add_argument("--deploy", action="store_true", help="production profile (Cloudflare Access, systemd units)")
    ap.add_argument("--run", choices=("service", "advisory"),
                    help="run ONE component in the foreground (exec; for the systemd units)")
    ap.add_argument("--init-env", action="store_true",
                    help="with --deploy: write the persistent service/webhook tokens to the env file once, then exit")
    a = ap.parse_args(argv)
    if a.init_env:
        if not a.deploy:
            ap.error("--init-env needs --deploy")
        path, written = init_deploy_env()
        print(f"{path}: {', '.join(written) + ' written' if written else 'tokens already present'} (values not shown)")
        return 0
    p = plan(a, probe=not a.run)  # a unit runs one component: the other's port is busy by design
    if a.dry_run:
        print(dry_run_text(p))
        return 0
    for w in p["warnings"]:
        print(f"warning: {w}", file=sys.stderr)
    if not p["campaign"]:
        return 2
    if p["deploy"]:
        need = [k for k, v in (("CF_ACCESS_TEAM_DOMAIN", p["env_advisory"]["CF_ACCESS_TEAM_DOMAIN"]),
                               ("ALLOWED_EMAILS", p["env_advisory"]["ALLOWED_EMAILS"]),
                               ("CF_ACCESS_AUD", p["env_advisory"]["CF_ACCESS_AUD"]),
                               ("ADVISORY_SERVICE_TOKEN", p["env_service"]["ADVISORY_SERVICE_TOKEN"]),
                               ("ADVISORY_TURN_WEBHOOK_TOKEN", p["env_service"]["ADVISORY_TURN_WEBHOOK_TOKEN"])) if not v]
        if need:
            print(f"deploy profile incomplete, missing: {', '.join(need)} (see the warnings)", file=sys.stderr)
            return 2
    p["run"].mkdir(parents=True, exist_ok=True)  # raw-io: runtime dir
    media = Path(p["env_advisory"]["ADVISORY_MEDIA_DIRS"].split("=", 1)[1])
    media.mkdir(parents=True, exist_ok=True)  # advisory checks that the media dir exists  # raw-io: media bytes dir
    (p["run"] / "empty.env").write_text("", encoding="utf-8")  # raw-io: runtime config
    p["overlay"].write_text(json.dumps(p["overlay_json"], indent=2) + "\n", encoding="utf-8")  # raw-io: runtime config
    if a.run:  # one component, in the foreground (systemd): exec, so signals and the exit code are its own
        cmd, cwd, env = ((p["cmd_service"], BLADES, p["env_service"]) if a.run == "service"
                         else (p["cmd_advisory"], p["advisory_root"], p["env_advisory"]))
        os.chdir(cwd)
        os.execvpe(cmd[0], cmd, {**os.environ, **env})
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
