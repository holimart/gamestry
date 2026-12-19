# Carry the story so far into the voice table's chat (advisory + opencode; contract C6). Import next to play.just:
#     import '/mnt/work4t/Projects/gamestry/blades_mcp/harness/history.just'
# Source: the campaign's narration log (never raw Claude Code transcripts). Read-only on the campaign.
#   just app-history export --md --out /tmp/lt.md     look at what the GM will read (seed + verbatim pages)
#   just app-history import --dry-run                 check (is the voice table up? imported already?)
#   just app-history import                           seed it: a new conversation "<Campaign> — continued", opened
# Options: --turns 40 --budget-tokens 40000 --digest-tokens 16000 --digest-file F --with-errata
#          import: --url http://127.0.0.1:8750 (or $BLADES_ADVISORY_URL) --token T (or $ADVISORY_SERVICE_TOKEN)
#                  --force (seed again) --no-activate
# The campaign in git and in the DB (SQLite backend, table/campaigns/.storage = sqlite):
#   just campaign-snapshot                            the story from gamestry.db as the tracked text files (state, log,
#                                                     narration, lore, canon, transcript); `git diff` shows progress;
#                                                     never commits. Also runs after session_end and deploy-stop
#                                                     (BLADES_AUTO_SNAPSHOT=0 turns that off)
#   just storage import-media                         media dir (portraits, voices, scene art) -> DB blobs (idempotent)
#   just storage materialize | status | export --to files --out DIR

history_bin := source_directory() / ".." / ".venv" / "bin" / "blades"

# the story so far into the voice table: just app-history import [--dry-run] [--turns N] [--url U] [--force]
app-history *args:
    @"{{history_bin}}" history "$@"

# the story from the DB as the tracked text files (git diff = progress; never commits): just campaign-snapshot [--out DIR]
campaign-snapshot *args:
    @"{{history_bin}}" storage snapshot "$@"

# campaign storage: just storage status | import-media | materialize | snapshot | export --to files --out DIR
storage *args:
    @"{{history_bin}}" storage "$@"
