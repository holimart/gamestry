---
name: blades-gm
description: Blades in the Dark rules and `just` command reference for running the game at this table. Load when you need a rule (position/effect, resist, harm, stress/trauma, score, downtime, XP) or the exact command syntax.
---

# Blades GM quick reference

## Canon (the verbatim narration log; ids like s1.t313)
- `just recall "Marr coin Ledger House"` → verbatim passages + ids, CORRECTIONS first, facts, open business.
  `--context 1` adds the neighbouring turns. Expand a hit: `just narr show s1.t313 --before 2 --after 1`.
- `just dossier "Mother Kestrel"`: attitude (and why), voice, wants/knows, open business, first + latest appearance.
- `just ledger` (open offers/debts/promises) · `just ledger add "<text>" --who Corin --kind offer --ref s3.t4` ·
  `just ledger settle L3 "paid in full" --ref s3.t9`.
- `just retcon "<wrong>" "<right>" [--ref s2.t8]`: the player corrected a fact; the wrong text stays, marked.
- Before a reply that names known NPCs (if the table uses canon checks): `just check-draft "<draft>"` → fix, then send.
- If canon is silent: offer options or ask; don't invent motives, family or debts for known NPCs.

## Rolls
- **Action roll**: dice = action rating (+1 assist, +1 push for 2 stress or special armor, +1 devil's bargain).
  Highest die: 6 success, 4-5 partial (success + consequence), 1-3 fail + consequence; two 6s = crit. 0 dice: 2d keep lowest.
  `just roll ash prowl --pos risky --eff standard --assist ilaria --push dice --narr "..."`
- **Position** (controlled/risky/desperate) sets how bad consequences get; **effect** (limited/standard/great) how much
  progress (clock ticks 1/2/3). Desperate rolls mark attribute XP.
- **Consequence**: `just roll ash finesse --cons "guard's knife" --harm 2` -> PENDING + the player's options (fitting
  armor, resist attribute with real dice and trauma odds, accept). The PLAYER picks: `just consequence ash prowess`
  / `just consequence ash special` / `just consequence ash accept`. Physical -> Prowess, mental/social -> Resolve,
  deception/perception -> Insight. Shadow = detection/security (push: stealth/athletics); Fortitude = fatigue/poison.
- **Resist**: attribute dice, stress = 6 - highest die (crit clears 1); harm drops a level. Special armor (Shadow,
  Fortitude...) resists for 0 stress. `just resist ash prowess` / `just harm ash 2 "cut" --resist special`.
- **Push after the roll**: `just roll ash prowl --amend push_dice [--push-with-special-armor]`.
- **Fortune roll** for NPCs and luck: `just fortune 2 does Corve act tonight`.
- **Group**: `just group ash prowl ilaria`. **Flashback**: `just score flashback ash 1 "bribed the porter"`.

## Stress, trauma, harm
- 9 stress -> trauma (stress clears, out of the scene); 4 trauma -> retire. Choose: `just advance choose ash Reckless`.
- Harm: L1 lesser (2 slots), L2 moderate (-1d), L3 severe (needs help), L4 fatal. `just harm ash 1 "bruised"`.

## Score
- `just score start "Job" --target "Who" --tier 2 --loads ash=light,ilaria=light` (engagement roll + tier gap).
- Items: `just score item ash "Fine lockpicks"`. Position: `just score position desperate`.
- Payoff: `just score payoff 4 --heat quiet` (rep, heat, downtime, upkeep, entanglement, passive heat in one call).

## Downtime (2 free activities per PC)
- `just downtime ash indulge` / `train --track prowess` / `recover` / `long_term_project --clock "..."` / `reduce_heat`.
- Several at once: `just downtime batch '[{"character":"ash","activity":"indulge"}, ...]'`. End: `just downtime end`.
- Entanglement: pick one option, apply one of its listed choices.

## Clocks, NPCs, notes, fixes
- `just clock tick "Ledger House falls" 2`, `just clock create "Watch closes in" 6 --scope long --links t4`
  (scope: scene | score | session | long; links: threads tN and/or other clocks). `just clock archive|restore "<clock>"`,
  `just clock list [--archived]`, `just clock update "<clock>" --scope .. --links ..`. `just scene end "<summary>"`
  archives scene + completed clocks; phase changes do too, payoff takes score clocks, session end session clocks,
  `note thread close tN` its linked clocks. `--on-link-complete archive`: go when a linked clock fills.
- `just faction "Old Marr" --delta -1`, `just note npc "Brannock Hale" "watchman"`, `just note thread "..."`.
- `just adjust crew coin +1 "tip"`, `just adjust ash pending =clear "ruling"`, `just undo`.
- Session end: `just advance session_end --xp ash=playbook:2 --xp ilaria=insight:1 --crew-xp 1`.
- Ideas: `just oracle bargain|complication|npc|district|entanglement`. Handoff: `just handoff`.
- Every command: `just <command> --help`.
- Notes: `just note npc|place|asset "<Name>" "<what>"` first; `just note fact "<existing name>" "..."` (never creates factions).
- Session-end gate: fix what it lists, or `--waive crew_xp,npc_facts` what you leave on purpose; placeholders: fill or `--skip-narration 38.2`.
- Never discuss tools, hooks or checks with the player; "[GM-only ...]" lines are for you alone.

Dice are part of the story: every roll command prints ONE line starting with 🎲 (e.g. `🎲 Ash · Prowl 3d (risky/standard) [4,2,6] → 6 success`). Copy each 🎲 line verbatim into your reply, next to the narration of that roll. Never narrate a roll's outcome without its 🎲 line.

