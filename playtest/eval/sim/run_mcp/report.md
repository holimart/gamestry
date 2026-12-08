# Lantern Tide — Session Report (session 1 of the MCP run)

## Summary
The crew paid Old Marr and fed him a false Severos departure. Ilaria and Ash told Pell about Lt. Corve and got a hard lead. Ash and Ilaria then robbed the Ledger House counting house of its three debt ledgers, laid a debtor ghost to rest with a hired Whisper, and finished the session by bringing Pell to the barge to read the ledgers for the two missing Warden traps.

## Final numbers
- **Crew:** Tier 1, hold weak, coin 3, rep 11/12, heat 2, wanted 0, crew XP 2/8.
- **Ash (Lurk):** stress 4/9, trauma 0, harm L1 (gashed arm), Shadow spent. XP: playbook 5/8, prowess 1/6, insight 0, resolve 5 (carried over from before the session).
- **Ilaria (Leech):** stress 4/9, trauma 0, harm L1 (bruised ribs), Fortitude spent. XP: playbook 5/8, insight 2/6.
- **Clocks:**
  - Ledger House falls 6/8.
  - Ilaria: Publish the proof 6/8.
  - Ledger House finds the source 3/6, frozen while Vey is suspected.
  - Ledger House muscle arrives 2/4, left unfilled (score clock, now stale).
- **Phase:** free play.

## Events
1. Marr decision: keep paying, feed false info. Ash's Consort roll 2d [1, 6], risky, with Ilaria's assist (Ilaria +1 stress), success.
2. Pell and Corve: Ash's Survey 2d [4, 4], controlled, partial. Pell noticed her watching. He then gave the night-book facts: Corve asked twice to "review" Edric's trap.
3. Counting-house score (target tier 2, stealth): engagement 1d [4], risky start.
   - Prowl 4d [2, 3, 1, 1], fail: skylight trap-wire and roof watcher. Shadow resisted the L2 glass harm to L1.
   - Ilaria Tinker 3d [4, 6, 1], desperate, success: vapour on the clerks. Ash assisted.
   - Ash's flashback with Hask's inventory sheet cost 1 stress and made the position controlled.
   - Ash Finesse 2d [5, 2], controlled, partial: the lock opened and the muscle clock ticked to 2/4.
   - Ilaria Tinker 2d [5, 1], risky, partial: the club landed. Fortitude resisted L2 to L1.
   - Ash Prowl 3d [2, 1, 6], risky, success: quiet takedown of the roof watcher, tied with his own rope.
4. Payoff: +4 coin, upkeep -1 (coin 6), rep +3, heat +2 then -2 passive. Entanglement [3, 2] gave Rivals or Unquiet Dead. I chose Unquiet Dead (the ledgers' ghost). The crew paid a 2-coin Whisper, so coin was 4 and then 3 after Ilaria's extra downtime action.
5. Downtime: Ash indulged [2] and trained Prowess. Ilaria's proof project [6] ticked +3 to 6/8. She indulged [2]. Her Ledger House project [5] ticked +2 to 6/8, as a paid extra action. Both of their stresses went 6 to 4.
6. Pell read Corve's slip against the night book, which matched. He then read the ledgers in the barge lab with Ilaria and Greyfen.
7. XP: +2 playbook each at session end, then +1 playbook each for beliefs, awarded via `advance op=xp` after the session had closed.

## Rules applied
- Action rolls: highest die, 6 success, 4–5 partial, 1–3 fail. The tool rolled all dice.
- Assist: +1d and 1 stress for the helper (Ilaria on the Consort and prowl rolls, Ash on the vapour roll).
- Special armor reduced harm by one level and cost 0 stress (Shadow for Ash, Fortitude for Ilaria).
- Flashback: 1 stress to change the score position to controlled.
- Desperate roll marked attribute XP automatically (Ilaria, Insight).
- Score payoff: coin, rep (2 + target tier − crew tier), heat, upkeep, passive heat, entanglement at 0d keep lowest (heat 4–5).
- Downtime: 2 free activities each, plus 1 coin for the extra. Long-term project rolls always tick a clock. Indulge rolls the lowest attribute.
- Session end: playbook XP for hitting the stealth and tinker triggers.

## Unsure items
- **Ash's desperate rolls.** The player claimed Ash had desperate rolls from the stealth run and the watcher takedown. None were. Her rolls were risky or controlled, so she got no attribute XP.
- **Ilaria's desperate rolls.** Her "proof and the ghost" were downtime actions, not desperate rolls. Only the vapour Tinker was desperate.
- **Stress tracking.** I misreported Ash's and Ilaria's stress mid-session. Assist and flashback costs were applied correctly by the tool. I corrected the numbers in chat.
- **Flashback source.** The player's first proposal used Pell, which was implausible in the fiction. We switched to Hask. The 1-stress cost and controlled position were GM calls.
- **Engagement.** I gave +1d for the Marr misdirection and used target tier 2 for the Ledger House. The tool applied −1d for the tier gap. Both were judgment calls.
- **Payoff coin of 4.** This was my choice. A stolen set of ledgers has no obvious cash value.
- **Heat profile "standard".** Arguable. The alarm rang once and an enforcer was drugged, but there were no deaths and no killings.
- **Entanglement.** I picked Unquiet Dead over Rivals. I did not roll the "cost" choice. The player picked a 2-coin Whisper.
- **Whisper payment.** It was applied through `adjust`, not a dedicated tool.
- **Beliefs XP.** It was awarded after `session_end` because the first session_end had already closed. The belief text came from the player, not the campaign file.
- **Controlled partial consequence.** The partial survey roll on Pell cost only the information that Pell noticed Ash watching. No stress or clock was involved.
- **Muscle clock.** I invented it mid-score, and it is stale now. Remove it or leave it as history.
- **Log numbering.** Roll log refs jump (#3 to #8 and so on). This is the helper's numbering, not skipped events.
- **Transcript.** Five placeholder narrations (logs 9, 10, 13, 17, 18) were filled at wrap-up. Some earlier scenes were journaled twice, once with the roll and once with a separate journal entry.

## Helper usefulness
- **Useful:**
  - **Bookkeeping.** It tracked stress, harm, coin, XP, load and clocks without errors. It did assist stress, flashback stress, upkeep, passive heat and heat automatically.
  - **Warnings and reminders.** Reminders about special armor, load and frozen clocks were timely.
  - **Resolution.** `harm` with `resist='special'` resolved resists in one call. `score op=payoff` bundled payoff, heat, upkeep and entanglement.
  - **Hooks.** NPC hooks kept Corve, Pell and the Ledger House threads in play.
- **Friction:**
  - **Narration timing.** Passing `narration=` in the roll call means writing prose before the dice. I had to roll without narration and fill the journal afterward, and the placeholders needed a wrap-up pass.
  - **Entanglement flow.** The tool left the cost choice to the GM, which meant one more round of prompts.
  - **Missing helpers.** There was no tool for belief XP after session end, no way to retire the stale muscle clock, and no direct "hire a Whisper" action.
  - **Log refs.** Some log numbers were reused across rolls and journal entries, which made `fill` targeting fiddly.
- **Verdict:** strongly net positive. Fewer arithmetic errors than doing it by hand, and the reminders caught state I'd have missed. A small tweak to narration ordering would remove most of the friction.
