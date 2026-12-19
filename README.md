# gamestry: Blades in the Dark with Claude as game master

A Blades in the Dark campaign (crew **Lantern Tide**: Ash the Lurk, Ilaria the Leech) is played in Claude Code with Claude as GM. Code helpers do the bookkeeping, rules and rolls; the LLM does the storytelling.

This repo holds the campaign, the helper toolkit, and the experiments that tuned it.

- **Experiment history, with every result and cost:** [`docs/EXPERIMENTS.md`](docs/EXPERIMENTS.md)
- **Current recommendation:** [`playtest/eval/RECOMMENDATION.md`](playtest/eval/RECOMMENDATION.md)
- **Why the setup is designed this way (choice ← evidence):** [`docs/DESIGN.md`](docs/DESIGN.md)

---

## Play (the live campaign)

```bash
cd table && just play                    # dashboard in background + Claude Code
# or, in two terminals:
cd table && just dashboard               # → http://127.0.0.1:8777  (live read-only state page)
cd table && claude                       # the GM session
```

What lives in `table/`:
- [`table/CLAUDE.md`](table/CLAUDE.md): the GM role. Rich prose, ask the player at each decision point, copy each 🎲 line into the reply, never mention tools.
- [`table/.claude/settings.json`](table/.claude/settings.json): env (campaign dir), permissions (`just *`), and the **recommended hook set**:

  | Hook event | Handler | What it does |
  |---|---|---|
  | SessionStart | `session_start` | injects the brief and the cheat-sheet |
  | UserPromptSubmit | `prompt_lite` | delivers GM-only next-turn notes and flags 🎲 lines missing from chat |
  | PostToolUse | `post_write` / `post_bash` | lints hand edits; journals chat prose |
  | Stop | `stop` | journals prose next to the dice lines |

- [`table/.claude/skills/blades-gm/SKILL.md`](table/.claude/skills/blades-gm/SKILL.md): rules and commands reference, loaded on demand.
- [`table/justfile`](table/justfile): imports [`blades_mcp/harness/play.just`](blades_mcp/harness/play.just), so all `just` recipes are available.
- `table/campaigns/lantern_tide/`: **the live campaign state.** It holds:
  - `state.json`: the truth;
  - `log.jsonl`: every roll and change, append-only;
  - `transcript.md`: prose and dice;
  - `status.md`: export.

Useful commands inside `table/`:
- `just brief` / `just status`
- `just configure --preset dashboard`: quieter chat; details stay on the dashboard.
- `just undo`
- `just lint --fix`

New table from a seed: `cd blades_mcp && just new-table <dir> --seed lantern_tide`. The code is in [`table.py`](blades_mcp/src/blades_mcp/table.py) and the template in [`blades_mcp/play/`](blades_mcp/play).

**Historical record**, not live:
- [`status.md`](status.md): hand-kept state up to session 24.
- [`playtest/story-so-far.md`](playtest/story-so-far.md): static save of the story.
- [`playtest/session-2026-12-06.md`](playtest/session-2026-12-06.md): the original playtest transcript. Converter: [`playtest/convert.py`](playtest/convert.py).

---

## The helper toolkit: [`blades_mcp/`](blades_mcp)
Full reference: [`blades_mcp/README.md`](blades_mcp/README.md). It covers the tools, the feature flags table, presets, the data model, rules decisions, and one section per development round. **480 tests:** `cd blades_mcp && just test`.

One engine, three interfaces:

| Interface | Entry | Notes |
|---|---|---|
| **CLI + just** (recommended) | [`bcli.py`](blades_mcp/src/blades_mcp/bcli.py), [`harness/play.just`](blades_mcp/harness/play.just) | `blades <cmd>` / `just <cmd>`; tiny context, cheapest |
| MCP server (24 tools) | [`server.py`](blades_mcp/src/blades_mcp/server.py), [`mcp-config.json`](blades_mcp/mcp-config.json) | `claude --mcp-config blades_mcp/mcp-config.json` |
| Claude Code hooks | [`cchooks.py`](blades_mcp/src/blades_mcp/cchooks.py), [`hooks/*.json`](blades_mcp/hooks) | settings variants: `settings.json` (recommended), `-enforce`, `-ambient`, `-full`, `-lore` |

Code map (`blades_mcp/src/blades_mcp/`):

| Area | Files |
|---|---|
| Rules engine (pure) | [`engine.py`](blades_mcp/src/blades_mcp/engine.py), [`consequence.py`](blades_mcp/src/blades_mcp/consequence.py) (pending consequences, resist and armor), [`dice.py`](blades_mcp/src/blades_mcp/dice.py) |
| Helper behaviour | [`features.py`](blades_mcp/src/blades_mcp/features.py) (all flags and presets), [`reminders.py`](blades_mcp/src/blades_mcp/reminders.py) (reminders, hooks, dedupe), [`options.py`](blades_mcp/src/blades_mcp/options.py) (next options, ⚠ lines) |
| Storage | [`store.py`](blades_mcp/src/blades_mcp/store.py) (atomic JSON, log, snapshots, undo, journal), [`importer.py`](blades_mcp/src/blades_mcp/importer.py), [`export.py`](blades_mcp/src/blades_mcp/export.py), [`lint.py`](blades_mcp/src/blades_mcp/lint.py) |
| Extras | [`dashboard.py`](blades_mcp/src/blades_mcp/dashboard.py) (live HTML page), [`handoff.py`](blades_mcp/src/blades_mcp/handoff.py) ("previously on"), [`oracle.py`](blades_mcp/src/blades_mcp/oracle.py), [`lore/`](blades_mcp/src/blades_mcp/lore) (fact store, ingest, who/search, injection) |
| Data (editable JSON) | [`data/rules.json`](blades_mcp/src/blades_mcp/data/rules.json) (rules, house rules, resist mapping, features), [`playbooks.json`](blades_mcp/src/blades_mcp/data/playbooks.json) (7 playbooks, armor scopes, XP triggers), [`crews.json`](blades_mcp/src/blades_mcp/data/crews.json), [`entanglements.json`](blades_mcp/src/blades_mcp/data/entanglements.json), [`oracles.json`](blades_mcp/src/blades_mcp/data/oracles.json), [`gm_checklists.json`](blades_mcp/src/blades_mcp/data/gm_checklists.json) |
| Seeds | [`seeds/lantern_tide.json`](blades_mcp/seeds/lantern_tide.json) (status.md as JSON), [`seeds/lantern_tide_lore/`](blades_mcp/seeds/lantern_tide_lore) |
| GM prompts | [`harness/gm-system*.md`](blades_mcp/harness), [`harness/lore-rule.md`](blades_mcp/harness/lore-rule.md), [`harness/style-anchor.md`](blades_mcp/harness/style-anchor.md) |

**Tuning knobs:**
- `just configure --preset helper_terse|helper_full|strict_clerk|silent_bookkeeper|dashboard`
- individual flags via `--set flag=value`
- or the env `BLADES_FEATURES` (a preset name or JSON).

The defaults are the tested recommendation.

**House rules** encoded in `rules.json`:
- Wanted 0 entanglement is 2d keep lowest (switchable);
- passive heat −2 (Just Passing Through + hidden lair);
- Marr upkeep 1 coin a week;
- extra coin on a downtime roll gives +1d.

**Needs checking:** the heat 4–5 and 6+ rows of the entanglement table are reconstructed, not verified against the book.

---

## Experiments
- **Headless comparisons A–H:** [`playtest/eval/`](playtest/eval), write-up [`comparison.md`](playtest/eval/comparison.md).
- **Live-play simulator:** [`playtest/eval/sim/simulate.py`](playtest/eval/sim/simulate.py). Variants are selected with `python3 simulate.py <variant> <run_dir>`, with `GM_MODEL` and `SCENARIO` env vars. Batches 1–4, with blind judge files `judge_story*.md` and audits `audit_bookkeeping*.md`.
- **Big-campaign memory lab:** [`biglab/`](biglab), with [`RESULTS.md`](biglab/RESULTS.md) and the lore add-on source [`biglab/blades_lore/`](biglab/blades_lore). The add-on is merged into blades_mcp.
- **Canon lab (round 14):** [`canonlab/`](canonlab), with [`RESULTS.md`](canonlab/RESULTS.md). It tests the append-only narration log, recall, dossiers, injection and canon checks on the real campaign, using a canon quiz and a player bot that knows canon.
- **Summary of everything:** [`docs/EXPERIMENTS.md`](docs/EXPERIMENTS.md).

Cost note: play runs on the Claude subscription. `total_cost_usd` is an API-price estimate used only as a usage proxy, and with `--resume` it is cumulative.

---

## Directory map
```
README.md                  ← this file
docs/EXPERIMENTS.md        ← full experiment log (story scores, cost per session, findings)
table/                     ← LIVE campaign table (play here)
blades_mcp/                ← helper toolkit (engine, CLI, MCP, hooks, dashboard, lore, tests)
biglab/                    ← big-campaign memory lab (synthetic world, strategies, checker)
canonlab/                  ← round-14 canon lab (bootstrapped table copy, quiz key, sim, judge, runs)
playtest/                  ← original playtest transcript, story-so-far, eval runs + simulator
status.md                  ← historical hand-kept state (pre-toolkit)
ideation.md                ← early board-game ideation (unused)
```
