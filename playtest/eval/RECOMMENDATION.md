# Blades helper: findings and recommended setup (2026-12-07)

> Full experiment history: [docs/EXPERIMENTS.md](../../docs/EXPERIMENTS.md) · Project map: [README.md](../../README.md)

## Evolution (live-play sims, Sonnet GM + Sonnet player bot, blind Opus judge /50)

| Batch | CLI + hooks story | CLI $ | MCP story | MCP $ | Key change |
|---|---|---|---|---|---|
| 1 (round 3–8) | 36 | 0.33 | 39 | 0.94 | first live sims |
| 2 (round 9) | 37 | 0.60 | 36 | 1.22 | consent-gated consequences |
| 3 (round 10) | 28.5 | 0.48 | 37 | 1.10 | precision hooks; the CLI player never saw dice |
| **4 (round 11)** | **37** | **0.58** | 34.5 | 1.28 | 🎲 line copied to chat, XP integrity, aliases |

**Bookkeeping in batch 4:**
- 83 of 84 rolls were visible to the player.
- 0 invented dice, 0 numeric drift, 0 junk factions.
- CLI rule errors: 4.0 → 1.0 per run.

## Recommended setup for real play
- **Interface:** the `blades` CLI through `just` + Claude Code hooks (journal from chat, lint, prompt-lite next-context), with the default `helper_terse` preset.
- **Model:** Sonnet GM. Haiku is too weak at rulings; Opus is better prose but pricier, and resolved beats off-screen.
- **Harness:** the `blades_mcp/play/` table template (`just new-table <dir>`, then run `claude` there): CLAUDE.md + skill + hooks.
- **Keep on:**
  - consent-gated consequences,
  - the session-end gate (with waivers, no force),
  - roll guards,
  - the 🎲 line copy rule,
  - the reminders and hooks dedupe.
- **Keep off:**
  - the enforcing Stop hook (now precise, but adds turns),
  - oracles (never used),
  - the style anchor and "full" stack (meta leakage, slower).
- **Memory for a long campaign** (biglab):
  - LLM-extracted fact store, with `lore ingest --llm` after each session;
  - an explicit `lore who` lookup per scene;
  - injection only for NPCs the player names.
  - In this short session, lore added +35% cost for small gain. It pays off as the campaign grows (biglab: 90% recall vs 71% for raw files).

## Round 12 (open issues)
1. Consequence lifecycle: a push success cancels the pending consequence; a ref is required with 2+ pending; `pending` is not waivable; better detection and vapour typing.
2. Guard confirm bypasses (late push, crit across PCs); MCP guard text says "ask the player".
3. XP `why` validation; under-award detection; XP at the turn cap.
4. The CLI journal drops 19–28% of paragraphs; placeholders are filled although the prose was journaled.
5. Parsing hygiene: commas in parentheses, the upkeep detector, alias short forms, lore seed junk, the lore rule leaking into non-lore prompts.

Evidence lives in `sim/`: judge_story{,2,3,4}.md, audit_bookkeeping{,2,3,4}.md, the blind*/_key files, and biglab/RESULTS.md.
