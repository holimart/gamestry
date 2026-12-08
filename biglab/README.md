# biglab — world memory for a LONG campaign

Question: what is the best way to store a large campaign's world knowledge so that an LLM GM stays consistent
and does not forget details? Measured against a checker that planted the facts. Results: [RESULTS.md](RESULTS.md).

```
biglab/
  gen/worldgen.py, gen/banks.py   seeded generator of the synthetic 34-session campaign "Brine & Ember"
  world/corpus/                   the generated campaign (386 files, 1.1 MB)  <- the raw view (S0)
  key/                            CHECKER ONLY: answer_key.json (100 planted facts), truth.json (dossiers), scenes.json
  blades_lore/                    the add-on helper package (store, ingest, queries, scene, check, hooks, MCP, lore.just)
  build/                          derived stores: lore_full (LLM+parse), lore_det (parse only), wiki/, memory/ (S4)
  runner/strategies.py            the strategies (S0..S7, S2_det): prompt, tools, view builder, justfile, hooks
  runner/simulate.py              GM (Sonnet, claude -p --resume per turn) vs player bot (Haiku); adapted from playtest/eval/sim
  runner/batch.py                 strategies x modes in parallel, then judge
  runner/build_summaries.py       S4 summaries (Haiku)
  checker/judge.py                per-turn Haiku judge + string match against the key -> scores.json
  checker/report.py               scores -> markdown tables
  runs/<batch>/<strategy>_<mode>/ per-run view dirs (ONLY that strategy's files) + conversation.md, turns.jsonl, sim_stats.json, scores.json
```

Python: `PY=/mnt/work4t/Projects/gamestry/blades_mcp/.venv/bin/python` (3.12, has `mcp`, pytest, sqlite FTS5).

## 1. Regenerate the world
```bash
$PY gen/worldgen.py --seed 1337          # -> world/corpus/ + key/  (deterministic for a seed)
```
130 NPCs, 24 factions, 48 locations, 30 items, 12 clocks, 34 sessions (log + 3 transcripts each), prep and downtime notes,
NPC/faction/location/item notes written at introduction (so some are outdated), errata (retcons), clock snapshots,
handouts (letters, ledgers, parish records), rumor tables, player notes.

100 planted facts (key/answer_key.json), each with a quiz question, the canonical answer, accept/wrong regexes and sources:
| type | n | what |
|---|---|---|
| mark | 20 | distinctive look/habit mentioned ONCE in an old transcript ("burn scar across the back of her left hand") |
| lie | 10 | what a PC told an NPC ("Ash told Inspector Coil she was in Severos on the 12th"), truth in the session log |
| promise | 10 | promises/debts, one later paid (must not be "still owed") |
| secret | 10 | confided in a whispered back-room scene |
| retcon | 12 | later errata/log supersedes an older note (pronouns, eyes, safehouse, event date, family, leader, item power, origin) |
| trap | 12 | an NPC's statement contradicted by another file (letter, pawn inventory, parish record, dues ledger, lookout report) |
| combo | 14 | needs 2–3 files (nameless seller identified later; item left with NPC + NPC's stash; sibling + debt) |
| state | 12 | superseded state: latest clock value, who died, new faction leader, who stole an item, a burned location |

12 "focal" NPCs carry 2–4 planted facts each; the play-through visits each of them once.

## 2. Build the stores (blades_lore)
```bash
export PYTHONPATH=$PWD/blades_lore
LORE_DIR=build/lore_det  $PY -m blades_lore.cli ingest world/corpus --base world/corpus          # parse only, ~1 s
LORE_DIR=build/lore_full $PY -m blades_lore.cli ingest world/corpus --base world/corpus --llm    # + Haiku extraction (cached)
LORE_DIR=build/lore_full $PY -m blades_lore.cli wiki build/wiki                                  # S1 wiki
$PY runner/build_summaries.py                                                                    # S4 memory/
```

## 3. Run
```bash
$PY runner/simulate.py S0_raw quiz runs/smoke/S0_raw_quiz --turns 2     # smoke
$PY runner/batch.py runs/batch1 --par 3 --turns 12                       # all strategies x {quiz, play}, then judge
$PY checker/judge.py runs/batch1/S3_inject_quiz                          # (re)judge one run
$PY checker/report.py runs/batch1                                        # tables
```
Each GM turn is `claude -p --model sonnet --setting-sources project,local` (no user CLAUDE.md / user hooks) with the
strategy's `--system-prompt-file`, `--tools`, `--allowedTools` and `--settings` (hooks). `total_cost_usd` is cumulative for a
resumed session; the runner takes deltas. Tool calls and per-API-call context sizes come from the session JSONL in
`~/.claude/projects/`. The runner backs off 10+ min on rate-limit errors instead of recording failures.

Isolation: a run dir holds only that strategy's view (corpus copy, wiki, memory files or a lore dir). `key/`, `world/`,
`build/`, `gen/` are in `--disallowedTools Read(...)`, and every tool call path outside the run dir is audited (`out_of_view`).

## 4. Add a strategy
Add an entry to `STRATEGIES` in `runner/strategies.py`:
- `prompt`: the MEMORY SOURCES paragraph appended to the common GM prompt;
- `tools` / `allowed`: Claude Code tools and permission rules (e.g. `Bash(just *)`);
- `view`: what to copy into the run dir (`corpus`, `wiki`, `memory`, `lore_facts`, `lore_full`, `lore_chunks`; add a branch in `build_view` for new kinds);
- `just`: `None` + `cmds=[...]` to expose selected lore commands as recipes, `"lore"` to import the full `lore.just`, or a list of raw lines;
- `hooks`: `["inject"]` and/or `["capture"]`.
Then `runner/batch.py runs/<batch> --only <name>`.

## 5. blades_lore (the add-on helper)
See [blades_lore/README.md](blades_lore/README.md): commands, hooks, MCP tools, blades_mcp integration point, tests
(`cd blades_lore && $PY -m pytest -q tests`).
