# Carry the story so far into the voice table's chat (advisory + opencode; contract C6). Import next to play.just:
#     import '/mnt/work4t/Projects/gamestry/blades_mcp/harness/history.just'
# Source: the campaign's narration log (never raw Claude Code transcripts). Read-only on the campaign.
#   just app-history export --md --out /tmp/lt.md     look at what the GM will read (seed + verbatim pages)
#   just app-history import --dry-run                 check (is the voice table up? imported already?)
#   just app-history import                           seed it: a new conversation "<Campaign> — continued", opened
# Options: --turns 40 --budget-tokens 40000 --digest-tokens 16000 --digest-file F --with-errata
#          import: --url http://127.0.0.1:8750 (or $BLADES_ADVISORY_URL) --token T (or $ADVISORY_SERVICE_TOKEN)
#                  --force (seed again) --no-activate

history_bin := source_directory() / ".." / ".venv" / "bin" / "blades"

# the story so far into the voice table: just app-history import [--dry-run] [--turns N] [--url U] [--force]
app-history *args:
    @"{{history_bin}}" history "$@"
