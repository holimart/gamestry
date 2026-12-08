# Design rationale: why the current setup looks the way it does

Each design choice is listed with the evidence that led to it. Evidence links point into [EXPERIMENTS.md](EXPERIMENTS.md) and the run folders.

| # | The setup has… | …because we learned | Evidence |
|---|---|---|---|
| 1 | **Code does the bookkeeping; the LLM tells the story** | The hand-kept GM (A) made 5 rule errors in one session: push after roll, resist XP, rep formula, missing passive heat, stress as a consequence. Every helper run had 0 numeric drift and 0 invented dice. | headless A vs B; audits 1–4 |
| 2 | **A helper, not a gatekeeper: soft rules, warn, override** | Strict MCP v1 (B) was correct but the prose collapsed to 31 lines. Soft rules plus reminders brought the prose back (C/D). | comparison.md rounds 1–2 |
| 3 | **Every behaviour is a flag, with presets** | Each knob had a different cost/story effect. Reminders cost about $0.06 but changed decisions (Shadow, thread closing); some features were pure noise. Tuning needs switches, not rewrites. | F1 vs F2; round 5 |
| 4 | **The CLI + `just` is the main interface, not the MCP** | Base context is 4.6k for the CLI vs 18–28k for the MCP (tool schemas + default prompt). Batch 4: CLI 37/50 at $0.58 vs MCP 34.5 at $1.28. The MCP GMs also leaked tool talk to the player more. | G1; batch 3–4 |
| 5 | **Terse responses, dedupe, no change diffs** | Tool results stay in context forever, which was the biggest cost driver. Terse cut response size by 69% and cost by 16% with no loss of prose. Repeated reminders (upkeep, armor) were the top "noise" complaint. | E1 vs D2; round 4 |
| 6 | **Hooks journal the chat prose into the transcript** | GMs forgot `--narr`/journal calls, which left placeholders. With hooks, the GM just writes to the player and the transcript fills itself. This works in live play, not headless (G2 failed under `-p`). | G2 vs sim batch 1 |
| 7 | **The 🎲 player line, copied verbatim into chat** | CLI tool output is invisible to the player. In batch 3, 2 of 31 rolls were shown and the story fell to 28.5. After the 🎲 line: 33/33 shown, story 37. This was the single biggest story fix. | batch 3 → 4 |
| 8 | **Consequences stay pending until the player chooses resist / armor / accept** | Combined roll+resist let GMs decide for the player: an unconsented Haunted trauma, and Shadow spent without asking. After the change: about 22 player-chosen resists, 0 auto. | batch 1 → 2 |
| 9 | **Armor scope and consequence types live in data** (Shadow: detection/security + stealth pushes; Fortitude: poison/fatigue; vapour = poison only when the PC breathes it) | GMs misapplied armor both ways. Fortitude was used against a club blow; Ilaria's own vapour was typed "physical", so no Fortitude and an avoidable trauma. | audits 1, 3, 4 |
| 10 | **Roll guards with strict confirms** (0d → rated sibling action, late push, crit carry-over, engagement override) | GMs let pushes happen after the roll, carried a crit's effect into another PC's roll, and quietly changed desperate to risky. A blanket `confirm` bypassed the guards, so confirms are now per-guard. | batches 2–4 audits |
| 11 | **A session-end gate with per-item waivers, no blanket force, no XP waiver; XP needs logged evidence** | Unearned XP landed in 4 of 6 runs in batch 3, through four routes. A blanket `--force` also skipped real gaps. Batch 4: 0 firm unearned XP. | batch 3 → 4 |
| 12 | **Typed notes plus aliases** ("Old Marr", "Crane" resolve; no implicit factions) | GMs created junk factions ("Both", "old_marr") and the gate demanded facts for names that notes rejected. Batch 4: 0 junk factions, aliases resolved in 5/5 runs. | batch 2–4 audits |
| 13 | **Decision threads, and a reminder when the story resolved one** | In batch 1 no run closed both the Marr and Pell decisions. From batch 2 on, all of them did. | batch 1 → 2 |
| 14 | **GM-only prefixes; no tool talk in the fiction** | "That hook is a false positive" and "Add him as an NPC, then retry" reached the player and cost story points. | judge 2–3 |
| 15 | **No enforcing Stop hook, ambient injection, oracles or style anchor in the default table** | The "full" stack scored worst (25/50): meta leaks, and blocks hid replies. Oracles were called 0 times. After the precision fix the enforcing hook fired 0 times, so it only adds turns. Kept as opt-in. | batch 2–3 |
| 16 | **A Sonnet GM** | Opus had the best prose but resolved beats off-screen and invented unseen facts. Haiku kept the books but got 19/50, contradicted itself and let rules bend. | batch 2 |
| 17 | **Upkeep is automatic, but a hand payment counts** (only "weekly/upkeep/hush" payments) | Players pay Marr in the fiction. One entanglement fee was wrongly counted as upkeep, so the detector was narrowed. | batch 4 audit |
| 18 | **Lore add-on: an LLM-extracted fact store plus `lore who` once per scene; inject only player-named NPCs** | Raw files gave 19 contradictions and 36% proactive use; the fact store with lookups gave 90% recall and 75% proactive use. Injection made the GM stop looking things up. Without LLM extraction, recall was 21%. | biglab |
| 19 | **Lore is off in the current table** | In a short campaign it cost +35% for little gain (batch 4 lore run). It pays off as the campaign grows. | b4_lore_1 |
| 20 | **A live HTML dashboard, with an optional quiet chat** (`dashboard` preset) | Reminders in chat compete with the story; state belongs beside the chat, not in it. | user request + the noise findings |
| 21 | **The table template uses the tested hook set** (`prompt_lite`, `stop`) | The template had the full/enforce set, which the experiments ranked worst. It was aligned with the batch-4 tested config. | round 13 cleanup |
| 22 | **Evaluate with live multi-turn sims, a blind judge, 2+ runs, and a fixed anchor** | Headless runs misrepresent play: no chat prose, and the GM plays both sides. The judge varies ±6, and the same transcript scored 36 and 28. The anchor (batch-1 MCP) scored 39–43 across judges. | EXPERIMENTS §1–2 |

## Still open
- **XP by vice/beliefs judgment:** the gate checks evidence, but the GM still interprets it.
- **Secrets:** NPCs rarely act on secrets (biglab).
- **Entanglement table:** the heat 4–5 / 6+ rows are unverified against the book.
- **Long campaigns:** one long session vs a fresh session per scene with `handoff` is untested, as is multi-session continuity.
