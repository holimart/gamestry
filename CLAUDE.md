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
- `blades_mcp/harness/` just recipes, `gm-rules.md` (GM rules source), `voice_table.sh` launcher, `deploy.just` +
  `install-systemd.sh` + `deploy.sh` (the deployed table, see Deploy). `src/blades_mcp/tablelock.py` campaign lock.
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

## Deploy (https://glt.artisens.eu)
The voice table as a service: same processes as `just voice-table` (play mode), behind Cloudflare Access, as systemd
user units. Recipes in `blades_mcp/harness/deploy.just` (imported by `table/justfile`); run them in `table/`.

**What lives where**
- `$ADVISORY_ROOT/.env` (advisory's, read-only to us): Cloudflare credentials for `deploy-cf`
  (`CLOUDFLARE_API_TOKEN`, `CF_ACCOUNT_ID`, `CF_ARTISENS_ZONE_ID`), and the ONLY keys the launcher takes from it:
  `CF_ACCESS_TEAM_DOMAIN`, `ALLOWED_EMAILS`/`ALLOWED_EMAIL`, `ANTHROPIC_API_KEY`.
- `~/.config/gamestry/env` (0600, `$GAMESTRY_ENV_FILE`): `CF_ACCOUNT_ID`, `TUNNEL_TOKEN`, `CF_ACCESS_AUD` (written by
  `deploy-cf`), `ADVISORY_SERVICE_TOKEN`, `ADVISORY_TURN_WEBHOOK_TOKEN` (generated once by `deploy-units`). Only the
  cloudflared unit loads it whole; the launcher reads single keys. Never `cat` it.
- Cloudflare: tunnel `glt`; ingress `glt.artisens.eu -> 127.0.0.1:8750` (advisory), `glt-dash.artisens.eu ->
  127.0.0.1:8777` (dashboard); two CNAMEs; Access app `GLT` covering both hosts (one AUD), policy `GLT-allowed-users`,
  the shared OTP login. Advisory's own `advise` tunnel/app are never touched (own names).
- Units (`~/.config/systemd/user/`): `gamestry-game` (MCP :8771, dashboard :8777 on 127.0.0.1, media watcher, webhook;
  holds the campaign lock), `gamestry-advisory` (:8750 + opencode :8752, `AUTH_MODE=cf`, `NODE_ENV=production`, data
  `<repo>/.voice/advisory`, Requires game), `gamestry-cloudflared`. Both app units run
  `voicetable --deploy --run service|advisory`: one env builder for dev and prod (`just deploy-env` shows it).
- Domains: `GLT_DOMAIN`, `GLT_DASH_DOMAIN`. The dashboard panel shows an "open in a new tab" link (the Access login
  cannot render framed; one visit sets its cookie); the dashboard sends `frame-ancestors 'self' https://$GLT_DOMAIN`.

**Sequence** (first time; advisory master must have branch `cf-multihost`, else `deploy-plan` stops):
1. `just deploy-plan` (no network; check the call list), `just deploy-units-plan` (prints the units).
2. `just deploy-cf` (Cloudflare apply; idempotent, re-run to resume).
3. `just deploy-units` (preflight, tokens, units, `enable --now`); once: `loginctl enable-linger "$USER"`.
4. `just deploy-health` (local origins 2xx; public hosts answer 302/403 = Access, never 200). `just deploy` = 1-4.
Upgrades: `git pull`, `uv sync`, `just deploy-units` (rewrites units), `just deploy-restart`.

**Ops:** `deploy-status`, `deploy-logs [N|-f]`, `deploy-restart`, `deploy-stop` (stopped, still enabled),
`deploy-down` (disabled + stopped; Cloudflare objects stay), `table-lock` (who holds the campaign).
**Campaign lock:** while the game service runs in play mode (deployed or `just voice-table`), `just play` /
`just resume` refuse (`<repo>/.voice/locks/<campaign>.lock`, pid + start time, stale locks ignored); the voice-table
preflight warns when a Claude Code play session holds it. To play in Claude Code: `just deploy-stop` first.
**Rollback:** `just deploy-down` (the public host then shows a Cloudflare 502 behind Access). Remove completely: delete
the three unit files + `systemctl --user daemon-reload`, then the tunnel `glt`, its CNAMEs and Access app `GLT` in the
Cloudflare dashboard. The campaign itself is only ever written through the game service (same as a voice-table
session); back up `table/campaigns/` before the first deploy.

## Test
`cd blades_mcp && env -u BLADES_CAMPAIGNS_DIR -u BLADES_CAMPAIGN -u BLADES_CLI_PREFIX uv run pytest -q`
(conftest sets `BLADES_PLAY=1`). Add `--storage sqlite` (or `just test-sqlite`) to run the whole suite on the SQLite
backend; both must pass. The system python is old; use the venv. Bind only random ports in tests; never
8730/8732/8741/8742/8750/8752/8760/8771/8777.

## Commits
Small logical commits; message ends with the `Co-Authored-By:` line. Do not push unless asked.
