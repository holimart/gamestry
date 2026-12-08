# Opt-in extras (round 8). Import after play.just:
#     import '/mnt/work4t/Projects/gamestry/blades_mcp/harness/extras.just'
extras_bin := source_directory() / ".." / ".venv" / "bin" / "blades"

# 2-3 ideas: just oracle bargain | complication [position] | npc | district [name] | entanglement [faction]
oracle *args:
    @"{{extras_bin}}" oracle "$@"

# write a ~1.5k "previously on..." to campaigns/<name>/handoff.md (for a fresh GM session)
handoff *args:
    @"{{extras_bin}}" handoff "$@"
