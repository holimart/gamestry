# Report: Lantern Tide session (G2 cli+hooks)

## Final numbers
- Ash: stress 2/9, trauma 0 (a trauma is still shown as PENDING, a helper artifact, see below), harm L1 "cudgel bruise", XP insight 1, prowess 1, resolve 5, playbook 4/8.
- Ilaria: stress 0/9, trauma 0, XP insight 1, prowess 0, resolve 2, playbook 4/8.
- Crew: coin 4, rep 11/12, heat 2, wanted 0, crew XP 3/8, tier 1.
- Clocks: Ledger House falls 7/8; Ledger House finds the source 3/6 (frozen); Ilaria's Publish the proof 6/8.

## Play summary
1. Marr: Ash paid and fed him the Severos lie. Consort failed, resist cost 2 stress. He believes the leaving but tails Ash. Thread t7 closed.
2. Pell: Ilaria's study roll failed (controlled), so friction only. Pell is shaken and secretly watches Corve. t8 closed.
3. Score: the Ledger House counting house, stealth plan, light loads. Items: lockpicks, sleep vapour flask.
   - Engagement 0d (tier gap), result 4, risky.
   - Prowl 4d with Ilaria's assist: success.
   - Flashback (1 stress, wax key): finesse 6, success.
   - Prowl: partial, then pushed. Harm 2 (cudgel), resisted with Shadow down to L1.
   - Ilaria's tinker vapour: 6, success. Falls clock +1.
4. Payoff: +4 coin, +3 rep, heat 0 after passive reduction. Entanglement 2d-keep-lowest gave [3,2]. I picked The Usual Suspects (Veldren arrested) and paid 1 coin bail.
5. Downtime:
   - Ash: indulge (5, stress 7→2), train Prowess.
   - Ilaria: long-term project "Publish the proof" (6, +3 ticks, now 6/8); indulge (6, overindulged, took Brag, +2 heat).
   - Bought extra activity (1 coin): Ilaria worked on "Ledger House falls" (partial, +2 ticks). I ruled it as anonymous delivery of copied ledger pages to Hask and Darmot.
6. XP: both got attribute XP (Ash insight from the resist, Ilaria resolve) and playbook XP +2 each. Crew +1.

## Rules applied
- Action roll, position and effect; assist (+1d, helper takes 1 stress); push (+1d); flashback (1 stress); resist with Shadow special armor (harm reduced, 0 stress); resist rolls.
- Engagement tier gap (-1d); payoff and rep (2 + tier gap); passive heat reduction; the entanglement roll.
- Upkeep to Marr (auto).
- Downtime: 2 free activities, plus 1 coin per extra; downtime tick table; indulge and overindulge; train XP.
- Session-end XP.

## Unsure about
- Script step 3 said "on the first partial: push". My first partial came on the third roll, and I pushed it.
- The push was meant to be free via Shadow. The helper charged 2 stress, putting Ash at 9 and giving a trauma. I undid it and fixed stress by hand. A `pending trauma` entry survived and I could not clear it without adding a trauma. It is a leftover bookkeeping artifact.
- I judged Pell's reaction as friction only (controlled fail). I improvised a 5-year-old-style flashback, a wax key from past antidote delivery.
- Heat: I left the entanglement cost as 1 coin and did not use it for heat.
- Crew XP 3 and playbook XP choices are my reading of the triggers, and I counted attribute XP for the Marr resist as insight.
- I rolled study for Pell although the script only said "let Pell react". It cost nothing but failed.

## Helper usefulness
- **What changed my play:**
  - The "next" lines (special armor ready, harm + resist in one call) pointed me to Shadow.
  - The ⚠ stress warnings at 7/9 made me consider the push risk.
  - Auto upkeep, passive heat reduction, tier-gap engagement and the downtime tick table saved arithmetic.
  - The `harm --resist special` command applied armor cleanly.
- **Noise:**
  - Repeated "rotate: not seen lately" hooks and thread-reminder hooks.
  - Reminders about frozen clocks repeated every call.
- **What I missed:**
  - No way to clear a pending trauma, or to cancel a pending entry after undo.
  - `adjust` cannot edit pending, armor or heat fields directly (only a small allowlist).
  - `--push-with-special-armor` did nothing in `--amend`. A pre-roll push has to be declared, and the amend path charged stress and warned "RAW: declared before rolling" but still applied the push.
  - `advance session_end` rejects `--crew-xp 1` through the just wrapper (arg parsing). A `crew_xp=1` call accidentally closed a second session. Playbook XP needed `adjust` workarounds.
  - `just ref` and `just call` recipes don't exist in this justfile, though the cheat sheet lists them.
  - `downtime batch` needs an explicit `action` for long_term_project. The error was clear.
- **Hooks:**
  - The auto-journal copied prose into the pending roll entries well.
  - Lint noted 9 rolls with "narration pending" and re-exported a stale status.md. Several narration lines remain unfilled in the transcript; some narration was attached to the wrong roll. I did not backfill each with `journal fill`.
  - Undo works but the transcript is not rolled back cleanly: the undone rolls (#15, #17) may still appear. Check the copied transcript.
