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

## Test
`cd blades_mcp && env -u BLADES_CAMPAIGNS_DIR -u BLADES_CAMPAIGN -u BLADES_CLI_PREFIX uv run pytest -q`
(conftest sets `BLADES_PLAY=1`). The system python is old; use the venv. Bind only random ports in tests; never
8730/8732/8741/8742/8750/8752/8760.

## Commits
Small logical commits; message ends with the `Co-Authored-By:` line. Do not push unless asked.
