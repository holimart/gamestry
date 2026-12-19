#!/usr/bin/env bash
# systemd USER units for the deployed voice table (https://glt.artisens.eu). usage: install-systemd.sh [--dry-run|--apply]
#   gamestry-game.service        game service: MCP :8771, dashboard :8777 (127.0.0.1 only), media watcher, turn webhook
#   gamestry-advisory.service    advisory :8750 (+ opencode :8752) with the deploy env (Requires/After the game service)
#   gamestry-cloudflared.service cloudflared tunnel run; TUNNEL_TOKEN from the env file (never on argv)
# --dry-run (default) prints the units, writes nothing. --apply: preflight, writes ~/.config/systemd/user/ only,
# generates the persistent service/webhook tokens once, daemon-reload, enable --now.
# Only the cloudflared unit reads the env file (EnvironmentFile=); the launcher reads just the keys it needs from it,
# so the tunnel token never reaches advisory or the agent.
# Overrides: GAMESTRY_ENV_FILE, GAMESTRY_SYSTEMD_DIR, ADVISORY_ROOT, NODE_BIN, CLOUDFLARED_BIN, GAMESTRY_REQUIRES_MOUNTS_FOR,
# BLADES_CAMPAIGN / BLADES_STORAGE / BLADES_DB (copied into the units when set), SYSTEMCTL (tests).
set -euo pipefail
mode=dry-run
case "${1:-}" in
  ""|--dry-run) mode=dry-run ;;
  --apply) mode=apply ;;
  -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
  *) echo "usage: $0 [--dry-run|--apply]" >&2; exit 2 ;;
esac

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
blades="$(cd "$here/.." && pwd)"
repo="$(cd "$blades/.." && pwd)"
env_file="${GAMESTRY_ENV_FILE:-$HOME/.config/gamestry/env}"
unit_dir="${GAMESTRY_SYSTEMD_DIR:-$HOME/.config/systemd/user}"
adv="${ADVISORY_ROOT:-$repo/../advisory}"
adv="$(cd "$adv" 2>/dev/null && pwd || echo "$adv")"
py="$blades/.venv/bin/python"
node_bin="${NODE_BIN:-$(command -v node || true)}"
cfd_bin="${CLOUDFLARED_BIN:-$(command -v cloudflared || true)}"
mounts="${GAMESTRY_REQUIRES_MOUNTS_FOR:-/mnt/work4t}"
systemctl_bin="${SYSTEMCTL:-systemctl}"
node_dir="$(dirname "${node_bin:-/usr/bin/node}")"
campaign_env=""
for k in BLADES_CAMPAIGN BLADES_STORAGE BLADES_DB; do  # the table's campaign + storage backend, as installed
  [ -n "${!k:-}" ] && campaign_env="$campaign_env $k=${!k}"
done

game_unit() {
cat <<UNIT
[Unit]
Description=gamestry voice table: game service (MCP :8771, dashboard :8777, media watcher, turn webhook)
RequiresMountsFor=$mounts
After=network.target avis-serve.service

[Service]
Type=simple
WorkingDirectory=$blades
Environment=PYTHONUNBUFFERED=1 GAMESTRY_ENV_FILE=$env_file ADVISORY_ROOT=$adv${campaign_env}
ExecStart=$py -m blades_mcp.voicetable --deploy --run service
Restart=always
RestartSec=3
TimeoutStopSec=20
KillMode=mixed
NoNewPrivileges=true

[Install]
WantedBy=default.target
UNIT
}

advisory_unit() {
cat <<UNIT
[Unit]
Description=gamestry voice table: advisory (:8750, opencode :8752) behind Cloudflare Access
RequiresMountsFor=$mounts
Requires=gamestry-game.service
After=gamestry-game.service avis-serve.service

[Service]
Type=simple
WorkingDirectory=$adv
Environment=GAMESTRY_ENV_FILE=$env_file ADVISORY_ROOT=$adv NODE_BIN=$node_bin PATH=$node_dir:/usr/local/bin:/usr/bin:/bin${campaign_env}
ExecStart=$py -m blades_mcp.voicetable --deploy --run advisory
Restart=always
RestartSec=3
TimeoutStopSec=15
KillMode=mixed
MemoryMax=16G

[Install]
WantedBy=default.target
UNIT
}

tunnel_unit() {
cat <<UNIT
[Unit]
Description=gamestry voice table: Cloudflare tunnel (glt)
After=gamestry-advisory.service

[Service]
EnvironmentFile=$env_file
ExecStart=$cfd_bin tunnel --no-autoupdate run
Restart=always
RestartSec=3
TimeoutStopSec=15
MemoryMax=128M
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths=$HOME/.cache/cloudflared

[Install]
WantedBy=default.target
UNIT
}

units=(gamestry-game gamestry-advisory gamestry-cloudflared)
render() {
  case "$1" in
    gamestry-game) game_unit ;;
    gamestry-advisory) advisory_unit ;;
    gamestry-cloudflared) tunnel_unit ;;
  esac
}

if [ "$mode" = dry-run ]; then
  for u in "${units[@]}"; do
    echo "# ---- $unit_dir/$u.service (dry run: not written)"
    render "$u"
    echo
  done
  echo "# --apply would: write the tokens once to $env_file (0600), write these units, daemon-reload, enable --now"
  exit 0
fi

# ---- preflight (refuse before any write)
fail() { echo "refused: $*" >&2; exit 1; }
[ -x "$py" ] || fail "no venv at $py (uv sync in $blades)"
[ -n "$node_bin" ] && [ -x "$node_bin" ] || fail "node not found (set NODE_BIN)"
[ -n "$cfd_bin" ] && [ -x "$cfd_bin" ] || fail "cloudflared not found (set CLOUDFLARED_BIN)"
[ -f "$adv/server/index.js" ] || fail "advisory not found at $adv (set ADVISORY_ROOT)"
[ -e "$env_file" ] || fail "$env_file missing: run \`just deploy-cf\` first"
[ -L "$env_file" ] && fail "$env_file is a symlink"
[ "$(stat -c %a "$env_file")" = 600 ] || fail "$env_file must be mode 0600"
grep -q '^TUNNEL_TOKEN=.' "$env_file" || fail "$env_file has no TUNNEL_TOKEN (run \`just deploy-cf\`)"
grep -q '^CF_ACCESS_AUD=.' "$env_file" || fail "$env_file has no CF_ACCESS_AUD (run \`just deploy-cf\`)"
BLADES_LOCK_DIR="${BLADES_LOCK_DIR:-}" "$py" -m blades_mcp.tablelock guard voice-table --warn || true

GAMESTRY_ENV_FILE="$env_file" "$py" -m blades_mcp.voicetable --deploy --init-env
mkdir -p "$unit_dir"
for u in "${units[@]}"; do
  render "$u" > "$unit_dir/$u.service.tmp"
  mv "$unit_dir/$u.service.tmp" "$unit_dir/$u.service"
  echo "wrote $unit_dir/$u.service"
done
"$systemctl_bin" --user daemon-reload
for u in "${units[@]}"; do
  "$systemctl_bin" --user enable --now "$u.service"
done
echo "enabled: ${units[*]}"
echo "units must survive logout: loginctl enable-linger \"\$USER\" (once)"
