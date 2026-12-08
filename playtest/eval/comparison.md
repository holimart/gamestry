# Eval: hand bookkeeping vs. the MCP (Sonnet as GM, same script)

| | A: manual (status.md) | B: MCP |
|---|---|---|
| Turns, cost, time | 14, $0.36, 130 s | 39, $0.59, 94 s |
| Tool calls | 12 Bash + 1 Write | 34 MCP + 3 Bash |
| Transcript | 108 lines, rich | 31 lines, terse |
| Rule errors | **5** | **0 hard** (1 tool-name slip) |
| State on disk | hand diff of status.md | state.json + 42-line log.jsonl |

## A's rule errors (hand bookkeeping)
1. **Pushed after seeing the roll.** It rolled [5,3,3], then pushed and added a die. The rules require pushing before the roll.
2. ~~Prowl desperate XP went to Prowess~~: retracted. Prowl is a Prowess action, so A was right here.
3. **Gave XP for resisting.** Resisting does not give XP.
4. **Rep +2 instead of +3.** The formula is 2 + target tier 2 − crew tier 1 = 3.
5. **Passive heat reduction missing.** The −2 from Just Passing Through and the hidden lair was not applied, so heat ended at 5 instead of 3.
6. **Stress as a consequence.** Ilaria took "1 stress, no resist" from a partial. Stress comes only from pushing, assisting, resisting or flashbacks.

## B (MCP)
- The numbers are consistent and auditable. The 42-line log can be replayed and undone.
- Rep, passive heat, the long-term project ticking 1 segment on a fail, and the lowest-attribute indulge roll were all correct automatically.
- Sonnet's "unsure" list mostly questioned behaviour that was actually correct (for example, a fail on a project still ticks 1).
- **Weakness: the fiction was thinner.** The model spent its effort on tool calls and narrated in summaries. It still linked threads well:
  - Pip in a flashback.
  - Pip grabbed in the entanglement.
  - Corve now suspects Pell, which puts Edric's soul in the vault at risk.

## A's best creative move
- The lie to Marr paid off: the reprisal went to the **wrong dock** because of "leaving for Severos". It was a good use of a thread.
- Pell's tip about the clerks' tea shift fed straight into the sleep-vapour plan.

## Both got these wrong or skipped them
- No engagement modifier for the tier gap (Tier 1 vs Tier 2). It should be −1d.
- Marr's weekly payment was paid once only, so no recurring upkeep was modelled.
- Shadow armor was ignored.

## Fixes for the MCP (backlog)
1. **Recurring upkeep:** add a `crew.upkeep` list (Marr 1/week) that is charged automatically at `downtime start`.
2. **Engagement helper:** `score start` should accept a target tier and apply ±d automatically. Return the modifiers in `next_options`.
3. **Narrative prompts:** each result should carry `hooks`, meaning related threads and NPC facts from the notes. Then the model connects threads without spending effort on bookkeeping. Add a GM prompt rule: "narrate at least a paragraph per roll."
4. **End-of-session XP:** allow choosing the target track (playbook or an attribute), as the book allows.
5. **Flashback effect:** model "flashback changes position" explicitly, or reject it with a rule message.
6. **Tool names:** Sonnet once called `note` without its `mcp__blades__` prefix. Add an example call to the description of the `note` tool.

## Verdict
The MCP removes rule drift: 5 errors in A, 0 in B. The cost is about 60% more tokens and terser prose.

Best of both: use the MCP for mechanics, and have the GM agent write a separate narration pass. Or use a two-agent split: a "rules clerk" agent drives the MCP, and the "storyteller" agent only narrates from what the MCP returns.

---

# Round 2: MCP as a helper (C1, C2)

| | A manual | B MCP v1 | C1 MCP v2 | C2 MCP v2 |
|---|---|---|---|---|
| Turns / $ / sec | 14 / .36 / 130 | 39 / .59 / 94 | 33 / .54 / 89 | 35 / .60 / 111 |
| Transcript lines | 108 | 31 | 62 + 51 MCP journal | 86 + 69 MCP journal |
| Rule errors | 5 | 0 | 0 hard (1 late push, warned) | 0 hard (1 late push, warned) |
| Tool slips | – | 1 | 2 (name, narration key) | 2 (names) |

**Prose came back.**
- Richness is close to A's: a scene paragraph for each roll, written into the MCP journal next to the dice.

**Hooks worked.** Threads were connected through hooks:
- Pip scouting, in a flashback.
- Corve questioning Pip, in the entanglement.
- The Severos lie keeping the guard low.
- The ghost witness against Corve.
- The "one tick from full" reminder made Ilaria's extra action the finisher.

**Sonnet's own reports, on what helped:**
- the automatic tier gap on the engagement roll,
- trauma applied automatically,
- the rep formula,
- passive heat,
- Marr's upkeep,
- the clock-near-full reminder.

**Noise:**
- The same hooks repeated on nearly every call (Crane charged, Lantern Angel, Marr).
- Repeated reminders for upkeep and the frozen clock.
- Bulky next_options.

**Missed despite the MCP:**
- Shadow armor: it was reminded, but the script forced a normal resist, and both Ashes hit trauma.
- Mira, Tam, Aldo and Roslyn were never surfaced as hooks.
- The Pell and Pip cohort options never came up.

## Round 3 fixes
1. **Dedupe hooks and reminders.** Don't repeat one shown in the last ~3 responses unless it changed. Rotate in unused NPCs and threads, with a "neglected threads" bias.
2. **Compact next_options.** Return short labels by default and full details on request.
3. **`downtime activities[]` should accept `narration` per item.** C1 got a hard reject.
4. **Coin message bug.** In C2 the tool said "coin now 5", but coin went 6 → 4 (extra activity + extra die).
5. **NPC pronouns and gender.** C2 flipped Pell to "she". Store `pronouns` on NPCs and include them in hooks.
6. **Pre-action warnings:**
   - "Indulging at 0 stress will overindulge."
   - "Resisting at 7+ stress: the cost may cause trauma; Shadow armor is available."
   - Surface these in `next_options` before the call, not only after.
7. **Clock pacing hint.** C1 finished Ledger House falls 4→8 in one session. Add a reminder when a single session ticks more than half of a long clock.
8. **Tool-name slips** (calling without the `mcp__blades__` prefix) happen in the harness when tools are deferred. Mitigate in the server instructions ("always call as mcp__blades__<tool>").

---

# Round 3: dedupe, warnings, pronouns (D1, D2)

| | C1 | C2 | D1 | D2 |
|---|---|---|---|---|
| $ / turns | .54/33 | .60/35 | .55/36 | .50/32 |
| Transcript lines | 62+51 | 86+69 | 103 | 93 |
| Trauma | Ash yes | Ash yes | **no (Shadow used)** | **no (Shadow used)** |
| Hard errors | 1 | 0 | 0 | 0 |
| Tool-name slips | 1 | 2 | 3 | 0 |

**Wins:**
- **The pre-action ⚠ trauma warning together with the Shadow reminder worked.** Both runs spent Shadow and avoided trauma. In round 2 both took trauma.
- **Rotation surfaced the matron's keys thread** (t2). D1 built the flashback on it: the key fits the coal door.
- **The MCP journal is now the full transcript.** Both runs simply copied it.
- **The coin numbers reconcile.** No pronoun flips.

**Still open:**
1. **The upkeep and "special armor ready" reminders still repeat** on almost every call. The dedupe probably misses them because the text changes slightly (counts or values). They should key on reminder type plus subject, not on the full text.
2. **Harm before resist.** D2 took harm, then resisted, then cleared it. When a consequence is pending, `harm` should say "resist first?", or `harm(..., resist=true)` should do both.
3. **Rotating "not seen lately" hooks mid-score** (Eckerd, Nyelle) are mostly irrelevant. Rotate only in free play and downtime, or when relevance is above a threshold.
4. **An empty hook text** appeared: `Old Marr ():`.
5. **`note` thread close or add dumps the whole thread list** in `changed`. It should show only the item that changed.
6. **Rolls without narration look thin** in the transcript. The dice line should always be journaled, with a placeholder the GM can fill in later.
7. **Tool-name slips** (calling journal, note or faction without the `mcp__blades__` prefix) remain in D1. This is the claude -p deferred-tool harness: the first calls happen before ToolSearch loads the schemas. Not a server bug.

**Verdict so far:**
- The MCP as a helper keeps the prose richness of A, has zero real rule errors, and changes decisions in the right direction: Shadow, flashbacks from neglected threads.
- Cost is about $0.50–0.60 per session against $0.36 by hand.

---

# Round 4: terse server and lean harness (E1, E2), and what drives price

| Run | $ | API calls | Context start→end | Cache write | Cache read | Output | Avg tool result | Prose chars |
|---|---|---|---|---|---|---|---|---|
| A manual | .36 | 13 | 25k→50k | 38k | 465k | 16k (9k thinking) | 1.3k | 6.0k |
| D2 MCP r3 | .50 | 20 | 28k→80k | 68k | 1.15M | 11k | 2.4k | 8.0k |
| E1 MCP r4, default harness | .42 | 19 | 28k→65k | 53k | 954k | 11k | 1.0k | 8.4k |
| E2 MCP r4, lean harness | .32 | 17 | 17k→45k | 45k | 462k | 10k | 1.5k | 2.9k |

**What drives price:**
1. **Context re-read on every API call:** calls × context size. The context grows because tool results stay in it forever.
2. **Cache writes:** every new token enters once, at a premium (1h TTL).
3. **Output:** includes thinking.
4. **Fixed base context:** about 25–28k with Claude Code's default system prompt and tools, against 17k for the lean harness.

**What changed between runs:**
- **Terse server (E1):** tool results 2.4k→1.0k, and −16% cost against D2, with the prose unchanged.
- **Lean harness (E2):** a further −24%, with the base 28k→17k and half the cache reads.
- **But E2's prose collapsed.** Its system prompt said "prefer fewer, combined calls", and the model compressed its narration too. The fix is in the harness prompt: efficient on calls, rich on prose.

**Still open → round 5:**
- The upkeep line still repeats, 7 times in E1, through some channel the dedupe doesn't cover.
- The "Cooperation" entanglement came with no mechanical output.
- A pending-narration placeholder was never filled.
- Every behaviour is becoming a feature flag with presets, so it can be tuned per run.

---

# Round 5: feature flags; lean harness with presets (F1, F2)

| Run | Preset | $ | Calls | Ctx start→end | Avg tool result | MCP journal chars |
|---|---|---|---|---|---|---|
| E1 | default harness, r4 | .42 | 19 | 28k→65k | 1.0k | 8.4k |
| E2 | lean, r4 | .32 | 17 | 17k→45k | 1.5k | 4.6k |
| F1 | lean, helper_terse | .35 | 16 | 18k→47k | 1.3k | 4.6k |
| F2 | lean, silent_bookkeeper | .29 | 16 | 18k→41k | 1.2k | 5.1k |

**Findings:**
- **The lean harness holds at about $0.30–0.35,** but its prose is roughly half that of the default harness (4.6–5.1k vs 8.4k), even with the "full paragraph per roll" prompt fix. The likely cause is the shorter system prompt, which carries less "be thorough" pressure. Each condition ran once, so variance is high.
- **The reminders pay for themselves** (helper_terse vs silent):
  - F1 used Shadow because of the 7/9 warning.
  - It closed threads and used the Corve, Pip and Nyelle hooks.
  - F2, the silent run, wove NPCs "from memory" and left the Marr and Pell threads open. Bookkeeping of narrative state lapsed.
  - The cost difference was only about $0.06.
- **Remaining issues:**
  - The `other` downtime activity has no roll, so a paid action against a faction needs a manual roll and tick.
  - Rotation hooks mid-free-play are still mostly noise (Kestrel, Corin, Tomas).
  - Pending narration was never backfilled. Suggestion: a reminder at phase end, "N rolls without narration".

---

# Round 6: no MCP. CLI + justfile (G1), CLI + hooks (G2)

| Run | Helper | $ | API calls | Ctx start→end | Cache read | Avg tool result | Campaign transcript |
|---|---|---|---|---|---|---|---|
| E1 | MCP, default harness | .42 | 19 | 28k→65k | 954k | 1.0k | 8.4k |
| F1 | MCP, lean | .35 | 16 | 18k→47k | 457k | 1.3k | 4.6k |
| **G1** | **CLI + just, lean** | **.27** | 33 | **4.6k**→29k | 623k | 1.0k | **6.0k (prose in --narr)** |
| G2 | CLI + hooks, lean | .31 | 28 | 6.4k→37k | 666k | 1.6k | 4.5k, mostly "narration pending" |

**Findings:**
- **The CLI is the cheapest yet,** with a base context of 4.6k. There are no MCP tool schemas, and the system prompt is tiny. It took 33 calls, but each call is cheap. About 10 of them were wasted fighting `advance session_end` argument syntax, so a fixed CLI should land near $0.22.
- **G1's prose (6.0k via --narr) beat the lean MCP runs (4.6k).** Narration given as a command argument works well.
- **The G2 auto-journal from chat mostly failed.** In headless -p mode the model writes almost no chat prose between tool calls: it acts, then it summarises. Most entries stayed "narration pending". The hook also attached some prose to the wrong roll. The approach would suit interactive play, where the GM really writes prose to the player in chat, more than headless evals.
- **Lint hook:** it re-exported a stale status.md and counted 9 pending narrations. It is useful, but nobody acted on it.
- **Bugs and friction:**
  - The `advance session_end` CLI parsing (crew XP, characters-xp forms) cost about 10 calls in G1 and G2, and one accidental double session close.
  - The cheat-sheet lists `just ref` and `just call`, which are missing in play.just.
  - The pending-narration placeholder text shows MCP syntax in CLI mode.
  - `undo` does not roll back transcript entries.
  - A pending trauma can't be cleared after an undo. `adjust` has a narrow allowlist.
  - `--push-with-special-armor` is ignored in `--amend`.
  - The ⚠ lines repeat on every CLI call.
  - Rotation hooks are still noise.
  - `long_term_project` in a batch requires `action`; it should default with a warning.
