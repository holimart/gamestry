# gamestry: developer notes

This file is for developing gamestry. The GM at the table never reads it (`table/.claude/settings.json` excludes it
via `claudeMdExcludes`). The GM's instructions are generated (see "GM rules").

## Repo map
- `table/` the play folder. `just play` / `just resume <id>` = Claude Code as GM (hooks, saved to the story);
  `just voice-table [--dev]` = the browser voice table (advisory + opencode). `table/campaigns/` is the LIVE campaign.
- `blades_mcp/` Python toolkit (uv). `src/blades_mcp/`: `engine.py` rules, `server.py` MCP tools (stdio or HTTP),
  `bcli.py` the `blades` CLI behind `just`, `cchooks.py` Claude Code hooks (roll guard, narration capture, gated by
  `BLADES_PLAY`), `canon/` hash-chained narration log, `dashboard.py` (:8777), `features.py` flags, `agency.py`
  player-pick checks, `media.py` scene art/music (avis + advisory), `gameservice.py` the voice-table service,
  `voicetable.py` its launcher.
- `blades_mcp/harness/` just recipes, `gm-rules.md` (GM rules source), `voice_table.sh` launcher.
- `blades_mcp/voice/` voice-table config for advisory (opencode config, profile, UI overlay).
- `docs/` design; `docs/CONTRACTS-voice-table.md` is binding for the advisory / avis / gamestry seams.
- `biglab/`, `canonlab/`, `playtest/` experiments and evals.

## Rules of the house
- **Never write the live campaign from a dev session.** Tests and experiments use temp dirs or copies; never touch
  `table/campaigns/*`. A plain `claude` in `table/` is a dev session (nothing saved); only `just play` / `just resume`
  / `just voice-table` (without `--dev`) save to the story.
- **Claude Code play must not regress.** `just play`, `just resume`, the hooks and their outputs stay as they are;
  `tests/test_baseline.py` pins them (incl. a byte golden of a scripted scene).
- **Where code goes:** advisory = generic voice/chat core, avis = generic media + GPU service, gamestry = the game.
  Nothing game-specific goes into advisory or avis; change a seam in the contracts doc first.
- **GM rules:** edit `blades_mcp/harness/gm-rules.md`, then `just gen-rules` (in `blades_mcp/`). It writes
  `table/CLAUDE.md`, `table/AGENTS.md`, `blades_mcp/play/{CLAUDE,AGENTS}.md` and the voice agent config. Never edit
  those by hand; a test fails on drift.

## Storage (D10)
- All campaign data goes through `blades_mcp/src/blades_mcp/storage.py`. A `Space` is one campaign in one backend:
  `store.space(name)` or `storage.space_for_dir(<campaign dir>)`; paths are relative to the campaign
  (`state.json`, `log.jsonl`, `narration/narration.jsonl`, `lore/facts.jsonl`, `media/index.jsonl`, ...).
  Typed helpers: state, events, snapshots, journal, hook state, narration + HEAD (`append_pair`), FTS (`space.fts`),
  ledger, lore, media index, `touch_session`, `record_turn`.
- **Files** (default, `BLADES_STORAGE` unset or `files`): today's layout, byte-identical (the golden scene pins it).
- **SQLite** (`BLADES_STORAGE=sqlite`): one `gamestry.db` (WAL, foreign keys) at `$BLADES_DB` or
  `<campaigns dir>/gamestry.db`. Each campaign path is routed to its own table (`storage.ROUTES`); rows keep the exact
  text, so reading back gives the same bytes. `game_session` holds Claude Code / opencode / advisory session ids;
  narration rows and `player_turn` rows point at them. FTS lives in `narration_fts` / `lore_chunks_fts`. Media bytes,
  locks, check markers and LLM caches stay files under the campaign dir.
- **Never add raw file IO on campaign files.** Use the Space. Any other file operation (Claude Code transcripts,
  seeds, scratch, media bytes) carries a `# raw-io: <what>` marker; `test_storage.py` greps for unmarked ones.
- **Switch a campaign:** `just storage-import --campaigns-dir ../table/campaigns [-c NAME]` copies files -> DB
  (verifies text + narration chain), then run with `BLADES_STORAGE=sqlite` (for the table: in the `env` of
  `table/.claude/settings.json` and of the game service). Back: `just storage-export [--out DIR]`.
  `blades storage status` shows both stores. The files stay after an import (a backup); nothing reads them on SQLite.

## Test
`cd blades_mcp && env -u BLADES_CAMPAIGNS_DIR -u BLADES_CAMPAIGN -u BLADES_CLI_PREFIX uv run pytest -q`
(conftest sets `BLADES_PLAY=1`). Add `--storage sqlite` (or `just test-sqlite`) to run the whole suite on the SQLite
backend; both must pass. The system python is old; use the venv. Bind only random ports in tests; never
8730/8732/8741/8742/8750/8752/8760.

## Commits
Small logical commits; message ends with the `Co-Authored-By:` line. Do not push unless asked.
