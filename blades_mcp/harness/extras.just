# Opt-in extras (round 8). Import after play.just:
#     import '/mnt/work4t/Projects/gamestry/blades_mcp/harness/extras.just'
extras_bin := source_directory() / ".." / ".venv" / "bin" / "blades"

# 2-3 ideas: just oracle bargain | complication [position] | npc | district [name] | entanglement [faction]
oracle *args:
    @"{{extras_bin}}" oracle "$@"

# write a ~1.5k "previously on..." to campaigns/<name>/handoff.md (for a fresh GM session)
handoff *args:
    @"{{extras_bin}}" handoff "$@"

# ---- canon (round 14): the append-only narration log and what indexes it (inert until `just narr init`)
#   just recall "Marr coin"          verbatim snippets + ids (corrections first)
#   just dossier "Mother Kestrel"    what canon says about an NPC, every line cites ids
#   just narr show s1.t313 --before 2 --after 1
#   just retcon "<wrong>" "<right>" [--ref id]      just ledger [add|settle ...]
#   just prep "<subject>" [--kind npc]   just secret add|list|reveal ...   just secrets (OOC peek)
#   just check-draft "<draft>"       just ideate "<situation>"      just audit-session [N]
#   just capture [--dry-run]         just narr bootstrap <sources...>   (migration)

# verbatim canon search: just recall "Marr coin" [--context 1]
recall *args:
    @"{{extras_bin}}" recall "$@"

# NPC/faction dossier from canon: just dossier "Old Marr"
dossier *args:
    @"{{extras_bin}}" dossier "$@"

# narration log: just narr show <id> | import | list | sessions | verify | reindex | render | ingest --llm | bootstrap
narr *args:
    @"{{extras_bin}}" narr "$@"

# append a correction: just retcon "<wrong>" "<right>" [--ref s2.t8]
retcon *args:
    @"{{extras_bin}}" retcon "$@"

# open business: just ledger | ledger add "<text>" --who X --kind offer --ref id | ledger settle L3 "<how>"
ledger *args:
    @"{{extras_bin}}" ledger "$@"

# hidden truths (GM-only): just prep "<subject>" [--kind npc|faction|place|mystery|job|scene]
prep *args:
    @"{{extras_bin}}" prep "$@"

# just secret add "<subject>" "want: ..." "secret: ..." [--kind npc] | secret [list] | secret reveal H3 "<how>"
secret *args:
    @"{{extras_bin}}" secret "$@"

# OOC, for the player after the campaign: every hidden truth (spoilers)
secrets *args:
    @"{{extras_bin}}" secrets "$@"

# check a draft reply against canon before sending: just check-draft "<draft>"
check-draft *args:
    @"{{extras_bin}}" check-draft "$@"

# ideas grounded in canon: just ideate "<situation>"
ideate *args:
    @"{{extras_bin}}" ideate "$@"

# between-session audit -> errata entries: just audit-session [N] [--model sonnet]
audit-session *args:
    @"{{extras_bin}}" audit-session "$@"

# sweep recent Claude Code sessions that played this table (also outside it): just capture [--dry-run]
capture *args:
    @"{{extras_bin}}" capture "$@"

# ---- voice table: scene art and music (avis jobs; the picture/music fill in on the book page when ready)
# open a scene: just scene start "<title>" [--art "<what the picture shows>"] [--music "<mood>"] [--cast id1,id2]
scene *args:
    @"{{extras_bin}}" scene "$@"

# a picture for this moment: just art "<what it shows>" [--caption ".."] [--cast id1,id2]
art *args:
    @"{{extras_bin}}" art "$@"

# new background music (instrumental): just music "<mood>" [--caption ".."]
music *args:
    @"{{extras_bin}}" music "$@"

# ---- characters: one face and one voice per character (lore entity + approved assets under media/characters/)
#   just character card "Lady Vanna Strell"        facts, identity prompt, assets, voice (any name / alias / id)
#   just character list [q]                        PCs and NPCs with portrait / voice status
#   just character portrait "<name>" [--n 4]       N candidates (drafts); the player picks: just character approve <aid>
#   just character voice "<name>" --like "Damien Black" | --mix "a:0.6,b:0.4" | --spec f.json
#        [--fx pitch_st=-2,room=small,filters=ghost] [--gen temperature=0.7]   (fx keys = avis's: pitch_st eq bass_db
#        treble_db filters room reverb volume_db)
#   just character upload "<name>" <file> [--kind reference]      just character retire <aid>      just character sync
character *args:
    @"{{extras_bin}}" character "$@"

# the state alias map ('Old Marr' -> faction rival_smugglers): just alias list [q] | alias set "<alias>" <faction|npc|place>
# <id> | alias drop "<alias>"   (logged; just undo reverts it). Lore curation: just lore merge|hide|unhide|retype|rename
alias *args:
    @"{{extras_bin}}" alias "$@"
