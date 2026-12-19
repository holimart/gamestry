# Blades helper recipes for a play/eval directory. In that directory's justfile:
#     import '/mnt/work4t/Projects/gamestry/blades_mcp/harness/play.just'
# Every recipe passes its arguments straight to the `blades` CLI (quotes are kept).
# Campaign data: $BLADES_CAMPAIGNS_DIR (default: ./campaigns if it exists), campaign: $BLADES_CAMPAIGN or the only one.
set positional-arguments
set export

blades_bin := source_directory() / ".." / ".venv" / "bin" / "blades"
blades_py := source_directory() / ".." / ".venv" / "bin" / "python"
BLADES_CAMPAIGNS_DIR := env("BLADES_CAMPAIGNS_DIR", invocation_directory() / "campaigns")
# hints and placeholders in the output are spelled as `just ...` commands
BLADES_CLI_PREFIX := "just"

# list recipes
default:
    @just --list --unsorted

# compact cheat-sheet of every command
help:
    @"{{blades_bin}}" help

# campaign brief (add --detail for the long form)
brief *args:
    @"{{blades_bin}}" brief "$@"

# action roll: just roll ash prowl --pos risky --narr "..."
roll *args:
    @"{{blades_bin}}" roll "$@"

resist *args:
    @"{{blades_bin}}" resist "$@"

consequence *args:
    @"{{blades_bin}}" consequence "$@"

group *args:
    @"{{blades_bin}}" group "$@"

fortune *args:
    @"{{blades_bin}}" fortune "$@"

score *args:
    @"{{blades_bin}}" score "$@"

harm *args:
    @"{{blades_bin}}" harm "$@"

clock *args:
    @"{{blades_bin}}" clock "$@"

downtime *args:
    @"{{blades_bin}}" downtime "$@"

advance *args:
    @"{{blades_bin}}" advance "$@"

faction *args:
    @"{{blades_bin}}" faction "$@"

note *args:
    @"{{blades_bin}}" note "$@"

journal *args:
    @"{{blades_bin}}" journal "$@"

adjust *args:
    @"{{blades_bin}}" adjust "$@"

undo *args:
    @"{{blades_bin}}" undo "$@"

state *args:
    @"{{blades_bin}}" state "$@"

options *args:
    @"{{blades_bin}}" options "$@"

ref *args:
    @"{{blades_bin}}" ref "$@"

# character sheet: just sheet ash   (no name = every PC + the crew line)
sheet *args:
    @"{{blades_bin}}" sheet "$@"

# a rule in plain words: just explain engagement | heat | xp | stash | push | resist (no topic = the list)
explain *args:
    @"{{blades_bin}}" explain "$@"

# is this session really at the table? hooks, campaign, settings, dashboard
doctor *args:
    @"{{blades_bin}}" doctor "$@"

# may the GM voice the PCs (short lines, small actions)? just voice on|off|status
voice *args:
    @"{{blades_bin}}" voice "$@"

# stop a roll the player didn't pick: just guard block|warn|off|status
guard *args:
    @"{{blades_bin}}" guard "$@"

# any MCP tool by name: just call advance op=session_end crew_xp=1
call *args:
    @"{{blades_bin}}" call "$@"

list:
    @"{{blades_bin}}" list

new *args:
    @"{{blades_bin}}" new "$@"

char *args:
    @"{{blades_bin}}" char "$@"

configure *args:
    @"{{blades_bin}}" configure "$@"

# live read-only dashboard in the browser (run in a second terminal): just dashboard [--port 8777] [--open]
dashboard *args:
    @"{{blades_bin}}" dashboard "$@"

# start a PLAY session (only these are saved to the story; plain `claude` here is a dev session) + the dashboard:
# just play [claude args]
# Refused while the voice table (dev or deployed) holds the campaign; the session holds it while it runs.
play *args:
    @"{{blades_py}}" -m blades_mcp.tablelock guard claude-play --pid $$ || exit 1 ; (nohup "{{blades_bin}}" dashboard > .dashboard.log 2>&1 &) ; echo "dashboard: http://127.0.0.1:8777" ; BLADES_PLAY=1 claude "$@"

# resume ANY Claude Code session (e.g. one started outside this dir) with this table's CLAUDE.md, hooks and env,
# plus the dashboard in the background: just resume <session-id> [claude args]
resume sid *args:
    @"{{blades_py}}" -m blades_mcp.tablelock guard claude-play || exit 1
    @(nohup "{{blades_bin}}" dashboard > .dashboard.log 2>&1 &) ; echo "dashboard: http://127.0.0.1:8777"
    @bash "{{source_directory()}}/resume.sh" "{{invocation_directory()}}" "$@"

# write status.md from state.json
status *args:
    @"{{blades_bin}}" status "$@"

# validate + normalise state.json, log.jsonl, transcript.md, status.md
lint *args:
    @"{{blades_bin}}" lint --fix "$@"

# any command: just b roll ash prowl
b *args:
    @"{{blades_bin}}" "$@"

# the VOICE TABLE in the browser (advisory + opencode + the blades tools): speak or type, read it as a book.
# just voice-table [--dev] [--dry-run] [--campaign NAME] [--open]   (--dev = nothing saved to the story)
voice-table *args:
    @bash "{{source_directory()}}/voice_table.sh" "$@"
