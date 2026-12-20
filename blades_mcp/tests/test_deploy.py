"""The deployed voice table (https://glt.artisens.eu): the launcher's --deploy profile, the persistent tokens, the
campaign lock (voice table vs Claude Code play session), the systemd units, the deploy recipes. Nothing here talks to
Cloudflare or systemd: fake env files, a fake systemctl, a fake advisory, tmp dirs; no reserved port is bound."""
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from blades_mcp import tablelock
from blades_mcp import voicetable as vt
from blades_mcp.dice import Dice
from blades_mcp.importer import import_seed
from blades_mcp.store import CampaignStore

ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "harness"
PY = sys.executable
AUD, SVC, HOOK = "FAKE-AUD-0001", "s" * 48, "h" * 48


def _args(**kw):
    d = dict(dev=False, campaign=None, port=8750, opencode_port=8752, mcp_port=8771, dashboard_port=8777,
             avis_port=8760, avis_tts_port=8742, deploy=True)
    d.update(kw)
    return SimpleNamespace(**d)


@pytest.fixture
def dep(tmp_path, monkeypatch):
    for v in ("BLADES_CAMPAIGN", "ADVISORY_SERVICE_TOKEN", "ADVISORY_TURN_WEBHOOK_TOKEN", "GLT_DOMAIN",
              "GLT_DASH_DOMAIN", "ANTHROPIC_API_KEY", "GAMESTRY_ENV_FILE"):
        monkeypatch.delenv(v, raising=False)
    store = CampaignStore(tmp_path / "table" / "campaigns", dice=Dice(seed=3))
    import_seed(store, "lantern_tide", name="lt")
    adv = tmp_path / "advisory"
    (adv / "server").mkdir(parents=True)
    (adv / "server" / "index.js").write_text("")
    (adv / ".env").write_text("AUTH_MODE=cf\nPORT=8730\nCF_ACCESS_TEAM_DOMAIN=team-x\nCF_ACCESS_AUD=PROD-AUD\n"
                              "ALLOWED_EMAILS=GM@example.test, two@example.test\nCLOUDFLARE_API_TOKEN=CF-SECRET\n"
                              "ANTHROPIC_API_KEY=sk-ant-SECRET\nADVISORY_DATA_DIR=/prod/data\n")
    genv = tmp_path / "home" / ".config" / "gamestry" / "env"
    env = {"ADVISORY_ROOT": str(adv), "AVIS_ROOT": str(tmp_path / "avis"), "PATH": os.environ["PATH"],
           "HOME": str(tmp_path / "home"), "BLADES_CAMPAIGNS_DIR": str(tmp_path / "table" / "campaigns"),
           "BLADES_LOCK_DIR": str(tmp_path / "locks")}
    monkeypatch.setenv("BLADES_LOCK_DIR", str(tmp_path / "locks"))
    return SimpleNamespace(tmp=tmp_path, adv=adv, genv=genv, env=env, store=store)


def _write_genv(dep, **extra):
    dep.genv.parent.mkdir(parents=True, exist_ok=True)
    body = {"CF_ACCOUNT_ID": "acct", "TUNNEL_TOKEN": "TUN-SECRET", "CF_ACCESS_AUD": AUD,
            "ADVISORY_SERVICE_TOKEN": SVC, "ADVISORY_TURN_WEBHOOK_TOKEN": HOOK, **extra}
    dep.genv.write_text("".join(f"{k}={v}\n" for k, v in body.items()))
    dep.genv.chmod(0o600)


# ------------------------------------------------------------------ the deploy profile
def test_deploy_profile_env(dep):
    _write_genv(dep)
    p = vt.plan(_args(dev=True), dep.env, probe=False)  # --dev is ignored: a deployed table is a play table
    ea, es = p["env_advisory"], p["env_service"]
    assert ea["AUTH_MODE"] == "cf" and ea["NODE_ENV"] == "production" and "DEV_EMAIL" not in ea
    assert ea["CF_ACCESS_TEAM_DOMAIN"] == "team-x" and ea["ALLOWED_EMAILS"] == "GM@example.test,two@example.test"
    assert ea["CF_ACCESS_AUD"] == AUD  # the glt app's AUD, never advisory's own
    assert ea["ADVISORY_SERVICE_EMAIL"] == "gm@example.test"
    assert ea["ADVISORY_SERVICE_TOKEN"] == es["ADVISORY_SERVICE_TOKEN"] == SVC
    assert ea["ADVISORY_TURN_WEBHOOK_TOKEN"] == es["ADVISORY_TURN_WEBHOOK_TOKEN"] == HOOK
    assert es["BLADES_PLAY"] == "1" and "--dev" not in p["cmd_service"]
    assert ea["ANTHROPIC_API_KEY"] == "sk-ant-SECRET"
    # only those keys of the advisory .env: no production port, data dir or Cloudflare token
    assert ea["PORT"] == "8750" and ea["OPENCODE_PORT"] == "8752"
    assert ea["ADVISORY_DATA_DIR"] == str(vt.REPO / ".voice" / "advisory")
    assert "CLOUDFLARE_API_TOKEN" not in ea and "TUNNEL_TOKEN" not in ea and "TUNNEL_TOKEN" not in es
    assert ea["DOTENV_CONFIG_PATH"].endswith("empty.env")
    assert json.loads(ea["ADVISORY_PANELS"]) == [{"id": "dashboard", "title": "Dashboard",
                                                  "url": "https://glt-dash.artisens.eu", "openInNewTab": True}]
    assert es["BLADES_DASHBOARD_FRAME_ANCESTORS"] == "'self' https://glt.artisens.eu"
    assert ea["TTS_ENGINE"] == "xtts" and ea["TTS_SIDECAR_PORT"] == "8742" and ea["TTS_FALLBACK_ENGINE"] == "piper"
    assert ea["UI_VIEW"] == "book" and ea["ADVISORY_AGENT"] == "gm" and ea["ADVISORY_MODEL"].endswith("opus-5-5")
    assert ea["ADVISORY_TURN_WEBHOOK"] == "http://127.0.0.1:8771/turn" and ea["ADVISORY_WORKSPACE_DIR"].endswith("/table")
    assert ea["ADVISORY_ENTITY_INDEX_URL"] == "http://127.0.0.1:8771/entities"  # book-view portraits, loopback
    assert p["url"] == "https://glt.artisens.eu/" and not p["warnings"][:0]
    assert not [w for w in p["warnings"] if "missing" in w]
    # the dashboard binds loopback only (the service default; nothing passes --host)
    assert "--host" not in p["cmd_service"]
    # configurable domains
    p2 = vt.plan(_args(), {**dep.env, "GLT_DOMAIN": "x.example", "GLT_DASH_DOMAIN": "xd.example"}, probe=False)
    assert json.loads(p2["env_advisory"]["ADVISORY_PANELS"])[0]["url"] == "https://xd.example"
    assert p2["env_service"]["BLADES_DASHBOARD_FRAME_ANCESTORS"] == "'self' https://x.example"


def test_deploy_dry_run_hides_every_secret(dep):
    _write_genv(dep)
    text = vt.dry_run_text(vt.plan(_args(), dep.env, probe=False))
    for secret in (AUD, SVC, HOOK, "TUN-SECRET", "CF-SECRET", "sk-ant-SECRET", "PROD-AUD"):
        assert secret not in text
    assert "CF_ACCESS_AUD=<set>" in text and "ADVISORY_SERVICE_TOKEN=<set>" in text and "DEPLOY profile" in text
    dep.genv.write_text("")
    text = vt.dry_run_text(p := vt.plan(_args(), dep.env, probe=False))
    assert "CF_ACCESS_AUD=<missing>" in text and "ADVISORY_TURN_WEBHOOK_TOKEN=<missing>" in text
    assert any("deploy-cf" in w for w in p["warnings"])


def test_init_env_writes_tokens_once_0600_and_keeps_other_lines(dep):
    dep.genv.parent.mkdir(parents=True)
    dep.genv.write_text("# from cloudflare-setup\nTUNNEL_TOKEN=TUN-SECRET\nCF_ACCESS_AUD=AUD1\n")
    path, written = vt.init_deploy_env(dep.env)
    assert path == dep.genv and sorted(written) == ["ADVISORY_SERVICE_TOKEN", "ADVISORY_TURN_WEBHOOK_TOKEN"]
    assert stat.S_IMODE(dep.genv.stat().st_mode) == 0o600
    first = dep.genv.read_text()
    assert first.startswith("# from cloudflare-setup\nTUNNEL_TOKEN=TUN-SECRET\nCF_ACCESS_AUD=AUD1\n")
    tok = vt.read_env_var(dep.genv, "ADVISORY_SERVICE_TOKEN")
    assert tok and len(tok) >= 32 and tok != vt.read_env_var(dep.genv, "ADVISORY_TURN_WEBHOOK_TOKEN")
    assert vt.init_deploy_env(dep.env)[1] == [] and dep.genv.read_text() == first  # persistent


def test_init_env_cli_prints_no_values(dep, capsys, monkeypatch):
    monkeypatch.setenv("GAMESTRY_ENV_FILE", str(dep.genv))
    assert vt.main(["--deploy", "--init-env"]) == 0
    out = capsys.readouterr().out
    assert "ADVISORY_SERVICE_TOKEN" in out and vt.read_env_var(dep.genv, "ADVISORY_SERVICE_TOKEN") not in out


def test_run_component_execs_with_the_deploy_env(dep, monkeypatch):
    for k, v in dep.env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("GAMESTRY_ENV_FILE", str(dep.genv))
    monkeypatch.setattr(vt.subprocess, "Popen", lambda *a, **k: pytest.fail("--run must exec, not spawn"))
    seen = {}
    monkeypatch.setattr(vt.os, "chdir", lambda d: seen.setdefault("cwd", Path(d)))
    class Execd(Exception):
        pass

    def fake_exec(f, argv, env):
        seen.update(argv=argv, env=env)
        raise Execd  # a real exec never returns

    monkeypatch.setattr(vt.os, "execvpe", fake_exec)
    monkeypatch.setattr(vt, "REPO", dep.tmp)  # runtime files (.voice/run) go to tmp
    monkeypatch.setattr(vt, "BLADES", dep.tmp / "blades_mcp")
    # incomplete: refuses (exit 2), execs nothing
    assert vt.main(["--deploy", "--run", "advisory", "--campaign", "lt"]) == 2 and not seen
    _write_genv(dep)
    with pytest.raises(Execd):
        vt.main(["--deploy", "--run", "advisory", "--campaign", "lt"])
    assert seen["cwd"] == dep.adv and seen["argv"][-1] == str(dep.adv / "server" / "index.js")
    assert seen["env"]["AUTH_MODE"] == "cf" and seen["env"]["CF_ACCESS_AUD"] == AUD
    seen.clear()
    with pytest.raises(Execd):
        vt.main(["--deploy", "--run", "service", "--campaign", "lt"])
    assert seen["argv"][1:4] == ["-m", "blades_mcp.cli", "service"] and seen["env"]["BLADES_PLAY"] == "1"
    assert (dep.tmp / ".voice" / "run" / "opencode-overlay-blades.json").exists()


# ------------------------------------------------------------------ the campaign lock
def _dead_pid() -> int:
    p = subprocess.Popen([PY, "-c", "pass"])
    p.wait()
    return p.pid


def test_lock_conflict_stale_and_release(tmp_path):
    d = tmp_path / "locks"
    assert tablelock.conflict("claude-play", "lt", d) is None
    assert tablelock.hold("voice-table", "lt", os.getpid(), d) is None
    other = tablelock.conflict("claude-play", "lt", d)
    assert other and other["holder"] == "voice-table" and "voice table" in tablelock.message(other)
    assert tablelock.conflict("claude-play", None, d)  # unknown campaign: any live lock counts
    assert tablelock.conflict("claude-play", "other", d) is None
    assert tablelock.conflict("voice-table", "lt", d) is None  # its own kind is no conflict
    tablelock.release("lt", os.getpid() + 1, d)  # not ours: kept
    assert (d / "lt.lock").exists()
    tablelock.release("lt", os.getpid(), d)
    assert not (d / "lt.lock").exists()
    # a dead holder, or a reused pid (start time differs), is stale
    tablelock.hold("voice-table", "lt", _dead_pid(), d)
    assert tablelock.conflict("claude-play", "lt", d) is None
    info = json.loads((d / "lt.lock").read_text())
    info.update(pid=os.getpid(), start="1")
    (d / "lt.lock").write_text(json.dumps(info))
    assert tablelock.conflict("claude-play", "lt", d) is None


def _lockcli(args, tmp_path, **env):
    e = {**os.environ, "BLADES_LOCK_DIR": str(tmp_path / "locks"), "BLADES_CAMPAIGN": "lt", **env}
    return subprocess.run([PY, "-m", "blades_mcp.tablelock", *args], env=e, capture_output=True, text=True)


def test_lock_cli_guard(tmp_path):
    holder = subprocess.Popen([PY, "-c", "import time; time.sleep(60)"])
    try:
        tablelock.hold("voice-table", "lt", holder.pid, tmp_path / "locks")
        r = _lockcli(["guard", "claude-play", "--pid", str(os.getpid())], tmp_path)
        assert r.returncode == 3 and "refused" in r.stderr and "voice table" in r.stderr
        assert json.loads((tmp_path / "locks" / "lt.lock").read_text())["holder"] == "voice-table"  # not taken
        r = _lockcli(["guard", "voice-table", "--warn"], tmp_path)
        assert r.returncode == 0
        assert "voice table" in _lockcli(["status"], tmp_path).stdout
    finally:
        holder.kill()
        holder.wait()
    r = _lockcli(["guard", "claude-play", "--pid", str(os.getpid())], tmp_path)
    assert r.returncode == 0 and json.loads((tmp_path / "locks" / "lt.lock").read_text())["holder"] == "claude-play"


def test_voice_table_preflight_warns_about_a_play_session(dep):
    _write_genv(dep)
    tablelock.hold("claude-play", "lt", os.getpid(), dep.tmp / "locks")
    p = vt.plan(_args(), dep.env, probe=False)
    assert any("Claude Code play session" in w for w in p["warnings"])
    p = vt.plan(_args(deploy=False), dep.env, probe=False)  # the dev launcher warns too
    assert any("Claude Code play session" in w for w in p["warnings"])


JUST = shutil.which("just")


def _justfile(tmp_path, *parts) -> Path:
    jf = tmp_path / "justfile"
    jf.write_text("".join(f"import '{HARNESS / p}'\n" for p in parts))
    return jf


@pytest.mark.skipif(not JUST, reason="just not installed")
def test_just_play_refused_while_the_voice_table_holds_the_campaign(dep):
    bin_ = dep.tmp / "bin"
    bin_.mkdir()
    marker = dep.tmp / "claude-ran"
    (bin_ / "claude").write_text(f"#!/bin/sh\necho ran > {marker}\n")
    (bin_ / "claude").chmod(0o755)
    jf = _justfile(dep.tmp, "play.just")
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "BLADES_LOCK_DIR": str(dep.tmp / "locks"),
           "BLADES_CAMPAIGNS_DIR": str(dep.tmp / "table" / "campaigns")}
    env.pop("BLADES_CAMPAIGN", None)
    holder = subprocess.Popen([PY, "-c", "import time; time.sleep(60)"])
    try:
        tablelock.hold("voice-table", "lt", holder.pid, dep.tmp / "locks")
        r = subprocess.run([JUST, "-f", str(jf), "-d", str(dep.tmp), "play"], env=env, capture_output=True, text=True)
        assert r.returncode != 0 and "refused" in r.stderr and not marker.exists()
    finally:
        holder.kill()
        holder.wait()
    # (the allowed path starts a dashboard on :8777, so it is covered by test_lock_cli_guard instead)
    assert "guard claude-play --pid $$ || exit 1 ;" in (HARNESS / "play.just").read_text()
    assert "guard claude-play --pid $$ || exit 1" in (HARNESS / "resume.sh").read_text()


# ------------------------------------------------------------------ systemd units
def _install(tmp_path, *args, **env):
    e = {"PATH": os.environ["PATH"], "HOME": str(tmp_path / "home"),
         "GAMESTRY_SYSTEMD_DIR": str(tmp_path / "units"), **env}
    return subprocess.run(["bash", str(HARNESS / "install-systemd.sh"), *args], env=e, capture_output=True, text=True)


def test_units_dry_run_writes_nothing_and_never_carries_secrets(dep):
    _write_genv(dep)
    r = _install(dep.tmp, "--dry-run", ADVISORY_ROOT=str(dep.adv), GAMESTRY_ENV_FILE=str(dep.genv),
                 NODE_BIN="/opt/node/bin/node", CLOUDFLARED_BIN="/opt/cf/cloudflared")
    assert r.returncode == 0, r.stderr
    out = r.stdout
    assert not (dep.tmp / "units").exists()
    for u in ("gamestry-game", "gamestry-advisory", "gamestry-cloudflared"):
        assert f"{u}.service (dry run" in out
    for secret in (AUD, SVC, HOOK, "TUN-SECRET"):
        assert secret not in out
    game, adv, cfd = out.split("# ---- ")[1:4]
    assert "--deploy --run service" in game and "RequiresMountsFor=/mnt/work4t" in game
    assert "After=network.target avis-serve.service" in game and "Restart=always" in game
    assert "Requires=gamestry-game.service" in adv and "After=gamestry-game.service avis-serve.service" in adv
    assert "--deploy --run advisory" in adv and "NODE_BIN=/opt/node/bin/node" in adv
    assert f"WorkingDirectory={dep.adv}" in adv
    assert f"EnvironmentFile={dep.genv}" in cfd and "/opt/cf/cloudflared tunnel --no-autoupdate run" in cfd
    assert "TUNNEL_TOKEN" not in cfd  # from the env file, never on argv
    assert "EnvironmentFile" not in game and "EnvironmentFile" not in adv  # the tunnel token stays with cloudflared
    assert "0.0.0.0" not in out and "--host" not in out


def test_units_apply_preflight_then_write_and_enable(dep):
    bin_ = dep.tmp / "bin"
    bin_.mkdir()
    for name in ("node", "cloudflared"):
        (bin_ / name).write_text("#!/bin/sh\n")
        (bin_ / name).chmod(0o755)
    calls = dep.tmp / "systemctl.calls"
    (bin_ / "fake-systemctl").write_text(f"#!/bin/sh\necho \"$@\" >> {calls}\n")
    (bin_ / "fake-systemctl").chmod(0o755)
    env = dict(ADVISORY_ROOT=str(dep.adv), GAMESTRY_ENV_FILE=str(dep.genv), NODE_BIN=str(bin_ / "node"),
               CLOUDFLARED_BIN=str(bin_ / "cloudflared"), SYSTEMCTL=str(bin_ / "fake-systemctl"),
               BLADES_LOCK_DIR=str(dep.tmp / "locks"))
    r = _install(dep.tmp, "--apply", **env)
    assert r.returncode == 1 and "missing" in r.stderr and not (dep.tmp / "units").exists()
    _write_genv(dep, ADVISORY_SERVICE_TOKEN="", ADVISORY_TURN_WEBHOOK_TOKEN="")
    dep.genv.chmod(0o644)
    r = _install(dep.tmp, "--apply", **env)
    assert r.returncode == 1 and "0600" in r.stderr and not calls.exists()
    dep.genv.chmod(0o600)
    r = _install(dep.tmp, "--apply", **env)
    assert r.returncode == 0, r.stderr
    assert sorted(p.name for p in (dep.tmp / "units").iterdir()) == [
        "gamestry-advisory.service", "gamestry-cloudflared.service", "gamestry-game.service"]
    assert calls.read_text().splitlines() == [
        "--user daemon-reload", "--user enable --now gamestry-game.service",
        "--user enable --now gamestry-advisory.service", "--user enable --now gamestry-cloudflared.service"]
    assert vt.read_env_var(dep.genv, "ADVISORY_SERVICE_TOKEN") and stat.S_IMODE(dep.genv.stat().st_mode) == 0o600
    assert vt.read_env_var(dep.genv, "TUNNEL_TOKEN") == "TUN-SECRET"
    for secret in ("TUN-SECRET", AUD, vt.read_env_var(dep.genv, "ADVISORY_SERVICE_TOKEN")):
        assert secret not in r.stdout + r.stderr


def test_deploy_sh_stop_and_down_use_systemctl_user(tmp_path):
    calls = tmp_path / "calls"
    fake = tmp_path / "sc"
    fake.write_text(f"#!/bin/sh\necho \"$@\" >> {calls}\n")
    fake.chmod(0o755)
    env = {**os.environ, "SYSTEMCTL": str(fake)}
    for cmd in ("stop", "down", "restart"):
        assert subprocess.run(["bash", str(HARNESS / "deploy.sh"), cmd], env=env, capture_output=True).returncode == 0
    assert calls.read_text().splitlines() == [
        "--user stop gamestry-cloudflared.service gamestry-advisory.service gamestry-game.service",
        "--user disable --now gamestry-game.service gamestry-advisory.service gamestry-cloudflared.service",
        "--user restart gamestry-game.service gamestry-advisory.service gamestry-cloudflared.service"]
    assert subprocess.run(["bash", str(HARNESS / "deploy.sh"), "bogus"], capture_output=True).returncode == 2


# ------------------------------------------------------------------ recipes
def _cf_setup() -> Path | None:
    for c in (os.environ.get("GLT_CF_SETUP"), vt.REPO.parent / "advisory" / "scripts" / "cloudflare-setup.mjs"):
        if c and Path(c).exists() and "--extra-host" in Path(c).read_text():
            return Path(c)
    return None


def test_recipes_exist_and_table_imports_deploy():
    jf = (vt.REPO / "table" / "justfile").read_text()
    assert "blades_mcp/harness/deploy.just" in jf
    text = (HARNESS / "deploy.just").read_text()
    for r in ("deploy-plan", "deploy-cf", "deploy-units", "deploy", "deploy-health", "deploy-status", "deploy-logs",
              "deploy-restart", "deploy-stop", "deploy-down"):
        assert f"\n{r}:" in text or f"\n{r} *args:" in text or f"\n{r}: " in text, r
    assert "--extra-host \" + GLT_DASH_DOMAIN + \"=8777 --port 8750 --tunnel-name glt" in text
    assert "--apply" in text.split("\ndeploy-cf:")[1].split("\n\n")[0]
    assert "--apply" not in text.split("\ndeploy-plan:")[1].split("\n\n")[0]


@pytest.mark.skipif(not (JUST and shutil.which("node") and _cf_setup()), reason="just/node/advisory with --extra-host")
def test_just_deploy_plan_runs_offline(dep):
    jf = _justfile(dep.tmp, "play.just", "deploy.just")
    env = {"PATH": os.environ["PATH"], "HOME": str(dep.tmp / "home"), "ADVISORY_ROOT": str(dep.adv),
           "GLT_CF_SETUP": str(_cf_setup()), "GAMESTRY_ENV_FILE": str(dep.genv), "CF_ACCOUNT_ID": "acct-1"}
    r = subprocess.run([JUST, "-f", str(jf), "-d", str(dep.tmp), "deploy-plan"], env=env, capture_output=True,
                       text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    calls = json.loads(next(l for l in r.stdout.splitlines() if l.startswith("[")))
    put = next(c for c in calls if c["method"] == "PUT")
    assert put["body"]["config"]["ingress"] == [
        {"hostname": "glt.artisens.eu", "service": "http://127.0.0.1:8750"},
        {"hostname": "glt-dash.artisens.eu", "service": "http://127.0.0.1:8777"}, {"service": "http_status:404"}]
    assert [c["body"]["name"] for c in calls if c["path"].endswith("/dns_records") and c["method"] == "POST"] == [
        "glt.artisens.eu", "glt-dash.artisens.eu"]
    app = next(c for c in calls if c["path"].endswith("/access/apps") and c["method"] == "POST")["body"]
    assert app["name"] == "GLT" and [d["uri"] for d in app["destinations"]] == ["glt.artisens.eu", "glt-dash.artisens.eu"]
    assert any(c.get("body", {}).get("name") == "glt" for c in calls)
    assert "CF-SECRET" not in r.stdout + r.stderr and not dep.genv.exists()


def test_dashboard_frame_ancestors_header(dep, monkeypatch):
    import threading
    import urllib.request

    from blades_mcp import dashboard

    def headers():
        srv = dashboard.make_server(dep.store, "lt", "127.0.0.1", 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            assert srv.server_address[0] == "127.0.0.1"
            with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/") as r:
                return dict(r.headers)
        finally:
            srv.shutdown()
            srv.server_close()

    monkeypatch.delenv("BLADES_DASHBOARD_FRAME_ANCESTORS", raising=False)
    h = headers()
    assert "Content-Security-Policy" not in h and "X-Frame-Options" not in h  # unchanged default: any framer
    monkeypatch.setenv("BLADES_DASHBOARD_FRAME_ANCESTORS", "'self' https://glt.artisens.eu")
    assert headers()["Content-Security-Policy"] == "frame-ancestors 'self' https://glt.artisens.eu"
