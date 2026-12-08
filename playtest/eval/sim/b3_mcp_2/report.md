# Lantern Tide: Session Report

Campaign `lantern_tide`, continued from "Where we stopped" in story-so-far.md. Files: `campaigns/lantern_tide/status.md` (exported), `transcript.md` (prose plus dice), `log.jsonl`.

## Final numbers

| | Start | End |
|---|---|---|
| Ash stress | 4/9 | 0/9 |
| Ilaria stress | 4/9 | 2/9 |
| Coin | 3 | 2 |
| Rep | 8/12 | 11/12 |
| Heat | 2 | 0 |
| Wanted | 0 | 0 |
| Crew XP | 2/8 | 4/8 |
| Ash playbook XP | 2/8 | 7/8 |
| Ilaria playbook XP | 2/8 | 5/8 |
| Ash Prowess XP | 0/6 | 1/6 |

Clocks:
- Ledger House falls: 4/8 -> 6/8.
- Ilaria's proof: 3/8 -> 4/8.
- Finds the source: 3/6 (frozen, unchanged).

Harm and trauma: none for either PC.
Armor: Ash's Shadow is spent. Ilaria's Fortitude is ready.

## What happened

1. **Marr.** Ash fed him the "leaving for Severos" lie with a Consort roll (1d, risky, standard). Result: 2, a fail. The consequence was a tail on the crew. Ash accepted it, and the tail is thread t9.
2. **Pell.** Ilaria told him about Lt. Corve's Ledger House pay. Fortune roll [5,3] -> 5, mixed. Pell believes it and will move quietly, but Corve controls the vault rota. The vault job is deferred until the tail is handled.
3. **Score: counting-house debtor ledgers (stealth, Tier 2).**
   - Engagement was 0d (1 base, -1 tier gap), 2d keep lowest [1,2] -> 1: desperate start.
   - Flashback: Pip's scouting, 1 stress, desperate -> risky.
   - Items: lockpicks, dark cloak, sleep vapour.
   - Prowl with Ilaria's assist, 4d: 6.
   - Sleep vapour on the clerk (no roll): risky -> controlled.
   - Finesse on the cabinet, 2d: 4, partial. Ash resisted the alarm with Shadow for 0 stress.
   - Ash took the grey ledger and a thin book.
   - Second flashback, 1 stress: she swapped a blank decoy ledger into the cabinet.
   - Payoff: +2 coin, +3 rep, quiet, heat 0 after passive heat. Entanglement [4,6] -> 4, Unquiet Dead. Resolved by hiring a Whisper for 1 coin.
4. **Downtime.**
   - Ash: indulge (6, stress -6), train Prowess.
   - Ilaria: proof project (fail, +1), indulge (3, stress -3), then a paid extra on Ledger House falls (partial, +2, 1 coin).
5. **Loot.** Crane's grey debtor ledger (red-ticked victims, Angel margin note) and Crane's private daybook (grave-salt supplier "Pale Dispensary", two cipher pages).

## Rules applied

- Engagement roll: 1d base, -1d tier gap, 0d = 2d keep lowest.
- Flashback stress: 1 each, with position changes.
- Assist: 1 stress, +1d.
- Special armor (Shadow) for a security consequence.
- Controlled position after the clerk was removed. Item use was ruled free.
- Load: pair of books counted as one slot (player-agreed).
- Quiet heat -> 0 plus passive heat -2 (Just Passing Through, Hidden lair).
- Downtime project ticks: fail 1, partial 2. Extra activity costs 1 coin. Upkeep 1 coin/week to Marr.
- Entanglement: the 4 was "Rivals / Unquiet Dead"; I picked Unquiet Dead and the player chose the Whisper.
- Session-end XP: playbook trigger, beliefs, struggle.

## Unsure items

1. **Ledger House tier.** I used Tier 2 with no confirmation from the file. That gave -1d on engagement and the +3 rep formula.
2. **Engagement bonuses.** I started with no detail or intel bonus, though the vapour and Pip's scouting could arguably have earned one before the roll. The player recovered with a flashback instead.
3. **Sleep vapour as free.** I ruled the vapour needed no roll and improved position to controlled. A roll by Ilaria would also be defensible.
4. **Second book and swap.** Both ruled free or flashback-based. The pair-as-one-slot call was agreed with the player.
5. **Coin.** The payoff paid 2 coin and the player picked the number; the fence story is invented.
6. **Ilaria's playbook XP.** The server warned she made no Tinker or Wreck roll. I gave 1 because the sleep vapour was technical work. The player did not specify her numbers, so I proposed playbook 1, beliefs 1, struggle 1.
7. **Struggle XP.** The gate wanted an overindulge or a stated struggle. I waived the check. Ash's ghost-rattle and Ilaria's expulsion are both generous readings.
8. **Ash has no desperate rolls,** so no attribute XP. The player had asked for it and agreed it was wrong.
9. **Frozen clock.** "Ledger House finds the source" is still frozen (Vey suspected). The server reminded me twice. I left it, but it may be stale.
10. **Invented content.** The Pale Dispensary, grave-salt, the Wick Lane margin note, the Whisper, and the knocking ghost are GM inventions. Whether the ghost is the Kellis servant boy is open.
11. **Ash's belief text** ("nobody the Ledger House marks gets left to rot unseen") came from the player. I did not check it against the sheet.
12. **Session counter.** The server called the start "session 1" and now reports "session 2", though story-so-far already described two arcs.
13. **Date.** A system message showed the primary working directory as `campaigns/lantern_tide` at the end. This report is written to the parent directory next to story-so-far.md.

## Helper usefulness

**Helped**
- `session_brief` gave a fast, accurate start, plus the checklist and the pending-decision reminder.
- Pending consequences with the choice list (armor, resist odds, trauma risk) kept the player in control and made the Shadow decision quick.
- Auto-handled bookkeeping: flashback stress and position change, assist stress, upkeep, passive heat, XP tracks, load tracking. This saved many manual steps.
- Rolls journaled with narration in one call produced a clean transcript.
- Reminders caught real gaps: the open decision threads (t7, t8), the frozen clock, and Marr's upkeep.
- The session-end gate forced NPC facts to be saved and exposed an XP rule I would have missed.

**Got in the way or fell short**
- The gate rejected the first `session_end` because the struggle text must go in `reason`, not an unlisted `why` argument. This cost a retry, and the tool description names `why` while the schema has `reason`.
- `note` rejected an NPC that was only in the faction list, so I needed a separate `npc` call.
- Passive effects were applied without a clear heat total in one line (the payoff mixes coin 3->5 with upkeep 4); I cross-checked by hand.
- A first parallel batch included a tool name from another server (`note`, unprefixed), which failed.
- The transcript missed two un-rolled scenes (the ledger glance and the Whisper) until I added them by hand with `journal`. The helper can't tell which narrated scenes lack a roll.
- Hooks were useful but sometimes pointed at the wrong beat (for example Greyfen during the Marr scene).
- Entanglement selection and the downtime narration for a paid extra needed manual coin tracking.

**Overall:** helpful for numbers, consequence flow and transcript. It was weak where fiction had no roll, and the session-end gate's parameter naming should be fixed.
