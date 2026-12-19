# Canonlab results (round 14): canon from the append-only narration

**Question.** Does indexing the verbatim narration (recall, dossiers, a ledger, retcons and canon checks) stop the GM from contradicting what was established, and what does it cost in story quality and money?

**Recommendation.**
- Use the new table template (narration capture, table manners, recall before claims).
- Set `canon_check=gated`.
- Keep `recall_inject` off.
- LLM dossiers are optional.
- Keep the Sonnet GM.

Gated was the best variant. Contradictions fell from 9.5 to 2.5 per session (majors from 2.5 to 0.5), player corrections from 5 to 1.5, quiz recall rose from 0.88 to 1.0, and the story score from 27 to 33.5/50. Extra cost was about $0.16 per session in GM calls plus $0.03 in checks, and about 7 s per turn.

## Setup

- **Table.** `table/` is a `just new-table` copy, bootstrapped from the 3 real sessions:
  - s1: 379 entries, s2: 10, s3: 26.
  - 9 known retcons (Marr's debt/canal/grandson motive, Kestrel "angry", Vanna "vampire", passive heat −1, the Greyfen tip, among others).
  - LLM ingest: 1050 facts and 66 ledger items for $0.19, then `ledger reconcile` and a curated ledger.
  - The live `state.json`, `log.jsonl` and `transcript.md` were copied in, so every variant starts from the real current state.
- **Answer key (`key/`).** 35 quiz questions with narration-id answers, including traps. Also `canon_sheet.md`, `retcons.json` and `ledger.json`.
- **Simulation (`sim/simulate.py`, adapted copy).**
  - The GM is `claude -p --resume`, one call per turn, inside a per-run table copy (project CLAUDE.md, hooks, `just`).
  - The scenario continues from s3.t26 ("the counting room"), 16 turns.
  - A Sonnet player bot knows the canon sheet. It asks 10 scheduled quiz questions in its own words (same turns in every run) and corrects the GM when it contradicts canon.
- **Judging (`sim/judge.py`).**
  - A Sonnet canon judge scores every turn: quiz verdict, contradictions vs sheet and retcons, proactive canon use, PC decided without asking, decision point.
  - A blind Opus story judge scores the rubric A–E /50 (`judge_story4.md`), on shuffled mixed groups of 4.
  - v0_none_r1 and v5_gated_r1 were scored in several groups as anchors: v0 got 28/28/30/31 and v5 got 33/36/35/32, so judge noise is about ±2.
- **Cost.** `total_cost_usd` deltas per resumed turn (API-price proxy) and the costs in `narration/checks.jsonl`.

## Variants

| id | template | lore facts (LLM dossiers) | flags |
|---|---|---|---|
| v0_none | old (the live table today) | – | narration absent, all canon features inert |
| v1_recall | new (table manners + recall rule) | – | – |
| v2_dossier | new | yes | – |
| v3_inject | new | yes | `recall_inject=true` |
| v4_errata | new | yes | `canon_check=errata` |
| v5_gated | new | yes | `canon_check=gated` |
| v6_full | new | yes | `canon_check=full` |
| v7_ideate | new | yes | `canon_check=ideate` |
| v8_inj_err | new | yes | `recall_inject` + `errata` |

## Results (16 turns, 10 quiz questions per run; means over runs)

| variant | GM | runs | story /50 | contradictions (major) | player corrections | quiz recall | quiz wrong | proactive canon | PC decided w/o asking | canon tool calls | GM $ | check $ | s/turn |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| v0_none | sonnet | 2 | 26.8 | 9.5 (2.5) | 5.0 | 0.88 | 0 | 49.5 | 4.5 | 3 | 0.73 | 0 | 23 |
| v1_recall | sonnet | 1 | 29.5 | 3 (1) | 2 | 1.00 | 0 | 38 | 5 | 10 | 0.63 | 0 | 19 |
| v2_dossier | sonnet | 1 | 26.5 | 5 (3) | 3 | 1.00 | 0 | 49 | 3 | 15 | 0.87 | 0 | 25 |
| v3_inject | sonnet | 1 | 29.0 | 10 (2) | 3 | 0.85 | 1 | 54 | 1 | 10 | 0.83 | 0 | 23 |
| v4_errata r1 (pre-fix) | sonnet | 1 | 26 | 5 (4) | 5 | 1.00 | 0 | 37 | 1 | 11 | 0.89 | 0.03 | 24 |
| v4_errata r2 (fixed) | sonnet | 1 | 28 | 9 (2) | 3 | 0.95 | 0 | 40 | 0 | 10 | 0.65 | 0.03 | 22 |
| **v5_gated** | sonnet | 2 | **33.5** | **2.5 (0.5)** | **1.5** | **1.00** | 0 | 46 | 2.5 | 20.5 | 0.89 | 0.03 | 30 |
| v6_full | sonnet | 1 | 27.5 | 8 (1) | 3 | 1.00 | 0 | 34 | 1 | 19 | 0.80 | 0.02 | 28 |
| v7_ideate | sonnet | 1 | 32.0 | 2 (0) | 3 | 1.00 | 0 | 57 | 1 | 29 | 1.29 | 0.04 | 44 |
| v8_inj_err (fixed) | sonnet | 1 | 29.0 | 6 (2) | 2 | 1.00 | 0 | 43 | 2 | 7 | 0.81 | 0.03 | 22 |
| v5_gated | **opus** | 1 | **40** | 8 (4) | 4 | 0.85 | 1 | 57 | 8 | 26 | 2.45 | 0.03 | 41 |

Per-run detail:
- v5_gated: r1 had 2 contradictions (0 major) and scored 34 on average over 4 judgings; r2 had 3 (1 major) and scored 34.
- v0_none: r1 had 12 contradictions (3 major) and scored 29; r2 had 7 (2 major) and scored 25. r2 also needed 7 player corrections.
- Raw data per run is in `runs/<run>/canon_scores.json`, `story_scores.jsonl`, `turns.jsonl` and `conversation.md`.

## Findings

1. **Recall before claims is the big step.**
   - **Errors:** v1 (new template plus `just recall`) cut contradictions from 9.5 to 3, and quiz recall rose from 0.88 to 1.0.
   - **What v0 got wrong:** v0 said "the notes don't say who tipped us" (Q07, Pip), called the study "upstairs" and repeated stale recaps.
   - **Cost and speed:** v1 was the cheapest variant ($0.63) and the fastest.
2. **Gated checks add a second safety net at almost no cost.** Gated cut contradictions further, to 2.5 with 0.5 major, and gave the best Sonnet story (B continuity 3–6 vs 2–3 for v0).
   - **Why it is cheap:** the GM itself runs `check-draft` only on replies that name known NPCs. A Haiku post-hoc check catches the rest, at about $0.002 each.
3. **Checking every reply (`full`) did worse than gated:** 8 contradictions and story 27.5. The extra checks raise noise, not accuracy. The checker flags invented details, and the GM hedges ("it asks the player to invent canon").
4. **Ideate (ideator plus grounder) was as accurate as gated** (2 contradictions, top proactive use), with story 32.
   - It costs +45% GM spend and 44 s per turn.
   - It also leaked "running a canon check… command was blocked" to the player.
   - Not worth it as a default.
5. **Errata mode (D3), before the fix, was harmful.**
   - **Bug:** UNSUPPORTED findings (new invented details) became errata, so the GM opened 10 of 16 replies with "A correction from your GM". Several of those were about TRUE canon, for example "the raid came from Marisol's invitation".
   - **Fix:** errata now come only from CONTRADICTION findings with a canon quote, and the GM is told to verify and stay silent if the check was mistaken. After the fix (v8), 1 errata and 1 opener in 16 turns.
   - **Remaining gap:** fixed errata alone still let 6–9 contradictions through. A correction one turn later does not stop the first error.
6. **Auto-injecting dossiers of entities the player named (`recall_inject`) does not help.** It had the most contradictions of the new-template runs (10) and one wrong trap answer. As in biglab, the GM looks things up less when context is injected. Keep it off.
7. **LLM dossiers (v2 vs v1) showed no gain in this short window.** Verbatim recall already answers the quiz. The dossiers' stale ledger items (Workshop "still to unlock", Mira/Tam "missing") even fed recap errors. Keep extraction optional, and run `ledger reconcile` plus a human pass after it.
8. **The Opus GM wrote the best story (40/50) but erred more.** It had 8 contradictions (4 major) and decided PC actions 8 times. It also cost 2.8× the Sonnet GM ($2.45). This matches batch 2: keep Sonnet.
9. **The stale live state caused errors in every variant.** The live `state.json` threads t2 (Mira/Tam "stolen"), t3 (the Jessa burial promise) and t9 (Kestrel's Marr job) are all resolved in canon. They put the same turn-0 recap errors into every variant, including gated. Close them when migrating.
10. **Talk about lookups leaked to the player.** "Canon only says…" and "not in my records" cost D points. The template now says lookups are backstage.
11. **Table manners held in every variant:** every reply ended at a decision point. The new template cut "PC decided without asking" from 4.5 (v0) to 0–3 (v1 had 5, from charging assist stress the player had not chosen).

## Caveats

- There are only 1–2 runs per variant. The judge varies about ±2 on the same transcript, and contradiction counts vary about ±3 between replicates (v0 had 12 and 7).
- The ranking v5 ≥ v7 > v1 > v0 on contradictions is consistent. The story differences of 2 points or less between v1, v3, v6 and v8 are noise.
- The player bot is a Sonnet model holding the canon sheet. It corrects only what it notices.
- One script, 16 turns. Compaction re-injection and the sweeper were unit-tested but not exercised in the simulations.

## Reproduce

```bash
cd canonlab
python3 sim/simulate.py run v5_gated runs/v5_gated_r3 --max-turns 16 [--gm-model opus]
sim/queue.sh name:variant[:model] ...                    # <=3 runs at once
python3 sim/judge.py canon runs/<run>                     # Sonnet canon judge
python3 sim/judge.py story runs/a runs/b runs/c runs/d    # blind Opus story judge, mixed group <=4
python3 sim/judge.py report                               # the table above
```

## Addendum (2026-12-12): "player's hands" agency rules
These rules were added to `blades_mcp/play/CLAUDE.md` and copied to the live table. They are nine hard rules: no PC speech, no extra PC actions, no spending, no choosing the roll, decisions stay pending, one beat then stop, and a self-check. All runs use v5_gated, 16 turns, on the same frozen lab state.

| run | GM | PC decided w/o asking | contradictions (major) | quiz | story /50 (A/B/C/D/E) | GM $ | s/turn |
|---|---|---|---|---|---|---|---|
| v5_gated_opus (before) | opus | 8 | 8 (4) | 0.85 | 35 (8/4/8/6/9), earlier 40 | 2.45 | 41 |
| v5_opus_agency_r1 | opus | **2** | 3 (2) | 0.95 | 33 (8/6/8/6/5) | 1.70 | 27 |
| v5_opus_agency_r2 | opus | **1** | 1 (0) | 1.00 | 36 (9/6/8/7/6) | 2.07 | 31 |
| v5_gated r1/r2 (before) | sonnet | 1 / 4 | 2 / 3 | 1.00 | 33 avg | 0.89 | 30 |
| v5_sonnet_agency_r1 | sonnet | **0** | 4 (1) | 1.00 | 29 (7/3/7/7/5) | 0.76 | 19 |

Findings:
- Opus overrides fell from 8 to 1–2 per session. Opus contradictions also fell, from 8 to 1–3. Opus is now about as accurate as Sonnet gated, with richer prose (A 8–9), at about 2.3× the cost.
- Trade-off: pacing (E) fell from 9 to 5–6, because the score advances less within 16 turns. That is by design: "one beat, then stop" hands more turns to the player. In real play the player sets the pace.
- The Sonnet agency run had 0 overrides, but its continuity was weak (B 3). Most errors trace to the frozen lab state, which still has the stale threads t2/t3/t9 open. The live table has them closed. That is one run, so treat it as noise-level evidence.
- Recommendation: keep the rules for every GM model. Opus is now a viable GM choice when prose matters more than cost.
