# Voice table: interface contracts (binding for all three repos)

These are the seams between advisory (generic voice/chat core), avis (generic multimedia + GPU service) and
gamestry (the game). Each repo builds its side against this file. Change a contract here first, then in code.
Plan and reasons: `MASTERPLAN-voice-table.md`.

Every new behaviour is **opt-in**. With no new env vars set, advisory, avis and gamestry behave exactly as before.

## Ports (loopback only)

| Port | Who |
|---|---|
| 8730 | advisory production (unchanged) |
| 8732 | advisory production opencode (unchanged) |
| 8741 | advisory-tts.service (legacy XTTS sidecar; retired once prod points at avis) |
| 8742 | **avis serve: XTTS-compatible speech facade** |
| 8760 | **avis serve: job API** |
| 8750 | gamestry voice-table advisory instance |
| 8752 | gamestry voice-table opencode (`OPENCODE_PORT`) |
| 8771 | gamestry blades MCP (streamable HTTP, `/mcp`) |
| 8777 | gamestry dashboard (unchanged) |

## C1. avis serve (generic multimedia service; avis repo)

`avis serve [--host 127.0.0.1] [--port 8760] [--tts-port 8742] [--no-tts]`. Standard library only. It runs as a
systemd user unit `avis-serve.service` (installer in avis `scripts/`).

**Auth.** On start, write a random token (0600) to `$AVIS_SERVE_TOKEN_FILE` (default `$XDG_RUNTIME_DIR/avis-serve.token`).
Every request except `GET /health` needs `Authorization: Bearer <token>`.

**Job API (port 8760)**
- `GET /health` → `{ok, gpu:{total_mb, used_mb, resident:[...], busy:<job id>|null}, queue:<n>, tts:{ready, loading}}`
- `POST /v1/jobs` `{kind:"image"|"music"|"video", model?, name?, params:{prompt|caption, negative?, size?, seed?,
  duration?, instrumental?, ...same names as the avis CLI}, out_dir:<absolute>, group?:<string>, priority?:int}`
  → `202 {id, status:"queued"}`.
  - `out_dir` must sit under one of `AVIS_SERVE_OUT_ROOTS` (colon-separated; default: the avis `out` root).
  - A new job with the same `group` cancels that group's still-**queued** jobs. Running jobs finish.
- `GET /v1/jobs/<id>` → `{id, kind, model, status:"queued"|"running"|"done"|"failed"|"cancelled", files:[abs paths],
  error, seconds, created, started, finished, group}`
- `POST /v1/jobs/<id>/cancel`
- `GET /v1/events`: SSE stream; each event is `event: job` with the job body above, sent on every status change.

**Speech facade (port 8742).** This port speaks exactly the protocol of advisory's `server/tts/xtts/server.py`:
`GET /health`, `GET /voices`, `POST /synth`, `POST /cancel`, with the same bodies, the same audio stream and
`Authorization: Bearer`. Its token file is `$AVIS_TTS_TOKEN_FILE` (default `$XDG_RUNTIME_DIR/avis-tts.token`).
- Advisory uses it with **no code change**: `TTS_SIDECAR=external TTS_SIDECAR_PORT=8742 TTS_SIDECAR_TOKEN_FILE=…/avis-tts.token`.
- Several advisory instances (production + game) share the one XTTS.

**GPU policy (one card, 11 GB)**
- One GPU job runs at a time (`gpu.lock` flock, so plain `avis` CLI runs stay compatible).
- XTTS stays resident while the VRAM fits alongside the job. Each model's estimate lives in `models.json`.
- If a job does not fit, XTTS is unloaded first, and while unloaded the facade's `/health` reports `ready:false` and
  `/synth` answers `503`. Advisory then uses its fallback engine (Piper, CPU). After the queue drains, XTTS reloads.
- Priority: speech > music > image > video.
- **Speech first.** Each `/synth` opens a speech window (open while streaming + `speech_window_ms`, 4 s, after);
  `POST /v1/speech/hold {seconds, reason?}` (job token; max 600, 0 = release) holds it open. While it is open and
  XTTS is ready, no GPU job starts (it stays queued), and XTTS is never unloaded for a job.

**MCP (optional extra, `avis[mcp]`).** `avis mcp` exposes tools `generate_image`, `generate_music`, `job_status`, `gpu_status`
that call the job API.

## C2. advisory additions (advisory repo; all opt-in)

| Env / setting | Default | Effect |
|---|---|---|
| `ADVISORY_AGENT` | `advisory` | opencode agent name used in `prompt_async` |
| `ADVISORY_UI_OVERLAY_DIR` | unset | served at `/overlay/*`; `theme.css` is linked and `overlay.js` loaded as a module if present |
| `ADVISORY_PANELS` | unset | JSON `[{"id","title","url"}]`; side tabs with an iframe each (e.g. the game dashboard) |
| `ADVISORY_MEDIA_DIRS` | unset | `name=/abs/dir,…`; served at `/media/<name>/<path>`, auth-checked, no traversal, safe content types |
| `ADVISORY_TURN_WEBHOOK` | unset | POST JSON (header `x-advisory-webhook-token: $ADVISORY_TURN_WEBHOOK_TOKEN`) twice per turn: `{"event":"turn.start", user, workspace, session_id, turn_id, prompt, started_at}` before the prompt is dispatched (awaited at most 1500 ms), and `{"event":"turn.end", user, workspace, session_id, turn_id, prompt, answer, finished_at}` after the turn (logged and retried 3×). Failures never block a turn. A receiver treats a body without `event` as `turn.end` |
| setting `ui.view` (env `UI_VIEW`) | `chat` | `book`: reader view (serif pages, one page per answer, markdown, figures); the user can switch views |
| setting `stt.target` (env `STT_TARGET`) | `send` | `compose`: finished transcript segments are appended to the composer text box, not sent |
| composer | always shown | a text box + Send button (typing works with voice on or off); Enter sends, Shift+Enter is a new line |

**Markdown.** Answers render through a small, dependency-free, HTML-escaping markdown renderer (headings, emphasis,
lists, tables, blockquotes, code, links with an http/https/media scheme only). Both views use it.

**Media placeholders (inside answer text)**
- `![caption](media:REF)` renders a figure with the caption and an empty plate, `data-media-ref=REF`.
- `[♪ caption](media:REF)` renders a music ribbon, "composing…".
- `REF` matches `[A-Za-z0-9_.:-]{1,80}`.

**Media events**
- `POST /api/media/events` (logged-in user or `ADVISORY_SERVICE_TOKEN`) with body
  `{ref, kind:"image"|"audio"|"video", status:"pending"|"ready"|"failed", url?, caption?, loop?}`.
- It is stored (table `media_events`, replayed on page load) and pushed over WS as `{type:"media", ...}`.
- On `ready`, the matching placeholder fills in. If no placeholder exists, the figure or ribbon is attached at the
  top of the newest answer.
- `url` must be `/media/...` or same-origin.

**Audio channel**
- Music plays on its own `<audio>` element, separate from the speech sink.
- It is ducked (about 25 % volume) while speech plays and restored afterwards.
- Speech is never paused, cut or queued because of music.
- A small music control (play/pause/volume) appears when music exists.

## C3. gamestry side (gamestry repo)

- `blades-mcp serve --http --port 8771` serves the existing tools over streamable HTTP at `/mcp`. This is the
  same tool set as stdio.
- **The roll guard and agency checks move into the tools.** A roll/resist/downtime tool call is refused unless the latest
  player message named it; the mode comes from `features.py` (`player_roll_guard`). The message comes from the
  webhook's `turn.start` (voice table) or the Claude Code transcript (stdio MCP in a play launch). With no known
  current turn the tools do not block. The `blades` CLI under Claude Code keeps its PreToolUse hook guard.
- New tool `scene` (CLI `just scene start "<title>" [--art "<prompt>"] [--music "<mood>"]`):
  1. opens a scene in the log;
  2. posts avis jobs (group `scene-art` / `scene-music`, out_dir `campaigns/<c>/media/`);
  3. posts `pending` media events to advisory;
  4. returns the placeholder markdown (`![…](media:<job id>)`) for the GM to put in the page.
  Tools `art` and `music` do the same at any moment the GM chooses.
- **Automatic music cues** (`BLADES_AUTO_MUSIC=1`, set by the voice table): `score start` and a downtime start (also
  the one `score payoff` opens) queue one instrumental track (group `scene-music`, prompt from the plan type,
  engagement, target and detail, or the downtime mood + heat), once per score / downtime (index field `cue`); the
  tool result carries a `music:` line with the `[♪ …](media:<id>)` placeholder for the top of the page.
- **Speech hold** (`BLADES_SPEECH_HOLD=<max s>`, voice table 180): on `turn.start` the game service asks avis to hold
  GPU jobs for the turn; on `turn.end` it shortens the hold to the reply's estimated reading time + 5 s. So speech
  is synthesised first; pictures and music render after the reply has been spoken.
- **A media watcher** follows avis `/v1/events` and posts `ready`/`failed` media events. The URL is
  `/media/campaign/<file>` (advisory `ADVISORY_MEDIA_DIRS=campaign=<campaign>/media`).
- **The turn webhook receiver** (`/turn` on the game service) takes both events: `turn.start` sets the player
  message for the agency checks; `turn.end` appends prompt + answer to `narration.jsonl` (keys `p:<turn_id>` /
  `g:<turn_id>`, advisory's framing stripped, OOC turns skipped) only for a voice table started in play mode (the same
  rule as `BLADES_PLAY`).
- **`just voice-table [--dev]`** (in `table/`) starts: blades MCP (8771) + dashboard (8777) + media watcher + webhook
  receiver + an advisory instance with:
  - `PORT=8750`, `OPENCODE_PORT=8752`, `AUTH_MODE=dev`, `ADVISORY_DATA_DIR=<repo>/.voice/advisory` (repo root,
    gitignored, **outside** the workspace: the sandboxed agent cannot read the advisory DB or opencode home; only
    non-secret files live under `table/`);
  - `ADVISORY_WORKSPACE_DIR=table`, `ADVISORY_AGENT=gm`, `ADVISORY_CONFIG_DIR=blades_mcp/voice/config` (agent `gm` has a
    short persona prompt; opencode loads the generated `table/AGENTS.md` from the workspace),
    `ADVISORY_PROFILES_DIR` + `ADVISORY_PROFILE=gm` (blades tools allowed; no shell, edits or web);
  - `ADVISORY_OPENCODE_OVERLAYS` (mcp.blades → `http://127.0.0.1:8771/mcp`), `ADVISORY_UI_OVERLAY_DIR`, `ADVISORY_PANELS` (dashboard);
  - `ADVISORY_MEDIA_DIRS`, `ADVISORY_TURN_WEBHOOK`, `UI_VIEW=book`;
  - speech via avis (C1) when avis serve is up, else Piper;
  - default model `anthropic/claude-opus-5-5`; `ANTHROPIC_API_KEY` from the environment, else only that line of
    `$ADVISORY_ROOT/.env` (advisory's own `.env` is kept out with `DOTENV_CONFIG_PATH`); never printed.
- **Book theme** (`ADVISORY_UI_OVERLAY_DIR/theme.css`) targets `body[data-view="book"|"chat"]`, `<article class="page">`
  per answer, `<figure data-media-ref data-media-status="pending|ready|failed">` and the music ribbon
  `[data-media-kind="audio"]`.
- **avis out roots:** `avis serve` must list the gamestry campaigns dir in `AVIS_SERVE_OUT_ROOTS`, or scene jobs are
  refused (the tools say so).
- Paths: `ADVISORY_ROOT` (default `../advisory` relative to the gamestry repo) and `AVIS_ROOT` (default `../avis`).

## C5. Characters: one face and one voice each (gamestry ↔ avis ↔ advisory; design `EXPLORE-character-identity.md`)

**gamestry model.** A character is a lore entity; its id (slug of the full name, e.g. `lady_vanna_strell`;
the PC Ash = `marisol_teve`) is the key everywhere: asset rows, preset ids, `[[voice:<id>]]` tags, the voice map.
Assets: `campaigns/<c>/lore/assets.jsonl` (SQLite table `character_asset`), files under
`campaigns/<c>/media/characters/<id>/`. avis and advisory never read these; they only see paths and ids.

**avis job `kind: "character"`** (job API 8760): `{kind:"character", model:"klein", params:{prompt, negative, n:1-8,
size:"768x1024", seed}, out_dir:<campaign>/media/characters/<id>, group:"character-<id>"}`. Done = `files` holds the
n images (any names, under `out_dir`). gamestry renames them to `portrait-v<n>.<ext>` and records draft assets.

**Reference images in image jobs:** `params.refs: [{image:<abs path under AVIS_SERVE_OUT_ROOTS>, weight:1.0,
kind:"subject"}]` (≤3, model klein). gamestry sends refs only for cast members with an approved portrait.

**Voices (avis, job API 8760, Bearer):**
- `POST /v1/voices {id, spec}`: spec = C4 compile body minus id, plus optional `gen` and `fx`. Ids: drafts
  `<entity>.v<n>`, approved `<entity>` (re-posted on approve).
- `POST /v1/voices/preview {id, text, lang}` → `audio/wav` bytes (also accepted: JSON `{audio_b64}` or `{file}`).
  gamestry stores it as `media/characters/<id>/voice-v<n>-sample.wav` (the dashboard plays it).
- `DELETE /v1/voices/<id>`: gamestry drops the draft preset after approving (best effort).

**advisory voice map:** `POST /api/tts/voice-map` (header `x-advisory-service-token: $ADVISORY_SERVICE_TOKEN`), body
= the `tts.voiceMap` value `{"xtts": {"<entity id>": "<preset id>"}}` (engine from `BLADES_VOICE_MAP_ENGINE`), the
full map each time (replace, not merge). Sent at game-service start and on every voice approve / retire. Unknown
tag ids keep the narrator voice.

## C6. Session seed: the story so far in a new chat (gamestry → advisory → opencode)

**advisory (opt-in `ADVISORY_SESSION_IMPORT=1`):** `POST /api/sessions/import` (behind auth; the service token from
loopback) body `{title, key?, metadata?, activate?=true, force?=false, dryRun?=false, messages: [{role: "user" |
"assistant", text, display?, createdAt?}]}`. OpenCode 2.x gets a new session through its own transcript import
(`POST /api/experimental/session/import`): real user and assistant messages, ids ascending just before now (the next
turn id sorts after them), agent = `ADVISORY_AGENT`, model = the selected model; the model reads them as its own
history. advisory writes one turn per user message (status `done`, segment text = `display` or `text`, the following
assistant messages as its responses), so chat and book views show the pages. Nothing is dispatched; no turn webhook
fires (the story is not captured twice). `key` is remembered: a second import with it answers 409
`{error:"ALREADY_IMPORTED", existing:{sessionId,title}}` unless `force`. `dryRun` validates and reports `existing`,
writes nothing. 201 `{sessionId, title, turns, activated}`; 400 bad body, 409 no model selected, 501 on a 1.x pin.
`activate` makes it the active conversation (the one the UI opens).

**gamestry:** `just app-history export|import` (`blades history`, `apphistory.py`). Source = the narration log only
(no Claude Code transcripts). Seed user message `# Previously on <Campaign>` (display: "Previously on <Campaign>: the
story so far ..."): table note, session log, cast, earlier exchanges outlined, current state (brief), pending
character choices, open business (ledger), retcons; then the newest exchanges verbatim (player → user, GM → assistant
with that turn's 🎲 lines in front), starting and ending on a GM page, `--turns 40` / `--budget-tokens 40000`
(chars/4). OOC turns left out. `key` = `gamestry:<campaign>:history`, title `<Campaign> — continued`. Read-only on the
campaign. `just voice-table` sets `ADVISORY_SESSION_IMPORT=1`; the GM rules skip the recap when a conversation starts
with the seed.
