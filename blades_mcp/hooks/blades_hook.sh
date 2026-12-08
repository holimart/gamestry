#!/usr/bin/env bash
# Claude Code hook entry: blades_hook.sh <session_start|prompt|post_write|post_bash|stop>  (hook JSON on stdin)
# Campaign: $BLADES_CAMPAIGNS_DIR (+ $BLADES_CAMPAIGN if the dir holds several campaigns).
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec "$here/../.venv/bin/python" -m blades_mcp.cchooks "$@"
