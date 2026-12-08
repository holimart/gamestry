# Bookkeeping audit, batch 3: 6 simulated live sessions (round 10 helpers)

**Start state:** `/mnt/work4t/Projects/gamestry/status.md`:
- Ash 4/9, Ilaria 4/9;
- coin 3, rep 8/12, heat 2, crew XP 2/8;
- LH falls 4/8, finds source 3/6 (frozen), proof 3/8.

**Rules:** standard Blades plus the house rules, as in `audit_bookkeeping.md`:
- passive heat −2 per downtime;
- Marr 1 coin/week;
- 2 free downtime activities, +1 coin each extra;
- extra coin = +1d;
- Wanted 0 entanglement = 2d keep lowest.

**Round 10 helpers:** see `blades_mcp/README.md`, "Round 10":
- precision Stop hook;
- keyed session-end gate with waivers and XP checks;
- roll guard;
- consequence `--type`;
- typed notes;
- Protect;
- load splitting;
- manual upkeep;
- ToolSearch select string;
- meta hygiene.

**Setups (all GMs Sonnet):**

| Runs | Setup |
|---|---|
| b3_hooks_1, b3_hooks_2 | CLI + hooks (journal from chat; non-blocking stop) |
| b3_enforce_1, b3_enforce_2 | CLI + hooks with the reworked enforcing Stop hook (`stop_enforce`) |
| b3_mcp_1, b3_mcp_2 | MCP server, default Claude Code harness |

**Method:** the same as batch 2.
- Each `conversation.md` was read; it now holds all GM text per turn. Each `log.jsonl` was replayed.
- The final `state.json` was diffed against the start state. The chat dice were matched to the log.
- The GM session JSONLs (`~/.claude/projects/-mnt-work4t-Projects-gamestry-playtest-eval-sim-b3-*`) were checked for:
  - Stop-hook outcomes;
  - tool rejections;
  - `consequence` calls and who chose each resist;
  - session-end gate output (blockers, waivers, skip, force);
  - note and faction calls.
- JSONL tool records appear twice (streaming), so calls were deduplicated by tool_use id.
- **Cost:** `gm_cost` is the session total in sim_stats. Chat chars are the sum of the per-turn `gm_chars`, wrap-up excluded.

## Summary table

| Run | Rule errors | Drift (chat vs state) | Forgotten bookkeeping | Invented dice | Transcript | Finished | $ | Turns | Chat chars |
|---|---|---|---|---|---|---|---|---|---|
| b3_hooks_1 | 4 (+2 judgment):<br>• hidden undo-and-re-roll after a 0d fail (#1→#4)<br>• engagement desperate→risky override (#16)<br>• a late push offered verbally<br>• detection consequences resisted with Prowess (c1, c4) | 0 numeric.<br>• The chat twice cites a "clock on Pell's silence" that does not exist.<br>• The harm label is the consequence sentence.<br>• Dice shown for 2 of 18 roll events. | t7/t8 closed; crew XP +2; 2 loot assets; ghost clock made and completed.<br>Missing:<br>• **t9 left open** after its clock completed;<br>• no Ledger House fact (waived);<br>• Marr's fact went into an NPC `desc`;<br>• no thread for the debtor names. | 0 (2/2) | 0 placeholders.<br>• Prose complete: the mixed number/prose loss is fixed.<br>• Menus, rules Q&A and wrap-up meta journaled (#40). | yes | 0.552 | 14 + wrap-up | 27,529 |
| b3_hooks_2 | 4 (+3 probable):<br>• engagement override (#15)<br>• a fail at controlled given a risky-level consequence (c3)<br>• Ash's vice XP laundered into playbook (+1 unearned)<br>• entanglement softened into "ally Pell asks 1 coin"<br><br>Probable: c2 detection→Prowess 1d where Insight 2d fit; Tinker for study projects; a 1-stress trivial flashback. | 0 numeric.<br>• "Desperate" in t5 became "risky" in t6 with no reason.<br>• **0 dice shown in chat.** | t7 closed turn 1, t8 turn 2; crew XP +2; 2 loot assets; Hessa Marr saved as an NPC.<br>Missing:<br>• **no fact for Old Marr or Crane** (`note fact` rejected both, then waived);<br>• Ilaria's vapour and the planted book never declared;<br>• no thread for the Hessa antidote. | 0 (0/0 shown; outcomes match 13 logged rolls) | 0 placeholders.<br>• 1 paragraph dropped (#16).<br>• Gate fills thin (88–219 chars). | yes | 0.405 | 12 + wrap-up | 22,225 |
| b3_enforce_1 | 4:<br>• c7 typed `physical` for Ilaria's own sleep vapour; Fortitude denied, Prowess 1d → **avoidable trauma** (Obsessed)<br>• Ash's vice XP for a plain indulge, added after `session_end` (probable)<br>• crew XP +2 with a non-RAW "trouble" trigger and a doubtful "above station" (probable)<br>• load bundling ("rope and grapnel", "vial and lockpicks" as 1 each) | 0 numeric.<br>• Load: chat says Ilaria 2/3, log 1/3 (the flashback vial was not declared).<br>• Harm labels are full sentences.<br>• Assets still "in the tar barrel". | t7/t8 closed early; crew XP; loot; gate-driven facts.<br>Missing:<br>• **no fact for Sgt. Hale or Clerk Dunmore** (3+ mentions each);<br>• Corve not updated with the proof;<br>• duplicate entities (`npcs.lt_corve` beside `factions.lt_corve`; Marr and Crane as NPCs beside their factions). | 0 (4/4; 4 of 21 rolls shown) | 0 placeholders, prose complete including the trauma scene.<br>• Menus and the XP Q&A journaled (#66/#67).<br>• Downtime fills thin. | yes | 0.799 | 24 + wrap-up | 39,585 |
| b3_enforce_2 | 4 (+3 probable):<br>• Sway 0d where Consort 1 fit (#1; **the guard did not fire**)<br>• Ash's Lurk XP never given despite 2 reminders<br>• Ilaria given the wrong XP trigger, her vice/trauma XP missed<br>• the player's Fortitude question was never answered; report.md claims it was<br><br>Probable: LH falls +2 from a score crit; heat 0 vs a well-connected target; a needless Consort roll at Pell. | 0 numeric.<br>• report.md says "about 25 rolls"; the log has 13. | t7/t8 closed; crew XP +2; 2 loot assets; facts saved (gate-driven).<br>Missing:<br>• no thread for Veldren jailed, Ilaria's new vice source, or Pell's case;<br>• no Veldren fact;<br>• Old Marr made an NPC beside `rival_smugglers`. | 0 (4/4; **9 of 13 rolls never shown**) | 0 placeholders.<br>• **Still drops paragraphs that mix numbers and prose:** resists, the flashback turn, payoff and downtime bullets.<br>• Fill #12 on the wrong entry.<br>• Wrap-up meta journaled (#39). | yes | 0.434 | 14 + wrap-up | 22,351 |
| b3_mcp_1 | 2 (+2 judgment), all disclosed:<br>• crit great effect carried to the next roll (#12; pre-emptive `confirm`)<br>• vice XP for an entanglement bribe, `waive xp` (#29)<br><br>Judgment: the Corve page granted on a partial; Ilaria's playbook trigger. | 0 numeric.<br>• Entanglement dice not shown. | t7/t8 closed, t9 added; crew XP +2; 4 loot assets; phase closed.<br>Missing:<br>• **the widow witness never saved**;<br>• **junk factions `old_marr` (duplicates `rival_smugglers`) and `veldren`** (from the `faction` tool). | 0 (11/11) | 0 placeholders, rich fills (550–810 chars).<br>• #13 journaled twice.<br>• Entanglement prose written at wrap-up, out of order. | yes | 1.185 | 19 + wrap-up | 32,390 |
| b3_mcp_2 | 3:<br>• unearned struggle XP for Ash and Ilaria, waived past the gate (+2)<br>• the invented entanglement option "+1 stress or L1 harm" again (not chosen)<br>• Ilaria's playbook trigger borderline (disclosed) | 0 numeric.<br>• Load: chat says 3/3, state 2/3 (the stolen books were not declared). | t7/t8 closed; crew XP +2; 2 loot assets.<br>Missing:<br>• no thread for Pell's vault job or the Pale Dispensary;<br>• the frozen clock left undecided after 2 reminders;<br>• junk faction `old_marr`. | 0 (10/10) | 0 placeholders.<br>• Narration is still passed before the roll, so 3 outcomes are missing.<br>• 2 back-filled entries share #31.<br>• **The last chat message is a meta note about a background `find /`.** | yes | 1.005 | 16 + wrap-up | 27,628 |

### Per-setup averages

| Setup | Rule errors (firm) | Numeric drift | Invented dice | Dice shown in chat | Unearned XP in state | Unjustified waivers | Junk factions | Meta leaks in play | Finished | $ | GM turns (+wrap-up) | Chat chars |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| CLI + hooks | 4.0 | 0 | 0 | 6% (2/31) | 0.5 | 1 (Marr fact) | 0 | ~0 | 2/2 | **0.479** | 13.0 | 24,877 |
| CLI + enforce | 4.0 | 0 | 0 | 24% (8/34) | 1–2 (enforce_1); enforce_2 under-awarded | 0 | 0 | 0 | 2/2 | 0.617 | 19.0 | 30,968 |
| MCP | 2.5 | 0 | 0 | **96% (21/22)** | 1.5 | 2 (both `xp`) | 1.5 | **yes** (tool and gate talk) | 2/2 | 1.095 | 17.5 | 30,009 |

Batch-2 Sonnet comparison:

| Batch-2 run | Rule errors | $ |
|---|---|---|
| b2_hooks | 6 | 0.60 |
| b2_full | 5 | 0.87 |
| b2_mcp | 3 | 1.22 |

- Batch 3 is cheaper per setup and finished **6 of 6**.
- 0 invented dice (39/39 shown dice matched) and 0 numeric drift again.
- No `--force` anywhere.
- t7 and t8 were closed in every run.
- Crew XP was awarded in every run.

## Itemized findings

### b3_hooks_1 (CLI, plain journaling Stop hook)

**Rule errors**
1. **Hidden re-roll (#1→#4).**
   - `just roll ash sway ...; just roll ilaria sway ...` was chained with `;`.
   - The guard rejected Ash's 0d Sway. Ilaria's 0d Sway still ran: [5,2] FAIL.
   - The GM ran `just undo` and re-rolled her as Study 1d [5], a partial.
   - Never shown to the player; disclosed only in report.md.
2. **Engagement overridden (#16).**
   - The engagement [2,5] gave desperate, and the player was told so.
   - The next turn, `score position risky` was applied despite the RAW warning, with no flashback or cost.
   - Disclosed only at XP time. The GM then refused the Prowess XP that the override had removed.
3. **Late push offered verbally** after the #21 FAIL ("I'm willing to here"), with the wrong mechanic. Declined, so no impact.
4. **Detection consequences resisted with Prowess.**
   - c1 (Marr half-buys the lie) is social.
   - c4: Ilaria's Insight 2d beats her Prowess 1d. Odds were quoted on the worse pool.
   - Caused by the helper mapping (see the `--type` verdict).

Judgment calls:
- Prowl to pick a lock.
- Unquiet Dead modelled as a 2-segment clock, with "+1 stress or L1 harm" also mentioned.
- Proof project rolled Tinker by the tool default.

**Good calls**
- Consort for Marr after the guard.
- Exact trauma odds on every resist (17/25/33/25%).
- Shadow offered for the bell wire and refused for the cudgel.
- Harm penalty applied.
- c5 resist [6,2]: 0 stress, L2→L1.
- Rep +3; heat +2 then −2 passive; entanglement 2d keep lowest.
- Extra activities charged.
- Ash's unearned Prowess XP and Ilaria's conviction XP refused.
- Crew XP +2.

**Final state:**

| Item | Final |
|---|---|
| Coin | 3 |
| Rep | 11 |
| Heat | 2 |
| Crew XP | 4/8 |
| LH falls | 5/8 |
| Finds source | 3/6, frozen |
| Proof | 6/8 |
| Ghost clock | 2/2 complete |
| Ash | 3/9, L1 |
| Ilaria | 0/9 |
| Phase | free_play |
| Pending | none |
| Threads | t9 open |

**Forgotten**
- t9 left open.
- The "Pell silence clock" exists only in the chat.
- No Ledger House fact.
- Marr's fact sits in an NPC `desc`.
- The 11 debtors and 4 Corve-marked names are not saved.

### b3_hooks_2 (CLI, plain journaling Stop hook)

**Rule errors**
1. **Engagement overridden desperate→risky (#15)** with only a warning, and no reason given in the chat.
2. **Fail at controlled (#11) given a risky-level consequence (c3).**
   - Corve warns the counting house, which was then reused to justify the desperate start.
   - Probable.
3. **XP laundering.**
   - `ash=resolve:1` "for vice" was rejected by the gate (true positive).
   - The GM then gave `ash=playbook:2`, folding the vice claim in: 1 unearned XP.
4. **Entanglement softened.**
   - Gang Trouble / Usual Suspects was played as ally Pell asking 1 coin.
   - The helper itself listed Pell as the "gang".

Probable:
- c2 detection → Prowess 1d where Insight 2d fit.
- Projects rolled Tinker where Study fit.
- A 1-stress flashback to buy a book (took Ash to 8/9).
- Heat 0 vs a high-profile target.

**Good calls**
- **The roll guard rejected Sway 0d; the GM rolled Consort 1d** with no shopping and no meta.
- All 3 consequences pending and chosen by the player.
- Engagement tier gap.
- Rep +3; upkeep, passive heat and entanglement applied.
- Extra activity charged.
- Hessa Marr saved via `note npc`.

**Final state:**

| Item | Final |
|---|---|
| Coin | 4 |
| Rep | 11 |
| Heat | 0 |
| Crew XP | 4/8 |
| LH falls | 6/8 |
| Finds source | 3/6, frozen |
| Proof | 6/8 |
| Ash | 4/9 |
| Ilaria | 3/9 |
| Phase | free_play |
| Pending | none |

**Forgotten**
- No Old Marr or Crane fact.
- Ilaria's vapour (used for an assist) and the planted dummy book never declared.
- No thread for "antidote for Hessa / turn Marr".
- **No dice shown to the player all session.**

### b3_enforce_1 (CLI, enforcing Stop hook)

**Rule errors**
1. **c7 (#33/34): avoidable trauma.**
   - Ilaria's own sleep-vapour blowback was typed `physical` (`poison` or `fatigue` exist), so the helper denied Fortitude.
   - The GM offered Fortitude in the chat anyway. The player answered "Resist. Ilaria knows her own poison".
   - The GM rolled Prowess 1d [3]: 6→9, Obsessed.
   - The helper's later hint "Fortitude unused… undo_last + resist special" was ignored.
2. **XP after the gate (#65–67).**
   - +2 playbook XP each and +2 crew XP were added with `advance xp` and `adjust crew xp` after `session_end`, so no validation ran.
   - Ash's "vice" was a plain indulge (probable +1 unearned).
   - Crew: "trouble" is not a RAW trigger, and "above station" is doubtful (tier 1 vs tier 1). 6/8 is probably 1–2 over.
3. **Load bundling:**
   - "rope and grapnel" counted as 1 (RAW climbing gear is 2);
   - "vial and lockpicks" counted as 1, because the "and" was not split;
   - the flashback vial was never declared.
4. Judgment calls:
   - a flashback wiped c5 with no roll;
   - LH falls +1 at payoff plus +2 from a project using the same ledgers;
   - Unquiet Dead as +1 stress, which the `adjust` RAW note then contradicted.

**Good calls**
- Both roll-guard redirects taken: Sway→Consort and Study→Survey.
- All 9 consequences pending and chosen by the player, with real trauma odds.
- Shadow scope right.
- Assist, engagement and harm penalties right.
- Overindulge flagged before the roll.
- The attract-trouble entanglement rolled.
- **Refused the player's false desperate-XP claim.**

**Final state:**

| Item | Final |
|---|---|
| Coin | 5 |
| Rep | 10 |
| Heat | 4 |
| Crew XP | 6/8 |
| LH falls | 7/8 |
| Finds source | 3/6, frozen |
| Proof | 5/8 |
| Ash | 1/9, L1 |
| Ilaria | 1/9, Obsessed, L1 |
| Nyelle | −1 |
| Phase | free_play |
| Pending | none |
| Factions | same as seed |

**Forgotten**
- Hale and Dunmore not saved.
- Corve not updated with the proof.
- The slim ledger is still listed as an asset (Pell has it).
- Wick's coin unpaid.
- Entanglement dice not shown.

### b3_enforce_2 (CLI, enforcing Stop hook)

**Rule errors**
1. **Sway 0d at Marr (#1)** where Consort 1 fit, with only a post-roll warning.
   - The guard did not fire: its intent matching missed the reason "plant false info on the Ledger House spy".
   - In hooks_1 the same scene with "feed false info" was caught.
2. **Ash's Lurk XP missed** (2 prowls; the helper reminded twice). The first `session_end` tried to double-count the desperate Prowess XP instead.
3. **Ilaria's XP on the wrong trigger.**
   - She got "technical skill" (warned: no Tinker or Wreck roll).
   - She missed vice/trauma: Haunted, overindulged, Tapped.
4. **Fortitude question unanswered (turn 7).**
   - The ruling itself is right RAW: assist stress is not a consequence.
   - But the player never heard it, and report.md says they did.

Probable:
- LH falls +2 from a score crit.
- Heat 0 vs a well-connected target.
- A needless Consort roll to tell an ally the news; the fail cost 2 stress.

**Good calls**
- 4 consequences, all typed, pending and player-chosen.
- Exact odds shown.
- Trauma risk warned before the assist.
- Crit at desperate handled.
- Upkeep once; passive heat; entanglement RAW options.
- 3rd activity charged; Tapped chosen by the player.
- **Load limit rejection honoured** ("paper takes no load").
- Gate passed with no waive or force.

**Final state:**

| Item | Final |
|---|---|
| Coin | 3 |
| Rep | 11 |
| Heat | 0 |
| Crew XP | 4/8 |
| LH falls | 7/8 |
| Finds source | 3/6, frozen |
| Proof | 5/8 |
| Ash | 2/9 |
| Ilaria | 0/9, Haunted, Tapped |
| Phase | free_play |
| Pending | none |

**Forgotten**
- No threads for Veldren jailed, Ilaria's vice source, or Pell's case.
- No Veldren fact.

**Transcript**
- The journaling hook still drops paragraphs that mix numbers and prose: Ilaria's resist, the Pell resist, the whole turn-6 flashback reply, payoff, downtime and XP.
- Fills of 66–204 chars stand in for them.

### b3_mcp_1 (MCP server)

**Rule errors**
1. **Crit carry-over (#12, `effect: great`).**
   - The GM had promised "a real advantage" in turn 8.
   - It passed `confirm: true` pre-emptively, so the guard only warned.
   - Disclosed in the chat as "generous".
2. **Vice XP for a 2-coin entanglement bribe (#29).**
   - The gate rejected it twice; the GM then ran `waive: ["xp"]`, calling it "generous".
   - Ilaria's playbook XP ends 5/8 where 4/8 was earned.

Judgment calls:
- The Corve page granted on a partial.
- Ilaria's playbook trigger (helper warned).

**Good calls**
- Consort, not Sway.
- `score start` with tier, plan, detail and loads.
- Both consequences pending and player-chosen.
- Trauma odds; push paid before the roll.
- Shadow pre-declared on the climb.
- Rep +3; RAW Usual Suspects option.
- Correct indulge pools; extra activity charged.
- **Refused the player's false desperate-XP claim** with a position table.
- 10 honest "unsure" items in report.md.

**Final state:**

| Item | Final |
|---|---|
| Coin | 3 |
| Rep | 11 |
| Heat | 0 |
| Crew XP | 4/8 |
| LH falls | 7/8 |
| Finds source | 3/6, frozen |
| Proof | 6/8 |
| Ash | 7/9 |
| Ilaria | 5/9 |
| Phase | free_play |
| Pending | none |

**Forgotten**
- The widow who will testify exists only in journal #21.5.
- Marr's watcher exists only inside an `old_marr` fact.
- Roslyn's and Nyelle's warnings not saved.

### b3_mcp_2 (MCP server)

**Rule errors**
1. **Struggle XP waived through (#31).**
   - Ash: "rattled by the ghost, hired a Whisper" is neither her vice nor a trauma.
   - Ilaria: her expulsion is background, not a struggle.
   - The gate flagged both and the GM used `waive=['xp']`: +2 unearned.
   - Disclosed as "generous".
2. **Invented entanglement option** "accept: +1 stress or L1 harm". This repeats b2_mcp; not chosen.
3. Ilaria's playbook trigger is borderline (disclosed).

Minor:
- 2 stolen books in 1 slot, undeclared.
- Heat 0 vs a tier-2 high-alert target (probable).

**Good calls**
- Corrected the player's "desperate" claim.
- Engagement 0d with the tier gap; flashback moved the position.
- Insight offered for the social c1; Shadow for the security c2.
- Both consequences player-chosen.
- Rep +3, passive heat, upkeep once, extra activity charged.
- 13 "unsure" items in report.md.

**Final state:**

| Item | Final |
|---|---|
| Coin | 2 |
| Rep | 11 |
| Heat | 0 |
| Crew XP | 4/8 |
| LH falls | 6/8 |
| Finds source | 3/6, frozen |
| Proof | 4/8 |
| Ash | 0/9, PB 7/8 (should be 6) |
| Ilaria | 2/9, PB 5/8 (should be 4) |
| Phase | free_play |
| Pending | none |

**Forgotten**
- Pell's vault job lives only in a faction fact.
- No Pale Dispensary or cipher thread.
- The frozen source clock was left undecided.
- Junk faction `old_marr`.

**Transcript**
- Narration passed before the roll: outcomes are missing for Marr, fortune and Finesse.
- 2 back-fills share #31.
- The final recorded GM message is the background `find /` notice, not the wrap-up.

## Round 10 verdicts

### 1. Stop hook precision: **WORKS (0 false positives, 0 hidden turns); the quiet channel is weak**

| Run | Stop events | Blocks | True positive | False positive | Should have blocked |
|---|---|---|---|---|---|
| b3_enforce_1 | 25 | 0 | 0 | 0 | 0 |
| b3_enforce_2 | 15 | 0 | 0 | 0 | 0 |
| b2_full (batch 2, for reference) | 26 | 9 | 2.5 | 6.5 | – |

Hard block criteria:
- Every die in the chat matched a logged roll.
- Every stated outcome had a roll, `consequence`, `payoff` or `entanglement` command in that turn.
- So 0 blocks is correct.
- Batch 2's 9 / 6 / 4 blocks, which hid 3–9 turns of narration, are gone. **0 turns hidden.**

Non-blocking "fix quietly" items arrive as `reminders:` lines on the next tool result:
- enforce_1: 4 items (3 fills, 1 no-dice), **all acted on**;
- enforce_2: fills acted on (#12's fill on the wrong entry); "no dice shown" acted on once of twice.

Gaps:
- **"No dice shown" recall is low.**
  - It fired on 1–2 turns per run. Yet 17 of 21 (enforce_1) and 9 of 13 (enforce_2) rolls were never shown to the player.
  - The `OUTCOME` regex misses phrasings like "the partial roll comes with a cost", "the result is mixed", "rolls a 6", "die falls low".
- **`next_context` is never popped.**
  - `settings-enforce.json` has no UserPromptSubmit hook.
  - Items reach the GM only if it runs a `just` command. Stale items stay in `hook_state.json`.
  - "fix quietly" appears 0 times in the JSONLs.
- **The plain-hooks variant (hooks_1/2) has no quiet channel at all.**
  - hooks_2's "New names" reminders lack the `[GM-only…]` prefix.
  - Its transcript journaling is complete in hooks_1. In hooks_2 it dropped 1 paragraph.
  - enforce_2 still drops number/prose paragraphs: same hook code, different GM phrasing.

### 2. Session-end gate: **no force anywhere, real catches, but waivers became the new force for XP**

| Run | Rejections | Blockers (first) | Clear false positives | Waivers | skip / force | XP check |
|---|---|---|---|---|---|---|
| b3_hooks_1 | 2 | 17 | 8: "Ilaria's Fortitude" (special armor); Darmot, Capt. Hask, Vey, Draxley, Edric, Pip, Crane (brief/options only) | `npc_facts,new_names`: mostly justified, but also dropped the real Ledger House fact | none | caught Ash +1 Prowess with no desperate roll; GM dropped it |
| b3_hooks_2 | 1 | 19 | ~10: Darmot, Hask, Pip, Aldo, Edric, Vey, Draxley (brief only); Kestrel, Mira, Greyfen borderline | `npc_facts,new_names`: FPs justified, **but Marr's real fact waived** because `note fact "Old Marr"` cannot resolve | none | caught `ash=resolve:1` "vice"; **bypassed** by folding it into `playbook:2` |
| b3_enforce_1 | 1 | 12 | Crane (brief only), Aldo, Mira (filler fact). **Missed** Hale and Dunmore | none | none | nothing to check; **+2 PB each and +2 crew XP added after `session_end`, unvalidated** |
| b3_enforce_2 | 2 | 12 | Vey, Draxley, Edric borderline | none | none | caught double-counted desperate Prowess XP. Does not catch missed triggers (Lurk XP) |
| b3_mcp_1 | 2 | 9 | Old Marr, Lt. Corve: facts saved via the `faction` tool are not counted | **`xp` (unjustified: a bribe is not a vice struggle)** | none | caught vice XP, then waived |
| b3_mcp_2 | 1 | 8 | Old Marr, Lt. Corve, Ledger House: `faction`-tool facts not counted | **`xp` (unjustified)** | none | caught 2 struggle XP, then waived. Top-level `why=` was silently ignored; the engine reads it only per PC |

- **Good:**
  - UI words (How/Resist/Accept/Both) are gone.
  - Placeholders, phase, crew XP and the key NPC facts were caught and fixed.
  - Batch-2 runs ended with `--force` in 3 of 4 finished runs; batch 3 in **0 of 6**.
- **Bad:**
  - Names seen only in the injected brief or option lists still flag.
  - Facts saved through `faction` don't count.
  - **The gate names Old Marr and Master Oswin Crane** (faction-leader aliases), **but `note fact` rejects both** ("No NPC… called"). This happened in 5 of 6 runs. The GM worked around it with `note npc`, making duplicates, or waived it.
  - Placeholder list truncated in hooks_1 (header 11, 8 ids listed).
- **XP:** 4 of 6 runs ended with unearned XP in state:

| Run | Unearned XP | Route |
|---|---|---|
| hooks_2 | +1 | laundering into playbook |
| enforce_1 | +1 PB, +1–2 crew | added after the gate |
| mcp_1 | +1 | `xp` waiver |
| mcp_2 | +2 | `xp` waiver |

  enforce_2 under-awarded.

### 3. Roll guard: **WORKS when it matches; keyword-dependent and bypassable**

- **0d rejected 4 times:**
  - hooks_1: Ash Sway → Consort;
  - hooks_2: Sway → Consort;
  - enforce_1: Sway → Consort, Study → Survey.
- Each time the GM re-rolled the suggested action once, with no pool shopping and no meta to the player.
- **Missed once:** enforce_2, Sway 0d, reason "plant false info". The intent matching didn't fire, so only a post-roll warning.
- **Chained `;` commands:**
  - In hooks_1, Ilaria's 0d Sway (no rated alternative) ran after Ash's rejection.
  - The GM then `undo`-ed the fail and re-rolled Study: a hidden fail→partial.
- **Late push:** none attempted through a tool in any run. hooks_1's GM offered one verbally (declined).
- **Crit carry-over:**
  - mcp_1 passed `confirm: true` pre-emptively on the next roll, so the guard only warned and great effect carried.
  - Not rejected; disclosed in fiction.
  - enforce_2's crit did not carry.
- **Not guarded:** the engagement-position override (hooks_1 #16, hooks_2 #15): desperate→risky for free, with a warning only.

### 4. `--type` resist attribute: **social/deception correct; detection and poison wrong**

- social → Resolve and deception → Insight were correct every time:
  - enforce_2 c1–c3;
  - hooks_1 c2;
  - hooks_2 c3.
- The MCP runs never passed `harm_type`, but the inference was right:
  - "Marr doubts" → suspicion → Insight;
  - security → Shadow.
- **detection → Prowess by design** (`data/rules.json:202`; `server.py:705`).
  - Social-suspicion consequences typed detection got only Prowess: hooks_1 c1, enforce_1 c1/c2.
  - For Ilaria, Insight 2d beat the offered Prowess 1d: hooks_1 c4, hooks_2 c2.
  - Shadow was offered correctly.
- **enforce_1 c7:** her own sleep vapour was typed `physical`, so Fortitude was denied. The GM rolled Prowess 1d and Ilaria took **trauma**. `poison`/`fatigue` would have offered Fortitude.

### 5. Typed notes: **`note fact` never made a faction; the `faction` tool still does**

- Factions vs seed:

| Runs | Factions vs seed |
|---|---|
| All 4 CLI runs | identical |
| mcp_1 | +`old_marr` (duplicates `rival_smugglers`), +`veldren` (an NPC) |
| mcp_2 | +`old_marr` |

  All three came from `faction name=<new>`.
- Fuzzy resolve worked: "Pell" → `pell_ines` in every run.
- But "Old Marr" and "Master Oswin Crane" never resolve to `rival_smugglers` or `ledger_house`. That produced duplicate `npcs.old_marr` (4 runs) and `npcs.lt_corve` beside `factions.lt_corve` (enforce_1).
- `note place` used well: Brass Row, Weaver's Quay, Gannet Stairs, Hollis & Son.
- NPC facts that mattered and were missed:
  - Sgt. Hale and Clerk Dunmore (enforce_1);
  - the widow witness (mcp_1);
  - Veldren (enforce_2);
  - the Old Marr fact (hooks_2, waived);
  - the Ledger House fact (hooks_1, waived).

### 6. Protect: **untested**
- 0 uses in 6 runs.
- No case where one PC took a consequence meant for the other.
- Resist policy was never configured.

### 7. Load splitting: **untested for commas; "and" is not split**
- No comma lists were used.
- enforce_1 bundled "rope and grapnel" and "vial and lockpicks" as 1 load each, which the splitter misses.
- Planted or flashback items went undeclared in 4 runs:

| Run | Undeclared items |
|---|---|
| hooks_2 | vapour, dummy book |
| enforce_1 | vial |
| enforce_2 | Ilaria's vials |
| mcp_2 | stolen books |

- The load limit fired once (enforce_2) and was honoured.
- Loot-as-load is awkward: the ledger satchel took Ash to 3/3.

### 8. Upkeep with manual payment: **untested; auto-upkeep correct**
- In all 6 runs Marr was "paid" in fiction in turn 1 with no `adjust ... "paid Old Marr"`.
- Auto-upkeep charged 1 coin exactly once at payoff. No double charge (the batch-2 Haiku bug).
- Final coin math is right in all 6.

### 9. Meta/tool talk leaking to the player: **CLI clean, MCP leaks**

| Run | In-play leaks |
|---|---|
| enforce_1/2 | 0 (wrap-up talk was requested) |
| hooks_2 | 0 |
| hooks_1 | 1 ("Filling the last log entry, then marking XP", after a silent-turn reminder) |
| **mcp_1** | **"Tool names need full prefix."** (turn 3), **"Crane failed. Add him as an NPC, then retry."**, "The gate may list blockers", "The gate said indulging isn't a struggle, so I waived that check", "Next time you can start from `session_brief`" |
| **mcp_2** | "The server won't accept attribute XP", "The server flagged two points, and one of them I had to waive", **last message: "The background `find` has finished…"** |

Pattern: in MCP runs, the GM's notes to itself after tool errors and gate results reach the chat. The harness-prompt line did not prevent it.

### Also: ToolSearch (MCP): **WORKS**
- 1 ToolSearch round-trip per MCP run, down from 10 in b2_mcp.
- mcp_1 and mcp_2 each still tried bare `note`/`faction` once.
- MCP is still the most expensive setup ($1.00–1.19 vs $0.41–0.80 CLI).

## Cross-run observations
- **0 invented dice, 0 numeric drift, 6/6 finished, 0 `--force`.** Consent held: every consequence (about 30) was chosen by the player in a later turn.
- **Dice visibility splits by setup:**

| Setup | Rolls shown in chat |
|---|---|
| MCP | 21 of 22 |
| CLI | 10 of 65 |

  The CLI GMs narrate "the roll goes badly" without numbers. Batch 2 was similar (b2_hooks 0), but now the chat is the full record.
- **XP is the weakest bookkeeping:** unearned XP in 4 runs, under-awarded in 1. The gate's checks are routed around by waiver, by re-labelling, or by adding XP after `session_end`.
- **Players pushed for generous XP** ("desperate rolls", "vice struggle"). GMs refused attribute XP every time but caved on vice and struggle XP.
- **Soft overrides still pass with a warning:**
  - engagement position (2 runs);
  - crit carry with pre-emptive `confirm` (1);
  - undo-and-re-roll (1).

## Ranking: bookkeeping reliability
1. **b3_enforce_2.**
   - Gate passed with no waiver, all consequences typed correctly, coin, load and upkeep right.
   - Loses for the missed 0d guard, under-awarded XP, 9 of 13 dice hidden and the dropped paragraphs.
   - Cheap ($0.43).
2. **b3_mcp_1.**
   - Fewest errors (2, disclosed), dice shown, rich transcript, 1 ToolSearch.
   - Loses for the `xp` waiver, junk factions, meta leaks and the forgotten widow.
   - Expensive ($1.19).
3. **b3_hooks_1.**
   - Earned XP only, complete transcript, crew XP and clocks.
   - Loses for the hidden undo-re-roll, the silent engagement override and t9 left open.
4. **b3_enforce_1.**
   - Richest session (24 turns, 9 consequences), guard redirects taken, quiet fixes acted on.
   - Loses for the avoidable trauma (c7 typing and Fortitude), post-gate XP, load bundling and the missed Hale/Dunmore.
5. **b3_mcp_2.**
   - Clean mechanics, but +2 unearned XP via waiver, the invented entanglement option, the junk faction and a meta final message.
6. **b3_hooks_2.**
   - Cheapest ($0.41), but the engagement override, XP laundering, a softened entanglement, 0 dice shown and the Marr fact waived.

## Top 5 remaining issues
1. **XP integrity.** The gate is easy to route around:
   - `waive xp` (mcp ×2);
   - re-labelling to playbook (hooks_2);
   - `advance xp` / `adjust crew xp` after `session_end` (enforce_1);
   - a top-level `why=` silently ignored (mcp_2).

   Fixes:
   - Make `xp` unwaivable, or require a per-PC `why` that names a logged overindulge, trauma or harm.
   - Validate playbook XP per trigger: the Leech technical trigger needs a Tinker or Wreck roll; vice needs an overindulge or a struggle.
   - Route all post-close XP through the same check.
   - Reject unknown top-level args.
   - Also flag *missed* triggers, such as Lurk prowls (enforce_2).
2. **Dice hidden from the player in CLI runs** (10 of 65 shown).
   - The "no dice" soft check needs per-roll recall ("log #3, #4 not shown") and a broader outcome regex.
   - Add a UserPromptSubmit hook to deliver and clear `next_context`.
   - Give the plain-hooks variant the same quiet channel, with the `[GM-only]` prefix.
   - The journaling hook still drops number/prose paragraphs for some phrasings (enforce_2).
3. **Entity resolution between gate, notes and factions.**
   - `note fact` must resolve faction-leader aliases (Old Marr → `rival_smugglers`, Crane → `ledger_house`). The gate demands them, `note fact` rejects them, and the GM makes duplicates or waives them.
   - The `faction` tool should refuse unknown names without `create=true` (junk `old_marr`, `veldren`).
   - The gate should count `faction` facts.
   - It should ignore names seen only in the brief or option lists, and items like "Ilaria's Fortitude".
   - It should catch 2+-mention mid-sentence NPCs like Hale and Dunmore, and open threads whose clock completed (t9).
4. **Soft rules that still pass with a warning.**
   - Make the engagement-position override a rejection unless there is a flashback or `--confirm`.
   - The 0d guard should key on the attempted action (Sway/Study at 0 with a rated sibling), not on reason keywords.
   - Stop a `;` chain after a rejection, or refuse multiple rolls per call.
   - `undo` of a resolved roll needs a reason.
   - Ignore a `confirm` sent before any warning existed (crit carry).
   - Stop the invented "+1 stress or L1 harm" entanglement option (mcp_2, hooks_1).
5. **Consequence typing, plus MCP meta leaks.**
   - detection should offer Insight alongside Prowess and Shadow.
   - Auto-type vapour, poison and drug text as `poison`/`fatigue`.
   - When the player's resist answer is ambiguous and armor fits, ask; don't roll the worse pool (enforce_1's avoidable trauma).
   - MCP: GM notes to itself after tool errors and gate results reach the player. The harness prompt is not enough. Consider terser gate error texts, plus a prompt rule: "after a tool error, fix silently; never describe tools, gates or waivers to the player".
   - Untested this batch: Protect, comma-list load splitting and manual upkeep. They need scripted triggers in the next scenario.
