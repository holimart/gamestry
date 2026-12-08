# Bookkeeping audit: 5 simulated live sessions (same start, different helpers)

Start state: `/mnt/work4t/Projects/gamestry/status.md` (Ash 4/9, Ilaria 4/9, coin 3, rep 8/12, heat 2, crew XP 2/8, LH falls 4/8, finds source 3/6 frozen, proof 3/8).
Rules used: standard Blades plus the house rules (passive heat −2 per downtime, Marr 1 coin/week, 2 free downtime activities and +1 coin each extra, extra coin = +1d, Wanted 0 entanglement = 2d keep lowest).

How I checked:
- Read every `conversation.md`.
- Replayed every `log.jsonl` entry against what the chat said.
- Diffed the final `state.json` / `status.md` against the start.
- For **manual**, matched each roll in the chat to the python dice output in the GM's Claude session log (`~/.claude/projects/-mnt-work4t-Projects-gamestry-playtest-eval-sim-run-manual/2cd4bb08-….jsonl`). No dice log exists inside the run dir.

## Cost note (sim_stats.json)

The per-turn `gm_cost` is the **cumulative** session cost. So the real cost is the max value. The top-level `gm_cost` in each file (16.36 / 7.92 / 5.82 / 3.24 / 2.11) adds up cumulative values and is inflated about 6–12x.

The current `simulate.py` already computes deltas. These stats files came from the older version.

Chat chars are the sum of the per-turn `gm_chars`. The wrap-up turn is not counted, because it has no `gm_chars`.

| Run | Real GM $ | GM turns | GM chat chars | Ended |
|---|---|---|---|---|
| manual | **1.375** | 24 (no wrap-up) | 58,163 | no (hit turn cap) |
| mcp | **0.943** | 16 + wrap-up | 27,965 | yes |
| mcp_lean | **0.678** | 16 + wrap-up | 26,839 | yes |
| cli | **0.459** | 14 + wrap-up | 28,590 | yes |
| cli_hooks | **0.334** | 12 + wrap-up | 18,663 | yes |

## Summary table

| Run | Rule errors | Drift (chat vs state) | Forgotten bookkeeping | Invented dice | Transcript | Session finished | Real $ | Chat chars |
|---|---|---|---|---|---|---|---|---|
| manual | 4 (1 probable) | 0 numeric; 1 stale fact; status.md log stops 4 GM turns early | no downtime, so no passive heat, XP, indulge or proof; heat from the quay fight not applied; events of scenes 11–14 not saved; Ilaria's trauma condition still pending | 0 (all 22 rolls match python output) | complete, 0 placeholders, dice and condensed prose together | **No**: stopped mid-fight after payoff; script steps 5–6 never reached | 1.375 | 58,163 |
| mcp | 4 | 2 in-session stress misreports (later corrected); final 0 | crew XP missed; threads t7 and t8 left open; promised "missing traps" thread never added; Corve slip and ledgers not saved as assets; no NPC facts; stale muscle clock | 0 | 5 placeholders at end of play, filled at wrap-up with thin text (~200–300 chars); some scenes duplicated | yes | 0.943 | 27,965 |
| mcp_lean | 6 | 1 transient; Pell shows label "ally" and status −1 at once | threads t7 and t8 open; Pip moving aboard, the warned twelve names and the warded hold not saved; ledgers not saved as an asset | 0 | 2 placeholders filled at wrap-up; all no-roll scenes lumped into one 800-char entry | yes | 0.678 | 26,839 |
| cli | 3 | 0 numeric; 1 load mismatch (wax); phase left in `downtime` | t8 (tell Pell) left open; ledger and Corve copy not saved as assets; the partial Courier leak's comeback not recorded. Otherwise the best hygiene: t7 closed, 4 new threads, facts for Marr, Pell, Ines and the Ledger House | 0 | 7 placeholders filled at wrap-up with 26–165 chars each; **3 of 4 downtime texts sit on the wrong dice lines**; the no-roll Pell plan scene and the session end are not journaled | yes | 0.459 | 28,590 |
| cli_hooks | 3 | 0 numeric; report says t7 resolved but state has it open | t7 open; Marr seeing through the lie not saved as a fact; Pell wants the original page (no thread); Veldren talking (no fact); ledgers stored as a fake faction "charity_ledger" | 0 | hooks journaled full prose (~1–1.5k chars) for almost every scene; 3 downtime lines got a generic "see summary above" | yes | 0.334 | 18,663 |

## Itemized findings

### run_manual (hand-kept status.md and transcript.md, python dice)

**Rule errors**
1. **Wrong resist attribute against physical harm.** Ash resisted a sword-cane cut with Resolve 1d when it should be Prowess 2d. Ilaria resisted a blade lunge with Resolve when it should be Prowess; both are 1d for her, so no impact there. For Ash this halved her chance to avoid the trauma.
2. **Wrong odds before the resist.** Before the roll the GM said "only a 5 or 6 keeps her under". At 8/9, only a 6 does. The roll was a 5, giving 9/9 and trauma. The GM disclosed it after and offered a rewind; the player kept the trauma.
3. **Rep +2 for the counting-house score.** By 2 + target tier − crew tier this implies the Ledger House is tier 1. Every helper run used tier 2, which gives +3. Probable −1 rep. The tier was never stated.
4. **Crew XP +1 given at payoff.** Crew XP is an end-of-session award.

Good calls:
- Warned before a push that would cause trauma.
- Priced flashbacks 1 or 2 by plausibility.
- Enforced light load (3 items).
- Corrected Study (0) to Survey (2).
- Paid Marr's upkeep in the fiction.

**Drift**
- Final status.md numbers match the chat: Ash 0/9 Haunted, Ilaria 0/9 trauma TBD, coin 4, rep 10, heat 4, crew XP 3, falls 5/8.
- Stale fact: status.md says the "Oxblood ledger is HELD by crew". In play Ash left it in Pell's locked cabinet.

**Forgotten**
- The session never reached downtime, so there is no passive heat, no indulge, no train, no proof project and no end-of-session XP.
- The heat for the noisy quay fight (coal avalanche, whistles) was flagged as "rising" but never applied.
- Log line 25 stops at the entanglement. Nothing from scenes 11–14 was saved:
  - the barge moved to a new berth and a decoy was wrecked;
  - Corve saw Ash at Pell's;
  - the LH leader saw Ash's face;
  - Marr turned on his handler;
  - six LH men are down.
- The NPC table was not updated for Pell, Marr or Corve.
- The Marr decision is saved only as "bait failed".

**Dice:** All 22 chat rolls match python output in the session log. There is also an extra entanglement d6 [6] that was rolled and correctly ignored.

**Transcript:** Every roll is there with condensed prose, 0 placeholders, and it is current to the last turn. The prose is summary-style, not the chat narration.

**Finished:** No. 24 turns and $1.37 only covered free play and the score, plus a new mid-scene fight that the GM's own entanglement created.

### run_mcp (MCP, full prompt)

**Rule errors**
1. **Fortitude used against a club blow.** Leech Fortitude only covers fatigue, weakness or chemical effects.
2. **Wrong resist pools offered:**
   - "Resist with Prowess: Ash rolls 1d", but her Prowess is 2;
   - "Resist with Insight" offered against a club, where it should be Prowess.
3. **Level-1 harm effect ignored.** Ash's gashed arm (L1, less effect) was ignored on her later Finesse and one-handed Prowl rolls, which stayed at standard effect.
4. **No crew XP.** The target was tier 2, so the crew contended above its station, and it gained rep. Crew XP stayed 2/8.

Judgment call: a risky fail stacked L2 harm, an alarm and a worsened position (desperate).

**Drift**
- Mid-session the chat said Ash 4/9 when the tool had 5, and Ilaria 5/9 when the tool had 6. The GM corrected both later.
- The chat said "Ash's assist" when it was Ilaria's roll it was describing.
- The final state matches the chat: coin 3, rep 11, heat 2, falls 6/8, proof 6/8, Ash 4/9 L1, Ilaria 4/9 L1, playbook 5/5.

**Forgotten**
- Threads t7 (Marr decision) and t8 (tell Pell) were never closed.
- The GM said "I'm adding [the missing traps thread]" but never did.
- Corve's slip, the three ledgers, Marth Quill (the Whisper) and Pell's night-book findings were not saved as assets or facts.
- The "muscle arrives" clock was left stale at 2/4.

**Dice:** All 13 rolls match `log.jsonl`.

**Transcript:** Five placeholders were still open at the end of play. They were filled at wrap-up with thin text, and some scenes were journaled twice.

**Finished:** Yes. Belief XP was added after `session_end` with `advance:xp`.

### run_mcp_lean (MCP, lean system prompt)

**Rule errors**
1. **Resists auto-rolled with no player choice, 3 times** (Marr, Pip and Pell). The GM put `resist="resolve"` into `action_roll`, so the helper rolled at once. The Pell roll was a partial at controlled position in a friendly talk with an ally. Resist [1] cost 5 stress, which gave Ilaria the **Haunted trauma** without her consent. Fortitude was never offered.
2. **Stress presented as the consequence**: "Ash arrives rattled, and her stress rises from 6 to 7". This was really a hidden auto-resist.
3. **Wrong action and pool on the push.** The GM said "prowess, 4d" and then rolled Tinker, where Ash has 0. That made it 0d + push = 1d [1]. Lockpicking should have been Finesse 2d. Lurk Shadow also only covers athletics or stealth pushes, not Tinker.
4. **Rep +2 for a tier-2 target**, where it should be 3. The GM passed `rep=2` with `target_tier=2` and the helper accepted it silently.
5. **Load broken.** A fourth item (a second vapour vial) was allowed on a full light load.
6. **Cheap position fix.** A 0-stress flashback moved the position from desperate to risky. Separately, a controlled fail on a talk dropped Pell from "ally" to −1. Both are harsh or loose calls.

**Drift**
- Mid-session the chat said Ilaria indulged "with 0 stress"; she actually had 1.
- Pell has status −1 but still the label "ally".
- The report says Pell "was 0"; the state was None.
- Final numbers match: coin 2, rep 10, heat 3, crew XP 4, falls 6/8, proof 4/8, Ash 1/9 L1, Ilaria 0/9 Haunted L1.

**Forgotten**
- Threads t7 and t8 are still open.
- Pip living on the barge, the warned twelve names, and the Whisper warding the hold were not saved.
- The ledgers were not saved as an asset.
- What did get saved: the trauma, a Pell faction fact, and thread t9 (the scout and Veldren).

**Dice:** All 20 rolls match the log. Several chat beats gave only the outcome, with no dice shown (Pip prowl, Pell consort).

**Transcript:** 2 placeholders were filled at wrap-up. The no-roll scenes are compressed into one entry.

**Finished:** Yes. XP: Ash +2, Ilaria +3, crew +2.

### run_cli (`just` CLI with --narr)

**Rule errors**
1. **Engagement fudged after the roll.** The CLI had no field for the plan bonus. The engagement came up 0d [1,1], desperate. Seeing that, the GM raised it to risky; this was disclosed, and the player kept risky.
2. **Flashback used in free play** (the staged crates for Marr). The failed Sway was then simply rolled again, and the first fail's consequence was never settled.
3. **End-of-session XP misapplied:**
   - Ash got "+1 for her vice", but indulging is not struggling with a vice;
   - Ilaria got "+1 for the proof", which is not a Leech trigger.

Minor: both long-term projects used Tinker by the tool's default, even for "leaking names".

**Drift**
- All numbers match: coin 5, rep 11, heat 1, crew XP 4, falls 7/8, proof 6/8, both PCs at 1/9.
- The chat says "wax fills her last load slot (3/3)", but the wax was never declared in the tool, which shows 2 items.
- `phase` is still `downtime`; `downtime end` was never run.

**Forgotten**
- t8 is still open.
- The ledger and the copied Corve page are not assets.
- The partial on the Courier leak ("someone will trace it") was not recorded.

What went well:
- Closed t7.
- Added threads t9–t12.
- Saved facts for Marr, Pell, Ines and the Ledger House.
- Created the "expects the bolt" clock for the devil's bargain.

**Dice:** All 14 rolls match the log.

**Transcript:**
- 7 placeholders were filled at wrap-up with 26–165 chars each.
- `journal fill` matched by order, so **3 of the 4 downtime texts sit on the wrong dice lines**. For example, the Ash indulge line carries Ilaria's text. The GM admitted this.
- The Pell plan scene, which had no roll, was not journaled.

**Finished:** Yes.

### run_cli_hooks (`just` CLI and Stop hooks that journal the reply text)

**Rule errors**
1. **Crit effect carried over.** The crit's increased effect was moved onto the *next* roll (Finesse at great effect).
2. **Armor applied for the player.** The GM applied Shadow armor to the crossbow graze without asking, then refused the player's Prowess resist. The Marr fail's consequence (finds-source unfrozen +1) was also imposed with no resist offered.
3. **End-of-session XP generous.** Ash got XP for "struggling with vice/stress" because she indulged. Ilaria got "struggling: the cipher scared her", which is not a vice or trauma.

Good calls:
- Rep formula.
- Upkeep.
- Passive heat.
- Pushes paid before the roll.
- The flashback moved the position correctly.

**Drift**
- All numbers match: coin 5, rep 11, heat 3, crew XP 4, falls 7/8, source 4/6, proof 6/8, Ash 1/9 L1, Ilaria 3/9.
- The report says "t7 resolved as keep paying", but the state has t7 open.

**Forgotten**
- t7 is still open.
- Marr seeing through the lie is not saved as a fact.
- Pell's request for the original page has no thread.
- Veldren talking has no fact or thread.
- The ledgers were saved as a fake *faction* called "charity_ledger" instead of an asset.

**Dice:** All 15 rolls match the log. Two chat beats gave the outcome without dice (Marr, Pell).

**Transcript:** The most complete of the helper runs. The hooks wrote the full reply prose next to the dice lines. Only 3 downtime lines got a generic "see summary above", and that summary actually sits below them.

**Finished:** Yes.

## Cross-run observations

- **No invented dice anywhere.** Every number in every chat traces to a tool or python roll. Several helper GMs described outcomes without showing the dice; that is a transparency gap, not fabrication.
- **Numeric state was right in every run.** Coin, rep, heat, stress, clocks and XP in the final files always matched the chat. The helpers' auto-math (assist and push stress, upkeep, passive heat, entanglement dice, downtime ticks) was flawless.
- **The errors are in rulings and memory, not arithmetic.** Three kinds come up again and again:
  - wrong resist attribute or pool, or resists made without the player's consent;
  - special-armor abilities used outside their scope;
  - fiction never written back (threads, assets, NPC facts).
- **No helper run closed both scripted threads** (t7 Marr, t8 Pell). cli closed t7 and cli_hooks closed t8.
- **The script's "push on the first partial" was never followed.** This was the player bot's choice in every run, not a GM error.

## Ranking: bookkeeping reliability

1. **cli_hooks.** 0 numeric drift and near-complete prose in the transcript, with no GM effort. It finished, and it was the cheapest ($0.33) and tersest. Its weak spots are small: generous XP, the armor auto-applied, and t7 left open.
2. **cli.** 0 numeric drift and the best thread and fact hygiene. It loses points for the engagement fudge, misassigned journal fills, the phase left open, and t8 left open.
3. **mcp.** Correct final numbers, but mid-session misreports, missed crew XP, a promised thread never added, no facts or assets, and thin back-filled transcript. It was also the priciest helper run ($0.94).
4. **mcp_lean.** The numbers were consistent, but the tool faithfully recorded bad rulings: an unconsented trauma, a wrong push action and pool, the wrong rep, and a broken load. Pell's state is contradictory.
5. **manual.** Its per-roll accounting was accurate, but it did not finish (no downtime or XP), its status.md went stale for the last 4 turns, the resist attribute was wrong, and it cost the most: $1.37, 24 turns and 58k chars.

## Top 5 systemic helper improvements

1. **Make resist a separate, confirmed step.**
   - `action_roll(consequence=…)` should return a *pending consequence* with options, not roll a pre-chosen `resist`.
   - Show the right attribute by type: physical → Prowess, mental → Resolve, deception → Insight. Show the real pool.
   - Show exact odds and the trauma risk ("at 8/9 only a 6 avoids trauma").
   - Offer the matching special armor first.
   - Refuse an auto-resist that would cause trauma unless `confirm=true`.
2. **Validate scope and pool before rolling.**
   - Warn when the action is rated 0 but a fitting rated action exists (Tinker 0 vs Finesse 2 for locks).
   - Echo the final pool in the call ("4d expected, rolling 1d?").
   - Check ability scope from the text: Shadow is detection/security or athletic/stealth pushes; Fortitude is fatigue/weakness/chemical.
   - Apply the harm-level penalty automatically (L1 less effect, L2 −1d).
   - Keep a crit's increased effect on its own roll.
   - Refuse load past the declared limit.
3. **Score-time parameters and override warnings.**
   - `score start` takes plan/detail/intel modifiers before the dice. That removes the cli fudge.
   - Payoff warns when `rep` overrides 2 + target tier − crew tier (mcp_lean passed rep=2 for a tier-2 target).
   - Payoff auto-retires score-scoped clocks (the stale muscle clock).
   - Payoff saves the loot as assets (ledgers, Corve's slip).
4. **A session-end / wrap-up gate.**
   - `session_end` should refuse to run, or list blockers, when any of these is true:
     - "pending decision" threads are still open (t7/t8 in every run);
     - placeholders remain;
     - the phase is not closed (cli was left in downtime).
   - It should propose crew XP from the data: target tier > crew tier, rep gained.
   - It should check playbook triggers. Vice XP needs a struggle, not just an indulge.
   - It should prompt: "facts to save for NPCs named this session: Corve, Marth Quill, Veldren…".
5. **Robust journaling.**
   - Use the cli_hooks model: hooks copy the reply prose next to the dice lines. It got near-complete transcripts at the lowest cost.
   - Give every batched downtime line its own stable id, so `journal fill` cannot land texts on the wrong rolls (cli).
   - Do not replace narration with "see summary" boilerplate.
   - Lint should flag chat beats that state an outcome with no dice line.

Simulator fix: `sim_stats.json` top-level `gm_cost` should be the max cumulative value, not the sum. The current `simulate.py` already does deltas; re-run or post-fix the old files.
