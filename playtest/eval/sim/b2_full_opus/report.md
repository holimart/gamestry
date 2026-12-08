# Lantern Tide: Session 1 report (2026-12-07)

Campaign `lantern_tide`. The session continued from story-so-far.md "Where we stopped".
State file: `campaigns/lantern_tide/state.json`. Status: `campaigns/lantern_tide/status.md` (re-exported, lint OK).
Transcript: `campaigns/lantern_tide/transcript.md` (every roll has a prose paragraph; Ash's train beat was added as a journal entry).

## Final numbers

| | Start | End |
|---|---|---|
| Ash stress | 4/9 | **3/9** (trauma 0) |
| Ilaria stress | 4/9 | **2/9** (trauma 0) |
| Ash XP | playbook 2, prowess 0 | **playbook 4/8, prowess 1/6** |
| Ilaria XP | playbook 2 | **playbook 4/8** |
| Crew coin | 3 | **2** |
| Crew rep | 8/12 | **11/12** |
| Crew heat / wanted | 2 / 0 | **1 / 0** |
| Crew XP | 2/8 | **4/8** |
| Ash Shadow | spent | spent (recharged for the score, then used) |
| Ilaria Fortitude | ready | ready |

Clocks:
- Ledger House falls: 4/8 → **7/8** (+1 from the score, +2 from Ilaria's long-term project)
- Pell's case against Corve: new → **3/6**
- Ilaria: Publish the proof: 3/8 → **4/8**
- Ledger House finds the source: 3/6, still frozen
- Smoke clears, clerk returns: score clock, 1/4, removed at payoff

Coin flow: 3, +1 payoff, −1 Marr upkeep (auto at payoff), −1 for the extra downtime activity = **2**.
Heat flow: 2, +0 (quiet), −2 (Just Passing Through / hidden lair), +1 (entanglement) = **1**.

Assets gained: Crow's Foot debt ledger, black red-cross ledger.
Threads closed: t7 (Marr: keep paying and feed lies), t8 (tell Pell about Corve). New: t9 (Edric's soul in the deep vault under Corve).

## What happened (short)
1. Ash fed Old Marr the "leaving for Severos" lie. Sway 0d failed. She resisted with Prowess (+1 stress), so Marr suspects but won't report. He knows the name "Teve".
2. Ilaria told Pell about Corve. A fortune roll said Pell didn't know. Corve had signed the transfer of Edric's ghost-trap to the deep vault.
3. Score, Counting house ledgers: Tier 2 target, stealth, roof and skylight entry. Desperate engagement. A flashback (clogged flue) bought Risky. Prowl success, Survey partial (Shadow absorbed the consequence), pushed Prowl to escape. Loot: two ledgers.
4. Entanglement, The Usual Suspects: Veldren was picked up and talked (+1 heat).
5. Downtime: Ash indulged and trained Prowess. Ilaria worked the proof (fail, +1), indulged, and paid 1 coin for an extra project on Ledger House falls (+2). The red-cross ledger revealed tonic victims' bodies paid into the Wardens' deep vault, initialled "C."
6. Pell got the "C." entries (+2 on his clock). Vault job is set for next session.
7. Session end XP: Ash +2 playbook, Ilaria +2 playbook, crew +2.

## Rules applied
- Action rolls: highest die; 0d = 2d keep lowest (Ash's Sway).
- Consequences became PENDING, and the player chose resist (Prowess) or special armor (Shadow). Resist cost = 6 − highest die.
- Assist: +1d, and the helper took 1 stress. Push: +1d for 2 stress.
- Engagement: base 1d, −1d for tier gap (T2 vs T1), +0 intel, stealth plan with a point-of-entry detail.
- Flashback, 1 stress: used to improve position from Desperate to Risky before any action roll.
- Load: light (3). Items were declared as they came up (vapour flask, two rag masks).
- Special armor recharges at score start.
- Payoff: rep = 2 + target tier − crew tier = 3. Quiet heat. Lair and crew ability −2 heat. Upkeep charged at downtime start.
- Entanglement at heat 0–3 with Wanted 0: 2d keep lowest. GM picked one result and one listed choice (fortune resist at crew tier, 1d).
- Downtime: 2 free activities each, extra activity for 1 coin. Indulge rolls the lowest attribute. Long-term project ticks 1/2/3 by result.
- Session end XP by triggers. Crew XP: above-station target plus rep gained.

## Unsure items / GM calls to review
1. **Ash Sway at 0d.** I rolled before checking her rating. Consort 1d fit better and I didn't offer it. GM error; the dice stood.
2. **Black book continuity.** I narrated the book as still on the barge, but state says Hask holds it. The player chose fix A: Ilaria copied the Corve page before handing the book over.
3. **Desperate → Risky by flashback.** The tool warned that this overrides the engagement result. I accepted it because the flashback cost stress and changed the fiction.
4. **Payoff 1 coin.** The score was for evidence, not money, so I set coin low on judgment.
5. **Entanglement choice.** I picked The Usual Suspects over Gang Trouble, and fortune-resist out of the listed options. The resist failed, so +1 heat.
6. **Long-term project on "Ledger House falls".** This is a faction-collapse clock, not a PC project. I allowed it with Study, because the evidence work fits the clock's "evidence" ticks. It moved +3 this session and is now 7/8, which may be fast.
7. **Pell's clock pacing.** It went 0 → 3/6 in one session, and the tool flagged it. I had to remove and recreate the clock once to fix an invalid owner id ("Pell" → `pell_ines`).
8. **Ilaria +2 playbook XP.** I based it on the fiction (flue flashback = technical skill, ledger analysis = academic background), not on a Tinker or Wreck roll. The tool flagged this. Could reasonably be +1.
9. **Stray faction entry.** `note fact "black red-cross ledger"` created a faction-like entry for an item. It's harmless but untidy.
10. **"Teve" leak.** I invented that Marr knows Ash's real name (fail narration). It's now a hook with no source yet.
11. **Engagement roll pre-check.** Pip's intel was set to +0 at the player's request. It was fine but made the desperate start likely (0d).

## Helper usefulness

What worked well:
- **The pending-consequence flow** (PENDING with stress averages and trauma odds) made player choices clear and fast. The trauma-risk percentage was especially useful at 5/9 and 7/9.
- **The 0d warning** came after the Sway roll, with rated alternatives listed. It was correct, but too late to change the roll. A pre-roll check (`--expect`) or a blocking prompt for 0d would have prevented the error.
- **Score automation** was excellent: tier-gap math, armor recharge, rep formula, passive heat, upkeep, loot as assets, and the entanglement table with per-option mechanics. It saved many manual steps.
- **Downtime batch** ran five activities in one call, including the extra-activity coin cost and tick rules.
- **Stop-hook bookkeeping** (unfilled journal entries, lint owner error) caught real gaps. The transcript is complete because of it.
- **The session_end gate** forced fact capture for every NPC in scenes. That was tedious, but it gave a good save state for next session.
- **Thread and NPC hooks** surfaced linked facts (Corve, Hask holding the book) at the right moments. They were how I caught the continuity error.

Friction:
- `adjust` can't edit a clock owner; I had to remove and recreate the clock.
- The session gate flagged place names ("Towers", "Iruvian", "Dunslough", "Brightstone Canal") as new NPCs.
- `note fact` on an unknown subject silently creates a faction.
- Batch downtime logs train without a journal slot (32.2), so its prose needed a separate `journal` call.
- The XP gate warns on fiction-based triggers. That's fair, but it's noise when the call is deliberate.

Overall: high value. The helper handled almost all of the arithmetic and bookkeeping. The GM errors that remained (0d roll, continuity) were caught by its warnings and hooks, though in the 0d case only after the roll.
