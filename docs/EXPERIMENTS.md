# Experiments log: an LLM game master for Blades in the Dark

**Goal:** a rich story, with the most cost-effective helpers for bookkeeping, rules and rolls. MCP, `just`, hooks and presets are only ways to get there.

All dates are 2026-12-06/07. Costs are Claude Code's `total_cost_usd`, an API-price estimate. Play runs on the claude.ai subscription, so read the costs as a usage proxy, not a bill.

Related docs:
- current recommendation: [`../playtest/eval/RECOMMENDATION.md`](../playtest/eval/RECOMMENDATION.md)
- project map: [`../README.md`](../README.md)

---

## 0. Origin: a hand-run playtest
- **What:** a full campaign played with Claude as GM and bookkeeping by hand in [`status.md`](../status.md). Sessions 1–24: the Kellis mirror arc, then the Ledger House arc.
- **Transcript:** [`playtest/session-2026-12-06.md`](../playtest/session-2026-12-06.md) (readable), with the raw `.jsonl` beside it. Converter: [`playtest/convert.py`](../playtest/convert.py).
- **Static save:** [`playtest/story-so-far.md`](../playtest/story-so-far.md), to continue the old way.
- **Observed pain points:**
  - Wanted 0 entanglements (2d keep lowest) skew bad;
  - lots of manual arithmetic;
  - status drift risk.

---

## 1. Headless comparisons (`claude -p`, one-shot scripted session)
- **Scenario:** [`playtest/eval/scenario.md`](../playtest/eval/scenario.md). Sonnet GM; the GM also makes the player's choices.
- **Full write-up per round:** [`playtest/eval/comparison.md`](../playtest/eval/comparison.md).
- **Run dirs:** `playtest/eval/<RUN>/`, each with run.jsonl, transcript.md, report.md and status.md.
- **Tools:** [`cost.py`](../playtest/eval/cost.py) and [`stats.py`](../playtest/eval/stats.py).

| Run | Helper | $ | Turns | Transcript (bytes) | Finding |
|---|---|---|---|---|---|
| [A_manual](../playtest/eval/A_manual) | none, status.md by hand | 0.36 | 14 | 5,985 | 5 rule errors (push after roll, resist XP, rep formula, no passive heat, stress as consequence) |
| [B_mcp](../playtest/eval/B_mcp) | MCP v1 (gatekeeper) | 0.59 | 39 | 3,228 | 0 rule errors, but thin prose |
| [C1](../playtest/eval/C1_mcp2) / [C2](../playtest/eval/C2_mcp2) | MCP v2 helper (soft rules, reminders, hooks, journal) | 0.54 / 0.60 | 33 / 35 | 6.4k / 8.9k | prose came back; hooks wove threads; repeated reminders were noise |
| [D1](../playtest/eval/D1_mcp3) / [D2](../playtest/eval/D2_mcp3) | MCP v3 (dedupe, pre-action ⚠, pronouns) | 0.55 / 0.50 | 36 / 32 | 8.4k / 8.0k | the Shadow reminder prevented trauma in both runs |
| [E1](../playtest/eval/E1_default) | MCP v4 terse, default harness | 0.42 | 32 | 8.4k | terse results: −16% cost, prose kept |
| [E2](../playtest/eval/E2_lean) | MCP v4 terse, lean harness | 0.32 | 27 | 4.6k | lean harness: −24% cost, but prose halved |
| [F1](../playtest/eval/F1_lean_terse) | lean + `helper_terse` preset | 0.35 | 32 | 4.6k | reminders worth about $0.06 |
| [F2](../playtest/eval/F2_lean_silent) | lean + `silent_bookkeeper` | 0.29 | 26 | 5.1k | cheapest; threads left open |
| [G1](../playtest/eval/G1_cli) | CLI + just, no MCP | 0.27 | 35 | 6.0k | base context 4.6k (vs 18–28k); about 10 calls wasted on CLI syntax |
| [G2](../playtest/eval/G2_cli_hooks) | CLI + hooks (journal from chat) | 0.31 | 29 | 4.5k | auto-journal failed headless (no chat prose in `-p`) |
| [H1](../playtest/eval/H1_cli) / [H2](../playtest/eval/H2_cli_hooks) | CLI after syntax fixes | 0.12 / 0.21 | 14 / 22 | 4.1k / 2.8k | cheap but cut corners; showed headless is not a fair story test |

**Cost drivers measured:**
- (calls × context size) re-read from cache;
- cache writes of every new token, including tool results that stay in context forever;
- output including thinking;
- a fixed base context: Claude Code's default prompt and tools ≈ 25–28k, lean ≈ 17k, CLI ≈ 4.6k.

Biggest levers, in order: response size (terse), call count (batching, combined calls), base context (lean harness or CLI).

---

## 2. Live-play simulator (multi-turn, like interactive Claude Code)
- **Simulator:** [`playtest/eval/sim/simulate.py`](../playtest/eval/sim/simulate.py).
  - The GM is `claude -p --resume <session>`, one process per player turn, so Stop/UserPromptSubmit hooks fire as in interactive play.
  - The player bot is Sonnet with no tools, writing in the user's terse style.
  - Variants: `manual | mcp | mcp_lean | cli | cli_hooks | cli_full | cli_enforce | cli_lore`.
  - The `GM_MODEL` env var picks the GM model; `SCENARIO` picks the scenario ([`scenario2.md`](../playtest/eval/sim/scenario2.md) forces a manual upkeep payment, a list loadout and Protect).
- **Measurement gotchas:**
  - With `--resume`, `total_cost_usd` is **cumulative**; the simulator now records deltas.
  - After a Stop-hook block, `result` holds only the last message; the simulator reads the full turn from the session JSONL.
- **Judging:**
  - Each batch gets a **blind Opus story judge**: transcripts anonymised, tool names masked, wrap-up cut from batch 4 on. Rubric A Prose, B Continuity, C Agency, D Rules, E Pacing, /50 total.
  - Plus an **Opus bookkeeping audit**: rule errors, drift between chat and state, forgotten items, invented dice, transcript completeness.
  - Keys: `sim/blind*/_key_DO_NOT_SHOW.json`.
  - **Judge noise is about ±6 points:** the same transcript scored 36 and 28 under different judges. From batch 3 on there are 2 runs per setup, with the batch-1 MCP run as a fixed anchor (it scored 39, 43, 41, 40).

### Batch 1: five variants (round 8 helpers)
Results: [SUMMARY_batch1.md](../playtest/eval/sim/SUMMARY_batch1.md), [judge_story.md](../playtest/eval/sim/judge_story.md), [audit_bookkeeping.md](../playtest/eval/sim/audit_bookkeeping.md).

| Variant | Story /50 | Bookkeeping rank | GM $ | Turns | Finished |
|---|---|---|---|---|---|
| [run_cli_hooks](../playtest/eval/sim/run_cli_hooks) | 36 | 1 | **0.33** | 13 | yes |
| [run_cli](../playtest/eval/sim/run_cli) | 34 | 2 | 0.46 | 15 | yes |
| [run_mcp](../playtest/eval/sim/run_mcp) | **39** | 3 | 0.94 | 17 | yes |
| [run_mcp_lean](../playtest/eval/sim/run_mcp_lean) | 27 | 4 | 0.68 | 17 | yes |
| [run_manual](../playtest/eval/sim/run_manual) | 36 | 5 | 1.37 | 24 | **no** |

Findings:
- 0 invented dice and 0 numeric drift in every helper run.
- Failures were rulings: resists auto-rolled without consent (one unconsented trauma), armor scope, threads and facts never written back.

### Batch 2: round 9 (consent-gated consequences), extras, models
Results: [judge_story2.md](../playtest/eval/sim/judge_story2.md), [audit_bookkeeping2.md](../playtest/eval/sim/audit_bookkeeping2.md).

| Run | Setup | GM | Story | GM $ | Turns | Finished |
|---|---|---|---|---|---|---|
| [b2_hooks](../playtest/eval/sim/b2_hooks) | cli_hooks | Sonnet | **37** | 0.60 | 18 | yes |
| [b2_mcp](../playtest/eval/sim/b2_mcp) | mcp | Sonnet | 36 | 1.22 | 21 | yes |
| [b2_full](../playtest/eval/sim/b2_full) | cli + enforce + ambient + oracles + style anchor | Sonnet | 25 | 0.87 | 26 | **no** |
| [b2_full_opus](../playtest/eval/sim/b2_full_opus) | full | Opus | 28 | 1.43 | 11 | yes |
| [b2_full_haiku](../playtest/eval/sim/b2_full_haiku) | full | Haiku | 19 | 0.04 (cost reading doubtful) | 15 | yes |

Findings:
- **Consent works:** about 22 player-chosen resists, 0 auto.
- **Both decision threads were closed in every run** (0 runs in batch 1).
- **The "full" stack hurt:** meta talk leaked, and false-positive Stop blocks hid replies.
- **Oracles were never used.**
- **Haiku kept the books** but judged poorly. **Opus** wrote the best prose, but resolved beats off-screen.

### Batch 3: round 10 (precision hooks, waivers, roll guard), 2 runs each
Results: [judge_story3.md](../playtest/eval/sim/judge_story3.md), [audit_bookkeeping3.md](../playtest/eval/sim/audit_bookkeeping3.md).

| Setup | Story (runs) | Avg | Avg $ | Dice shown to the player |
|---|---|---|---|---|
| [b3_mcp_1](../playtest/eval/sim/b3_mcp_1), [_2](../playtest/eval/sim/b3_mcp_2) | 38, 36 | **37** | 1.10 | 21/22 |
| [b3_enforce_1](../playtest/eval/sim/b3_enforce_1), [_2](../playtest/eval/sim/b3_enforce_2) | 29, 31 | 30 | 0.62 | 8/34 |
| [b3_hooks_1](../playtest/eval/sim/b3_hooks_1), [_2](../playtest/eval/sim/b3_hooks_2) | 29, 28 | 28.5 | 0.48 | **2/31** |

Findings:
- **The key story loss:** CLI tool output is invisible to the player, so the dice were never shown.
- **The Stop hook is now precise:** 0 false blocks.
- **Unearned XP was still possible** by 4 routes.

### Batch 4: round 11 (🎲 player line, XP integrity, aliases, lore), scenario2
Results: [judge_story4.md](../playtest/eval/sim/judge_story4.md), [audit_bookkeeping4.md](../playtest/eval/sim/audit_bookkeeping4.md).

| Setup | Story (runs) | Avg | Avg $ | Dice shown |
|---|---|---|---|---|
| [b4_hooks_1](../playtest/eval/sim/b4_hooks_1), [_2](../playtest/eval/sim/b4_hooks_2) | 37, 37 | **37** | **0.58** | 33/33 |
| [b4_mcp_1](../playtest/eval/sim/b4_mcp_1), [_2](../playtest/eval/sim/b4_mcp_2) | 37, 32 | 34.5 | 1.28 | 32/32 |
| [b4_lore_1](../playtest/eval/sim/b4_lore_1) | 31 | 31 (n=1) | 0.78 | 18/19 |

Findings:
- **83/84 rolls were visible.**
- **CLI rule errors fell** from 4.0 to 1.0 per run.
- 0 invented dice, 0 junk factions, 0 firm unearned XP.
- Manual upkeep, list loadouts and Protect all worked.

### Progression summary

| Batch | CLI+hooks story / $ | MCP story / $ |
|---|---|---|
| 1 | 36 / 0.33 | 39 / 0.94 |
| 2 | 37 / 0.60 | 36 / 1.22 |
| 3 | 28.5 / 0.48 | 37 / 1.10 |
| **4** | **37 / 0.58** | 34.5 / 1.28 |

The player bot adds about $0.2–0.45 per simulated session; it is not part of real play.

---

## 3. biglab: memory for a big campaign
- **Code and docs:** [`biglab/README.md`](../biglab/README.md); results in [`biglab/RESULTS.md`](../biglab/RESULTS.md).
- **World:** a synthetic 34-session campaign. 386 files, 1.12 MB, 130 NPCs, 100 planted facts plus traps. Generator: [`biglab/gen/worldgen.py`](../biglab/gen/worldgen.py), seed 1337. Answer key in `biglab/key/`.
- **Harness:**
  - strategies: [`biglab/runner/strategies.py`](../biglab/runner/strategies.py);
  - runner: [`biglab/runner/simulate.py`](../biglab/runner/simulate.py);
  - checker: [`biglab/checker/judge.py`](../biglab/checker/judge.py), a two-stage judge.

| Strategy | Quiz recall | Proactive use | Contradictions | Hallucinations | $/session |
|---|---|---|---|---|---|
| S0 raw files (grep) | 71% | 36% | 19 | 11 | 0.70 |
| S1 LLM-extracted wiki | 84% | 72% | 6 | 6 | 0.62 |
| **S2 fact store + explicit `lore who`** | **90%** | **75%** | 9 | 9 | **0.53** |
| S2-det (no LLM extraction) | 21% | – | 14 | 8 | 0.28 |
| S3 store + injection | 81% | 67% | 6 | 8 | 0.48 |
| S4 rolling summaries | 75% | 61% | 10 | 10 | 0.34 |
| S5 hybrid | 86% | 69% | 8 | 5 | 0.60 |
| S6 BM25 passages | 85% | 57% | 10 | 6 | 0.77 |
| S7 store + lookup rule + named-only injection | 90% | 71% | 6 | 9 | 0.54 |

Findings:
- **LLM extraction is the biggest lever:** +69 points of recall.
- **Injection makes the GM stop looking things up.** Use it as a safety net, only for NPCs the player names.
- **Passages help with multi-file facts:** S6 scored 79% on those.
- **Total biglab usage:** about $27.

The lore add-on was merged into blades_mcp as [`src/blades_mcp/lore/`](../blades_mcp/src/blades_mcp/lore).

---

## 3b. canonlab: canon from the append-only narration (round 14)
- **Code and docs:** [`canonlab/RESULTS.md`](../canonlab/RESULTS.md). Helper code is in [`blades_mcp/src/blades_mcp/canon/`](../blades_mcp/src/blades_mcp/canon), documented in the "Round 14" section of `blades_mcp/README.md`.
- **World:** the REAL campaign. The 3 sessions were bootstrapped into the narration log: 415 entries plus 9 retcons for known wrong canon (Marr's debt/canal/grandson, Kestrel "angry", Vanna "vampire"…). Answer key: 35 quiz questions answered with narration ids.
- **Harness:**
  - The GM is `claude -p --resume` inside a per-run table copy that starts from the live state.
  - A Sonnet player bot knows canon, asks 10 scheduled quiz questions and corrects contradictions.
  - Sessions are 16 turns.
  - A Sonnet canon judge scores every turn; a blind Opus story judge scores mixed groups of 4, with v0/v5 as anchors.

| Variant (Sonnet GM) | Runs | Story /50 | Contradictions (major) | Player corrections | Quiz recall | GM $ + checks |
|---|---|---|---|---|---|---|
| v0: current table (no narration) | 2 | 26.8 | 9.5 (2.5) | 5.0 | 0.88 | 0.73 |
| v1: recall + table manners | 1 | 29.5 | 3 (1) | 2 | 1.00 | 0.63 |
| v2: + LLM dossiers | 1 | 26.5 | 5 (3) | 3 | 1.00 | 0.87 |
| v3: + recall_inject | 1 | 29.0 | 10 (2) | 3 | 0.85 | 0.83 |
| v4: errata (r1 pre-fix / r2 fixed) | 2 | 27.0 | 7 (3) | 4 | 0.97 | 0.80 |
| **v5: gated** | 2 | **33.5** | **2.5 (0.5)** | **1.5** | **1.00** | 0.92 |
| v6: full | 1 | 27.5 | 8 (1) | 3 | 1.00 | 0.82 |
| v7: ideate | 1 | 32.0 | 2 (0) | 3 | 1.00 | 1.33 |
| v8: inject + errata (fixed) | 1 | 29.0 | 6 (2) | 2 | 1.00 | 0.84 |
| v5 gated, **Opus** GM | 1 | 40 | 8 (4) | 4 | 0.85 | 2.48 |

Findings:
- **Recall before claims is the big lever.** Contradictions fell from 9.5 to 3, and recall reached 100%.
- **Gated canon checks add a cheap second net.** Gated scored best overall: 2.5 contradictions and +6.7 story points, at about $0.03 per session in Haiku checks.
- **Checking every reply (full) is worse than gated.** Its noise makes the GM hedge.
- **Ideate is as accurate as gated, but slow.** It takes 44 s per turn, costs +45% and leaked meta talk.
- **Errata mode was broken before the fix.** UNSUPPORTED findings became corrections, and the GM opened 10 of 16 replies with "A correction from your GM". Now only contradictions become errata (1 per session).
- **Dossier auto-injection does not help,** as in biglab.
- **Opus writes the best prose but errs more and decides for PCs.**
- **Stale live-state threads (t2, t3, t9) cause recap errors in every variant.**
- **Total canonlab usage:** about $25 (sims, judges and ingest).

---

## 4. Helper development rounds (blades_mcp)
Details per round are in [`blades_mcp/README.md`](../blades_mcp/README.md), in the "Round N" sections. Tests: [`blades_mcp/tests/`](../blades_mcp/tests), test_roundN.py; **510 tests pass**.

| Round | Change | Triggered by |
|---|---|---|
| 1 | MCP server: JSON state, rules engine, 20 tools, import of status.md | design |
| 2 | Soft rules (warn, not block), reminders, auto_applied, hooks, journal, session_brief, batching | B was thin, so "helper not gatekeeper" |
| 3 | Dedupe/rotation, compact options, NPC pronouns, pre-action ⚠, pacing and cohort hints | C1/C2 noise |
| 4 | Terse responses (−69% size), combined roll+consequence, resist-first | price analysis |
| 5 | **Every behaviour a feature flag**, presets (`strict_clerk`, `helper_full`, `helper_terse`, `silent_bookkeeper`), the `configure` tool | user: tunable knobs |
| 6 | **CLI + justfile + hooks** variant, lint, session reader | user: no-MCP alternative |
| 7 | CLI syntax and help, attribution of chat prose to rolls, undo strikes journal entries | G1/G2 friction |
| 8 | Enforcing Stop hook, ambient prompt hook, oracles, play-table template, handoff, style anchor | ideas to test |
| 9 | **Consent-gated consequences**, armor scope, payoff sanity, session-end gate | sim batch 1 |
| 10 | Precision Stop hook, waivers, roll guard, typed notes, Protect, resist policy | sim batch 2 |
| 11 | **🎲 player line**, XP integrity, aliases, MCP meta-leak prefix, **lore merge** | sim batch 3 |
| 12 | Consequence lifecycle, strict confirms, XP evidence, journal fidelity, parsing hygiene | sim batch 4 |
| 13 | **Live HTML dashboard** (`just dashboard`, http://127.0.0.1:8777), `dashboard` chat-quieting preset | user request |

---

## 5. Conclusions so far
- **Arithmetic is solved by any helper.** The remaining quality is about GM judgment, consent, and what reaches the player.
- **More machinery is not better.** The enforce, ambient, oracle and style stack lowered story scores. Helpers must stay invisible to the fiction.
- **Visibility matters:**
  - the player must see the dice: the 🎲 line raised CLI story from 28.5 to 37;
  - the dashboard moves state out of the chat.
- **Recommended setup:** CLI + just + hooks, Sonnet GM, `helper_terse`, about $0.58 per live session, played in [`table/`](../table).
- **For a long campaign:** add lore (LLM ingest after each session, `lore who` per scene).
- **For canon:** keep the append-only narration log (captured by hooks), require `just recall` before claims, and set `canon_check=gated` (canonlab).

## 6. Open ideas not yet tested
- One long session vs a fresh session per scene, using `just handoff`.
- A multi-session mini campaign, to test continuity across sessions.
- Player-style robustness: chatty, rules-lawyer and chaotic players.
- A two-agent split: Sonnet storyteller plus a Haiku clerk subagent.
- Lower `--effort` for the GM.
- Lore over several runs in the real campaign, once it grows.
