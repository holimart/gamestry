# Lantern Tide: session report

## Final numbers
- Crew: Tier 1, coin 5, rep 11/12, heat 1, Wanted 0, crew XP 4/8 (no advance yet).
- Ash (Lurk): stress 1/9, trauma 0, playbook XP 4/8, prowess XP 1/6. Shadow armor spent (recharges next score).
- Ilaria (Leech): stress 1/9, trauma 0, playbook XP 4/8. Fortitude ready.
- Clocks:
  - Ledger House falls 7/8
  - Ilaria: Publish the proof 6/8
  - Ledger House expects the bolt 1/4 (new)
  - Ledger House finds the source 3/6 (frozen)
- Threads: t7 closed (keep paying Marr and feed him lies). New t9 to t12: Marr's report, Pell's one-night wait, Ines's consecration at dusk, Veldren's half-name.

## What happened
1. Marr: two failed Sway/Consort-style rolls (assist, then a flashback with staged crates). Result: Marr is half-fooled and expects a bolt.
2. Pell: a failed Consort roll made him take the Corve page. Ilaria talked him down by roleplay (no roll). Pell waits one night.
3. Ines: partial success. She agreed to consecrate Edric's trap, and now knows Corve's name.
4. Counting house score (stealth, Tier 2):
   - Roof entry went clean.
   - The grille lock failed, with a spring-bell consequence.
   - Ash resisted with Shadow armor, then flashed back to the wax.
   - Devil's bargain retry succeeded: the ledger carries a Ledger House mark.
   - Payoff: 4 coin, rep +3, quiet heat.
   - Entanglement: Usual Suspects (Veldren), fortune roll 4, +1 heat.
5. Downtime: Ash indulge 6 and train prowess. Ilaria's proof +3, indulge 4, and a paid extra project on Ledger House falls (+2).

## Rules applied
- Action rolls: highest die; 0d rolls the lowest of 2d.
- Assist: +1d, helper takes 1 stress.
- Flashback: 1 stress each.
- Resist with special armor: 0 stress.
- Devil's bargain: +1d.
- Engagement: 1d, tier gap -1d.
- Payoff: rep 2 + target tier - crew tier = 3.
- Passive heat reduction from Just Passing Through and the hidden lair.
- Entanglement: 0d, 2d keep lowest.
- Downtime: 2 free activities each, an extra costs 1 coin. Long-term project ticks 1 / 2 / 3 / 5 by result.
- Session end: +2 playbook XP each, +2 crew XP.

## Unsure items
- **Engagement bonus.** The `score start` command has no way to enter plan modifiers. I rolled without the Marr-misdirection bonus and got [1,1] at 0d (desperate). I then used `score position` to raise it to risky, a GM ruling not backed by dice. The player agreed to keep risky. I should have asked for the modifier before rolling.
- **Assist dice.** The first assisted Sway showed 1d (apparently the assist die on a 0d action); I did not verify the dice count.
- **XP split.** I awarded all session XP as playbook XP (2 each). The exact triggers (vice, beliefs, stealth) are my reading of the player's request.
- **Entanglement choice.** I chose The Usual Suspects and resolved it with a fortune roll plus 1 heat. The fortune roll's mixed result is mapped to "+1 heat" by my own judgement.
- **Journal backfill.** Log #31 held four entries. The `fill` command replaced them in order, so my texts landed on different entries than I meant (e.g. the text for Ash's indulge may sit on an Ilaria entry). The roll lines are right and the prose summaries are loosely correct; the order is off. "Ash train" has no roll line.
- **Clock use.** I created "Ledger House expects the bolt" (4) on my own to track the Marr complication. Its ticks (the devil's bargain) are my interpretation.
- **Frozen clock.** "Finds the source" is still frozen while Vey is suspected. It's probably time to unfreeze it.

## Helper usefulness
- **Useful:**
  - Automatic upkeep and passive heat.
  - Payoff math (rep 3 and heat).
  - The entanglement option list.
  - Stress and trauma warnings (Ash at 7/9).
  - Overindulge warnings.
  - The lint check for missing narration.
  - Hooks that surfaced NPCs (Greyfen, Mira, Mother Kestrel) at the right moment.
- **Friction:**
  - `score start` has no modifier input.
  - Assist and 0d handling needs an explicit dice readout.
  - `journal fill` on a shared log number replaces entries in order, which is easy to misalign.
  - Hooks sometimes repeated the same ones; the "pending clock" reminder on the frozen clock was helpful.
- **Overall:** the helper handled the bookkeeping well and kept mistakes visible. Its gaps are the points above, where I had to apply a ruling by hand.
