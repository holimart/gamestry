# blades_lore — big-campaign world memory for the blades helper

blades_mcp keeps the **mechanics** (stress, clocks, faction status, coin) in `campaigns/<name>/state.json`.
blades_lore keeps the **narrative facts** of a long campaign — who has which scar, what Ash told Inspector Coil, who owes
whom, which notes were retconned — with source + session provenance and supersession, and gets them in front of the GM
at the right moment. It is an add-on: it does not modify blades_mcp and reads its state.json read-only.

## Store (`$LORE_DIR`, default `./lore`; put it next to the campaign: `campaigns/<name>/lore`)
- `entities.json`: id → name, type (npc/faction/location/item/clock), aliases, `blades_id` link.
- `facts.jsonl`: `{id, entity, attr, value, kind, obj, session, source, origin, quote, status, superseded_by, retcon}`.
  kinds: trait, mark, relation, event, promise, debt, lie, secret, claim. origin: parse, llm, gm-capture, manual, blades.
- Supersession: for single-valued attributes (pronouns, eyes, status, leader, holder, safehouse, value...), a retcon beats
  everything, then the latest session wins; the older value stays as `superseded` (shown as "outdated (do not use)").
  blades-origin facts beat both (mechanics are authoritative). Same-session disagreements and NPC claims that contradict the
  record are flagged in `lore conflicts`.
- `chunks.sqlite`: FTS5/BM25 index of raw text chunks for `search` / `recall`.
- `pending.jsonl`: facts auto-captured from GM replies, waiting for `lore accept`.

## Commands (`just lore <cmd>` via `lore.just`, or `python -m blades_lore.cli <cmd>`)
| command | what |
|---|---|
| `ingest <files/dirs> [--llm] [--base DIR]` | deterministic parse (frontmatter, `Key: value` bullets, NPC lists, clock lines, `- **Kind:** ...` errata lines) + FTS index; `--llm` adds Haiku extraction (cached per content hash) |
| `who/what <name>`, `where <place>` | dossier: current traits, lies/promises/debts/secrets first, marks, claims flagged, outdated values |
| `timeline <entity>`, `related <entity>` | all facts by session incl. superseded; relationship graph |
| `search <text>`, `recall <text>` | facts + passages; raw passages only (BM25) |
| `promises`, `lies`, `debts`, `secrets`, `claims` `[who]` | open social obligations |
| `conflicts [--all]` | contradictions for the GM to rule on (`--all` also lists resolved retcons) |
| `scene "<who/where/what>" [--budget 3500]` | size-capped dossier of the entities named, most consequential facts first |
| `check "<draft>" [--llm]` | flags PRONOUN, DEAD, OUTDATED (superseded value), SIDE (left/right) and UNKNOWN names; `--llm` adds a Haiku continuity pass |
| `add <entity> <attr> <value> [--kind K] [--session N] [--retcon]` | record a fact |
| `pending`, `accept <pid…|all>`, `reject …` | review auto-captured facts |
| `link <state.json>` | link to blades_mcp state (by id, then name) |
| `wiki <dir>` | render one markdown page per entity + index.md |

## Recommended use (from biglab/RESULTS.md)
Ingest with `--llm` after every session (deterministic-only parse scored 21% vs 90%), make the GM run `lore who <name>`
before portraying a known NPC (explicit lookups beat injection-only: 75% vs 67% proactive use), keep injection for
player-named entities only (`LORE_INJECT_LAST_REPLY=0`) as a safety net, review `lore pending` at session end.

## Hooks (`hooks/settings-lore.json`)
- **UserPromptSubmit → `hook inject`**: entities named in the player's message (always) and in the last GM reply (with a
  cooldown of `LORE_INJECT_COOLDOWN`=2 turns) get their dossiers injected as `additionalContext`, capped at
  `LORE_INJECT_BUDGET`=3000 chars. Verified: under `claude -p` (v2.1.337) the hook fires on the initial prompt AND on
  `--resume` turns. Log: `$LORE_DIR/inject.log`.
- **Stop → `hook capture`**: sentences in the GM's reply that name a known entity and carry a cue (promised, owes, told,
  scar, dead, secret, stole...) plus unknown proper names go to `pending.jsonl`; `LORE_CAPTURE_LLM=1` adds a Haiku pass.

## Integration with blades_mcp (the merge plan)
1. **CLI/just**: in a play dir justfile, `import '<blades_mcp>/harness/play.just'` and `import '<biglab>/blades_lore/lore.just'`.
   No name clashes: everything is under `just lore ...`.
2. **MCP**: `from blades_lore.mcp_tools import register; register(mcp)` at the end of `blades_mcp.server.build_server`
   (tools are prefixed `lore_`), or run standalone: `python -m blades_lore.mcp_tools`.
3. **Entity link**: `lore link campaigns/<name>/state.json` sets `blades_id` on lore entities and imports pronouns/status/notes
   as `origin=blades` facts that win supersession. blades_mcp's own `hooks` (NPC facts in responses) can call
   `lore.query.dossier(store, eid, budget=300)` for richer hooks.
4. **Hooks**: merge `settings-lore.json` into blades_mcp `hooks/settings*.json` (inject next to session_start; capture next to stop).
5. **Session id**: set `LORE_SESSION` from blades `state.session` so captured facts get the session number.

## Tests
`cd biglab/blades_lore && /mnt/work4t/Projects/gamestry/blades_mcp/.venv/bin/python -m pytest -q tests`
