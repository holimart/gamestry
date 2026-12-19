# Deploy the voice table at https://glt.artisens.eu (Cloudflare tunnel glt + Access, systemd user units).
# Import next to play.just. Cloudflare credentials (CLOUDFLARE_API_TOKEN, CF_ACCOUNT_ID, ALLOWED_EMAILS) come from
# $ADVISORY_ROOT/.env; what the deploy writes (TUNNEL_TOKEN, CF_ACCESS_AUD, tokens) goes to $GAMESTRY_ENV_FILE.
# Sequence: just deploy-plan -> just deploy-cf -> just deploy-units -> just deploy-health (or: just deploy).

glt_harness := source_directory()
glt_py := glt_harness / ".." / ".venv" / "bin" / "python"
ADVISORY_ROOT := env("ADVISORY_ROOT", canonicalize(glt_harness / ".." / ".." / "..") / "advisory")
GAMESTRY_ENV_FILE := env("GAMESTRY_ENV_FILE", home_directory() / ".config" / "gamestry" / "env")
GLT_DOMAIN := env("GLT_DOMAIN", "glt.artisens.eu")
GLT_DASH_DOMAIN := env("GLT_DASH_DOMAIN", "glt-dash.artisens.eu")
# the advisory Cloudflare script (needs --extra-host: advisory master with branch cf-multihost merged)
GLT_CF_SETUP := env("GLT_CF_SETUP", ADVISORY_ROOT / "scripts" / "cloudflare-setup.mjs")
glt_cf_args := "--domain " + GLT_DOMAIN + " --extra-host " + GLT_DASH_DOMAIN + "=8777 --port 8750 --tunnel-name glt --access-name GLT --policy-name GLT-allowed-users --env " + ADVISORY_ROOT / ".env" + " --env-file " + GAMESTRY_ENV_FILE

# Cloudflare preview: every API call as JSON, no network, no secrets
deploy-plan:
    @grep -q -- '--extra-host' "{{GLT_CF_SETUP}}" || { echo "{{GLT_CF_SETUP}} has no --extra-host: merge advisory branch cf-multihost first (or set GLT_CF_SETUP)" >&2; exit 1; }
    @CF_TUNNEL_NAME=glt node -- "{{GLT_CF_SETUP}}" --plan {{glt_cf_args}}

# Cloudflare apply: tunnel glt, ingress (glt -> :8750, glt-dash -> :8777), 2 CNAMEs, Access app GLT (both hosts, one AUD)
deploy-cf:
    @grep -q -- '--extra-host' "{{GLT_CF_SETUP}}" || { echo "{{GLT_CF_SETUP}} has no --extra-host: merge advisory branch cf-multihost first (or set GLT_CF_SETUP)" >&2; exit 1; }
    @t="$(sed -n "s/^CLOUDFLARE_API_TOKEN=//p" "{{GAMESTRY_ENV_FILE}}" 2>/dev/null | tail -1)"; [ -n "$t" ] && export CLOUDFLARE_API_TOKEN="$t"; CF_TUNNEL_NAME=glt node -- "{{GLT_CF_SETUP}}" --apply {{glt_cf_args}}
    @printf 'TUNNEL_TOKEN lines: ' && grep -c '^TUNNEL_TOKEN=' "{{GAMESTRY_ENV_FILE}}"

# systemd user units: preview (writes nothing)
deploy-units-plan:
    @bash "{{glt_harness}}/install-systemd.sh" --dry-run

# systemd user units: tokens once, write units, daemon-reload, enable --now
deploy-units:
    @bash "{{glt_harness}}/install-systemd.sh" --apply

# the whole deploy: preview, Cloudflare, units, health (waits for the services)
deploy: deploy-plan deploy-cf deploy-units deploy-purge
    @GLT_HEALTH_RETRIES=15 bash "{{glt_harness}}/deploy.sh" health

# local origins up, public hosts behind Access (302/403, never 200)
deploy-health:
    @bash "{{glt_harness}}/deploy.sh" health

deploy-status:
    @bash "{{glt_harness}}/deploy.sh" status

# journal of the three units: just deploy-logs [N | -f]
deploy-logs *args:
    @bash "{{glt_harness}}/deploy.sh" logs "$@"

deploy-restart:
    @bash "{{glt_harness}}/deploy.sh" restart
    @just deploy-purge

# purge Cloudflare's cache for the voice-table hosts (best effort; the UI is served no-cache anyway)
deploy-purge:
    @python3 -I "{{glt_harness}}/cf_purge.py" "{{GAMESTRY_ENV_FILE}}" "{{ADVISORY_ROOT}}/.env" "{{GLT_DOMAIN}}" "{{GLT_DASH_DOMAIN}}"

# stop the units (still installed + enabled), then snapshot the story to the tracked files (BLADES_AUTO_SNAPSHOT=0: skip)
deploy-stop:
    @bash "{{glt_harness}}/deploy.sh" stop
    @if [ "${BLADES_AUTO_SNAPSHOT:-1}" != 0 ]; then "{{glt_harness}}/../.venv/bin/blades" storage snapshot || echo "campaign snapshot failed: run just campaign-snapshot"; fi

# disable + stop the units; Cloudflare objects stay
deploy-down:
    @bash "{{glt_harness}}/deploy.sh" down

# the deploy profile's env and commands (secrets as <set>/<missing>)
deploy-env:
    @"{{glt_py}}" -m blades_mcp.voicetable --deploy --dry-run

# who holds the campaign (voice table / Claude Code play session)
table-lock:
    @"{{glt_py}}" -m blades_mcp.tablelock status
