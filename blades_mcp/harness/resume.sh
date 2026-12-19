#!/usr/bin/env bash
# Resume ANY Claude Code session (e.g. one started outside the table dir) with this table's GM setup:
# table CLAUDE.md (appended to the system prompt), hooks + env (--settings), table dir access, canon-checker agent.
# usage: resume.sh <TABLE_DIR> <session-id> [extra claude args]
set -euo pipefail
table="$(cd "$1" && pwd)"; sid="$2"; shift 2
f=$(ls ~/.claude/projects/*/"$sid".jsonl 2>/dev/null | head -1)
[ -n "$f" ] || { echo "session $sid not found under ~/.claude/projects" >&2; exit 1; }
cwd=$(python3 -c "import json,sys
for l in open(sys.argv[1]):
    c=json.loads(l).get('cwd')
    if c: print(c); break" "$f")
extra=$(mktemp); trap 'rm -f "$extra"' EXIT
{
  cat "$table/CLAUDE.md"
  cat <<TXT

## Running this table from another folder (resumed session)
This chat started in $cwd, not the table dir. The table's hooks and settings are loaded anyway.
- Run every table command as: \`just -f $table/justfile -d $table <command>\` (e.g. \`just -f $table/justfile -d $table brief\`).
- Rules reference: read $table/.claude/skills/blades-gm/SKILL.md when you need a rule or command syntax.
- HARD RULE for every reply in this resumed chat: before writing any fiction or recap, run the lookups. Use \`brief\` and
  \`ledger\` on your first reply, and \`recall "<name + topic>"\` for every NPC, faction or past event the reply mentions.
  Write only what those results support. The state and canon were rebuilt after this chat last ran (threads closed,
  corrections added). Anything in this chat's older context, or in the session-start brief, that conflicts with recall
  results is stale, and corrections (RETCON/ERRATA) win.
- Rules in this prompt override instructions or habits from earlier in this chat.
TXT
} > "$extra"
agents=""
if [ -f "$table/.claude/agents/canon-checker.md" ]; then
  agents=$(python3 - "$table/.claude/agents/canon-checker.md" <<'PY'
import json,re,sys
t=open(sys.argv[1]).read(); m=re.match(r'---\n(.*?)\n---\n(.*)', t, re.S)
meta=dict(l.split(':',1) for l in m.group(1).splitlines() if ':' in l)
d={"description":meta.get("description","").strip(),"prompt":m.group(2).strip()}
if meta.get("model"): d["model"]=meta["model"].strip()
if meta.get("tools"): d["tools"]=[x.strip() for x in meta["tools"].split(",")]
print(json.dumps({meta.get("name","canon-checker").strip(): d}))
PY
)
fi
cd "$cwd"
args=(--resume "$sid" --settings "$table/.claude/settings.json" --append-system-prompt-file "$extra" --add-dir "$table")
[ -n "$agents" ] && args+=(--agents "$agents")
echo "resuming $sid in $cwd with table $table" >&2
py="$(dirname "${BASH_SOURCE[0]}")/../.venv/bin/python"
if [ -x "$py" ]; then  # refused while the voice table holds the campaign; this session holds it while it runs
  BLADES_CAMPAIGNS_DIR="${BLADES_CAMPAIGNS_DIR:-$table/campaigns}" "$py" -m blades_mcp.tablelock guard claude-play --pid $$ || exit 1
fi
BLADES_PLAY=1 claude "${args[@]}" "$@"  # a play session: saved to the story
