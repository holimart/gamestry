# Lantern Tide — Session Report (session 1 of this save)

## Final numbers
- Crew (Smugglers, Tier 1, hold weak): coin 3, rep 11/12, heat 0, wanted 0, crew XP 4/8.
- Ash (Lurk): stress 7/9, trauma 0, no harm, Shadow ready. Playbook XP 4/8, prowess XP 1.
- Ilaria (Leech): stress 5/9, trauma 0, no harm, Fortitude ready. Playbook XP 5/8.
- Clocks: Ledger House falls 7/8; Ledger House finds the source 3/6 (frozen); Ilaria's Publish the Proof 6/8.
- Loot kept: debtor ledgers, tonic ledger, Corve page (body-run dates), Ledger House counting-house keys.
- Open threads: t1-t6 (carried), t9 (Pell's report on the vault, Corve's contacts and body runs). t7 (Marr) and t8 (tell Pell) closed.

## What happened
1. Marr: Ash fed him the Severos lie (Consort 1d + Ilaria assist, [1,4], partial). Accepted the consequence: Marr set a watcher on the quay.
2. Pell: Ilaria met him canal-side with a copy of the payroll page. He will keep quiet, check Edric's soul in the vault and watch Corve. Ash led the watcher to Kestrel's with a loud farewell. No roll.
3. Score, Ledger House counting house (stealth, Tier 2, light loads): engagement 1d [6], controlled. Roof Prowl 4d crit; strongroom Prowl 3d partial, resisted with Prowess (+2 stress); flashback (Ilaria drugged the clerk's tea, 1 stress) + Finesse pushed 3d success for the keys; climb-out Prowl 3d success.
4. Payoff: +4 coin, +3 rep, quiet heat, passive heat -2. Entanglement: The Usual Suspects (Veldren), paid 2 coin; Roslyn and Nyelle warned by runners.
5. Downtime: Ash indulged (fail, -1 stress) and trained prowess; Ilaria worked the proof (+3), indulged (-2 stress), and paid 1 coin for an extra project on Ledger House falls (+1).
6. Session end XP: Ash +2, Ilaria +3, crew +2.

## Rules applied
- Action roll: position, effect, assists (1 stress), push (2 stress for +1d), flashback (1 stress), resist (6 minus highest die), accepted consequence with no resist.
- Engagement roll: 1d base, +1 detail, -1 tier gap (Tier 2 target vs Tier 1 crew).
- Payoff: rep 2 + target tier - crew tier = 3; quiet heat; passive heat from Just Passing Through and the Hidden lair; entanglement 0d (2d keep lowest).
- Entanglement: Usual Suspects resolved by paying coin.
- Downtime: 2 free activities per PC, extra activity 1 coin; project rolls tick 1/2/3/5 by result.
- Session end: playbook, beliefs and vice XP triggers; crew XP for above station and reputation.

## Unsure items
- **Crit effect carried to next roll.** After the roofline crit I told the player the next beat had a "real advantage"; the player read it as great effect on the strongroom roll. RAW the crit's +1 effect belongs to that roll only, so I allowed it with confirm=true and the tool warned. Generous ruling.
- **Corve page on a partial.** The partial on the strongroom roll plus a resisted consequence led me to let Ash also grab the Corve page. A strict read says the partial should have cost it.
- **Ilaria vice XP.** Accepted a bribe to free her vice purveyor as a vice struggle. The cause was the crew's job, not her stupor. The gate flagged it and I waived `xp`. Weak trigger.
- **Ilaria playbook XP.** Trigger text is "technical skill or mayhem" but she rolled no Tinker or Wreck. Counted for the vapour and flashback setup.
- **Payoff coin.** I set 4 coin for a Tier 2 target with no cash in the loot. It is a judgment number, not rules-derived.
- **Ledger House falls ticks.** +2 for the ledger theft and +1 from the downtime project were GM calls with no fixed rule.
- **Ilaria's study roll for the debtors.** She had no Consort or Sway, so I used Study 1d.
- **Flashback cost.** Charged 1 stress to Ilaria for the tea-at-the-gate flashback. Plausible, but 0 or 2 would also be defensible.
- **Crit/partial dice.** The first roll was made with narration deferred and backfilled; prose was written after seeing the dice.
- **Desperate XP.** None earned; I corrected the player's claim that there were desperate rolls.

## Helper usefulness
**Helped**
- The brief and checklist set the opening quickly and listed the pending threads.
- Rolls echoed the real dice pool and flagged mismatches; consequences were recorded as pending, which kept the resist/accept choice with the player.
- The roll guard caught a carried crit effect, and the warning prompted an honest ruling.
- Payoff did coin, rep, passive heat, upkeep and entanglement in one call, with rule explanations.
- Session-end gating caught pending placeholders, unsaved NPC facts, the phase and a weak vice XP claim.
- Hooks and reminders surfaced relevant NPC facts (Pell, Corve, Aldo) at the right moments.

**Got in the way**
- Passing narration= to a roll happens before the dice, so it can't describe the result. I deferred and filled with journal op=fill, which cost an extra call per roll.
- The `why` parameter mentioned in a gate message does not exist in the advance tool schema; the real workaround was `waive=['xp']`. The gate message and schema disagree.
- `note kind=fact` rejects an NPC that exists only in the thread text (Crane); I had to create it as an NPC first.
- Faction/NPC naming is split: "Old Marr" lives inside "Rival smugglers" and also as a new faction `old_marr`, so facts landed on two entries.
- Several tool names failed on first use without the full mcp__blades__ prefix.
- The score payoff's coin and loot formulas are not documented, so I had to guess the coin value.

**Net:** the bookkeeping made the numbers trustworthy and kept the transcript complete. The main friction was the narration-before-dice ordering and a few schema/gate mismatches.
