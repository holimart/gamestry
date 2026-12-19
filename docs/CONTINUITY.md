# Continuity: the GM forgets, the player remembers (analysis and proposals)

This document reviews two real play sessions (2026-12-09):
- `c09d38b5…`, a fresh Opus GM in `table/`;
- `524897c3…`, the original session resumed, played with `just`.

The full player prompts are in the Claude Code logs, under `~/.claude/projects/-mnt-work4t-Projects-gamestry{,-table}/`.

## 1. What went wrong, with evidence

| # | Symptom (what you had to correct) | Root cause |
|---|---|---|
| 1 | The fresh GM invented Marr's motive: debt, a promised canal, or a grandson. Canon: *"Marr doesn't do causes, Marr does coin"*, 10 coin a month. | The table was started from a **state seed**: numbers, plus a one-line note per NPC. No verbatim history reached the GM, so it filled the gap with invention. |
| 2 | "Is she still angry?" The GM called Kestrel angry, but she's +2 after Ilaria treated her bouncers. | A status number without the *reason* and history behind it. The GM had the +2 but not the story that produced it. |
| 3 | Mixed-up ownership: the GM gave Pip's tonic tip to Greyfen, and missed that Roslyn is Ash's **sister**. | Relationships were not in a lookup-able form. |
| 4 | "Lady Vanna is not a real vampire, we just masked her." | Lossy summary: "dressed as a vampire" became "vampire". |
| 5 | You had to tell the GM to "read the orig session" for Edric's story. | No search over the full transcript. The GM only searches when told to, and then with grep in `~/.claude`. |
| 6 | "What about Corin and three coin?" A pending offer was dropped from the recap. | There is no ledger of open offers, promises and debts. |
| 7 | "It feels different than the first session." | Tone drift. Session 1 ran in short beats, each ending in a choice. Nothing tells a new GM what the table's style is. |
| 8 | "Narrate scenes, pause for our actions, play as Blades should." | The model resolves scenes off-screen (the bagman: one roll, then "two nights later…"). Opus did the same in sim batch 2. |
| 9 | Heat: "two passives, should go down two, check it." | **Bug:** passive heat is applied only inside the entanglement roll, so a downtime with no score never applies it ([`engine.py:1574`](../blades_mcp/src/blades_mcp/engine.py)). |
| 10 | The table transcript is nearly empty (2.9 kB). It holds *"(narration pending)"* stubs **and** the retracted wrong Marr theories. | The resumed session ran in `/mnt/work4t/Projects/gamestry`, **not `table/`**, so no `CLAUDE.md`, no hooks and no auto-journal. Retracted text is never marked as retracted. |
| 11 | The fix was manual: resume the old 4 MB session and "store verbatim". | Canon lives only inside Claude Code JSONL. It isn't portable or searchable, and it's tied to one tool. |

**Pattern:** state (numbers) is reliable. **Canon** (who said what, why, how they feel, what was promised, what was only a costume) is not stored, not searchable, and not checked.

## 2. Proposals

### A. A canon archive: portable, verbatim, any LLM
- `campaigns/<c>/canon/` holds one markdown file per session. It records verbatim player and GM turns, 🎲 lines and `[turn ids]`. Plain text, so any LLM or a human can read it.
- `just canon import <file>` takes Claude Code JSONL (from a generalised [`playtest/convert.py`](../playtest/convert.py)), a pasted chat export, or `.md`.
- **Backfill now:** the game portion of `dbef12cf`, the `524897c3` continuation and `c09d38b5`.
- **Retcon ledger:** `just retcon "<wrong>" "<right>" [--turn T]`. It marks retracted text such as the Marr theories or the vampire Vanna. Search results show the correction, not the error.

### B. Automatic capture, wherever you play
- Hooks already journal GM prose. Additions:
  - `UserPromptSubmit` stores **your prompt verbatim**;
  - `Stop` stores the full GM reply, not only prose next to dice.
- **Sweeper:** `just capture`, also run at SessionStart, scans recent Claude Code sessions that ran `just` commands for this campaign and appends any missing turns. That covers play outside `table/` (problem 10).
- **Guard:** any `just` command run outside `table/` warns "hooks inactive here, run `claude` in table/".
- **PreCompact hook:** before Claude Code compacts the context, save the verbatim turns. After compaction (`SessionStart` source=compact), re-inject dossiers for the NPCs currently in the scene.

### C. Retrieval: from explicit to automatic
1. **`just recall "<query>"`:** full-text search (BM25/FTS5, already in the lore add-on) over canon, plus lore facts. It returns **verbatim quotes with turn refs**.
2. **NPC dossiers and voice cards**, built after each session by LLM extraction (the biglab winner, S2):
   - their intro line and how they talk;
   - an **attitude timeline** (Kestrel: raided → bouncers healed → +2);
   - what they know, what they want, open debts and offers;
   - "not true" notes (Vanna: costume).
3. **Automatic pre-turn retrieval** (UserPromptSubmit), as an option:
   - pull named entities from your prompt and the current scene;
   - inject the top 3–5 verbatim canon snippets and dossier lines.
   - biglab caution: injection makes the GM lazy. Inject only named entities, keep the "look up before new facts" rule, and cap the snippets.
4. **An "open business" ledger:** offers, promises, debts, unpaid coin and pending choices (Corin's 3 coin). Shown on the dashboard and in every recap.

### D. Two-stage storytelling, as an option (`canon_check`)
Goal: catch contradictions **before** you see them.

| Variant | Flow | Player sees errors? | Cost |
|---|---|---|---|
| D1 **Draft → checker → present** | The GM writes its draft to `just draft`. A checker subagent (Haiku or Sonnet, with `recall`) lists claims that contradict canon, with quotes. The GM revises, then replies. | no | +30–60% per checked turn |
| D2 **Ideator + grounder** | Subagent 1 brainstorms where the scene could go. Subagent 2 pulls canon for every NPC and place in it and strikes the contradictions. The GM narrates the grounded version. | no | highest; best for new scenes |
| D3 **Post-hoc errata** (Stop hook) | After each reply, a Haiku check against canon. On a contradiction, the next turn opens with a short in-fiction "GM correction". | sometimes, then corrected | cheapest |
| D4 **Gated D1** | Run the checker only when the reply names known NPCs or factions, or makes new claims about them. Skip dice and pure-action turns. | no | ~+15% |

In Claude Code, D1/D2 run as a project subagent, `.claude/agents/canon-checker.md`, called via Task, or as `just check-draft`, which spawns `claude -p --model haiku`. Both are tool-agnostic. Another LLM can run the same CLI.

### E. Fact commits and claim extraction
- Every **new** fact the GM introduces, such as "Tomas wrote the ledger entries: departed, by own choice", is extracted after the turn into canon facts with a turn ref.
- Later contradictions are flagged against it. This turns improvisation into canon automatically and protects it.

### F. Table manners in the system prompt (`table/CLAUDE.md`, plus the skill)
Rules to add:
- **Play scenes in beats.** Never resolve a scene, journey or conversation off-screen unless the player says "skip" or "montage".
- **End every reply with a decision point** for the player. Never roll, and never decide what a PC does or says, without asking.
- Free play doesn't tick clocks unless the fiction clearly does.
- **Before introducing any NPC, motive or past event:** run `just recall` or `lore who`. If canon is silent, offer options or ask; don't assert.
- Keep recaps verbatim-grounded, and always list open business.
- **Style anchor from real canon:** 2–3 short verbatim session-1 exchanges, to set the tone (the clipped beats and the choice tables you liked). This differs from the generic style anchor that tested poorly.
- Model note: Opus writes the best prose but skips beats (sim batch 2), so these rules matter most for Opus.

### G. Player-side tools
- **Dashboard:**
  - a **Canon** search box (verbatim hits);
  - an **Open business** panel;
  - a **Corrections** list (retcons);
  - per-NPC dossiers on click.
- **A one-word fix from chat:** "retcon: Vanna was a costume" → `just retcon`. The fix lands in canon, so it never comes back.

### H. Between-session audit (cheap, batch)
- After a session, run an Opus or Sonnet auditor (like our `audit_bookkeeping`). It compares the session against canon and writes `errata.md`.
- The next SessionStart injects the errata.

### I. Fix now (bugs and hygiene)
- Passive heat must be applied at downtime start, or at the first activity when there's no entanglement.
- Clean the table transcript: mark the retracted Marr text, and backfill the missing narration from `524897c3`.
- `just play` is the only documented way in. Add a warning in the root folder.

## 3. How we'd test it (with the existing testbed)
- **A canon quiz from *our real* campaign**, extending the biglab checker. Plant real facts and traps:
  - Marr's motive;
  - Kestrel +2;
  - Vanna's costume;
  - Roslyn is Ash's sister;
  - Corin's 3 coin;
  - Edric's servants.
- **Variants:**
  1. none (current);
  2. recall CLI + rule;
  3. + dossiers;
  4. + auto-inject;
  5. + D3 errata;
  6. + D4 gated checker;
  7. + D1 full checker.
- **Metrics:**
  - contradictions per session;
  - proactive canon use;
  - corrections the player bot must make (the bot is given the canon and complains, like you did);
  - story score from the blind judge;
  - cost per session.
