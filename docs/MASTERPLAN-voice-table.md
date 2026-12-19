# Masterplan: the voice table (gamestry × advisory × avis)

Status: DRAFT for review. Nothing is built yet. Written 2026-12-19.

---

## 0. The request, verbatim

> now lets plan a wider goal. we want to keep the way to be possibly played with claudecode session BUT we want to add some more ways to play. we want to be ableonclide the work in ..advisory sibling repo that usesspeech to text and text to speech tonterct with opencode which is an option i would 'ike to use too. and in a sibling avis repo we have helers for image music amd video models which i want to be abke to use too. the master goal would be just that advisory keeps its function and we would be able to play in claudecode or using andescendant functionality from advisory. this needs directions in claudemmd too for developing amd separate playing claude md from developing claude md i suppose that table directory solves it. and then we want to be able to connect everything we have to the advisory opencode style. it should keeo its functionality for being able to speak and 'isten but we should also be able to control it with buttons meaning tjat speech to text wouldhave an otption to write things into a chat and not send them or send them as they are coming advisory style. advisory has already options for that i suppose we need to explore it. just command then here should be able to start a session and serve it. and also another functionality we wou'd need to be able to make the UI t onky write sruff but also show images the story wou'd be generaring with helper scriots from the avis and play music that it generates for scenes again from avis. videos alter too from avis but for now they take too long. and we should beable to write in the app not onky by text to speech. it might need to be able to switch xtts and other models in the gpu as needed. Core functionalities belong to advisory and soecialising as playing games belong to this repo. one style we should aim to should read as a book that could speak if we turn it on. also specific serving of the advisory opens the possibilty to show also the dashboard of the game we are creqring. And some more changes could be helping since claudecode saves things as files we could use the fact that opencode has a database and add another backend the possibility to use the database instead of files for the gaming since it migjt be more compact and anither tabkes beside opemcode chats coukd hold eith master key ids the data related to the sessions.it coukdd grow with the images amd music generated. now this needs carefull planning and exploring go plan explore and create a masterplan with our words verbatim and what follows from it as exploration resukts amd then we will go build it after we review everutyhing

## 0b. Review answers, verbatim (2026-12-19)

> nice yes the toolingsnare mcp inputs, adding images is a placeholder in the text as if the book and the images materialise when generated (goes async)n music also materialises when generated (instrumental so if it speaks it should not be disruoted), adviosry needs the things you stated yes, images sdxl js ok because imahes materialising after a minute are OK also we can make them smaller. the mcp that generates stuff should be able to switch different things on gpu and yes its a mcp but not onky because it needs to be called by the system not just from the session but that is ok i guess. basic dvisory holds the xtts it can delegate to a multimedia service and just send whwt it needs and it wou'd get generted (or advisory can retain its hold of it as another env var mode thats ok for different deployments) remember to asldd tests that test that advisory and gamestry retain the functionality it haas now so we do not kiloything. advisory we are now the develoer so please commit them push them. make advisory use the latest version two do it as upgrade step of advisory so that it uses the lates but pin it please yes. the players should be able to switch mode' as advisory does allows, separate gamestry db is ok, book view is ok amd chat respinses are own there under book right? pictures and mjsic at scene stsrts and the GM has the option to make them by book feeling i mean that images are inside text as if reading a book. english onky for now but generic so that it works if neededn for starters only desktop browser please. advisory has a deployment we can upgrade that ofc too but backwards compatible features apways please.

**What these answers settle** (each one is folded into the sections below):

| Topic | Settled |
|---|---|
| Tools | Game tools go to the agent as MCP. |
| Images | Each image starts as a placeholder in the text and fills in when generated (async, like a book). sdxl, smaller size. |
| Music | Fills in when generated. Instrumental only, and it never interrupts speech. |
| Media service | Switches models on the GPU. It has two front doors: MCP for the GM session, and HTTP for the system (scene-start hooks). |
| XTTS | Mode A: advisory keeps XTTS itself (today's behaviour, default). Mode B: advisory delegates speech to the multimedia service. An env var picks the mode per deployment. |
| Regression tests | Tests guard everything that advisory and gamestry do today. |
| opencode | Upgrade advisory to the latest opencode (2.x), pinned, as its own advisory upgrade step. |
| Players | Players switch voice/flow modes as advisory already allows. |
| Storage | A separate `gamestry.db` (not inside opencode's DB). |
| Book view | The default view. The chat responses *are* the book pages: the same stream, rendered as a book; the chat view is a toggle. |
| When media is made | At every scene start, and whenever the GM chooses ("book feeling"). Images sit inside the text. |
| Language | English only for now, built language-generic. |
| Platform | Desktop browser only for now. |
| Compatibility | Every advisory change is backwards compatible, and the production deployment gets upgraded too. |
| Advisory changes already done | (1) XTTS idle stop + Start XTTS button, (2) `.opencode/goals/` untracked. Unit tests 601 pass, lint clean, typecheck still 144 known errors. Merged to master and deployed (see §6). |

## 1. The goals, restated (each traced to the words above)

| # | Goal | From |
|---|---|---|
| G1 | Claude Code play stays exactly as it is today | "keep the way to be possibly played with claudecode session" |
| G2 | A second way to play: advisory (voice + opencode) | "add some more ways to play … advisory … interact with opencode" |
| G3 | advisory keeps working as the advisor it is today | "advisory keeps its function" |
| G4 | Generic features go into advisory; game-specific ones live in gamestry | "Core functionalities belong to advisory and specialising as playing games belong to this repo" |
| G5 | Separate developer and player instructions, for both Claude Code and opencode | "separate playing claude md from developing claude md … table directory solves it" |
| G6 | Speak and listen, and also drive it with buttons. STT can either write a draft into the chat without sending, or send as it arrives | "write things into a chat and not send them or send them as they are coming" |
| G7 | Typed input in the app | "write in the app not only by text to speech" |
| G8 | One `just` command starts and serves a session | "just command then here should be able to start a session and serve it" |
| G9 | The UI shows scene images and plays scene music from avis; video comes later | "show images … play music … videos later" |
| G10 | GPU swapping between XTTS and the avis models | "switch xtts and other models in the gpu as needed" |
| G11 | A "book" style: reads like a book, can speak when turned on | "read as a book that could speak if we turn it on" |
| G12 | The game dashboard shown inside the served app | "show also the dashboard of the game" |
| G13 | An optional database backend in place of files, keyed by opencode session ids, also holding media | "use the database instead of files … tables beside opencode chats … master key ids … images and music" |

## 2. What exploration found

### 2.1 advisory (`/mnt/work4t/Projects/advisory`)

**How it works**
- A Node 20 + Hono + better-sqlite3 app with a no-build vanilla JS UI.
- It spawns its own `opencode serve` inside bwrap and talks to it over HTTP + SSE (`prompt_async` only). It has its own DB, `data/advisory.db`.
- `just dev` serves on port 8730. `just dev-voice` serves on 8790 with `data-dev`.

**Already there, and useful to us**
- **Workspace pointing.** `ADVISORY_WORKSPACE_DIR` / `ADVISORY_WORKSPACE_ALLOWLIST` can point opencode at `gamestry/table`. opencode then reads that repo's AGENTS.md.
- **Config hooks:**
  - `ADVISORY_CONFIG_DIR`: our own `opencode.base.json` + `AGENTS.md`;
  - `ADVISORY_OPENCODE_OVERLAYS`: extra **MCP servers**, providers, plugins;
  - `ADVISORY_INSTRUCTIONS_FILES`, `ADVISORY_PROFILES_DIR`, `ADVISORY_DATA_DIR`, `PORT`;
  - any setting can be set via env.
- **STT engines:** Parakeet (default, CPU), whisper.cpp (CUDA optional), WebSpeech, and others.
- **Send controls:** always-on Silero VAD; the Auto-send toggle; flow presets (Continuous / Conversational / Think it through / When addressed / Manual); "Send now"; per-segment Skip/Include; `flow.interrupt` = queue|early|interrupt.
- **TTS:** XTTS (GPU, about 2 GB VRAM, 75–200 s load, lazy start, idle stop), Piper (CPU), browser, cloud engines.
- **Narrator:** `narrator.final=chunked_full` reads the whole answer aloud. That is the basis for "a book that speaks".
- **`/?present=1`:** a read-only observer view. This is the precedent for a book/dashboard view.

**Gaps (all generic, so all belong in advisory core per G4)**
1. **No typed chat input and no editable draft.** Segments pile up in the sidebar; they are not text in a box. `history.sendMessageManually()` exists but nothing uses it.
2. **Answers render as plain `textContent`.** There is no markdown and no images, audio or video.
3. **The agent name `'advisory'` is hard-coded** in `server/dispatch/worker.js`.
4. **No UI extension point:** no static overlay directory, no panels or iframe slots.
5. **No GPU arbiter.** advisory ignores avis's `gpu.lock`.
6. **The bwrap sandbox** hides the GPU, `just`, `uv` and sibling repos. The network is shared, so loopback services are reachable.
7. **opencode version:** advisory pins **1.17.18**; the host has **2.3.2**.
8. **The production `.env` uses `AUTH_MODE=cf` and `./data`.** The game launcher must use its own data dir, its own port and `AUTH_MODE=dev`.
9. **advisory has uncommitted changes right now** (server/app.js, index.js, runtime.js, tts/routes.js, xtts/server.py, settings-panel.js, DEPLOY.md, install-systemd.sh). Land or stash them before we touch advisory.

### 2.2 avis (`/mnt/work4t/Projects/avis`)

**What it is**
- v0.1, standard library only, a CLI plus a Python API.
- Local open-weight models through headless ComfyUI (images, video) and per-backend venvs (music). No API keys.
- Calls are **synchronous and blocking**. ComfyUI is **started cold for every call**.
- An exclusive `flock` on `/mnt/work4t/models/gpu.lock` serialises every job.
- The library raises `SystemExit`/prints on errors, so call it as a subprocess or wrap it.

**GPU:** one **GTX 1080 Ti, 11 GB**. It fits one heavy job at a time.

**Measured speeds on this card**

| Kind | Option | Time | VRAM | Fit for play |
|---|---|---|---|---|
| Image | `sdxl` | ~1 min (first 141 s) | | best for live play |
| Image | `klein` | ~3.4 min | | better looking |
| Image | `zimage` | 2.5–3 min (cold ~10 min) | | |
| Music | `sa3` | 14 s per 90 s + 58 s load | 2.1 GB | **ideal scene ambience** |
| Music | `acestep` | 40–90 s per track + ~90 s load | 8–9.5 GB | songs |
| Video | `wan22` | ~13.5 min per 2 s clip | | not for live play (matches "later") |

### 2.3 gamestry (this repo)

**Layout**
- `table/` is already the player folder: `table/CLAUDE.md` is the GM persona.
- `blades_mcp/play/CLAUDE.md` is a byte-identical template copy.
- There is **no developer CLAUDE.md** anywhere. Developer guidance lives in README/status/ideation plus the root `table_guard` hook.

**The game toolkit**
- The game runs through `just` → `blades` CLI (`bcli.py`).
- An MCP server with 32 tools (`server.py`, FastMCP) already exists but the table does not use it.
- Dashboard: `dashboard.py`, stdlib HTTP on port 8777, polled `/api/snapshot`, read-only JSON endpoints. It can be embedded as is.

**Coupling to Claude Code**
- `cchooks.py` reads Claude Code's session JSONL to capture narration, link prose to rolls, and run the roll guard and stop checks.
- An opencode path needs an equivalent fed by opencode events.

**Storage**
- `store.CampaignStore` is only a partial facade. ~25 modules do raw file IO on campaign files: state.json, log.jsonl, snapshots/, transcript.md, recent.json, hook_state.json, narration/ (hash-chained jsonl + HEAD + FTS sqlite), canon/, lore/.

### 2.4 opencode's database

**Format**
- Host opencode 2.3.2 keeps sessions in **SQLite** (Drizzle migrations): `~/.local/share/opencode/opencode.db` → `/mnt/work4t/opencode`.
- The DB is **45 GB**. It has a `recovered_orphans` table, so it has been repaired before.

**Tables of interest**
- `session_v2` (id, directory, agent, model, …), `session_message`, `session_part`.
- A content-addressed `blob` / `blob_ref`.

**advisory's own opencode:** its sandboxed opencode has a *separate* DB under `data/home/...`, on the older 1.17.18 schema.

## 3. Decisions that follow (proposed; please review)

### D1. Two front doors, one game engine
- **Claude Code (unchanged):** `cd table && just play` / `just resume <id>`.
- **Voice table (new):** `cd table && just voice-table` (name open). It starts:
  1. the game service (blades MCP over HTTP + dashboard + media director),
  2. an advisory instance specialised by gamestry's env and config,
  3. and it opens the browser.
- Both doors share `blades_mcp` and the same campaign data. Only one door may be open on a campaign at a time; a campaign lock enforces this.

### D2. Split core and game per G4

| advisory core (generic, useful for the advisor too) | gamestry (game-specific) |
|---|---|
| typed composer + "dictate into composer" STT mode | GM agent prompt (AGENTS.md for table) |
| markdown rendering of answers | blades MCP tools, roll guard, canon capture |
| media message protocol + `/media` route + image/audio players | the "media director": when a scene starts, ask avis for art/music |
| configurable agent name / default agent | Blades book theme, PC sheets, scene prompts |
| *(avis, generic)* multimedia service: GPU switching, job queue, HTTP + MCP | prompts for art/music |
| UI extension: static overlay dir + side panels (iframe) | the dashboard page plugged in as a panel |
| reader ("book") view mode: answers as pages, TTS reads on toggle | campaign DB backend (optional) |
| `ADVISORY_TTS_PROVIDER=local\|media-service` (default local) | scene-start hook → multimedia service |
| music channel separate from the TTS sink, with ducking | per-scene music prompts |

Every advisory change is opt-in (off by default) and covered by advisory's tests. This is how G3 is protected.

### D3. Tools reach the agent over MCP on loopback, not inside the sandbox
- opencode in bwrap cannot see `just`/`uv`/GPU, but it can reach loopback.
- gamestry therefore runs `blades_mcp` as an **HTTP MCP server** (FastMCP streamable-http) outside the sandbox, and injects it through `ADVISORY_OPENCODE_OVERLAYS` (`mcp.blades`).
- The same server exposes `scene_art` / `scene_music` tools that enqueue avis jobs.
- No `ADVISORY_SANDBOX=none` is needed. This keeps advisory's security model intact.
- Claude Code keeps using `just`. The MCP tools and the CLI are already thin layers over `engine.py`.

### D4. A hook equivalent for opencode
The Claude Code hooks do three jobs. Here is how each moves:
- **Context injection** (session_start brief, `[blades now]`): an MCP tool `session_brief` plus AGENTS.md telling the GM to call it, or an opencode plugin that injects it. The plugin is preferred if opencode 1.17.18 supports `chat.message`-style hooks; to verify in phase 1.
- **Canon capture** (narration.jsonl): the game service subscribes to advisory's turn stream. Option A: advisory emits a generic "turn finished" webhook/event (core feature). Option B: read opencode messages via its HTTP API on `session.idle`. **A is cleaner**, and B needs no advisory change.
- **Roll guard / stop checks:** enforced *inside* the MCP tools, so they apply for any agent. The roll tool refuses unless the last player message names the roll. This makes the guard agent-independent, which is better for Claude Code too.

### D5. Developer vs player instructions (G5)
- **New root `CLAUDE.md` (developer):** repo map, test command, invariants (G1 regression tests, never write to the live campaign from dev sessions, commit rules), where advisory/avis live, and "advisory core vs gamestry" rule D2.
- **`table/CLAUDE.md` (player GM, Claude Code)** and **`table/AGENTS.md` (player GM, opencode)** are both **generated from one source**, `blades_mcp/harness/gm-rules.md`, with small per-agent sections (`just` commands vs MCP tool names). `blades_mcp/play/CLAUDE.md` becomes generated output too. A test fails if they drift.
- The `table/` directory stays the play boundary, as you said.

### D6. Input modes (G6, G7), built in advisory core
- **Composer:** a text box with Send. Typing always works, voice on or off.
- **STT modes** (new setting `stt.target`):
  - `send`: today's behaviour, sends as it arrives (with `flow.*` presets);
  - `compose`: transcribed text is **appended into the composer, not sent**. You edit it, then press Send or say a send word.
- **Buttons:** mic on/off, Send, Clear draft, Read aloud on/off, Stop speaking, Skip. The existing Skip/Include and Send now stay.

### D7. Book view (G11) and dashboard (G12)
- **Book view (advisory core: reader mode):**
  - serif typography, one page per GM beat, markdown rendered;
  - images inline at the top of a scene, music as a small "now playing" ribbon;
  - the speaker icon toggles TTS (`narrator.final=chunked_full`, tools/thinking silent).
- **Game theme:** gamestry supplies a CSS theme + page ornaments through the overlay dir.
- **Dashboard:** gamestry registers the existing dashboard (`:8777`) as a side panel or tab via the new panel API. No rewrite now.

### D8. Media pipeline (G9): placeholders that fill in
1. **Who asks.** At every scene start the system asks, and the GM may also ask at any moment ("book feeling"). Both go to the multimedia service (D9): the system over HTTP, the GM over MCP (`scene_art(prompt)` / `scene_music(mood)`). The request returns at once with a job id. The story never waits.
2. **The image appears as a placeholder.** The GM's text carries a marker where the image belongs, e.g. `![art:job_ab12 "the drowned chapel"]()`. The book renders it as a captioned empty plate.
3. **The plate fills in.** When the job finishes, a `media` event `{job, kind, url, caption}` reaches advisory, and the plate fades in the picture. If the job fails, the caption alone stays (it still reads like a book).
4. **Music works the same way.** A scene's music ribbon shows "composing…" and starts playing when ready.
   - Instrumental only (`--instrumental`).
   - Its own audio channel, **ducked under speech, never paused or cut by it, and it never interrupts speech**.
5. **Files.** Saved under `campaigns/<c>/media/` (content-addressed), recorded in the media table (D10), and served by advisory's `/media` route from the workspace.

**Defaults and rules:**
- images `sdxl` at a smaller size (768×512 first; configurable);
- music `sa3` instrumental, 90 s, looped;
- one GPU job at a time; a newer scene's request supersedes a stale queued one;
- video is off and listed in the config as "later".

### D9. Multimedia service + GPU switching (G10)
**One generic multimedia service owns the GPU.**
- It runs models from avis (image, music; video later) and can host XTTS.
- It switches what is loaded on the card as requests come in. Priority: live speech > music > image > video. It holds avis's existing `gpu.lock`, so plain `avis` CLI runs stay compatible.
- **Two front doors to the same job queue:**
  - **HTTP** (`POST /jobs`, `GET /jobs/<id>`, an event stream), for the *system*: gamestry's scene-start hook and advisory's TTS delegation;
  - **MCP**, for the *session*: the GM's tools.
- **It is generic**, with no game knowledge. Proposed home: **avis** (`avis serve`), since avis already owns the models, profiles and lock. Gamestry only sends prompts.

**Advisory's XTTS gets an env var mode (backwards compatible):**
- `ADVISORY_TTS_PROVIDER=local` (default) = today: advisory manages its own XTTS sidecar (managed or external/systemd, idle stop).
- `ADVISORY_TTS_PROVIDER=media-service` + `ADVISORY_MEDIA_SERVICE_URL` = advisory sends text + voice and gets audio back. The service decides when XTTS is on the card.
- **While the GPU is busy** with a long image/music job, speech falls back to **Piper (CPU)** (`tts.fallbackEngine` already exists) or waits, per setting.
- **Fit on 11 GB:** XTTS 2 GB + sa3 2.1 GB could share the card. That is a later optimisation; v1 loads one model at a time.

### D10. Storage backend (G13)
**Recommendation: do NOT add tables inside opencode's own `opencode.db`.**
- It is 45 GB and was repaired before.
- Drizzle migrations own its schema and can break or drop foreign tables on upgrade.
- advisory runs a *different* opencode DB on another schema version.

**Instead:**
- **A separate `gamestry.db` (SQLite, WAL)** whose rows carry the opencode `session_id` (and Claude Code session id) as keys. This is what you asked for, minus the shared file.
- A read-only `ATTACH` gives joins to opencode sessions when needed.
- **Tables:** campaign, game_session (↔ opencode/claude session ids), state_snapshot, event_log, narration (hash chain kept), journal, ledger, lore, media (path, sha256, kind, prompt, model, seed, scene_id, job status).
- ~~**Media bytes stay files** under `campaigns/<c>/media/`.~~ Revised 2026-12-19 (player: "everything deserves commit
  or to live in the session database (like voices and images too)"): media bytes live in `gamestry.db` too, see Status.
- **Order of work:**
  1. introduce a real `Storage` interface in blades_mcp (the ~25 raw-IO modules go through it);
  2. FileStorage = today's behaviour (G1 untouched);
  3. SqliteStorage behind `BLADES_STORAGE=sqlite`;
  4. a two-way export/import tool.
- **This is the biggest refactor; it comes last.** The voice table works on files first.
- **Status (P7, branch `storage-sqlite`): built.** `blades_mcp/storage.py` (Storage/Space interface; FileStorage =
  today, byte-identical; SqliteStorage = `gamestry.db` behind `BLADES_STORAGE=sqlite`, `$BLADES_DB`). Every module routes
  campaign IO through it (grep test). Whole suite green on both backends (`pytest --storage sqlite`). `blades storage
  import|export --to sqlite|files` (`just storage-import` / `storage-export`) round-trips the golden scene and a copy of
  lantern_tide byte-for-byte, narration chain verified. Live since `fd44ed3` (`table/campaigns/.storage` = sqlite).
- **Status (branch `persist-docs`): media + git snapshot.** Media bytes in the DB: content-addressed `blob(sha, mime,
  size, data)` + `media_file(campaign, path, sha)`; writers (portrait jobs, uploads, `character voice` spec + sample,
  scene art from the watcher) store into the DB; `campaigns/<c>/media/` is a gitignored cache that readers (dashboard
  `/media`, avis portrait refs, advisory) get materialized on demand; the game service materializes it at start.
  `blades storage import-media` ingests an existing media dir (idempotent, hashes re-checked); export to files writes
  media out. `just campaign-snapshot` writes the story from the DB as the tracked text files (git diff = progress),
  also after `advance session_end` and `just deploy-stop` (`BLADES_AUTO_SNAPSHOT=0` = off); never commits.
  Not done: read-only ATTACH of opencode.db, switching a running table without a restart, blob garbage collection.

### D11. Launch (G8)
- `just voice-table [campaign]` in `table/` runs `blades_mcp/harness/voice_table.sh`, which:
  1. checks that advisory, avis and opencode exist and that the GPU lock is free (warn only);
  2. starts the game service (MCP-HTTP + dashboard + media worker);
  3. starts advisory with `AUTH_MODE=dev`, `ADVISORY_DATA_DIR=<repo>/.voice/advisory` (outside the workspace), `PORT=8750`, `ADVISORY_WORKSPACE_DIR=table`, `ADVISORY_CONFIG_DIR=blades_mcp/voice/config`, the overlays (mcp.blades), the UI overlay dir, and the agent name `gm`;
  4. sets `BLADES_PLAY=1` semantics (saved to story);
  5. prints the URL; Ctrl-C stops everything it started.
- `just voice-table --dev` is the unsaved dev mode, mirroring today's play/dev split.

### D12. Keep-what-works tests (written FIRST, before any feature)
**Rule:** both repos get a "baseline" suite that pins today's behaviour, and every phase must keep it green.
- **advisory:**
  - today: 601 unit tests pass, plus the Playwright e2e suite;
  - **new baseline e2e:** the advisor flow with default env (VAD → segments → auto-send → streamed answer → narrator speech); the manual flow (auto-send off → Send now); Skip/Include; XTTS local mode; workspace switch;
  - a **config-compat test**: an old `.env` with no new vars gives identical settings.
- **gamestry:**
  - today: 534 tests pass;
  - **new baseline:** `just play` / `just resume` launch env (BLADES_PLAY=1); Claude Code hooks capture narration; the roll guard blocks; a dev session saves nothing; CLI command outputs (golden 🎲 lines);
  - a **FileStorage golden test**: the bytes of state.json, log.jsonl and narration.jsonl after a scripted scene are unchanged when the Storage layer lands.
- **avis:** current `tests/test_basic.py` plus CLI `--dry-run` goldens; the new service is tested with a fake backend (no GPU needed).

### D13. Advisory opencode upgrade (latest, pinned)
- **A separate advisory step** comes before any game feature: bump `OPENCODE_VERSION_PIN` from 1.17.18 to the latest 2.x (host has 2.3.2; check upstream for newer at upgrade time), pin it, and regenerate `docs/opencode-openapi-<ver>.json`.
- **Re-verify the wire facts in `SPIKE-opencode.md`:** `prompt_async`, SSE event names (`message.part.delta`/`updated`, `session.idle`), message-id ordering, permission replies.
- **The sandboxed DB migrates on first start** (1.x JSON/SQLite → 2.x SQLite). Back up `data/home` first; same for the production deployment.
- **Done when:** the baseline suites (D12) pass on 2.x, and the production deployment is upgraded with its data backed up.

## 4. Phases (each one reviewable and shippable)

Every phase ends with: all baseline suites green in every repo it touched (D12). Advisory changes are backwards compatible and off by default.

Status 2026-12-19: P0, P2, P4, P6 (gamestry side), P7 done and merged on `round15-table-fixes`; the table is deployed
(glt.artisens.eu, see root CLAUDE.md "Deploy"). P1, P3, P5 are advisory work, done on advisory `master` (deployed).
Built beyond the plan: characters (one face, one voice; cast plan; approve), lore tools, app-history import (C6),
media in the DB + git snapshots. Remaining: P8.

| Phase | Where | Delivers | Done when |
|---|---|---|---|
| P0 ✓ | all | Baseline keep-what-works tests (D12); developer CLAUDE.md; single-source GM rules → CLAUDE.md + AGENTS.md | baselines green on today's code; drift test green |
| P1 ✓ | advisory | opencode upgrade to latest 2.x, pinned (D13); deployment upgraded | advisory baseline green on 2.x |
| P2 ✓ | gamestry | blades MCP over HTTP; guard + capture inside tools; opencode 2.x plugin spike | gamestry baseline green; an opencode CLI session plays a scene via MCP |
| P3 ✓ | advisory | composer, `stt.target=compose`, markdown render, configurable agent | advisor mode unchanged by default; new e2e green |
| P4 ✓ | gamestry | `just voice-table`: launch advisory specialised, capture turns to narration | a scene played by voice + typing lands in narration.jsonl with ids |
| P5 ✓ | advisory | book/reader view (default for the game instance) with placeholders, media event protocol, `/media`, music channel with ducking, panel API (dashboard) | placeholders fill in from a fake media event; music ducks under speech |
| P6 ✓ | avis + advisory + gamestry | multimedia service (`avis serve`: HTTP + MCP, job queue, GPU switching); `ADVISORY_TTS_PROVIDER=media-service`; scene-start hook | a scene start shows a plate that fills with an sdxl image within ~1–2 min and starts sa3 music; speech keeps working (Piper fallback while busy) |
| P7 ✓ | gamestry | Storage interface → SqliteStorage (`gamestry.db`) + export/import | all tests pass on both backends; files↔DB round-trip lossless incl. hash chain |
| P8 (open) | later | video (wan22), warm ComfyUI, VRAM co-residency, Android, other languages | — |

## 5. Risks

- **opencode upgrade** 1.17.18 → 2.x (D13): wire facts and the DB migrate. Back up first; the baseline suite must pass before anything else.
- **The GPU is busy right now** (a HeartMuLa job held 9.8 GB during exploration). Integration tests must tolerate a held lock.
- **Image latency 1–3.4 min:** acceptable only if asynchronous. The story must never wait on art.
- **advisory is in production** (Cloudflare, systemd). Every core change is opt-in, and the game instance never shares its data dir or port.
- **Double play:** Claude Code and the voice table on the same campaign at once. The campaign lock refuses the second.

## 6. Questions

**Answered (§0b):**
1. opencode version: latest 2.x, pinned.
2. Storage: a separate `gamestry.db`.
3. Book view: the default.
4. When art/music is made: at scene starts and whenever the GM chooses.
5. Language: English only, built generic.
6. Platform: desktop browser only.

**Answered 2026-12-19, verbatim:** "default is anthropic key opus please avis yes yes merge intoaster and deploy we can work over master"
7. GM model: Anthropic provider (API key), Opus (`anthropic/claude-opus-5-5`) as the default; players can still pick another in advisory's model picker.
8. Multimedia service lives in **avis** (`avis serve`).
9. `xtts-idle-stop` merged into advisory `master` (ad16c3d), pushed, and deployed: DB backed up to `data/backups/advisory-20261219-134038.db`, app restarted at idle, `just health` OK. The installed `advisory-tts` unit already carried `--idle-timeout 1200`. From now on advisory work happens directly on `master`.
