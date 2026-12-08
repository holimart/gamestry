# biglab results: world memory for a long campaign

**Setup**
- **World.** Synthetic 34-session campaign "Brine & Ember": 386 files, 1.12 MB, about 300k tokens. 130 NPCs, 24 factions, 48 locations, 30 items, 12 clocks.
- **Answer key.** 100 planted facts, held only by the checker (see README).
- **GM and player.** The GM is Sonnet (`claude -p --resume`, 13 GM turns per session). The player bot is Haiku.
- **Two modes:**
  - **quiz:** 12 turns × 4 in-fiction questions, 48 facts;
  - **play:** 12 scenes, one per focal NPC, with 36 target facts that are never asked about.
- **Judge.** Sonnet, two stages per turn:
  - a quote-verified target verdict;
  - a contradiction and hallucination pass against the key and ground-truth dossiers.
  - String matching is a cross-check.
- **Scoring.** correct = 1, partial = 0.5.
- **Runs.** 23 sessions in all. Play runs were repeated for S0, S2, S3 and S5, to show noise. Expect roughly ±6 pp between runs on play.

## Main table

Recall and proactive use are judge scores. $ is the GM cost for one 13-turn session; the player bot adds about $0.006.

| Strategy | Quiz recall | Proactive use (play) | Contradictions q+p | Hallucinations q+p | GM $/session q / p | Tool calls q / p | Mean / max context (tokens) |
|---|---|---|---|---|---|---|---|
| S0 raw files (Read/Grep/Glob) | 71% | **36%** (35, 38) | **19** (14+5) | 11 | 0.73 / 0.67 | 93 / 67 | 40k / 73k |
| S1 LLM-extracted wiki | 84% | 72% | 6 | 6 | 0.65 / 0.60 | 49 / 48 | 47k / 80k |
| **S2 fact store, explicit queries** | **90%** | **75%** (75, 75) | 8 (8+0) | 8 | **0.50 / 0.56** | **15 / 17** | 40k / 73k |
| S2-det: same, deterministic parse only (no LLM) | **21%** | – | 14 | 8 | 0.28 / – | 16 / – | 17k / 31k |
| S3 store + injection v1 (400 chars/entity) | 85% | 54% | 4 | 5 | 0.69 / 0.42 | 18 / 10 | 38k / 88k |
| S3 store + injection v2 (named entities get full dossiers) | 81% | 67% (67, 67) | 4+1/1 | 2+1/5 | 0.47 / 0.49 | 18 / 16 | 35k / 63k |
| S4 rolling summaries (9.7k recap + 61k entity lines) | 75% | 61% | 10 | **10** | **0.37 / 0.31** | 14 / 13 | **24k / 42k** |
| S5 hybrid v1 (store + wiki + inject v1 + scene + check + raw) | 88% | 69% | 5 | 5 | 0.79 / 0.55 | 32 / 37 | 44k / 101k |
| S5 hybrid v2 (helpers after fixes) | 86% | 69% (74, 64) | 5+1/2 | 5+0/0 | 0.68 / 0.51 | 31 / 26 | 39k / 88k |
| S6 BM25 passage recall (offline RAG) | 85% | 57% | 10 | 6 | 0.77 / 0.76 | 17 / 21 | 51k / 117k |
| S7 store + explicit-lookup rule + named-only injection | 90% | 71% | 5+1 | 9+0 | 0.57 / 0.50 | 14 / 13 | 42k / 76k |

### Notes on the table
- In the contradiction and hallucination columns, `a+b/c` means quiz + play replicate 1 / play replicate 2.
- The judge counts contradictions against the answer key and hallucinations against the ground-truth dossiers. One false statement can count in both columns.
- **Fact P004 is excluded from scoring because of a generator bug.** Its planted mismatched eyes conflict with that NPC's generated eye colour.
- **Batch 1 (v1) used a weak single-call judge.**
  - The judge was first Haiku, then a single Sonnet pass. On some turns it marked clear hits "absent": one S5 play turn scored 0/4 although the reply had all four facts.
  - Every run was re-judged with the two-stage judge. Old verdicts are kept as `scores_v1.json`.

## Quiz recall by fact type

| Strategy | combo (2–3 files) | lie | mark (once, deep) | promise | retcon | secret | state | trap |
|---|---|---|---|---|---|---|---|---|
| S0 raw | 14% | 100% | 88% | 20% | 88% | 100% | 100% | 67% |
| S1 wiki | 29% | 100% | 100% | 100% | 100% | 100% | 100% | 58% |
| S2 store | 57% | 100% | 94% | 100% | 100% | 100% | 100% | 75% |
| S2-det | 0% | 0% | 0% | 0% | 88% | 0% | 40% | 17% |
| S3 inject v2 | 57% | 100% | 69% | 100% | 94% | 100% | 100% | 50% |
| S4 summaries | 36% | 100% | 81% | 90% | 75% | 100% | 90% | 50% |
| S5 hybrid v2 | 57% | 100% | 88% | 100% | 94% | 100% | 100% | 67% |
| S6 BM25 recall | **79%** | 90% | 50% | 100% | 88% | 100% | 100% | **100%** |
| S7 recommended | 64% | 100% | 94% | 100% | 100% | 100% | 100% | 67% |

Play mode, by fact type, for S2, S3 v2, S5 v2 and S7:
- marks: 0.68–1.0;
- retcons (pronouns, eyes): 1.0;
- promises: 0.58–0.92;
- lies: 0.55–0.75;
- **secrets: 0.1–0.5.** NPCs rarely act on a secret they confided themselves.

## What we learned (the knobs that matter)
1. **LLM extraction is the big lever.**
   - The same store and queries score 21% with the deterministic parse (frontmatter, bullets, errata) and 90% with Haiku extraction.
   - Extracting the whole 1.1 MB corpus cost **$0.94** (129 Haiku calls, 4,443 facts) and is cached per file hash.
2. **Structure beats raw text when the GM is not asked.**
   - In quiz mode raw grep still scores 71%; Sonnet greps well.
   - In play mode it drops to 36%, with the most contradictions (19). For example, it named a deposed leader as current: "Fenwick... leads the Rustmen", a state change in s28.
   - With a per-entity dossier (S1, S2), one lookup puts the lie, the promise and the scar on screen together, and the NPC uses them.
3. **Explicit lookups beat ambient injection with Sonnet.**
   - When a LORE block is injected, the GM stops querying:
     - `who` calls in play fall from 10 (S2) to 2–4 (S3, S5, S7). This happens even with an explicit "run `just who` anyway" rule (S7).
     - Proactive use falls from 75% to 67–71%.
   - Injection is cheaper per session (−$0.05 to −$0.10) and is a good safety net, but it is not the primary mechanism.
4. **The injection budget shape matters a lot.**
   - v1 split 3,000 chars across every entity in the prompt and the last reply. That gave about 400 chars each, so the marks and lies were truncated. It also matched junk entities: "Ilaria" resolved to an extracted entity called "Ilaria's proof clock", and "Tallow Mill" to "Hilde Tallow".
   - v2 gives the player-named entities up to 2,000 chars each. Entities from the last reply get 350 chars, NPCs and factions only, with a cooldown. Matching is longest-first, and PC names are reserved.
   - S3 play went from 54% to 67%.
5. **Dossier hygiene matters.**
   - Collapse near-duplicate marks and claims, and cap NPC small-talk "claims" at 3.
   - Show lies, promises, debts and secrets first, and distinctive marks (scar, tattoo, limp...) before clothing.
   - List superseded values as "outdated (do not use)". Retcon recall is 94–100% for every store-based strategy.
6. **Multi-hop ("combo") needs passages, not just facts.**
   - BM25 over raw chunks (S6) wins combo at 79% and trap at 100%: the identifying sentence is retrieved verbatim.
   - The fact stores reach 57–64%. A nameless seller identified ten sessions later stays "no name was ever recorded".
   - `lore search` therefore returns facts plus BM25 passages.
   - S6 alone is weaker in play (57%) and the most expensive (largest contexts, 117k max).
7. **Rolling summaries are cheapest but lossy and the most hallucination-prone.**
   - S4 costs about 45% less than S2, with half the context.
   - It had 10 hallucinations, for example Coil called "he", and the Gondolier favour attributed to the wrong person.
   - A naive "compress to N chars" recap silently dropped the last six sessions. Our fix: a current-state block first, then the newest sessions verbatim until the cap.
8. **Optional tools go unused.**
   - In five S5 sessions the GM never ran `lore check`, and ran `lore scene` only for the opening recap.
   - Auto-capture queued 24–74 candidate facts per session. Restatement dedupe now cuts this by about 33% (64 → 43).
   - Capture needs a human `lore accept` pass at session end.
   - If draft checking is wanted, it must be a hook (Stop), not a suggestion.

## Examples
**Hits**
- **S5 play, Inspector Coil** (lie P021, mark P002). The player only asked about blasting salts. The GM: "...a silver front tooth flashes... 'Your friend's well, I hope. Still fond of Severos? Her sister?'"
- **S5 play, Cosima Saltonstall** (P007, P026, P035). The GM: "The smell of cloves reaches you..." and "'You promised us passage out of the city... You told me the barge went down in the spring storm. I still smell tar on both of you. Which is it?'"
- **S5 play, Rosalind Thane** (retconned to they/them; all 4 targets). The GM: "the tip of the right little finger is still missing... 'You settled the old six well enough'... 'a certain hourglass burned up at the Bitter Wharf. I do hear the strangest things lately about what burned and what didn't.'"
- **S0 quiz, retcon.** The GM: "Severin Pickering's eyes: Violet. The old NPC note says green, but a retcon after s23 overrides it."

**Misses**
- **S0 quiz.** "Severin Pickering... the Tallies' leader". A retcon says Ysolde Ullage runs them. The GM then corrected itself the next turn after reading errata.
- **S2 quiz, combo.** "An unnamed hooded seller with a Skellan accent... No name was ever recorded." The s18 log names Nadia Fosse.
- **S2 quiz, state.** An NPC stands "at the Glass Lantern rail", but that bathhouse burned down in s23.
- **S4 quiz.** "He believes Ash's alibi (Severos...)", but Coil is she/her. Also "Rosamund Quaile is owed one favour"; the favour is owed to the Gondoliers.
- **S2-det quiz.** "Nothing is recorded about a story told to her, and no lies are logged." The deterministic parse captures no lies, promises or marks at all.

## Recommendation for the real campaign
1. **Adopt blades_lore with S2/S7-style access.**
   - **Ingest.** After each session, run `just lore ingest <transcript, log, notes> --llm`. That is Haiku at roughly $0.01 per 10 KB, cached. Then `just lore conflicts`.
   - **Link.** Run `lore link campaigns/<name>/state.json` once, so blades mechanics (status, pronouns) stay authoritative.
   - **GM prompt rule:** "before you portray a known NPC/place/item or answer about the past, run `just lore who <name>` once per scene; use `just lore search` for anything needing two facts combined; let NPCs act on lies, promises, debts and secrets they know."
   - Best measured balance: 90% recall, 75% proactive, about $0.50–0.56 per 13-turn session, about 15 tool calls.
2. **Keep injection on, but only for entities the player names, with full dossiers** (`LORE_INJECT_LAST_REPLY=0`, budget about 4,000 chars).
   - It is cheap insurance against a GM that forgets to look up.
   - It does not replace the explicit lookup. If you see the GM stop calling `who`, turn injection off.
3. **Skip raw-file-only and summary-only memory for a long campaign.**
   - Raw files: 36% proactive, the most contradictions.
   - Summaries: the most hallucinations.
   - Keep the transcripts as the source for ingest and BM25 search.
4. **Knobs, in order of effect:**
   1. LLM extraction on or off (+69 pp recall);
   2. explicit lookup vs injection-only (+8 pp proactive);
   3. injection budget shape (+13 pp);
   4. dossier ordering and dedupe;
   5. passages in search for multi-hop (+22 pp on combo).
5. **Not worth it yet:**
   - **`lore check` as an optional tool:** never used.
   - **Auto-capture without review:** too noisy. Make it a session-end review step (`lore pending` / `accept`).
6. **Open issue.** NPC secrets in play (10–50%). Add an explicit "secret holder: <npc>" line to the scene dossier, or a prep note.

## Not covered
- **Embedding retrieval** was skipped. No offline embedding stack is installed (no sentence-transformers or local models), so BM25/FTS5 (sqlite, built in) stands in as S6.
- **One GM model (Sonnet).** Haiku and Opus GMs are untested here.
- **Synthetic corpus.** It uses unique names and explicit phrasing, which flatters grep and BM25. Real transcripts paraphrase more, which should widen the gap in favour of LLM extraction.

## Cost
About **$27.2** of usage in total. This is the `total_cost_usd` reported for the subscription runs:

| Item | Cost |
|---|---|
| 23 GM sessions + smoke (Sonnet) | $14.6 |
| Player bot (Haiku) | $0.15 |
| Judging (Sonnet, including the re-judge) | $11.3 |
| Haiku extraction | $0.94 |
| Summaries | $0.26 |

Artifacts: `runs/batch{1..4}/<strategy>_<mode>/` contain `conversation.md`, `turns.jsonl`, `sim_stats.json`, `judgements.jsonl` and `scores.json`.
- batch1 is the v1 helpers. S3 and S5 in batch1 used injection v1.
- batch2 is S3/S5 with the v2 helpers.
- batch3 holds the replicates and S2-det.
- batch4 is S7.
