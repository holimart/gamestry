# Live-play simulation, batch 1 (5 variants, Sonnet GM + Sonnet player bot)

| Variant | Story (judge, /50) | Bookkeeping rank | Real $ | GM turns | Finished |
|---|---|---|---|---|---|
| **cli_hooks** | 36 (#2) | **#1** | **0.33** | 13 | yes |
| cli | 34 (#4) | #2 | 0.46 | 15 | yes |
| **mcp** (default harness) | **39 (#1)** | #3 | 0.94 | 17 | yes |
| mcp_lean | 27 (#5) | #4 | 0.68 | 17 | yes |
| manual | 36 (#3, best prose, worst pacing) | #5 | 1.37 | 24 | **no** |

Judge note: the judge called "push with Shadow armor" invented. It is valid: the Lurk's Shadow covers stealth pushes.

## Conclusions
- **Best value: cli_hooks.** Second-best story at about 1/3 of mcp's cost, the most reliable books, and the hooks journaled the full prose.
- **The arithmetic is solved.** No invented dice in any run, and zero final numeric drift in any helper run.
- **The remaining failures are rulings and things never written back:**
  - resists rolled without the player's consent (the combined roll + consequence flag let the GM pre-choose a resist; one unconsented trauma);
  - armor scope, wrong resist pools, load limits, crit effect carried over;
  - threads, NPC facts and assets never saved; the t7/t8 decision threads left open; crew XP missed.
- **Story craft to copy from mcp (the judge's #1):** new clues tie existing threads together; implausible flashbacks are vetoed with priced alternatives; dice and position are shown on every roll; armor and resist choices are left to the player.
- From manual: pre-roll trauma-odds warnings. Not its length.

## Next (batch 2)
- **Round 9 helper fixes:**
  - consent-gated consequences,
  - pool and scope checks,
  - payoff sanity and loot,
  - a session-end gate,
  - journal ids per batch item.
- **Then test:** cli_hooks + enforce Stop hook + oracles + style anchor, the same with Haiku and with Opus as GM, and one long session vs. a fresh session per scene (handoff).
