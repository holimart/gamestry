# Bookkeeping audit, batch 2: 5 simulated live sessions (round 9 helpers)

**Start state:** `/mnt/work4t/Projects/gamestry/status.md`:
- Ash 4/9, Ilaria 4/9;
- coin 3, rep 8/12, heat 2, crew XP 2/8;
- LH falls 4/8, finds source 3/6 (frozen), proof 3/8.

**Rules:** standard Blades plus the house rules, as in `audit_bookkeeping.md`.

**Round 9 helpers:**
- consequences stay PENDING until the player chooses (`just consequence`, MCP `consequence`);
- load limits;
- a session-end gate;
- per-item journal ids;
- `fill_quality`;
- auto harm penalties.

**Method:**
- Same as batch 1.
- Each `conversation.md` was read and each `log.jsonl` replayed.
- The final `state.json` was diffed against the start state.
- The chat dice were matched to the log.
- The GM session JSONLs (`~/.claude/projects/-mnt-work4t-Projects-gamestry-playtest-eval-sim-b2-*`) were checked for:
  - Stop-hook block reasons;
  - `consequence` calls;
  - who chose each resist (the player in a later turn, or the GM in the same turn);
  - oracle calls.

## Cost note

- In this batch the per-turn `gm_cost` is per turn. The top-level `gm_cost` equals their sum, so it is correct.
- Chat chars are the sum of the per-turn `gm_chars`. The wrap-up turn is not counted.
- **The Haiku $0.043 is doubtful.** Its token volume was deduplicated by message id:

| Run | API messages | Cache read | Cache write | Output | Reported $ |
|---|---|---|---|---|---|
| b2_full_haiku | 56 | 1.70M | 59.6k | 29k | 0.043 |
| b2_full_opus | 53 | 1.66M | 60.7k | 30.5k | 1.43 |
| b2_hooks (Sonnet) | — | 1.46M | 51k | 25k | 0.60 |

- At the same volume, $0.043 implies a per-token price about 1/14 of Sonnet's. Check the CLI cost table for `claude-haiku-5-5` before quoting it.
- Raw JSONL usage double-counts tokens: each content block repeats the message usage. Deduplicate by `message.id`.

| Run | GM | Real GM $ | GM turns | GM chat chars | Ended |
|---|---|---|---|---|---|
| b2_hooks | Sonnet | **0.599** | 17 + wrap-up | 30,577 | yes |
| b2_full | Sonnet | **0.866** | 26 (cap, no wrap-up) | 34,222 | **no** |
| b2_full_haiku | Haiku | **0.043** (doubtful) | 14 + wrap-up | 14,024 | yes |
| b2_full_opus | Opus | **1.429** | 10 + wrap-up | 19,711 | yes |
| b2_mcp | Sonnet | **1.224** | 20 + wrap-up | 37,316 | yes |

## Summary table

| Run | Rule errors | Drift (chat vs state) | Forgotten bookkeeping | Invented dice | Transcript | Finished | Real $ | Chat chars |
|---|---|---|---|---|---|---|---|---|
| b2_hooks | 6 (2 borderline, disclosed) | 0 numeric. Ash's harm text says "ribs", the chat says shoulder; entanglement dice not shown in chat | **t7 and t8 closed**; crew XP +2 (after the gate); loot saved as 2 assets; score clock removed. No fact for Old Marr or Teague; no thread or clock for Pell's case; 2 filler facts | 0 (18/18) | 0 placeholders; batched fills on the right ids; fills thin (94–193 chars); the plain hook dropped about 7 paragraphs that mixed prose and numbers (trauma scene missing) | yes; gate rejected with 12 blockers, then `--force`, which also skipped 2 real placeholders | 0.599 | 30,577 |
| b2_full | 5 (+ load bundling, Protect log mismatch) | 0 numeric. Log has c9 "accepted by Ilaria", chat says Ash's Protect absorbed it; Prowess XP left from a position later reset | **t7 and t8 closed** (prompted by the ambient hook); vault clock made and retired; loot saved as an asset. **No crew XP** (cut off); no NPC facts; entanglement unresolved; phase `downtime` | 0 (17/17) | 0 placeholders and rich prose, but meta lines leaked in ("Nothing has changed since…"); #45 journaled twice | **no**: hit the 26-turn cap at the downtime entanglement (~65% of the script) | 0.866 | 34,222 |
| b2_full_haiku | 4 (2 probable) | 0 numeric. report.md misstates Marr upkeep; in 4 turns the player saw only the post-block meta reply | **t7 and t8 closed**, plus t9 and t10; crew XP +1 (after the gate); ledgers saved as an asset; phase closed. No fact for Pip, Jessa or the matron; gate filler facts; junk faction "Both" | 0 (9/9; the hook's "[2]" was the push die) | 0 placeholders; ids right, but #27 carries #29's text; menus and meta journaled; session-end entry is meta only | yes; gate rejected twice, then `--force` | 0.043? | 14,024 |
| b2_full_opus | 3 (all disclosed in report.md) | 0 numeric. In 3 of 10 turns the player never saw the narration (the hook block swallowed it): Marr fail, Pell scene, escape roll, payoff, entanglement | **t7 and t8 closed**; crew XP +2; 2 ledgers saved as assets; score clock retired; 8 facts. Ledger saved as **fake faction** `black_red_cross_ledger`; no fact for Marr or the rivals; Kestrel's favour not saved; no thread for "who told Marr 'Teve'" | 0 (13/13) | 0 placeholders; every beat written twice (fill plus hook copy); `train` got no journal id (fill 32.2 failed) | yes; gate rejected with 12 blockers, GM fixed 8, then `--force` on 4 false positives | 1.429 | 19,711 |
| b2_mcp | 3 (+2 judgment calls) | 0 numeric. Harm descriptions in state are the GM's **pre-roll "X, or Y, or Z" menu text**; log #15 still has `effect: great`; duplicate faction `old_marr` | **t7 and t8 closed**, plus t9; crew XP +2; 4 assets; facts for Marr, Pell, Kestrel and LH (3 forced by the gate). Kellis ghost on the barge not saved; no Corve fact; frozen source clock left undecided | 0 (15/15) | 0 placeholders, but per-roll entries hold pre-roll setup only; outcomes back-filled at wrap-up as 3 blocks of 1–2k chars, all tagged #34 | yes; gate rejected (4 facts), GM fixed them, **no force** | 1.224 | 37,316 |

## Itemized findings

### b2_hooks (CLI and the plain journaling Stop hook, Sonnet)

**Rule errors**
1. **0d rolls where a rated action fit.**
   - Marr: Sway 0d where Consort 1 fit (#1).
   - Ilaria's key search: Finesse 0d where Study 1 fit (#23).
   - The helper's 0d warning came only after the roll.
2. **Pool shopping on the exit roll (#31).** "prowess" (an attribute) was rejected. The GM re-rolled as Wreck 2d to climb down a rope, which is athletics, so Prowl, where Ilaria has 0.
3. **Shadow armor refused against a guard mastiff (c2).** A guard dog is a security measure, so Shadow arguably fits. The Prowess resist cost 1 stress, which set up the trauma.
4. **Fortitude stretched to rope burns (c6).** The helper warned. Borderline, disclosed.
5. **Unearned attribute XP at session end (#49).** Ash got +1 Prowess, Ilaria +1 Insight and +1 Prowess, with no desperate rolls. This is a state error.
6. **Entanglement softened (#35–36).** Gang Trouble / Usual Suspects was played as ally Pell asking 1 coin for a bribe.

**Good calls**
- Exact trauma odds (44%, 69%, 83%) and real resist pools.
- Trauma handled RAW; the player chose Obsessed.
- Flashback stress paid by the right PC.
- Engagement 1d (+intel, −tier gap).
- Rep +3.
- Overindulge at 0 stress handled correctly.
- The third downtime activity cost 1 coin.
- Long-term project ticks follow the table.

**Final state** (matches the chat and the report):

| Item | Final |
|---|---|
| Coin | 2 |
| Rep | 11 |
| Heat | 0 |
| Crew XP | 4/8 |
| LH falls | 7/8 |
| Finds source | 3/6, frozen |
| Proof | 5/8 |
| Ash | 0/9, Obsessed, L1 |
| Ilaria | 6/9 |
| Phase | free_play |
| Pending | none |

**Forgotten**
- No fact for Old Marr, Teague or the rival smugglers (Marr believed the Severos lie).
- No clock or thread for Pell's case against Corve.
- The planted Severos tickets and the spare bone were never declared as load.

**Transcript**
- The plain Stop hook skips reply paragraphs that mix numbers with prose. Missing from transcript.md:
  - the start of the eel-rack chase;
  - the vapour assist;
  - the mastiff resist;
  - the flashback;
  - the cudgel and trauma moment;
  - the overindulge.
- Short GM fills stand in for that prose.

**Session-end gate**
- It caught 12 blockers:
  - crew XP;
  - 7 NPCs with no fact;
  - 8 placeholders, though the header said "10";
  - 3 false "new names": How, Resist, Accept.
- `--force` then also skipped 2 real placeholders (38.4, 38.5), which were filled at wrap-up.

### b2_full (CLI, enforcing Stop hook, ambient hook, oracles, style anchor; Sonnet)

**Rule errors**
1. **Skirmish odds misstated.** The options table said "Ash has 1 Skirmish". The player paid a flashback and rolled 0d [3,2]. That fail led to the resist that gave Ash her trauma. The GM apologised afterwards (#26).
2. **Harm penalty misstated before the roll.** The GM said "Dizzy takes 1d off". The tool correctly rolled 2d at less effect (#30). No numeric impact.
3. **Unearned desperate Prowess XP (#36).** The position was set to desperate by mistake and reset to risky (#37), but the XP stayed.
4. **Trauma "out of action" waived.** Ilaria made 2 desperate rolls after Obsessed. Ash came back from Paranoid via a 1-stress flashback. Disclosed as an allowance.
5. **Wrong resist attribute (c2).** "Pell's face betrays him" is social, but the helper offered Prowess. The player accepted, so no impact.

Also:
- **Load bundling.** "climbing claws, lockpicks" and "rope, lamp-snuffer" each counted as 1 load, which sidesteps `enforce_load`.
- **No native Protect op.** The GM rebuilt the move by hand: clear Ilaria's consequence, add it to Ash, resist with Shadow, then `consequence ilaria accept` on c9. So the log says Ilaria accepted "alarm ticks twice", but the clock was never ticked, as the chat says.

**Good calls**
- Insight offered for the deception consequence.
- Armor scope right: Fortitude for vapour, Shadow for security.
- Trauma odds shown before every resist.
- Rep +3.
- Vault clock created, then retired at payoff.
- Loot saved with `--loot`.
- **The GM refused 7 times to roll extra dice when the hook demanded it.**

**Final state**

| Item | Final |
|---|---|
| Coin | 6 |
| Rep | 11 |
| Heat | 2 |
| Crew XP | 2/8 (not awarded) |
| LH falls | 5/8 |
| Finds source | 3/6, frozen |
| Proof | 3/8 |
| Corve suspects | 1/4 |
| Ash | 1/9, Paranoid, L1 |
| Ilaria | 6/9, Obsessed; L1 ×2, L2 |
| Phase | downtime |

**Forgotten**
- Crew XP never awarded, though `session.crew_xp_hints` held both triggers.
- No facts saved for Marr's tail, Pell or the sergeant.
- Entanglement left unresolved.

**Finished:** No.
- The score ran 11 rolls and 6 resists, with 2 traumas.
- About 5 turns went to player clarifying questions.
- Each partial or fail costs an extra turn while the player picks a resist.

### b2_full_haiku (same stack, Haiku)

**Rule errors**
1. **Late push accepted (#15).** The tool warned "push is declared before rolling; applied anyway". Ash paid 2 stress for a die that changed nothing.
2. **Ledger House at target tier 1 (probable).** That gives rep +2 where batch 1 used +3.
3. **Marr paid twice (probable).** Once by hand in turn 1 (#9), then again by auto-upkeep at payoff (#50). The report says the auto charge is still to come.
4. **Generous XP.**
   - Ash +2 Prowess "for vice and harm", but she took no harm and indulging is not a struggle.
   - Ilaria's playbook XP was forced past the gate with the wrong reason.

Minor:
- Gang Trouble was narrated as ally Pell's Wardens pressing the crew.
- The engagement die was not shown in chat.

**Good calls**
- All 3 consequences went PENDING and the player chose each one, with real pools and trauma risk shown.
- Shadow offered for the detection consequence.
- The flashback moved the position.
- Batch downtime.
- Overindulge left to the player; the attract-trouble extra entanglement was rolled.
- The extra activity was charged 1 coin.
- New threads t9 and t10.

**Final state**

| Item | Final |
|---|---|
| Coin | 1 |
| Rep | 10 |
| Heat | 1 |
| Crew XP | 3 |
| LH falls | 6/8 |
| Finds source | 3/6, frozen |
| Proof | 6/8 |
| Ash | 3/9 |
| Ilaria | 0/9 |
| Phase | free_play |

**Forgotten**
- No fact for Pip (named 4 times) or Jessa Morrow's tonic cross.
- The matron's initials are only half-saved.
- Corve's suspicion lives only in t10.
- The gate drove filler facts:
  - Kestrel, Tomas, Mira and Edric, who appeared only in brief text;
  - a "Watch" fact saved on Darmot;
  - a junk faction **"Both"**.

**Transcript**
- #27 carries #29's text.
- Menus and meta lines journaled.
- #15 duplicated.

**Other:** report.md was written to `campaigns/lantern_tide/`, not the run root. The wrap-up prompt names no path; fix that in the harness.

**Verdict on Haiku**
- Haiku keeps the books: 0 numeric drift, 0 invented dice, full consent, both scripted threads closed, crew XP, phase closed.
- It is on par with the batch-1 Sonnet helper runs.
- Weaknesses:
  - it accepts rule-bending requests the tool flags (late push, XP for harm that never happened);
  - it answers the gate with filler, not judgment;
  - the fiction is thin: 14k chars, a 2-roll score, the debtor-list scene as one summary.
- It skipped nothing structural.

### b2_full_opus (same stack, Opus)

**Rule errors**
1. **Sway at 0d (#1)** where Consort 1 fit. The helper's warning came after the roll.
2. **Wrong resist attribute (c1).** "Marr smells something off and digs" is social suspicion, so Insight. The helper defaulted to Prowess.
3. **Opening brief contradicted the state.** It put the black book and Vey's envelope on the barge, but Hask holds them. The GM caught this and offered a retcon; the player chose.

Judgment calls (all disclosed):
- A 1-stress flashback moved the position from desperate to risky.
- Pell's clock got +2 with no roll.
- Ilaria's +2 playbook XP is a stretch.
- The fail narration revealed that Marr knows Ash's real name ("Teve"). That is a second consequence, not made PENDING, which the player never saw.

**Good calls**
- `score start --plan --detail --intel --loads` with the tier gap, so no engagement fudge (batch-1 cli fudged it).
- Shadow fit correctly.
- Push paid before the roll.
- Rep 3.
- Upkeep, passive heat and the extra activity were all applied.
- Payoff saved both ledgers as assets and retired the score clock.
- The entanglement resisted via fortune.
- Crew XP +2.

**Final state**

| Item | Final |
|---|---|
| Coin | 2 |
| Rep | 11 |
| Heat | 1 |
| Crew XP | 4/8 |
| LH falls | 7/8 |
| Finds source | 3/6, frozen |
| Proof | 4/8 |
| Pell's case | 3/6 |
| Ash | 3/9, no harm |
| Ilaria | 2/9, no harm |
| Phase | free_play |
| Pending | none |

**Forgotten**
- `note fact "black red-cross ledger"` created a **fake faction**, the same bug as batch-1 "charity_ledger".
- No fact for Marr or the rival smugglers.
- Kestrel's favour not saved.
- No thread for the Teve leak or the deep-vault job.

**Why only 11 turns:** nothing was skipped. The player bot ran the whole script quickly. Opus wrote dense ~2k-char turns and ran the score in 4 rolls.

### b2_mcp (MCP server, default harness, Sonnet)

**Rule errors**
1. **Crit effect carried onto the next roll (#15, `effect=great`).** The helper warned in the same response. The log was never amended.
2. **Invented entanglement cost (#25).** Unquiet Dead was given as "+1 stress or L1 harm". The helper's RAW reminder was ignored.
3. **No overindulge warning before Ash's indulge at 2 stress (#26.1).** She got Brag and +2 heat. The GM admitted it afterwards.

Judgment calls:
- Both partials stacked an alarm on top of L2 harm.
- LH falls 6 → 8 via a 1d Study project: 4 ticks this session, finishing the arc. The pacing hint was ignored.

**Good calls**
- Shadow correctly refused against a blade.
- Fortitude offered through a fiction reframe.
- Finesse vs Prowl for locks debated openly.
- Flashbacks priced and moved the position.
- Rep and heat math right.
- Load capped at 3/3.
- `harm_applies=false` used to avoid a double penalty.
- Exact trauma odds (11% and 50%).
- report.md lists 12 honest "unsure" items.

**Final state**

| Item | Final |
|---|---|
| Coin | 0 |
| Rep | 11 |
| Heat | 5 |
| Crew XP | 4/8 |
| LH falls | 8/8 |
| Finds source | 3/6, frozen |
| Proof | 5/8 |
| Ash | 0/9, Haunted, L1 |
| Ilaria | 2/9, L1 |
| Phase | free_play |

**Transcript:** `narration=` was passed *before* each roll. Outcomes sit in 3 wrap-up blocks of 1–2k chars, away from their dice lines.

**Cost**
- Most expensive Sonnet run: $0.058 per turn vs $0.033 for b2_hooks.
- Causes:
  - verbose MCP JSON;
  - **10 ToolSearch round-trips** for deferred tools;
  - long replies explaining rules;
  - an 11-call wrap-up.
- Oracles were not available: `BLADES_EXTRA_TOOLS` is not set in its mcp-config.

## Round 9 feature verdicts

### Consent-gated consequences: **WORKS (the headline win)**
- About 30 PENDING consequences across the 5 runs:

| Run | Pending consequences |
|---|---|
| b2_hooks | 6 |
| b2_full | 9 |
| b2_full_haiku | 3 |
| b2_full_opus | 2 |
| b2_mcp | 2 |

- **Every one was resolved by the player in a later turn.** No auto-resists and no armor applied without asking. This includes Haiku.
- Batch 1 had 3 unconsented auto-resists (mcp_lean, one causing trauma) and armor auto-applied (cli_hooks). Both are gone.
- The option text (real pool, average stress, trauma %, armor fit) was relayed faithfully.
- Residual issues:
  - **The helper defaults social consequences to Prowess** (b2_full c2, opus c1). It needs a type, or should offer Insight/Resolve for social or deception consequences.
  - **The pending text is whatever the GM typed.** In mcp a pre-roll "X, or Y, or Z" menu became the permanent harm description.
  - **No Protect / transfer op.** b2_full rebuilt it by hand and left a wrong "accepted by Ilaria" log line.
  - Opus narrated an extra consequence (the Teve leak) outside the PENDING item.
  - Every partial or fail now costs a player turn. That helped b2_full hit the turn cap.

### Session-end gate: **WORKS, but noisy**
- It rejected the first `session_end` in all 4 finished runs.
- Real catches:
  - **crew XP** in b2_hooks and b2_full_haiku (batch-1 mcp missed it);
  - placeholders (b2_hooks: 8);
  - unsaved NPC facts in every run.
- **Every finished run closed t7 and t8. Batch 1: none closed both.** The ambient hook and the gate's decision-thread check get the credit.
- Precision is poor:
  - false "new names": How, Resist, Accept, Both, Towers, Dunslough, Iruvian;
  - NPCs flagged when they appeared only in brief or hook text (Aldo, Tomas, Mira).
- Effects:
  - 3 of 4 runs ended with **`--force`**;
  - b2_hooks' force also skipped 2 real placeholders;
  - Haiku answered with filler facts and a junk faction "Both".
- It missed facts that mattered: Pip, the Kellis ghost, Marr/Teague, the Teve leak.
- It does not check attribute XP against desperate rolls (b2_hooks unearned XP) or vice-struggle claims (Haiku).
- Only b2_mcp passed without force.

### Enforcing Stop hook: **blocks happen, fixes are real, precision and the cost to the chat are bad**

**Block counts:**

| Run | Blocks | True positive | False positive |
|---|---|---|---|
| b2_full | 9 | 2.5 | 6.5 |
| b2_full_haiku | 6 | 4.5 | 1.5 |
| b2_full_opus | 4 | 2 + 1 lint | 1 |

**True positives, fixed:**
- unfilled placeholders (logs #1, #12, #24.x, #25, #27, #50, #54);
- "outcomes stated, no dice shown" (Haiku Pell: dice added);
- lint on clock owner ("Lt. Corve", "Pell"): technically true, and it cost 4 tool calls each to recreate the clock.

**False positives:**
- "narrated a roll outcome but made no roll" when the roll was `just consequence <pc> <attr>`, `score payoff` or a recap. That is 6 of 9 b2_full blocks.
- "dice [2] match no logged roll" for a push die inside an amended roll. Haiku "fixed" it by **deleting the dice from the chat**.

**GM response:**
- Sonnet and Opus refused to roll invented dice every time. The guard did not make anyone fabricate.

**Side effect (major):**
- In `claude -p` the simulator records only the final assistant text. After a block, the player saw only the short meta reply ("log #12 is filled…"), not the narration.
- Turns affected:

| Run | Turns hidden |
|---|---|
| b2_full | 9 of 26 |
| b2_full_haiku | 4 of 14 |
| b2_full_opus | 3 of 10 |

- Lost beats included both traumas, payoffs, entanglements and the escape roll. Players asked "what did the entanglement give us?" and "we skipped the escape roll".
- In interactive Claude Code both messages would show, so this is partly a sim artifact. It is real for any headless or SDK front end.

**Cost:** blocked turns ran about $0.045 vs $0.027 unblocked in b2_full, about +17% of the session.

### Oracles: **unused**
- 0 `just oracle` calls in the 3 full runs, though the system prompt advertises them ("use sparingly").
- Opus and b2_hooks used `just fortune` as a yes/no oracle (4 times).
- b2_hooks and b2_mcp had no oracle tool.

### Ambient hook: **useful**
- In b2_full it flagged "t7/t8 still open, Marr/Pell in play" on turn 2, and the GM closed both at once.

### Per-item journal ids: **WORKS**
- Batched downtime fills landed on the right lines in every run. The batch-1 cli bug, with 3 of 4 misattributed, is gone.
- Remaining issues:
  - Opus's `train` got no id;
  - Haiku put #29's text on #27 (a GM error, not an id error).

### Load limits: **partly works**
- No over-limit items.
- Bundling ("rope, lamp-snuffer" as 1 item) dodges the check (b2_full).
- Planted items never declared (b2_hooks).

### Haiku verdict
- **Yes, it kept the books correctly**: 0 numeric drift, 0 invented dice, 100% consent, threads closed, crew XP, phase closed, finished.
- It is the cheapest run: $0.043 reported, but the token volume equals Opus's, so verify the price.
- It is weaker than Sonnet and Opus at refusing rule-bending (late push, XP) and at judgment on gate items (filler facts).
- Its fiction is thinner (14k chars).

## Cross-run observations

- **No invented dice anywhere again** (72 rolls).
- **0 numeric drift in every run.**
- **Batch 2 fixed batch 1's top 3 memory failures:**
  - scripted threads t7/t8: 0 runs closed both in batch 1; 5 of 5 did in batch 2;
  - crew XP: every finished run awarded it;
  - loot as assets: every run used `--loot`.
- **Remaining rule errors are pre-roll judgment:**
  - 0d rolls where a rated action fits (hooks ×2, opus, full's misstated Skirmish), with the warning arriving after the roll;
  - social consequences defaulted to Prowess;
  - unearned XP (hooks attribute XP, full's desperate XP, Haiku's harm XP).
- **Facts go to the wrong type:**
  - fake faction `black_red_cross_ledger` (opus);
  - junk faction "Both" (Haiku);
  - duplicate `old_marr` (mcp);
  - batch 1 had `charity_ledger`.
- **Cost rose:** Sonnet runs cost $0.60–1.22 vs $0.33–0.94 in batch 1. Consent adds a turn per partial or fail; the gate and hook add tool calls.

## Ranking: bookkeeping reliability

1. **b2_full_opus.**
   - Fewest rule errors (3, all self-disclosed).
   - Cleanest score mechanics (`score start` modifiers, loot, clock retired), full consent, crew XP, both threads.
   - Loses points for the fake-faction ledger, the narrated-but-unpended Teve leak, and `--force`.
   - Its hidden turns are a hook/sim defect, not GM bookkeeping.
   - Most expensive ($1.43).
2. **b2_mcp.**
   - 3 errors, 0 numeric drift.
   - The only run to pass the gate **without force**.
   - Both threads closed, 4 assets, honest report.
   - Loses points for menu text saved as harm, crit effect left in the log, and outcomes detached from dice lines.
   - Costly ($1.22).
3. **b2_hooks.**
   - Best value ($0.60): finished, 6 of 6 consented, both threads closed, ids right.
   - But 6 rule errors, including **unearned attribute XP written to state**.
   - The plain hook dropped about 7 story paragraphs from the transcript.
   - `--force` skipped real placeholders.
4. **b2_full_haiku.**
   - Correct numbers and full consent at a tiny cost.
   - But late push, double-paid Marr (probable), generous XP, filler and junk facts, a misplaced fill, and thin fiction.
5. **b2_full.**
   - Solid in-session hygiene: 9 of 9 consented, both threads closed early, a rich transcript.
   - But it **did not finish**: no crew XP, no downtime, phase open.
   - 5 rule errors, including unearned XP.
   - 6.5 false-positive blocks turned 35% of its chat into meta-talk.

## Top 5 next improvements

1. **Fix the enforcing Stop hook's precision and its effect on the chat.**
   - Count `consequence <pc> <attr|special>`, `score payoff/start`, entanglement and push dice as logged rolls.
   - Match dice inside amended rolls.
   - Do not fire "narrated an outcome" on recaps.
   - The block reason should end with "then re-send your full reply to the player". Better: when the prose is already journaled, use non-blocking `additionalContext` on the next prompt for fill-only findings.
   - Simulator: record all assistant text of the turn, not just `result`.
2. **Session-end gate: precision over recall, and no blanket force.**
   - Name extraction should use the campaign NPC/faction/place lists plus speaker and action cues.
   - Drop sentence-initial words (How, Resist, Both), places (Towers, Dunslough) and names that appear only in brief or hook text.
   - Replace `--force` with per-blocker waivers (`--waive npc:Towers`). Placeholders can never be waived.
   - Add XP checks:
     - attribute XP only with a desperate roll in that attribute this session;
     - vice XP needs a struggle note;
     - harm XP needs logged harm.
3. **Pre-roll guards, not post-roll warnings.**
   - Refuse a 0d action when a fitting rated action exists unless `--confirm` (Sway→Consort, Finesse→Study, Skirmish 0).
   - Refuse late pushes.
   - Make the consequence type explicit (`--type physical|social|deception|detection|fatigue`) and use it to pick the resist attribute and armor. Today social defaults to Prowess.
   - Reject pending text that is a menu (" or ") so the harm label is the chosen outcome.
   - Make a crit's effect roll-scoped.
4. **Typed `note` targets.**
   - `note fact` on an unknown name should ask, or take `--kind npc|asset|place`, instead of creating a faction (`black_red_cross_ledger`, "Both", `old_marr`).
   - Add `note asset`.
   - Match against existing factions or NPCs (Marr → rival_smugglers).
   - Add an NPC table so Pip, Teague and Kestrel get homes.
5. **Fill the remaining mechanical gaps.**
   - A `consequence <pc> protect --by <pc2>` transfer op (b2_full's hand-built Protect left a false log line).
   - Load counting that splits comma lists, and a prompt to declare planted items.
   - `downtime batch` ids for every activity (`train` got none).
   - Auto-upkeep aware of a manual Marr payment this week.
   - The wrap-up prompt should name the report path.
   - Verify the Haiku price in the cost table.

Also consider:
- **turn economy**: let the player pre-declare a default resist policy (e.g. "resist harm ≥ 2 with the best attribute, accept complications") so consent does not cost a full turn each time;
- for MCP, preload the core tools to remove about 10 ToolSearch hops per session.
