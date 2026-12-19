#!/usr/bin/env bash
# The voice table: the game service (blades MCP over HTTP, turn webhook, media watcher, dashboard) + an advisory
# instance specialised for the game. usage: voice_table.sh [--dev] [--dry-run] [--campaign NAME] [--open]
# Env: ADVISORY_ROOT (default ../advisory next to the repo), AVIS_ROOT (../avis), BLADES_CAMPAIGNS_DIR,
# BLADES_CAMPAIGN, ANTHROPIC_API_KEY (else read from $ADVISORY_ROOT/.env, that one line only).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
py="$here/../.venv/bin/python"
[ -x "$py" ] || { echo "no venv: run 'uv sync' in $(dirname "$here")" >&2; exit 1; }
exec "$py" -m blades_mcp.voicetable "$@"
