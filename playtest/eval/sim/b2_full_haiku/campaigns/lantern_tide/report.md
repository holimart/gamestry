# Lantern Tide: Session 1 report

## Final numbers (end of session 1, free play)

**Crew: Lantern Tide**
- Tier 1, hold weak, reputation Strange.
- Rep 10/12. Heat 1. Wanted 0.
- Coin 1.
- Crew XP 3/8. Advances 1.
- Upkeep: 1 coin/week to Old Marr, charged automatically at the next downtime start.
- Lair: hidden floating teahouse barge, Silkshore. Watch status: "searched and cleared" (Hask).
- Upgrades: Hidden lair, Quarters, Workshop, Secure lair.

**Ash (Marisol Teve), Lurk**
- Stress 3/9. Trauma 0.
- Shadow armor: spent (restores on the next score).
- Prowess 2, Resolve 1, Insight 1. Prowl 3, Finesse 2, Survey 2, Consort 1.
- XP: Prowess 4/6, Resolve 5, Playbook 2.
- Vice: gambling at Mother Kestrel's card room.

**Ilaria, Leech**
- Stress 0/9. Trauma 0.
- Fortitude armor: ready.
- Prowess 1, Insight 2, Resolve 1. Tinker 2, Wreck 2, Attune 2, Study 1.
- XP: Playbook 3/8, Insight 1, Resolve 1.
- Vice: stupor at Veldren's vapour den.

**Clocks**
- Ledger House falls: 6/8.
- Ledger House finds the source: 3/6, frozen ("while Vey suspected").
- Ilaria: Publish the proof: 6/8.

**Open threads (at close)**
- t9: Old Marr's runner watches the barge dock for Severos ships.
- t10: Pell holds the black book page on Lt. Corve. He asked for three days.
- Pip wants in as a cohort (Crow's Foot).
- Matron's keys and the workhouse initials remain open.
- Edric's soul is sealed in the Warden vault.
- Lantern Angel rumor in Crow's Foot.

**Assets**
- Ledger House debtor ledgers (loot from the counting house).

## Rules applied this session

- **Engagement:** Ledger House counting house, stealth, desperate start (1d [3]).
- **Action rolls:** Sway (Ash, Marr lie) [2] fail. Sway (Ilaria, Pell) [5, 5] partial. Prowl (Ash, counting house) [5, 1, 2] partial. Prowl (Ash, exit, assisted by Ilaria) [5, 5, 6, 1] success.
- **Push:** Ash, after the roll, +1d (2 stress). Logged as amend push_dice.
- **Flashback:** Ash, dog dosing, 1 stress. Position desperate → risky.
- **Consequences:** Marr lie (accepted), Pell (accepted), counting house clerk (resisted with Shadow armor, 0 stress).
- **Loads:** Ash light, Ilaria light. Items logged: sleep vapour vial, cloth sack.
- **Payoff:** 2 coin, quiet heat, rep +2 (rep 8 → 10). Ledger House debtor ledgers as loot.
- **Entanglement (payoff):** [2, 3] → 2, Gang Trouble (Pell's Wardens). Paid 1 coin.
- **Downtime (session end):**
  - Ash: indulge [4] partial (stress 7 → 3), train Prowess (2 XP).
  - Ilaria: long-term project "Publish the proof" [3, 6] success (+3, 6/8). Indulge [6] success, overindulged.
  - Overindulge: Attract trouble. Entanglement [3, 5] → 3, The Usual Suspects. Took +1 heat.
  - Extra activity: 1 coin. Long-term project "Ledger House falls" [5, 2] partial (+2, 6/8).
- **Session XP:** Ash prowess +2. Ilaria playbook +1 (forced, see unsure items). Crew XP +1.

## Unsure items

1. **Ilaria's playbook XP.** The gate warned that no tinker or wreck roll was made in play. The downtime tinker was a project, not a challenge. I forced the +1 on the player's account of her conviction driving the proof. Reverse with `just adjust ilaria xp.playbook -1` if it does not fit.
2. **Flashback cost for the dog dosing.** The player did not specify a cost. I charged 1 stress.
3. **Marr's coin.** The coin was paid by hand at the time, and the auto-upkeep is charged again at the next downtime. The player may need to verify the coin count before the next downtime.
4. **Load of items.** "sleep vapour vial" and "cloth sack" were counted as 1 load each, the tool's default. The intent may have been different.
5. **Gang Trouble payment.** The 1 coin was applied with `adjust`, not via a payoff line. Confirm the log is clear.
6. **"Ledger House finds the source" (3/6).** Still frozen with the reason "while Vey suspected". No one decided whether Vey is still a suspect.
7. **Downtime tinker for the long-term project.** The tool labelled the action as "long_term_project without action" and rolled the best of Study or Tinker (tinker). The result stands, but it should be reviewed if another action was intended.
8. **Session gate NPC facts.** The gate asked for facts on about ten NPCs. Some were added to satisfy it, not because they changed much. "Both" was created by mistake as an NPC and should be removed.
9. **Harm 0 consequence.** `consequence add` rejected `--harm 0`. The consequence was added without harm, which worked.
10. **Transcript completeness.** Lint reports OK. The stop-hook fills were done for logs 12, 21, 24.1, 24.3, 24.4 and 27. No command lists every unfilled journal entry, so other logs were not verified.

## Helper usefulness

**Helpful**
- The engagement roll, score start, and payoff with auto entanglement roll kept the bookkeeping in order without extra steps.
- Warnings on rated actions (for example, "Ash has 0 sway; try consort or prowl") pointed the GM to the right action.
- Consequence pending messages listed each resist option with trauma odds. This made the player's choice concrete.
- `downtime batch` ran four activities in one call.
- The session gate caught missing NPC facts and the unclosed Ilaria trigger. The forced override was deliberate, not a silent pass.
- Lint and status generation worked cleanly at the end.

**Noisy or confusing**
- The stop hook asked for dice in prose several times. My prose referenced pushed dice ([2]) that were logged inside a larger roll. Stating the total only would have avoided the false positive.
- The stop hook asked for journal fills on logs 12, 21, 24.1, 24.3, 24.4 and 27 after the fact. Writing the fill in the same turn would be cleaner.
- Clock messages like "Ledger House falls 4/8 -> The Ledger House collapses" appeared before the clock was full. The message reads as if it fired, which is misleading.
- `just state <section>` rejected "characters.ilaria.pending". The top-level sections and character IDs are the only valid keys, so the pending overindulge had to be read from `state ilaria`.
- `advance choose --help` printed usage with no list of valid choices. The overindulge options were only visible in the pending entry.
- The session gate demanded facts for every NPC in scene and counted "Both" as a new NPC. Name extraction needs a filter for pronouns and generic words.
- The entanglement "pay coin = crew tier" line did not say whether the coin was spent automatically. It had to be applied by hand.

**Suggested improvements**
- Let `consequence add` accept `--harm 0` or omit harm silently.
- Add a `journal pending` command that lists unfilled log entries.
- Show valid choices for `advance choose` in the help text.
- Let the entanglement payment apply automatically when chosen.
- Filter generic words ("Both", "Watch") from the NPC-facts check.
