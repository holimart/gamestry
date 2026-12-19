#!/usr/bin/env bash
# The deployed voice table (systemd user units + Cloudflare tunnel glt). usage: deploy.sh health|status|logs [N|-f]|restart|stop|down
# health: local origins (advisory :8750 /healthz, game :8771 /health, dashboard :8777 /api/version, avis speech
# :8742 /health) and the public hosts, which must answer with the Access login (302/401/403), never 200.
# Env: GLT_DOMAIN, GLT_DASH_DOMAIN, GLT_HEALTH_SKIP_PUBLIC=1, GLT_HEALTH_RETRIES (default 1; `just deploy` waits), SYSTEMCTL.
set -uo pipefail
units=(gamestry-game.service gamestry-advisory.service gamestry-cloudflared.service)
sc="${SYSTEMCTL:-systemctl}"
domain="${GLT_DOMAIN:-glt.artisens.eu}"
dash="${GLT_DASH_DOMAIN:-glt-dash.artisens.eu}"

probe() {  # name url -> 0 when it answers 2xx
  local tries="${GLT_HEALTH_RETRIES:-1}" i
  for ((i = 1; i <= tries; i++)); do
    if curl -fsS --max-time 4 -o /dev/null "$2"; then echo "ok    $1  $2"; return 0; fi
    [ "$i" -lt "$tries" ] && sleep 2
  done
  echo "FAIL  $1  $2"; return 1
}

public() {  # host -> 0 when Access guards it (redirect/deny, not the app)
  local code
  code="$(curl -s --max-time 10 -o /dev/null -w '%{http_code}' "https://$1/")"
  case "$code" in
    302|303|401|403) echo "ok    public https://$1/ -> $code (Access login)"; return 0 ;;
    200) echo "FAIL  public https://$1/ -> 200: NOT behind Access"; return 1 ;;
    *) echo "FAIL  public https://$1/ -> ${code:-no answer}"; return 1 ;;
  esac
}

case "${1:-}" in
  health)
    bad=0
    probe advisory http://127.0.0.1:8750/healthz || bad=1
    probe game http://127.0.0.1:8771/health || bad=1
    probe dashboard http://127.0.0.1:8777/api/version || bad=1
    probe "avis speech" http://127.0.0.1:8742/health || echo "      (avis speech down: Piper fallback; avis-serve.service)"
    if [ "${GLT_HEALTH_SKIP_PUBLIC:-0}" != 1 ]; then
      public "$domain" || bad=1
      public "$dash" || bad=1
    fi
    exit "$bad" ;;
  status) "$sc" --user --no-pager status "${units[@]}"; exit 0 ;;
  logs)
    shift
    if [ "${1:-}" = -f ]; then exec journalctl --user -f "${units[@]/#/-u}"; fi
    exec journalctl --user --no-pager -n "${1:-100}" "${units[@]/#/-u}" ;;
  restart) exec "$sc" --user restart "${units[@]}" ;;
  stop) "$sc" --user stop "${units[2]}" "${units[1]}" "${units[0]}"
        echo "stopped (still installed and enabled: they start again at login/boot; \`just deploy-down\` disables them)" ;;
  down) "$sc" --user disable --now "${units[@]}"
        echo "disabled and stopped; unit files kept in ~/.config/systemd/user, Cloudflare tunnel/DNS/Access untouched" ;;
  *) sed -n '2,5p' "$0" >&2; exit 2 ;;
esac
