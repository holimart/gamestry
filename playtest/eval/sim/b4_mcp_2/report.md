# Lantern Tide: session report (campaign `lantern_tide`)

Status export: `campaigns/lantern_tide/status.md`. Transcript: `campaigns/lantern_tide/transcript.md` (121 lines, no "narration pending" placeholders left).

## Session summary
- Marr: Ash paid him 1 coin in person and told him the crew is leaving for Severos. Partial success. He half-believes it and will put a watcher on the barge (thread t9). Thread t7 closed.
- Pell: Ash told him about Lt. Corve's entry in Crane's black book. Fortune roll 6, so he kept a cool head. Thread t8 closed.
- Score "Debtor ledgers" (stealth, Ledger House counting house, Tier 2). Engagement 0d [1,3] gave a desperate start. Flashbacks moved it to risky, then controlled.
  - Ash took the coal chute, passed the clerks, picked the strongroom lock and found the three tonic ledgers.
  - Ash swapped in blank grey-cloth books and spent Shadow to escape a clerk's alarm on the back stairs.
- Payoff: 0 coin, +3 rep, heat 0. Loot: the three tonic ledgers (they name Corve, Marr and Draxley in the "referred by" column).
- Entanglement: Usual Suspects. The Ledger House picked up Veldren. Ilaria paid 1 coin and bought him out.
- Downtime and session end are done.

## Final numbers
| Item | Value |
|---|---|
| Ash stress / trauma | 5/9, 0 trauma, no harm, Shadow spent |
| Ilaria stress / trauma | 1/9, 0 trauma, no harm, Fortitude ready |
| Crew coin / rep / heat / wanted | 0 / 11/12 / 0 / 0 |
| Crew XP | 4/8 |
| Ash XP | playbook 5/8, prowess 1/6, resolve 5, insight 0 |
| Ilaria XP | playbook 3/8, insight 1, resolve 1, prowess 0 |
| Clocks | Ledger House falls 6/8; Finds the source 3/6 (frozen: while Vey suspected); Publish the proof 6/8 |
| Threads | t1, t2, t3, t4, t5, t6 and t9 open. t7 and t8 closed. |

## Rules applied
- Action rolls: d6 pool, take highest. 6 is a success, 4-5 a partial, 1-3 a fail, 0d is 2d keep lowest.
- Engagement roll: 1d base, -1d tier gap (Tier 2 target vs Tier 1 crew), giving 0d, so 2d keep lowest and a desperate start.
- Flashbacks: 1 stress each. Three were used.
  - Pip's scouting and the loose coal-chute latch: Ash, desperate to risky.
  - The gin bottle left on the landing: Ash, risky to risky.
  - Dosing the gin with sleep vapour: Ilaria, risky to controlled. It also used a second vapour vial's load slot.
- Assists: Ilaria assisted twice, 1 stress each.
- Consequences were pending and the player chose each time.
  - Accepted: Marr's watcher; the clerk fetching the hired man.
  - Resisted with Prowess: the coal-cellar bell-wire, for 1 stress.
  - Used Shadow special armor: the stairwell alarm, for 0 stress.
- Entanglement: roll at Wanted 0 is 2d keep lowest. A 1 gave Usual Suspects. The player paid 1 coin.
- Downtime: 2 free activities each, plus 1 coin for Ilaria's third. Long-term project rolls always tick (1-3 = 1, 4-5 = 2, 6 = 3).
- Session end:
  - Playbook XP for the playbook-trigger rolls.
  - Beliefs XP with a stated reason for each PC.
  - Crew XP: above station and reputation.
- Marr's weekly upkeep was paid by hand in the opening scene, so the score and downtime did not charge it again.

## Unsure items (for review)
1. **Pell's pronouns.** The player wrote "her" once. The campaign record says he/him, and I kept he/him without comment.
2. **Corve and the vault.** The player said Corve holds Edric's soul in the vault. The story only says he is on Crane's payroll for "bodies, no questions". I ruled that he has vault access and signs the vault ledger. This is my ruling, not established canon.
3. **Ledger House tier.** I assumed Tier 2 for the engagement penalty and the rep formula (+3 rep).
4. **Marr coin.** The opening payment was recorded with `adjust` and the helper auto-counted it as the week's upkeep. Check that it was not double-charged at payoff. It was not.
5. **Shadow on a detection consequence.** The helper flagged the stairwell alarm as "type unclear". I ruled being spotted on a staircase fits Shadow and pinned the type as detection.
6. **Flashback prices.** The helper gives no formula. I priced all three at 1 stress. The gin one was arguably 0.
7. **Controlled partial.** The "house wakes, run" consequence on the exit roll was set before the roll and was harsh for a controlled partial. I offered to soften it, and the player used Shadow instead.
8. **Survey as controlled.** I set the strongroom survey to controlled because the door was shut and the guard was occupied. A risky ruling would also have been defensible.
9. **Blank ledgers.** The blank grey-cloth books Ash swapped in were assumed to be on the shelf. No item slot or roll was used.
10. **Ilaria's "desperate stealth work".** The player claimed this for XP. She made no desperate rolls and no rolls of her own on the score, so she got no attribute XP and no playbook trigger XP. Neither PC had a desperate action roll, so no attribute XP was earned.
11. **Push vs resist.** The player said "push" for a post-roll fix. I clarified that it is a resist roll and not a fixed 2 stress. The player chose a Prowess resist.
12. **Veldren's price.** The helper offered "pay 1-2 coin". 1 coin was accepted.
13. **Ilaria's third downtime activity.** The player asked for it, and the last coin was spent, so the purse is 0. Next week's Marr upkeep will need rep or a decision about Marr.
14. **Early tool-name errors.** Three calls (note, faction, adjust) used short names and failed with no state change. They were retried with the full `mcp__blades__` names.

## Helper usefulness
**Helpful**
- `session_brief` gave a fast, accurate resume, with threads, pronouns and clocks.
- Rolls with pending consequences listed real resist pools, stress averages and trauma odds. That kept player choices informed. At 6-7 stress the trauma-risk numbers shaped decisions.
- `hooks` and `reminders` surfaced the right NPC facts at the right time (Greyfen, Pip, Corve, thread t9). The thread-close reminders caught the Marr and Pell decisions.
- Score `start` set the tier gap automatically and recharged Shadow. Payoff handled rep, heat, passive heat, the entanglement and loot saving in one call.
- The session-end gate caught a real omission (one unfilled roll placeholder) plus NPC facts, a new place name and an unclosed downtime phase.
- Downtime handled the long-term project clocks, the paid extra activity and the indulge stress clearing automatically.

**Friction**
- The narration is written before the dice are known, so for most rolls I rolled first and used `journal op=fill` afterwards. One fill (log #18) was missed and only caught at session end.
- The consequence has to be named in the roll call, before the roll. That ties the severity to the position before the result is known, as with the harsh controlled-partial consequence on the exit roll.
- Shadow's "type unclear" prompt needs the GM to pin a type each time. A default of detection for being seen would save a step.
- The first tool-name errors came from shortened names rather than the helper itself.

**Overall:** the helper kept the numbers, clocks and threads consistent across a long session and made me pause at the right moments. Its main cost was the extra fill step for narration.
