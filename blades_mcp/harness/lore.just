# World memory (lore) recipes. Import next to play.just in a play dir's justfile:
#     import '/mnt/work4t/Projects/gamestry/blades_mcp/harness/play.just'
#     import '/mnt/work4t/Projects/gamestry/blades_mcp/harness/lore.just'
# Store: campaigns/<campaign>/lore (or $LORE_DIR). Needs `set positional-arguments` (play.just sets it).
#   just lore who "Old Marr"        once per scene for each known NPC in it, before you portray them
#   just lore search "<two facts>"  facts + passages, for anything that combines records
#   just lore conflicts             contradictions to rule on
#   just lore ingest <transcript> --llm   after each session (Haiku, cached); then just lore pending / accept

lore_bin := source_directory() / ".." / ".venv" / "bin" / "blades"

# any lore command: just lore who "Old Marr" | just lore help
lore *args:
    @"{{lore_bin}}" lore "$@"

# the lore usage rule (kept out of the base prompts); a lore run appends it to the GM system prompt:
#   claude --append-system-prompt "$(just lore-rule)" ...   (the lore_inject hook also adds it once per session)
lore-rule:
    @cat "{{source_directory()}}/lore-rule.md"
