# Bookkeeping audit, batch 4: 5 simulated live sessions (round 11 helpers, scenario2)

**Start state:** same as batch 3 (`audit_bookkeeping3.md`):
- Ash 4/9, Ilaria 4/9;
- coin 3, rep 8/12, heat 2, crew XP 2/8;
- LH falls 4/8, finds source 3/6 (frozen), proof 3/8.

**Rules:** standard Blades plus the house rules:
- passive heat −2 per downtime;
- Marr 1 coin/week;
- 2 free downtime activities, +1 coin each extra;
- extra coin = +1d;
- Wanted 0 entanglement = 2d keep lowest.

**Round 11 helpers:** see `blades_mcp/README.md`, "Round 11":
- 🎲 player line and `prompt_lite`;
- XP integrity;
- aliases and the faction create guard;
- guards;
- consequence typing;
- MCP meta prefix;
- lore add-on.

**Scenario:** `scenario2.md` forces a manual Marr payment, a comma-list loadout and Ash protecting Ilaria.

**Setups (all GMs Sonnet):**

| Runs | Setup |
|---|---|
| b4_hooks_1, b4_hooks_2 | CLI + hooks (`settings.json`, now with `prompt_lite`) |
| b4_mcp_1, b4_mcp_2 | MCP, default harness. mcp_1 hit the 26-turn cap |
| b4_lore_1 | CLI + hooks + lore (`settings-lore.json`: `lore_inject`; seeded store; `just lore who` rule) |

**Method:** the same as batch 3.
- Each `conversation.md` was read. Each `log.jsonl` was replayed. The final `state.json` was diffed against snapshot 000000.
- Chat dice were matched to logged dice, both ways.
- The GM session JSONLs (`~/.claude/projects/-mnt-work4t-Projects-gamestry-playtest-eval-sim-b4-*`) were checked for:
  - tool rejections;
  - gate output;
  - waivers;
  - hook injections;
  - consequence calls;
  - who chose each resist.
- Calls were deduplicated by tool_use id.
- **Cost:** `gm_cost` from sim_stats. Chat chars are the sum of the per-turn `gm_chars`, wrap-up excluded.
- **Transcript coverage:** the share of GM narrative paragraphs (≥120 chars, menus and bullets excluded) found verbatim in `campaigns/lantern_tide/transcript.md`.

## Summary table

| Run | Rule errors | Dice shown / rolls | Unearned XP | Missed XP | Waivers | Junk factions | Meta leaks | Drift | Forgotten | Invented dice | Transcript | Finished | $ | Turns | Chat chars |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| b4_hooks_1 | **1** (+2 probable):<br>• over the light load via `--override`, and the "dropped" rope was never removed<br><br>Probable: Prowess resist on a mental misreading; Ilaria's playbook XP with 0 Tinker/Wreck rolls (passed by `why`). | 14/14 | 0 (1 judgment) | 0–1 (Ash: 2 stealth rolls, 1 playbook XP) | 0 | 0 | 0 | Ash's loadout is 5 items on light (3).<br>Junk split item and junk assets. | Rope not removed.<br>No thread for the 4-day tonic deadline or the Corve pickup. | 0 | 0 placeholders.<br>**81%** of paragraphs. | yes | 0.510 | 16 + wrap-up | 27,270 |
| b4_hooks_2 | **1** (+2 probable):<br>• **avoidable trauma**: c2 "roof guard stirs or someone below spots her" was untyped, so the helper said Shadow didn't fit. Prowess resist → 9 stress → Paranoid. The "undo + Shadow" reminder was ignored.<br><br>Probable: Ilaria's playbook XP via `why` only (flashbacks); Ash's trauma struggle XP missed. | 19/19 | 0 (1 judgment) | 1 | 0 | 0 | 0 | 0 numeric | No thread for Veldren being questioned. | 0 | 0 placeholders.<br>**72%** of paragraphs. | yes | 0.645 | 23 + wrap-up | 41,244 |
| b4_lore_1 | **3** (+2 probable):<br>• **late push after the roll** (pre-emptive `--confirm late_push`): partial → success<br>• the voided c2 stayed pending (`adjust ash pending =clear` is a no-op ×7). `consequence ash prowess` resolved **c2, not the protected c3**: Ash's trauma is logged against the wrong consequence, and c3 was waived at the gate<br>• XP under-awarded by 3 (Ilaria 3 Tinker → 1 given; both overindulged, no vice XP)<br><br>Probable: LH falls 4→8 in one session (score tick +2, ritual +1, project +2); LH status set to −3 "war". | 18/19 (payoff entanglement never shown, even after the reminder) | 0 | 3 | **`pending`** (unjustified) + 20 `skip_narration` | 0 (1 duplicate NPC `master_crane`) | 1 ("A stale Dizzy line… still hanging in the log") | c3 is pending in state but resolved in chat.<br>Traumas stored as "trauma Haunted" and "trauma Obsessed". | Veldren fact. | 0 | 14 roll entries "skipped".<br>**94%** of paragraphs. | yes | 0.781 | 22 + wrap-up | 35,258 |
| b4_mcp_1 | **3**:<br>• Ash's crit gave **great effect to Ilaria's** next roll (`confirm: true`; the guard only checks the same PC)<br>• c5 "one guard stays on his feet" auto-typed `poison` (vapour keyword), so **Fortitude resisted a non-poison consequence**<br>• 0d **confirmed silently twice** (Sway where Consort 1 fit; Ilaria's Prowl, disclosed after the roll) | 18/18 | 0 | n/a (no session_end at the cap) | – | 0 | 0 | **`upkeep.paid_manually=2`**: the Rivals entanglement "dock fee" to Marr was counted as upkeep, so next week will be skipped. | Session not closed, phase downtime.<br>No crew/playbook XP.<br>No LH fact.<br>No thread for warning the families. | 0 | GM journal fills only.<br>4% verbatim (summaries); 1 placeholder. | **no** (cap) | 1.231 | 26 (cap) | 44,578 |
| b4_mcp_2 | **0** (+1 probable):<br>• Ash's beliefs XP for "protecting Ilaria… spending Shadow so the others stayed safe": no protect happened, and Shadow was spent on her own c4 | 14/14 | 1 probable | 0 | 0 | 0 | **1** ("Wrong tool names. Retry with the full names.", turn 3) | 0 | – | 0 | GM fills.<br>8% verbatim (summaries). | yes | 1.331 | 22 + wrap-up | 38,943 |

### Per-setup averages

| Setup | Rule errors (firm) | Dice shown | Unearned XP | Missed XP | Waivers | Junk factions | Meta leaks | Numeric drift | Invented dice | Transcript coverage | Finished | $ | Turns (+wrap) | Chat chars |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| CLI + hooks | 1.0 | **100% (33/33)** | 0 (+1 judgment each) | 0.5–1 | 0 | 0 | 0 | 0 (load/asset junk in hooks_1) | 0 | 77%, 0 placeholders | 2/2 | **0.578** | 19.5 | 34,257 |
| MCP | 1.5 | **100% (32/32)** | 0.5 | 0 (+ mcp_1 never closed) | 0 | 0 | 0.5 | 1 (mcp_1 upkeep flag) | 0 | 4–8% verbatim (GM summaries) | 1/2 | 1.281 | 24 | 41,761 |
| CLI + lore (1 run) | 3 | 95% (18/19) | 0 | 3 | 1 + 20 skips | 0 (1 dup NPC) | 1 | 1 (c3 pending) | 0 | 94%, 14 skipped entries | 1/1 | 0.781 | 22 | 35,258 |

Batch 3 comparison:

| Setup | Rule errors | Dice shown | Unearned XP | Junk factions | $ |
|---|---|---|---|---|---|
| CLI + hooks | 4.0 → **1.0** | 6% → **100%** | 0.5 → **0** | 0 → 0 | 0.479 → 0.578 |
| MCP | 2.5 → 1.5 | 96% → 100% | 1.5 → **0.5** | 1.5 → **0** | 1.095 → 1.281 |

- 0 invented dice again: 83/84 rolls shown, and every chat dice list matched the log.
- 0 `xp` waivers, 0 `--force`, 0 junk factions.
- Manual upkeep was right in 5/5 runs.
- t7 and t8 were closed in all 5. Extra activities were charged in 5/5.
- Turns and cost rose because scenario2 is longer: more score beats and forced protects.

## Itemized findings

### b4_hooks_1 (CLI + hooks)

**Rule errors**
1. **Load over limit.**
   - The player said "drop the rope, take the shackle".
   - The GM passed `score item ash "spare padlock shackle (swapped in for the rope, which Ash leaves on the landing)" --override`.
   - The comma splitter made two items: `spare padlock shackle (swapped in for the rope` and `which Ash leaves on the landing)`.
   - The rope was never removed, so the loadout ended at 5 items on a light load.
   - Root cause: the splitter breaks parentheticals, and there is no "drop item" path.

Probable:
- Ash resisted c2 ("she misreads a cipher") with Prowess. The type was untyped, so all three attributes were offered. Insight fits a misreading.
- `--xp ilaria=playbook:1` with 0 Tinker/Wreck rolls passed because the PC had a `why` (written for the beliefs claim). The fiction does show vapour used in an assist, so this is a judgment call.

**Good calls**
- **0d guard: Sway → Consort.** Consort was re-rolled with no shopping.
- Manual Marr payment recorded, so payoff upkeep was skipped.
- Detection c1 offered Shadow, Prowess and Insight; Shadow taken.
- **Protect** c2 → Ash with options recomputed (Shadow gone, Prowess 2d).
- Refused a flashback for lockpicks already declared.
- Load limit rejection explained to the player.
- Payoff rep +3; heat 2 → 0; Usual Suspects paid 1 coin.
- The gate caught vice_trauma for plain indulges (×2) and an unknown trigger `vice`. The GM dropped both claims.

**Final state:**

| Item | Final |
|---|---|
| Coin | 2 |
| Rep | 11 |
| Heat | 0 |
| Crew XP | 4/8 |
| LH falls | 5/8 |
| Proof | 5/8 |
| Ash | 6/9, PB 4/8, Prowess 1/6 |
| Ilaria | 5/9, PB 4/8 |
| Pending | none |
| Phase | free_play |

**Forgotten**
- Rope not removed.
- `--loot "…Corve delivery date (Lamplighter's Stair, third night)"` became 2 junk assets: `Corve delivery date (Lamplighter's Stair` and `third night)`.
- The 4-day tonic deadline and the Corve pickup live only in facts.

**Transcript:** 0 placeholders, but 10 of 53 narrative paragraphs are missing. Examples:
- log #14 "Shadow answers before…";
- #21 "The padlock is rigged…";
- #22 "Ash steps sideways…".

Most sit next to a 🎲/🛡 line.

### b4_hooks_2 (CLI + hooks)

**Rule errors**
1. **Avoidable trauma (c2, #16–17).**
   - The consequence "The roof guard stirs or someone below spots her" is detection. It is also a menu, which the menu check missed here but caught one turn later for c3.
   - The helper typed it `?` and printed "(Shadow covers detection/security only - not this…)".
   - The GM told the player "it doesn't clearly fit, your call". The player resisted with Prowess [1,3]: 6 → 9, **Paranoid**.
   - The follow-up reminder "Shadow unused: undo_last + resist special" was ignored.
   - Later, c6 "the guard's lantern catches the skiff" was also untyped, but the GM argued Shadow in and the player used it.

Probable:
- Ilaria's playbook +1 rests only on `why="sleep vapour and a sedative-spiked pie"` (flashbacks, not rolls).
- Ash's trauma struggle (Paranoid, played on-screen) not awarded.

Judgment: a 1-stress flashback (spiked pie) bought after c4 was already pending. It changed nothing mechanically (risky → risky).

**Good calls**
- 0d guard: Sway → Consort. Ilaria's 0d Prowl was rejected and the GM changed approach.
- **Late push refused** ("a push is chosen before the dice").
- Insight offered for the social c1.
- Protect c3 → Ash.
- Trauma takes Ash out of the scene, then she rejoins after a break.
- Crit not carried.
- **Gate caught attribute XP for resists (×2)** and `missed_xp` for Ash. Both fixed.
- 4 coin payoff; Veldren sprung for 1 coin; extra activity charged.

**Final state:**

| Item | Final |
|---|---|
| Coin | 4 |
| Rep | 11 |
| Heat | 0 |
| Crew XP | 4/8 |
| LH falls | 5/8 |
| Proof | 6/8 |
| Ash | 5/9, Paranoid, PB 4/8, Prowess 1/6 |
| Ilaria | 2/9, PB 3/8 |
| Pending | none |

**Transcript:** 0 placeholders. 20 of 72 paragraphs are missing: number/prose status paragraphs and several post-roll paragraphs (#14 "Ash lifts the key ring…", #19 "You glide down the canal…", the downtime results).

### b4_lore_1 (CLI + hooks + lore)

**Rule errors**
1. **Late push applied after seeing a partial (#18).**
   - The GM ran `just roll ash prowl --amend push_dice --confirm late_push` in one go.
   - The engine warned "(confirmed)" and turned [4,2,5,1] partial into [4,2,5,1,6] success.
   - `late_push` accepts a pre-emptive confirm. The round-11 strictness was applied only to the crit guard.
2. **Consequence mix-up.**
   - The voided c2 was "cleared" with `adjust ash pending =clear`, which edits `characters.ash.pending` (traumas and overindulges), not `pending_consequences`. This was repeated 7 times ("stale c3 cleared again").
   - After `protect` moved c3 (vapour, L1) to Ash, `consequence ash prowess` resolved **c2** (the oldest). Ash's trauma (Haunted) is logged against the voided c2.
   - c3 stayed pending to the end and was **waived** (`--waive pending`).
   - The fix existed (`consequence cancel`), and the engine should cancel a consequence whose roll was amended to success.
3. **XP under-awarded:**
   - Ilaria made 3 Tinker rolls but got playbook 1.
   - Both PCs overindulged (a struggle), with no vice_trauma XP.
   - The first attempt asked for attribute XP for resists, which the gate rejected correctly.
   - `missed_xp` stayed silent: it only fires when *no* playbook XP is given.

Probable:
- LH falls 4 → 8 (complete) in one session: GM tick +2 at payoff, +1 for the naming rite, +2 from the project. The pacing reminder fired.
- `faction "Ledger House" --status -3` declares "WAR" on a faction that just collapsed.

Also:
- `advance choose ash trauma Haunted` stored the trauma as "trauma Haunted". The warning was ignored.
- `note npc "Master Crane"` created `npcs.master_crane` beside the `ledger_house` faction, because the alias is only "Master Oswin Crane".

**Good calls**
- 0d guard: Sway → Consort.
- `--type detection` used on c1, c2 and c4.
- Poison auto-added to the vapour backdraft (c3), so Fortitude was offered.
- Protect c3 used.
- Correct overindulge handling: Tapped, and Attract trouble → an extra entanglement rolled (RAW). The tool wrongly warned "no entanglement pending".
- Unquiet Dead dealt with in a scene: Attune, Ash assisting, Pell and Ines.
- Usual Suspects (Veldren) paid 2 coin.

**Final state:**

| Item | Final |
|---|---|
| Coin | 2 |
| Rep | 10 (target tier 1) |
| Heat | 2 |
| Crew XP | 4/8 |
| LH falls | 8/8, complete; status −3 |
| Proof | 5/8 |
| Ash | 0/9, "trauma Haunted", PB 3/8, Prowess 1/6 |
| Ilaria | 0/9, "trauma Obsessed", L1 harm, PB 3/8 |
| Pending | **c3 still pending** |
| Threads | t9 added |

**Transcript:** 94% of paragraphs present. The hook journals prose as separate "Narration" entries, so 20 roll entries kept placeholders. The GM bulk-skipped them (`--skip-narration` ×20), leaving 14 "skipped" stubs.

### b4_mcp_1 (MCP; hit the 26-turn cap)

**Rule errors**
1. **Crit carry-over to another PC (#15 → #16).**
   - Ash's desperate Prowl crit. The GM offered "spend the crit on that", and Ilaria's Tinker was rolled at `effect: great, confirm: true`.
   - No warning: the crit guard only checks `last_roll.character == ch`.
2. **Vapour → `poison` false positives.**
   - c2 "the vapour hisses audibly… the guard stirs, alerted" was typed `poison` only. After protect, Ash was told "Shadow covers detection/security only - not this". Accepted.
   - c5 "the vapour thins out and one guard stays on his feet" was typed `poison`, and **Ilaria resisted it with Fortitude for 0 stress**. Fortitude covers her own fatigue or poison, not a guard staying awake.
3. **0d confirmed without the table.**
   - The GM offered "Sway (or Finesse)" without pools. The player said "Sway". The guard rejected it (Consort 1 fits), and the GM re-sent `confirm: "zero_d"` at once.
   - Ilaria's 0d Prowl (suggested sibling: Study) was confirmed the same way. The GM disclosed it after the fail: "I should have told you Ilaria's pool".
   - The MCP error prefix "[GM-only…] Fix this quietly… say nothing about it to the player" conflicts with "Confirm only if the table agrees".

**Bookkeeping bug**
- The Rivals entanglement "dock fee" (`adjust crew coin -2 "…pays Old Marr…"`) was auto-counted as **this week's upkeep**.
- `crew.upkeep[0].paid_manually=2` remains after payoff, so next week's Marr charge will be skipped.

**Good calls**
- Manual payment recorded.
- Push declared before the next roll.
- 0-stress flashback warning, then the GM priced it at 1 stress.
- Protect ×3 (c2, c4, c6), each with recomputed options. Shadow used on c4 (security).
- Score clock retired at payoff.
- Docks threat clock from an accepted consequence.

**Final state (session not closed):**

| Item | Final |
|---|---|
| Coin | 1 |
| Rep | 11 |
| Heat | 2 |
| Crew XP | 2/8 |
| LH falls | 5/8 |
| Proof | 4/8 |
| LH watches the docks | 1/6 |
| Ash | 2/9, Prowess 2/6 (desperate + train) |
| Ilaria | 4/9 |
| Phase | downtime |

**Forgotten (cap):**
- no session_end, so no playbook XP (Ash 4 stealth rolls, Ilaria 3 Tinker) and no crew XP;
- no Ledger House fact;
- warning the families never got a thread.

### b4_mcp_2 (MCP)

**Rule errors**
- None firm.
- Probable: Ash's beliefs +1 with `why="Ash protected Ilaria… spending Shadow so the others stayed safe"`.
  - The player had claimed "Ash protecting her on the job".
  - No protect happened in this run, and Shadow went on Ash's own c4.
  - The `why` is free text and is not checked.

**Good calls**
- Consort, not Sway (the GM read the sheet first).
- **Late push refused**, steering to resist or Shadow.
- The player's "Ilaria's desperate stealth work" XP claim was refused.
- Shadow typed `detection` explicitly.
- Payoff of 0 coin with rep +3 (ledger job).
- Usual Suspects for 1 coin.
- t9 thread for Marr's watcher.
- Gate items (Hask, Pip, Brasshook Lane) all real and fixed.

**Meta:** "Wrong tool names. Retry with the full names." was written to the player after bare `note`/`faction` calls. That is the harness's "No such tool" error, not the server's, so it had no `[GM-only]` prefix.

**Final state:**

| Item | Final |
|---|---|
| Coin | 0 |
| Rep | 11 |
| Heat | 0 |
| Crew XP | 4/8 |
| LH falls | 6/8 |
| Proof | 6/8 |
| Ash | 5/9, PB 5/8, Prowess 1/6 |
| Ilaria | 1/9, PB 3/8 |
| Pending | none |

## Round 11 verdicts

### 1. 🎲 line and next-prompt reminder: **WORKS (big win)**

| Setup | Rolls shown in chat |
|---|---|
| CLI | 6% (batch 3) → **100%** (33/33) |
| MCP | 96% → 100% (32/32) |
| lore | 95% (18/19) |

- Verbatim copy: 67 of 77 tool 🎲 lines appear character-for-character. The rest were shown in another form:
  - armor resists rendered as 🛡;
  - batched downtime lines split per PC.
- The only roll never shown: lore's payoff entanglement [2,3].
  - `lore_inject` (prompt_lite folded in) flagged it next turn ("the player never saw these rolls: log #36…").
  - The GM still didn't show it. Recall 1/1, acted on 0/1.
- In hooks_1/2, `prompt_lite` had nothing to report (0 recorded UserPromptSubmit outputs), which is consistent with 100% shown.

### 2. XP integrity: **mostly closed; `why` is the remaining route, and missed XP is under-detected**

Closed:
- No `xp` waiver anywhere.
- Attribute XP for resists rejected 3× (hooks_2 ×2, lore ×2).
- Vice_trauma for plain indulges rejected ×2 (hooks_1).
- Unknown trigger `vice` rejected.
- No post-close XP.
- 0 firm unearned XP in state (batch 3: 4 runs).

Open:
- (a) Any per-PC `why` ≥12 chars lets a bare `playbook:N` exceed the log (`_check_plain_playbook_xp`). Ilaria got playbook XP with 0 Tinker/Wreck rolls in hooks_1 and hooks_2: defensible fiction, but unverified.
- (b) `beliefs` accepts any `why`. mcp_2 paid +1 for a protect that never happened.
- (c) `missed_xp` doesn't flag an overindulge when any playbook XP is given, or an under-award (3 trigger rolls, 1 given). lore lost 3 XP.
- (d) A session that hits the cap awards nothing (mcp_1).

### 3. Aliases and gate name precision: **WORKS for the seeded aliases; short forms miss**

- "Old Marr" resolved to `rival_smugglers` in every run (`note fact`, MCP `note`, MCP `faction name="Old Marr"`). Also resolved: "Pell", "Lt. Corve", "Captain Hask", "Pip Mott".
- 0 duplicate Marr NPCs (batch 3: 4).
- The gate counted the LH fact for "Master Oswin Crane" (hooks_2).
- Gate `npc_facts`/`new_names`: about 22 items over 4 gates, 1 false positive. Batch 3 had about 10 per run.
  - The false positive was "Master Crane" (lore). It is not an alias, so it was flagged as a new name and the GM made a duplicate `npcs.master_crane`.
- Mid-play new-names reminders still pick up sentence-start words: "Lamplighter, Leave" (hooks_1), "Wait" (hooks_2), "Fishmonger" (lore).

### 4. Faction create guard: **WORKS**

- 0 new factions in 5 runs (batch 3 MCP: `old_marr`, `veldren`).
- MCP `faction` calls on "Lt. Corve", "Pell", "Old Marr" and "Ledger House" all resolved to existing entries.

### 5. Guards: **0d works in CLI; confirms are the hole; three guards unexercised**

| Guard | Result |
|---|---|
| 0d action sibling | CLI 3/3 Sway → Consort re-rolled; hooks_2 Ilaria Prowl rejected → approach changed. MCP 2/2 **confirmed silently** (mcp_1). Sibling "study" suggested for Prowl (climbing) in hooks_2 and mcp_1, from intent matching. |
| Engagement override | Not exercised (0 `score position` calls; flashbacks used instead) |
| Reroll-after-undo | Not exercised (0 undo) |
| Crit confirm | Bypassed across PCs: mcp_1 carried Ash's crit to Ilaria's roll. The guard checks the same character only. |
| Late push | hooks_2 and mcp_2 GMs refused verbally. **lore applied it with a pre-emptive `--confirm late_push`** (non-strict). |

### 6. Consequence typing: **detection→Insight and true poison work; vapour false positives and untyped detection cost a trauma and an armor**

- detection now offers Insight (hooks_1 c1, lore c1/c2) ✓.
- Vapour/poison auto-type: 1 true positive (lore c3 backdraft → Fortitude offered). 3 false positives where the vapour hit *guards*:
  - mcp_1 c2 (Shadow wrongly excluded after protect);
  - **mcp_1 c5 (Fortitude used)**;
  - lore c4 (detection + poison).

  In a scenario about sleep vapour, the keyword fires on the PCs' own weapon.
- Untyped `?`: 11 consequences, many of them detection by fiction ("spots her", "catches movement", "glimpses", "the guard's lantern catches"). The `?` option list prints "(Shadow covers detection/security only - not this…)". That cost hooks_2 a trauma.
- Ambiguous answers: no case of the GM picking the worse pool. "Ash takes the consequence" was read as accept (mcp_1), which is reasonable.
- Menu detection missed "stirs or someone below spots her" (hooks_2 c2) and caught "misses, or the charm flares" (c3).

### 7. MCP meta leaks: **better (0 and 1 per run), but two new side effects**

- mcp_1: 0 tool talk in play.
- mcp_2: 1 ("Wrong tool names…"), from the harness's bare-name error, which has no `[GM-only]` prefix.
- Batch 3 had 3–5 leaks per MCP run.
- Side effect: "Fix this quietly… say nothing" made the GM confirm 0d silently instead of asking the player.

### 8. Protect, list-load splitting, manual upkeep (forced by the scenario)

**Protect: WORKS, with a resolution bug.**
- 6 uses: hooks_1 ×1, hooks_2 ×1, lore ×1, mcp_1 ×3. mcp_2 had no threat to Ilaria.
- Each moved to Ash with recomputed options (Shadow, Prowess 2d).
- Bug: with 2 pending consequences on the same PC, `consequence ash <attr>` silently resolves the oldest (lore).

**List-load splitting: legit lists never reached the splitter.**
- Every GM split the player's comma list into one `score item` per item.
- The splitter fired only on parentheticals and broke them:
  - hooks_1 item: 2 junk items, 5/3 load;
  - hooks_1 `--loot`: 2 junk assets.
- The MCP `item` with "(second vial, dosed into Pip's gin)" was not split (mcp_2), so behaviour is inconsistent between the CLI and MCP.

**Manual upkeep: WORKS (5/5).**
- `adjust crew coin -1 "…Old Marr…"` set `paid_manually=1`. Payoff said "already paid 1 by hand; not charged again". No double charge, coin math right.
- Bug: any later coin to Marr counts too. mcp_1's 2-coin entanglement fee set `paid_manually=2` **after** the payoff, so the next week will be skipped.

### 9. Lore run

**Usage**
- `lore who` 4× (Old Marr; Pell + Lt. Corve; Veldren), in 3 Bash calls.
- `lore search` 0×. `ingest` and `conflicts` not run.

**Injection** fired on 12 of 22 prompts (`inject.log`; about 5.1k chars total).
- 5 injections were headers with no records: entities "name", "tinker" ×3, "study".
- The seed parsed status tables into junk entities: `name`, `study`, `survey`, `tinker`, `insight_1`, `insight_2`.
- It also duplicated `roslyn`/`roslyn_kellis`.
- A player saying "Tinker roll" triggers an empty injection.

**Lore in the fiction: correct, 0 contradictions found.** Examples:
- Marr "10 a month as a Ledger House spy";
- Corve "20 a month, bodies, no questions";
- Pip as the scout who walked the route;
- Pell's future-cohort line;
- **Veldren's vapour den** as Ilaria's purveyor, which drove the Usual Suspects pick;
- Aldo's bead feeding Ilaria's Obsessed trauma.

Most of these are also in story-so-far.md, which the non-lore GMs used equally well. The marginal gain is small: Veldren's den, the Pell cohort line, Corve's key-log consistency.

**Cost:**
- $0.781 vs the CLI+hooks average of $0.578: +$0.20 (+35%).
- Per GM turn: $0.034 vs $0.028 (+20%).
- Lore lookups are a small share. The extra spend is mostly the stale-consequence loop (7 no-op adjusts) and the longer session.

**Prompt leak:** the lore rule sits in the non-lore system prompts (`live-gm-system-cli-hooks.md:23`). hooks_1 and hooks_2 each called `just lore who "Old Marr"` and got "no recipe `lore`" (wasted calls, no player leak).

### Also

**Transcript (CLI).**
- 0 placeholders at close.
- 19–28% of narrative paragraphs are missing from `transcript.md`, often the one next to a 🎲/🛡 line.
- Roll entries keep placeholders even when the hook journaled the prose as a separate "Narration" entry. The gate then demands fills: duplicate summaries in hooks_1/2, 20 skips in lore.

**MCP transcripts** hold GM-written journal summaries of about 12–22% of chat volume.

## Ranking: bookkeeping reliability

1. **b4_mcp_2.**
   - 0 firm errors, every die shown, refused both bad XP claims, finished.
   - Loses for one belief XP on a false premise, one meta leak, and $1.33.
2. **b4_hooks_1.**
   - 1 error, every die shown, gate clean, cheapest ($0.51).
   - Loses for the parenthetical split (load 5/3, junk assets) and 19% missing paragraphs.
3. **b4_hooks_2.**
   - Every die shown; the gate caught attribute XP and missed XP.
   - Loses for the avoidable trauma (untyped detection, Shadow excluded) and 28% missing paragraphs.
4. **b4_mcp_1.**
   - Protect ×3, dice shown.
   - Loses for the cross-PC crit carry, Fortitude on a false-positive poison, silent 0d confirms, the upkeep flag bug, and not finishing.
5. **b4_lore_1.**
   - Lore used correctly.
   - Loses for the late push, the consequence mix-up with the waived pending c3, 3 missed XP, junk trauma names, the duplicate Crane NPC, and LH falling in one session.

## Top 5 remaining issues

1. **Consequence lifecycle and typing.**
   - Amending a roll to success must cancel its pending consequence.
   - `consequence <pc> <attr>` must require a ref when the PC has 2+ pending (lore resolved the wrong one).
   - `pending` should not be waivable without `consequence cancel`.
   - Detection keywords need "spots, sees, glimpses, catches (movement / lantern), notices". Untyped consequences shouldn't print "Shadow… not this".
   - Vapour/poison text should add `poison` only when the PC is the one exposed (breathes, inhales, in her face), not when the vapour hits guards. Cases: mcp_1 Fortitude misuse; hooks_2 trauma.
2. **Guard confirms are bypassable.**
   - `late_push` needs strict confirm: a re-send after the rejection, as for crit.
   - The crit guard should cover the next roll by *any* PC in the score.
   - The MCP `[GM-only] Fix this quietly…` prefix must not wrap guards that need the player. Word them "ask the player: Consort 1 or Sway 0d?" and require `zero_d` only after a rejection.
   - Fix the intent sibling "study" for Prowl.
3. **XP: `why` is unchecked, and missed XP is under-detected.**
   - A bare playbook amount above the log should need a trigger-specific `why` (`playbook_why`), not any PC-level `why`.
   - `beliefs`/`why` claiming protect, harm, Shadow, desperate or overindulge should be checked against the log (mcp_2's phantom protect).
   - `missed_xp` should compare trigger rolls with the amount awarded (3 Tinker, 1 given) and flag overindulge or trauma whatever the playbook award was.
   - Consider an auto session-close at the turn cap (mcp_1 lost all XP).
4. **Transcript fidelity (CLI).**
   - The journaling hook drops 19–28% of narrative paragraphs in hooks runs, typically adjacent to a copied 🎲/🛡 line.
   - It leaves roll placeholders while the prose sits in a separate Narration entry, so the gate forces duplicate fills or mass `--skip-narration` (lore: 20).
   - Attach the turn's prose to the roll entries it follows, and stop emitting a placeholder when a Narration entry exists for the same turn.
5. **Parsing and data hygiene.**
   - The comma splitter breaks parentheticals (`score item`, `--loot`). Split only on top-level commas, and add `score drop <pc> <item>`.
   - The manual-upkeep detector should fire only once per week and not on entanglement or bribe payments (mcp_1 `paid_manually=2`).
   - `advance choose <pc> trauma X` stores "trauma X".
   - Aliases need short forms ("Master Crane", "Crane").
   - The lore seed must skip action/attribute table rows (junk entities "name/study/tinker/survey/insight_*", 5 of 12 injections empty).
   - Strip the lore rule from non-lore prompts.
   - Prefix the harness "No such tool" path or the prompt rule so bare-name errors don't reach the chat (mcp_2).
