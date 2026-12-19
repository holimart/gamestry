# blades_mcp — Blades in the Dark bookkeeping helper (MCP server)

> Project overview and experiment history: [../README.md](../README.md), [../docs/EXPERIMENTS.md](../docs/EXPERIMENTS.md). Recommended live setup: CLI + just + hooks (`hooks/settings.json`), preset `helper_terse`, Sonnet GM.

The LLM GM does the fiction. This server keeps the numbers: campaign state in JSON, dice, stress, trauma,
harm, clocks, XP, coin, heat, downtime. It is a **helper, not a gatekeeper**:

- **Never blocks the fiction.** A rules-as-written deviation (push after the roll, flashback in free play,
  overloaded, frozen clock ticked...) is applied and reported in `warnings`. Only nonsense input
  (unknown character, bad enum, non-numeric stress, missing argument) is a hard error.
  Config `strict: true` turns RAW violations back into errors; any rule-checked call accepts
  `override: true` (+ `reason`), which is logged.
- **Auto + announce.** Everything the rules apply automatically is listed in `auto_applied` with a one-liner
  (desperate XP, passive heat, upkeep, entanglement, healing ticks, engagement tier gap, special-armor
  recharge, auto-paid extra downtime, trauma, wanted...). Narrate it or `undo_last`.
- **Reminders.** Every response carries ≤6 ranked `reminders`: pending choices, stress ≥7, unused special
  armor, load used/available, clocks one tick from full, upkeep owed/due, likely XP triggers this session,
  heat/wanted thresholds, frozen clocks whose freeze condition is mentioned.
- **Hooks.** 1–4 `hooks`: NPC facts, open threads, clocks, assets whose names/tags overlap the call
  (characters, factions, score target, your narration), so connecting threads is cheap.
- **Journal.** `journal` appends prose to `campaigns/<name>/transcript.md` tagged with the log id.
  Roll tools take `narration=`: one call does the mechanics and writes dice line + prose to the transcript.
- **No repeats.** Reminders are deduped by a stable key (type + subject, e.g. `upkeep:<to>`, `armor_ready:<score>`,
  `stress:<pc>:<value>`): once shown, the same key stays quiet for 6 responses (12 for low priority) even if
  counts in its text change; a value that matters (stress 7 -> 8, owed amount) makes a new key. Hooks shown in
  the last 3 responses are skipped unless their text changed; entries with no text (e.g. an NPC with no notes or
  status) are never hooks. One hook slot rotates in a neglected NPC/thread (`[rotate: not seen lately] ...`)
  only in free play and downtime; mid-score only if it has some relevance to the call. Memory lives in
  `campaigns/<name>/recent.json` (not game state). NPC `pronouns` are stored and shown in hooks.
- **The player chooses the resist (round 9).** `action_roll(..., consequence=, harm=)` on a partial/fail records a
  PENDING consequence and lists the player's options: fitting special armor first, the resist attribute for the
  consequence type with the real pool and exact stress/trauma odds, then accept. The player picks ->
  `consequence(op='resist'|'accept')` (CLI `consequence ash prowess|special|accept`). Only when the player already
  chose: `player_chose_resist=true` with `resist=` (the old one-call roll + resist + harm). Flag `consequence_consent`
  off = old behaviour. Harm taken right after a bad roll without a resist gets a "resist first" note.
- **Terse by default (token cost).** Responses are compact one-line JSON: `result` (dice line + state delta in one
  line), `auto`, `warnings`, only new `reminders` (≤3) and `hooks` (≤2), and `next` only when the phase changed
  (plus ⚠ pre-action lines and the resist-first hint after a bad roll). No `changed` dict (it stays in log.jsonl).
  `verbosity='full'` per call, env `BLADES_VERBOSITY=full` or rules.json `verbosity` restore the full shape.
  `session_brief` is ~1.1k chars; `detail=true` for the long version. Mini session (tests/minisession.py, 14 calls):
  average response 1895 chars full -> 616 terse.
- **Every roll in the transcript.** A roll without `narration=` is still journaled: dice line plus a placeholder
  `_(narration pending ...)_` to fill in later with `journal`. List diffs show only the changed element
  (`threads[t8].status`), not the whole list.
- **Heads-up before acting.** `next_options` starts with ⚠ lines: indulging at 0 (or low) stress overindulges,
  push/resist/flashback at 7+ stress may trauma (and names ready special armor), no coin/rep for extra activities.
  Reminders add clock pacing (a long clock moved ≥ half its size this session) and cohort candidates at crew advance.
- **Fewer calls.** `session_brief` to start/resume; `score op=payoff` does payoff + heat + downtime start +
  upkeep + entanglement + passive heat; `downtime op=activities` takes a list.
- **Mechanical entanglements.** Each entanglement option carries concrete choices and who it most likely involves
  (e.g. Cooperation (Darmot / City Watch): do the favor, a PC loses a downtime action | refuse: status -1).
- **One dedupe memory.** session_brief, journal, get_state, get_options and undo_last share the reminder/hook
  memory with the roll tools, so "Upkeep ..." or "Special armor ready" is said once, not on every call.

Built on the official Python MCP SDK (`mcp` 2.x, where `FastMCP` is now `MCPServer`), stdio transport.

## Features (every helper behaviour is a switch)

Each flag is independent. Resolution, later wins: `data/rules.json` `features` < campaign
`state.config.features` (set with the `configure` tool) < env `BLADES_FEATURES` < per-call `verbosity`.
A layer may name a `preset` (resets to it, then its own flags apply) and/or `verbosity` (`terse`/`full` mini-preset).
Explicit flags always win over the preset in the same layer. `BLADES_FEATURES` is a preset name or JSON, e.g.
`BLADES_FEATURES='{"preset":"helper_full","hooks":false}'` for one eval run. Legacy `BLADES_VERBOSITY` still works.

```
mcp__blades__configure(campaign='lantern_tide')                                  # list flags, values, presets
mcp__blades__configure(campaign='lantern_tide', op='set', preset='silent_bookkeeper', flags={'reminders': True})
mcp__blades__configure(campaign='lantern_tide', op='reset')
```

| Preset | Reproduces | Main settings |
|---|---|---|
| `helper_terse` (default) | round 4 | everything on; one-line results, ≤3 new reminders, ≤2 hooks, `next` on phase change |
| `helper_full` | round 3 | `verbosity=full` (result objects, `changed`, all next_options, ≤6 reminders, ≤4 hooks, long brief); rolls journaled only with narration |
| `strict_clerk` | round 1 | `soft_rules=false`; no reminders/hooks/pre-action warnings; no upkeep, passive heat, tier gap, auto entanglement or auto downtime; no combined roll/batch; full results |
| `silent_bookkeeper` | automation only | all auto rules on, but no reminders, hooks, announcements, next options or auto-journal |

| Flag | Default | What it does |
|---|---|---|
| `soft_rules` | `true` | RAW deviations are applied with a warning (off = strict: they are rejected) |
| `warnings` | `true` | show `warnings` in responses (always logged) |
| `reminders` | `true` | ranked reminders in responses |
| `reminders_max` | `3` | max reminders per response |
| `reminder_dedupe` | `true` | a reminder key shown recently stays quiet |
| `reminder_dedupe_window` | `6` | responses a reminder key stays quiet (x2 for low priority) |
| `hooks` | `true` | related NPC facts / threads / clocks in responses |
| `hooks_max` | `2` | max hooks per response |
| `hook_rotation` | `true` | one hook slot rotates in a neglected NPC/thread |
| `rotation_phases` | `["downtime"]` | phases where a neglected NPC/thread may rotate in |
| `rotation_every` | `5` | at most one rotation per N responses |
| `auto_apply` | `true` | master switch for the auto_* rules below |
| `auto_passive_heat` | `true` | passive heat reduction (lair features), once per downtime: at the entanglement roll, or at downtime start / the first activity when no entanglement is pending (round 14 fix) |
| `auto_upkeep` | `true` | charge upkeep at downtime start |
| `auto_desperate_xp` | `true` | desperate roll marks attribute XP |
| `auto_engagement_tier_gap` | `true` | engagement dice adjusted by crew tier vs target tier |
| `auto_entanglement` | `true` | payoff rolls the entanglement |
| `auto_downtime_start` | `true` | payoff opens downtime (else back to free play) |
| `auto_trauma` | `true` | stress at max -> trauma + stress cleared (else stress caps and the GM is told) |
| `auto_announce` | `true` | list automatic effects (`auto`/`auto_applied`); off = silent (still logged) |
| `pre_action_warnings` | `true` | warning lines before risky calls (overindulge, trauma risk, no coin) |
| `next_options` | `"phase_change"` | off / phase_change (+ warnings and resist hint) / always (short list) / full |
| `changed_diff` | `false` | include the `changed` diff dict (always in log.jsonl) |
| `result_detail` | `"line"` | line = one-line result / full = the whole result object |
| `journal_auto_dice` | `true` | journal every roll even without narration= |
| `journal_placeholder` | `true` | auto-journaled rolls get a 'narration pending' placeholder |
| `combined_roll_consequence` | `true` | action_roll accepts consequence/resist/harm in one call |
| `consequence_consent` | `true` | a consequence on a partial/fail becomes PENDING with the player's options; resist in the same call only with `player_chose_resist=true` |
| `auto_harm_penalties` | `true` | action_roll applies harm penalties (L1 less effect, L2 −1d, L3 needs help); `harm_applies=false` skips |
| `enforce_load` | `true` | an item over the declared load is rejected unless `override=true` |
| `session_end_gate` | `true` | session_end lists keyed blockers; applies when fixed or waived (`waive=[...]`; placeholders: fill or `skip_narration`) |
| `roll_guard` | `true` | reject unless `confirm=true`: 0d when a rated action fits, late push/bargain, a crit's effect carried over, menu-style consequence text |
| `oracle_nudges` | `false` | score start / downtime start responses carry one `idea: oracle (optional): ...` |
| `fill_quality` | `true` | journal fill rejects filler ("see summary", < 40 chars) unless `override=true` |
| `batch_downtime` | `true` | downtime op=activities accepts a list |
| `clock_pacing_hint` | `true` | reminder when a long clock moved half or more this session |
| `cohort_hint` | `true` | reminder listing cohort candidates at crew advance |
| `session_brief_detail` | `false` | session_brief long form by default |
| `response_format` | `"json"` | json = compact one-line JSON / text = plain lines |
| `verbosity` | `"terse"` | convenience preset: terse / full (sets maxes, next_options, diff, detail) |
| `narration_capture` | `true` | hooks append player prompts and full GM replies to the append-only narration log (only when `narration/` exists) |
| `capture_guard` | `true` | `just` commands inside Claude Code warn once per 30 min when no prompt was captured for 15 min (hooks not running) |
| `recall_inject` | `false` | UserPromptSubmit injects dossiers of the entities the player named (cited by narration id) |
| `recall_inject_max` | `3` | max entities injected per prompt |
| `canon_check` | `"off"` | off / errata (post-hoc check of every reply, correction next turn) / gated (GM checks drafts naming known NPCs; post-hoc fallback) / full (check every draft) / ideate (full + ideator/grounder) |
| `errata_inject` | `true` | errata (checker/auditor) reach the GM on the next prompt / SessionStart |
| `compact_reinject` | `true` | after a compaction, SessionStart re-injects dossiers of the NPCs in the current scene |

`auto_apply` is a master switch for all `auto_*` flags. With `auto_trauma` off, stress caps at 9 and the GM is told
trauma is due. With `auto_downtime_start` off, payoff returns to free play (no upkeep / entanglement until
`downtime op=start entanglement=true`). Strict mode is `soft_rules=false` (or the legacy `strict: true`).

## Lean harness

A minimal `claude -p` setup: only the blades server, a short system prompt, and file tools.

```bash
cd <run dir>
claude -p --model sonnet \
  --strict-mcp-config --mcp-config /mnt/work4t/Projects/gamestry/blades_mcp/mcp-config.json \
  --system-prompt-file /mnt/work4t/Projects/gamestry/blades_mcp/harness/gm-system.md \
  --tools "Read,Write" --allowedTools 'mcp__blades__*' 'Read' 'Write' \
  -- "$(cat prompt.txt)"
```

`harness/gm-system.md` is the sample prompt (from playtest E2_lean). It says efficiency applies to tool calls only,
never to prose: about a full paragraph per roll. The E2 run without that line cut cost ($0.32 against $0.42) but the
prose shrank from 8.4k to 2.9k chars. Point `BLADES_CAMPAIGNS_DIR` (in the mcp-config `env`) at a copy of the
campaign for each run, and set `BLADES_FEATURES` there too to compare presets.

## Variant B: CLI + justfile + hooks (no MCP)

Same engine, store, features and terse responses, as plain shell commands the GM runs through Bash.

- **`blades` CLI** (`.venv/bin/blades`, `src/blades_mcp/bcli.py`): every MCP tool with short syntax; output is the
  terse response as text lines (`result:`, `auto:`, `warnings:`, `reminders:`, `hooks:`, `next:`; next-step hints are
  spelled as CLI commands). `blades help` is a 34-line cheat-sheet. Campaign: `-c NAME`, `$BLADES_CAMPAIGN` or the only
  one in `$BLADES_CAMPAIGNS_DIR`; features: `$BLADES_FEATURES` / `blades configure`. Errors are one line, exit 1/2.
  ```
  blades roll ash prowl --pos risky --assist ilaria --push dice --narr "..."
  blades roll ash finesse --cons "knife" --resist special --harm 2
  blades resist ash prowess          blades clock tick "Ledger House falls" 2      blades downtime ash indulge
  blades score start "Counting house" --target "Ledger House" --tier 2 --loads ash=light,ilaria=light
  blades score payoff 4 --heat quiet blades note thread "..."   blades journal fill 12 "..."   blades brief
  blades configure --preset helper_terse      blades lint --fix      blades call <tool> key=value ...
  ```
  Tested for parity: an 18-command session gives the same state.json and transcript.md as the same MCP calls.
- **justfile**: `justfile` here (`just test`, `just serve`, `just import ...` + the game recipes) and
  `harness/play.just` for a play/eval directory (`import '/mnt/work4t/Projects/gamestry/blades_mcp/harness/play.just'`):
  `just roll ...`, `just brief`, `just status`, `just lint`, `just help`, ... all pass arguments through with quoting kept.
  Data dir defaults to `./campaigns` of the invoking directory.
- **`blades lint [--fix]`** (`lint.py`): state.json ranges (stress, trauma, xp, actions, harm slots, coin/heat/wanted/rep/tier),
  clocks (size, filled, links, owner), references (score participants, duplicate thread ids), stable 2-space JSON;
  log.jsonl lines parse and seq never goes back; transcript.md headings, `> 🎲` dice lines, trailing spaces, blank runs,
  pending placeholders listed; status.md re-exported when stale. `--fix` clamps ranges and reformats; it reports what it fixed.
- **Claude Code hooks** (`hooks/settings.json`, `hooks/blades_hook.sh` -> `python -m blades_mcp.cchooks <event>`;
  all deterministic, no LLM; hook input JSON on stdin; output via `hookSpecificOutput.additionalContext`):
  - `SessionStart`: injects `blades brief` + the cheat-sheet, so the GM starts oriented without a call
    (`prompt` handler for UserPromptSubmit does the same, once per session; `BLADES_HOOK_HELP=0` drops the cheat-sheet).
  - `PostToolUse` Write|Edit|MultiEdit: a hand edit of state.json / log.jsonl / transcript.md / status.md runs
    `lint --fix` on that campaign; fixes and errors come back to the agent.
  - `PostToolUse` Bash (only `blades ...` / `just ...` commands) and `Stop`: the **session reader** reads the session JSONL
    (`transcript_path`) from its last offset (`campaigns/<name>/hook_state.json`), takes the assistant's story paragraphs
    (skips tool chatter, code, bookkeeping lines with `->`, `4/8`, `hook`), and journals them: into the pending roll's
    placeholder if there is one, else as a `### Narration (log #N)` entry. It flags dice lists like `[5, 3]` that match no
    logged roll, and suggests `blades note npc "Name" "..."` for capitalised names used twice that the campaign does not
    know. Notes go back as context and are queued in recent.json for the next command's reminders (shown once).
  - Verified live (haiku): the brief answered "Ash stress 4/9" with no call; prose written as plain text landed in the
    roll's transcript entry; the NPC note led the model to record the new NPC.

Round 7 (fixes from the live CLI runs G1/G2):
- `advance session_end` takes `--xp ash=prowess:2 --xp ilaria=playbook:1` (`+` for several tracks), `--crew-xp 2`,
  `--characters-xp` JSON as `{"ash":{"prowess":2}}` or `{"ash":{"track":"prowess","xp":2}}`, and bare `key=value`
  words (`crew_xp=2`). A second session_end with nothing played in between is rejected unless `--force`.
- Every command takes `--help` (usage + 2 examples); a parse error prints the same. All cheat-sheet commands are
  just recipes (`just ref`, `just call`, ... are tested).
- The "narration pending" placeholder is spelled for the interface: `just journal fill N "..."` (play.just sets
  `BLADES_CLI_PREFIX=just`), `blades journal fill N` for the bare CLI, the `mcp__blades__journal(op='fill', ...)` call in MCP mode.
- `undo` strikes the undone change's transcript entries (`### ~~title~~ ... undone`, `> ~~🎲 ...~~`, placeholder dropped).
- `advance choose <pc> --cancel [type]` drops a pending trauma/overindulge/advance; `adjust` takes any existing number or
  true/false field by dotted path with range checks (`armor.special_used =false`, `healing +1`) and `pending =clear`; logged.
- `--amend push_dice --push-with-special-armor` pays the late push with Shadow/Fortitude instead of stress.
- ⚠ pre-action lines share the reminder dedupe; rotation defaults to downtime only, at most once per 5 responses.
- `long_term_project` without `action` rolls the PC's best of study/tinker (or the clock's `action`), with a warning.
- Session reader attribution: text in the same assistant message as a `blades`/`just` tool_use goes to that command's
  entry; text in a later message (after the result, before the next tool) goes to the previous command's entry. The
  entry is found by the command's `journal: log #N` (PostToolUse `tool_use_id` + `tool_response`, or the tool_result in
  the session). No single entry (non-roll command, batch with several entries, text before any tool) -> a separate
  `### Narration` entry; prose is never guessed into another roll.

Run recipes (from a run directory holding `prompt.txt`, a `campaigns/` copy and a justfile with the `import` line):

```bash
export BLADES_CAMPAIGNS_DIR=$PWD/campaigns
# G1: CLI + justfile only (no hooks); the GM journals with --narr / just journal
claude -p --model sonnet --strict-mcp-config \
  --system-prompt-file /mnt/work4t/Projects/gamestry/blades_mcp/harness/gm-system-cli.md \
  --tools "Bash,Read,Write" --allowedTools 'Bash(just *)' 'Read' 'Write' \
  --output-format stream-json --verbose -- "$(cat prompt.txt)" > run.jsonl
# G2: CLI + hooks (brief injection, auto-journal from the session, lint on hand edits)
claude -p --model sonnet --strict-mcp-config \
  --settings /mnt/work4t/Projects/gamestry/blades_mcp/hooks/settings.json \
  --system-prompt-file /mnt/work4t/Projects/gamestry/blades_mcp/harness/gm-system-cli-hooks.md \
  --tools "Bash,Read,Write" --allowedTools 'Bash(just *)' 'Read' 'Write' \
  --output-format stream-json --verbose -- "$(cat prompt.txt)" > run.jsonl
```

Both prompts keep "rich prose, about a full paragraph per roll; efficiency is for tool calls only". In the hook
variant the GM simply writes its story as normal assistant text: no `--narr`, no `journal` calls needed.
`--allowedTools 'Bash(just *)'` limits Bash to just recipes (add `'Bash(blades *)'` to allow the CLI directly).

## Round 8 extras (all opt-in; defaults unchanged)

| Extra | Files | Enable |
|---|---|---|
| Enforcing Stop hook | `cchooks.py` event `stop_enforce`, `hooks/settings-enforce.json` | `claude --settings hooks/settings-enforce.json` |
| Ambient state on each player message | event `prompt_ambient`, `hooks/settings-ambient.json` | `--settings hooks/settings-ambient.json` (interactive; `claude -p` does not fire UserPromptSubmit for its prompt) |
| Everything | `hooks/settings-full.json` | `--settings hooks/settings-full.json` |
| Oracles | `data/oracles.json`, `oracle.py` | `blades oracle <bargain\|complication\|npc\|district\|entanglement> [subject] [--n 3]`, `just oracle ...` (import `harness/extras.just`), MCP tool with `BLADES_EXTRA_TOOLS=oracle` |
| Handoff | `handoff.py` | `blades handoff` / `just handoff` (writes `campaigns/<name>/handoff.md`), MCP tool with `BLADES_EXTRA_TOOLS=handoff` |
| Interactive table | `play/` (CLAUDE.md, justfile, `.claude/settings.json`, `.claude/skills/blades-gm/SKILL.md`), `table.py` | `just new-table <dir> [--seed lantern_tide \| --from-campaign DIR] [--name N]`, then `cd <dir> && claude` |
| Style anchor | `harness/style-anchor.md` | append to a system prompt (`--append-system-prompt "$(cat harness/style-anchor.md)"`) |

- **stop_enforce** journals prose like `stop`, then looks at the current turn (since the last player prompt) and
  blocks once (`{"decision": "block", "reason": ...}`; never when `stop_hook_active`) if: dice lists in the text
  match no logged roll; a roll outcome is narrated ("partial success", "rolls a 5", 🎲) with no roll command this
  turn; a roll made this turn still has "narration pending"; or lint finds a real error (status.md staleness and
  formatting are ignored). Verified live: haiku wrote "Ash rolls [6, 2]...", got blocked once with the reason, and
  tried to log the roll.
- **prompt_ambient** injects `[blades now] <changed numbers since the last player message, <=300 chars>` plus the top
  2 new reminders/hooks (same dedupe memory as tool responses).
- **Oracles** are original tables (bargains, complications by position, NPC name + role + quirk + want, district
  texture, entanglement flavour by faction type); picks use the campaign RNG (`BLADES_SEED` makes them reproducible),
  nothing is written to the campaign.

## Round 9: fixes from the 5-variant live simulations

From `playtest/eval/sim/audit_bookkeeping.md` (top 5) and the story judge. Defaults changed (each has a flag).

1. **Consent-gated consequences** (`consequence_consent`). Pending consequence + options; `consequence` tool / CLI
   command; resist attribute by type (`rules.json` `resist_attribute_by_type`, keywords in `consequence_keywords`;
   physical/fatigue/poison/detection -> Prowess, mental/social/supernatural -> Resolve, deception/perception ->
   Insight); exact odds (`consequence.py`: "at 8/9 only a 6 avoids trauma"); special-armor scope tags in
   `playbooks.json` (`resist_scope`, `push_actions`, `push_keywords`: Shadow = detection/security, push
   prowl/stealth/athletics; Fortitude = fatigue/weakness/poison). Wrong attribute or out-of-scope armor warns.
2. **Pre-roll checks** (soft): 0-rated action (with a fitting rated action from the intent), `expected_dice` mismatch,
   pool breakdown in the result line, push with special armor out of scope, harm penalties applied (L2 −1d, L1 less
   effect, L3 "needs help"), a crit's +1 effect carried to the next roll, unresolved consequence. Load over the
   limit is rejected unless `override` (`enforce_load`).
3. **Score**: `score start` takes `detail_bonus` / `intel_bonus` (CLI `--detail-bonus`, `--intel`); changing the
   position before the first action roll (engagement fudge) and 0-stress flashbacks that improve position warn;
   payoff warns when `rep` is off the formula, suggests crew XP (above station, reputation; kept for session end),
   saves `loot=[...]` as assets, and lists or retires (`retire_clocks=true`) the score's clocks.
4. **Session-end gate** (`session_end_gate`): lists blockers and applies nothing: open `decision` threads,
   narration placeholders, pending consequences / trauma / overindulge choices, phase not closed, unclaimed crew
   XP, NPCs named in this session's journal with no saved facts, new names with no entry; XP checks (vice XP after
   an indulge needs a struggle, playbook trigger vs. this session's actions). `force=true` / `--force` closes anyway.
5. **Journal**: batched downtime items get their own ids (`log #12.1`, `#12.2`; `journal fill 12.2 "..."`; a bare `12`
   with several pending items is rejected with the list); filler fills rejected (`fill_quality`); undo strikes
   sub-entries; lint and the Stop hooks read sub-ids. `stop_enforce` also catches downtime outcomes ("clears 3
   stress", "+2 ticks") with no roll command, and outcomes stated with no dice shown.

Also: **pronouns** in the brief, handoff and ambient hook for every NPC named there (`Pronouns: Pell he/him; ...`);
seed threads with decision semantics (t7 Marr, t8 Pell) get tag `decision` (schema 3 migration), shown as
`[decision]`, and a reminder fires when an NPC of an open decision thread is in play ("resolved? note thread close
t8 ..."). Tests: `tests/test_round9.py`.

## Round 10: precision (batch-2 audit)

From `playtest/eval/sim/audit_bookkeeping2.md` and `judge_story2.md`: consent worked, but noisy enforcement leaked
meta into the fiction (the full stack scored worst). Changes:

1. **Stop hook** (`cchooks.enforce_split`): blocks ONLY for dice in the text that match no logged roll, or a stated
   outcome with zero roll commands this turn. Dice shown in this turn's tool outputs (and any part of them: push
   die, resist die) count as logged; `consequence`, `payoff`, `entanglement`, `amend` count as roll commands;
   recaps / wrap-ups never fire; option tables ("push the roll for +1d") are not outcome claims. Fill-pending,
   "no dice shown" and lint findings are context for the next prompt ("fix quietly"), never a block. The block
   reason starts `[GM-only, never mention to the player]` and ends "re-send your complete player-facing reply after
   fixing; do not mention this check to the player". Precision set: `tests/data/stop_blocks_b2.json` (all 19
   batch-2 blocks).
2. **Session-end gate**: names come from the campaign's entities (NPCs, factions) named 2+ times, plus capitalized
   multiword names seen 2+ times mid-sentence (UI words like Resist/Accept/Both/How, sentence starts and known
   places excluded). Blockers are keyed (`threads`, `placeholders`, `pending`, `phase`, `crew_xp`, `npc_facts`,
   `new_names`, `xp`); `waive=[...]` (CLI `--waive crew_xp,npc_facts`) replaces the blanket force; placeholders
   can't be waived: fill, or `skip_narration=['38.2']` (CLI `--skip-narration`). XP: attribute XP needs a
   desperate roll in that attribute this session; vice XP needs an overindulge or `why='<the struggle>'`; harm XP
   needs logged harm. `force` now only repeats a session_end already done.
3. **Roll guard** (`roll_guard`): see the flag. Consequence `harm_type` (CLI `--type`) pins the type, so the resist
   attribute and the armor (social -> Resolve); unknown types are rejected; untyped non-harm consequences list all
   three attributes.
4. **Typed notes**: `note npc|place|asset <name> <what>` (`state.npcs`, `state.places`; `--pronouns`); `note fact`
   resolves an EXISTING PC/NPC/faction/place/asset case-insensitively and fuzzily ("kestral" -> Mother Kestrel) and
   never creates a faction.
5. **Mechanics**: `consequence op=protect by=<pc>` (CLI `consequence c3 protect ilaria`) moves a pending consequence;
   `score item ash "rope, lantern"` declares two items; every batched downtime activity (train too) gets its id;
   a manual coin payment naming an upkeep recipient (`adjust crew coin -1 "paid Old Marr"`) is this week's upkeep.
6. **Resist policy**: `configure resist_policy={ash: special_if_in_scope_else_ask}` (also
   `accept_if_no_harm_else_ask`, `*` = everyone; default `ask`).
7. **ToolSearch**: the server instructions end with one `select:mcp__blades__...` string for every registered tool.
8. **Meta hygiene**: every hook context line is prefixed `[GM-only, never mention to the player]`; the harness
   prompts say never to discuss tools/hooks/checks and name the wrap-up path (`report.md` in the run root).

Tests: `tests/test_round10.py`.

## Round 11: dice on the table, XP integrity, names, lore

From `audit_bookkeeping3.md` / `judge_story3.md` (CLI runs showed the player 10 of 65 rolls; unearned XP in 4 of 6).

1. **Dice visibility.** Every roll-like response starts with ONE player-facing line (`show_player` in MCP JSON, the
   first line in CLI text): `🎲 Ash · Prowl 3d (risky/standard) [4,2,6] → 6 success` (resists, fortune, group,
   engagement, entanglement, downtime rolls too); the mechanical `result:` line loses its 🎲. Prompts: copy each 🎲
   line verbatim. Hook `prompt_lite` (UserPromptSubmit, now in settings.json / settings-enforce.json; folded into
   `prompt_ambient` and `lore_inject`) delivers and clears `next_context` and lists rolls whose dice never appeared
   in chat (per roll, matched by dice list). The journaling hook keeps prose next to a copied 🎲 line.
2. **XP integrity.** No `xp` waiver. Playbook trigger = rolls of the playbook's trigger actions (2 XP = 2+ rolls),
   bare playbook amounts capped by the log, vice = overindulge or a per-PC `why`, beliefs = `why`, harm/desperate
   claims need logged harm/desperate rolls; unknown triggers and a top-level `why` are rejected; the MCP layer
   rejects unknown arguments for every tool (the SDK silently dropped them). `advance xp` after session_end runs
   the same checks against the closed session (history keeps the evidence); `adjust crew xp` after close is
   rejected. Missed triggers (trigger-action rolls with no playbook XP, overindulge, desperate rolls without
   auto XP) are `missed_xp` items (waivable).
3. **Names.** `state.aliases` (built from faction pronouns/notes/upkeep: Old Marr -> Rival smugglers, Master
   Oswin Crane -> Ledger House) used by `note fact`, `note npc` (no duplicate NPC beside the faction), `faction`
   and the gate. `faction` refuses unknown names unless `create=true`. The gate counts `faction` facts, reads
   only narrative lines (no bullets, tables, option lists, tool talk), catches role-titled NPCs ("Sgt. Hale",
   "Clerk Dunmore"), skips possessives ("Ilaria's Fortitude") and flags open threads whose clock completed.
4. **Guards.** Engagement override after the roll (`score position`) is a guard; the 0d guard keys on the action
   (rated sibling: sway->consort, study->survey, tinker->finesse...) as well as the intent; a re-roll right after
   undoing a roll warns, logs `reroll_after_undo` and queues a next-prompt note; the crit guard ignores a
   pre-emptive `confirm=true` (it needs `confirm='crit'` or a re-send after the rejection). Unquiet Dead lost the
   invented "+1 stress or L1 harm" option (RAW: Whisper/Rail Jack, or deal with it yourself).
5. **Consequence typing.** detection -> Prowess or Insight; vapour/poison/drug/fumes text adds `poison` even when
   `type=physical` is passed (Fortitude offered); every option list ends "if the player's answer doesn't name one,
   ask which; never pick, never roll the worse pool".
6. **MCP meta.** Tool errors and gate lists start `[GM-only, never mention to the player] Fix this quietly ...`;
   the server instructions say table talk stays in the fiction.
7. **Lore add-on** (copied from biglab/blades_lore into `blades_mcp.lore`, biglab unchanged; tests in
   `tests/test_lore.py`). Store: `campaigns/<name>/lore` (or `$LORE_DIR`). CLI `blades lore <cmd>` (`just lore`
   via `harness/lore.just`); `lore seed [--llm]` parses the seed's `seeds/<seed>_lore/` (status.md +
   story-so-far.md: faction table, PC friend/rival lines, "Name, a role" introductions, one history fact per
   sentence naming an entity) and links the blades state (factions, NPCs, places, leader aliases). MCP tools
   `lore_*` with `BLADES_EXTRA_TOOLS=lore` (+ the "lore who once per scene" rule in the instructions). Hook
   variant `hooks/settings-lore.json`: `lore_inject` injects full dossiers only for entities the PLAYER named
   (`LORE_INJECT_LAST_REPLY=0`). Recommended (biglab): `lore ingest <transcript> --llm` after each session, then
   `lore conflicts` and `lore pending`.

Tests: `tests/test_round11.py`, `tests/test_lore.py`.

## Round 12: consequence lifecycle, strict confirms, XP evidence, journal fidelity, hygiene

From `audit_bookkeeping4.md` (top 5 + round-11 verdict bugs).

1. **Consequences.** A late push / bargain that turns the roll into a success voids that roll's pending
   consequence (`voided_consequences`). Resist/accept without `ref` is rejected when the PC has 2+ pending.
   `pending` is no longer waivable at the gate (resolve it, or `consequence cancel <id>`). Detection keywords:
   spots / sees (not "sees through") / glimpses / catches / notices / alerted. Vapour/drug words type `poison`
   only when the PC is exposed (breathes, in her face, backdraft, woozy...; poison/toxin/venom always; explicit
   `type=poison` kept). Untyped consequences no longer print "Shadow... not this"; they say the armor fits if the
   consequence is in its scope. Menu detection catches "the guard stirs or someone below spots her".
2. **Guards.** `late_push` and `zero_d` are strict like `crit` (a generic pre-emptive confirm is refused; re-send
   after the rejection or `confirm='<kind>'`). The crit guard covers any PC's next roll in a score. 0d intent
   suggestions are dropped when the intent already fits the rolled action (Prowl climb no longer suggests Study).
   MCP guard errors say "This needs the player's choice: ask the player whether..." instead of "fix quietly";
   instructions cover "No such tool" (bare names); unknown tools/sections/playbooks errors carry `[GM-only]`.
3. **XP.** Playbook XP beyond the trigger-action rolls (trigger or bare amount) needs a `why` citing a logged
   event of this session (`log #N` or a consequence id) or a logged protect/harm/overindulge/desperate roll.
   A `beliefs` why must match this session's journal (2+ content words) or the log. Claims of protect/overindulge
   are checked (protects are logged per session). `missed_xp` flags under-awards (3 Tinker rolls, playbook 1)
   and overindulge without vice XP regardless of other playbook XP. After score payoff + downtime end with the
   session still open, reminders and the CLI next-prompt note say to close the session (turn-cap XP loss).
4. **CLI journal.** The session reader no longer drops story paragraphs containing stress ("5/9"), arrows or the
   word "hook"; it drops only code, tool talk and list/table blocks (b4_hooks_1/2: 41 dropped prose paragraphs,
   regression fixture `tests/data/b4_dropped_paras.json`). Prose journaled outside a roll entry fills the pending
   roll placeholders since the last prose (older ones point to it), so the gate stops forcing duplicate fills.
5. **Hygiene.** Lists split only on top-level commas (`score item`, `--loot`); `score drop <pc> <item>`. Manual
   upkeep counts only payments called weekly/upkeep/hush (not fees, entanglements, bribes), once per week.
   Traumas are stored bare ("trauma Haunted" -> "Haunted"). Aliases add short forms (Master Crane, Crane, Marr).
   Lore seed skips stat-table rows (name/study/tinker/survey/insight_*). The lore rule left the base prompts:
   `harness/lore-rule.md`, appended by the lore harness (`just lore-rule`) and by the `lore_inject` hook once per
   session.

Tests: `tests/test_round12.py`.

## Round 13: live dashboard

`blades dashboard [--port 8777] [--host 127.0.0.1] [--open]` (`just dashboard` in a table dir; `just play` starts it
in the background, then `claude`). A stdlib HTTP server (`src/blades_mcp/dashboard.py`), read-only, localhost by
default, no CDN: `/` is one page (inline CSS/JS, dark Doskvol palette), `/api/snapshot` reads state.json, log.jsonl,
transcript.md, recent.json and lore/ live with an mtime-based ETag (304 when unchanged; the page polls every 2 s and
re-renders without reload), `/api/lore?q=` searches the lore store. Sections: header (phase, session, score/plan/
engagement), waiting-on-the-player (pending consequences with options and odds, trauma/overindulge/advance
choices), PC cards (stress, trauma names, harm grid, armor/special armor, XP bars, vice, load + items, downtime
slots), crew (coin, rep, heat, wanted, XP, upkeep, upgrades, cohorts), SVG clocks (frozen/complete/links), event
feed (last 25, newest first, 🎲 lines, auto effects and warnings, new items flash), story (last 3 prose entries),
reminders + hooks, open threads (decisions starred), factions/NPCs with a filter, lore search.
Preset `dashboard` (flag `dashboard_mode`, default off): chat responses carry 1 reminder, 1 hook and one auto line
(+N more on the dashboard). `just new-table` prints the dashboard hint; play/CLAUDE.md mentions it.

Tests: `tests/test_round13.py`.

## Round 14: canon (the append-only source narration and everything that indexes it)

Everything indexes one immutable log per campaign: `campaigns/<c>/narration/narration.jsonl` (+ `HEAD`, rendered
`sessions/sN.md`). Each entry: stable id `s<session>.t<turn>`, speaker (player/gm/dice/system), verbatim text,
timestamp, session, source (file, uuid, promptId), and a sha256 hash chain (`prev`, `h`). The log is never rewritten:
corrections are new entries (`kind` retcon/errata) that point at the ids they correct. `narr verify` and `lint`
(also the post-write hook on a hand edit) report edits, deletions, reorders and a truncated tail (HEAD). Derived and
rebuildable: the FTS5 paragraph index (`narration/index.sqlite`, `narr reindex`), lore facts (source = narration id),
the open-business ledger (`canon/ledger.jsonl`, event-sourced add/settle/reopen), rendered session files.
All canon features are inert until `narration/` exists (`just new-table` creates it; old tables opt in with
`narr init` or `narr bootstrap`).

| Command (`just …` / `blades …`) | What |
|---|---|
| `narr import FILE [--since T --until T] [--turns A-B] [--session N]` | claude-session .jsonl (prompts, the full GM turn incl. text between tool calls, 🎲 dice lines), chat .md (`## PLAYER/GM/DICE`), .txt (`Player:`/`GM:`). Idempotent (uuid/promptId/content-hash keys; forks dedupe) |
| `narr show ID [--before N --after N]`, `narr list`, `narr sessions`, `narr stats`, `narr add`, `narr render` | read the log; context windows around any id |
| `recall "<query>" [--context N]` | verbatim passages with ids, CORRECTIONS first (and ⚠ on retracted hits), facts, open business; "Canon is silent: offer options or ask" when nothing matches |
| `dossier "<name>"` | per-NPC: NOT TRUE notes, attitude timeline, voice/intro quote, knows/wants, offers/debts, first and latest mention, each cited by id |
| `retcon "<wrong>" "<right>" [--ref id]` | appends a correction (finds the id when not given) + a `not_true` lore fact |
| `ledger [add/settle/reopen/reconcile]` | open business: offers, promises, debts, favors (cited) |
| `check-draft "<draft>"` / `--file` | D1: draft → checker → `CONTRADICTION`/`UNSUPPORTED` lines with canon quotes + ids, or OK |
| `ideate "<situation>"` | D2: ideator (3 directions) + grounder (keeps what canon supports, cites ids) |
| `audit-session [N]` | H: LLM audit of a session; errata entries; the next SessionStart injects them |
| `capture [--days 3] [--file F] [--dry-run]` | B: sweeper; imports play that happened outside the table dir (turns running game `just`/`blades` commands for this table, plus 2 turns after) |
| `narr ingest [--llm] [--session N]`, `narr claims` | C/E: LLM extraction of facts/attitudes/voice/offers with narration ids; claims of new GM turns vs canon |
| `narr bootstrap SRC[@since[..until]]... [--retcons F] [--ledger F] [--llm]` | J: migration: import, index, apply known retcons + ledger, (extract), render, verify |

LLM backend (LLM-agnostic): `BLADES_LLM_CMD` (any command that reads the prompt on stdin and prints the answer) or the
default `claude -p --model haiku` (`BLADES_LLM_MODEL` overrides). Costs of checks are logged to `narration/checks.jsonl`.

Hooks (table template): UserPromptSubmit stores the prompt verbatim (`p:<prompt_id>`), catches up the previous turn,
delivers errata (waits ≤25 s for a pending background check), adds the canon rule once per session (gated/full/ideate)
and, with `recall_inject`, dossiers of the entities the player named. Stop stores the full GM turn and, with
`canon_check` errata/gated (no `check-draft` this turn, a known name in the reply), starts a background check whose
CONTRADICTIONs become errata; the next turn opens with a short in-fiction correction. PreCompact stores every turn;
SessionStart(source=compact) re-injects dossiers of the NPCs in the scene, plus pending errata and open business.
`.claude/agents/canon-checker.md` is the subagent form of the checker. MCP (opt-in, nothing removed):
`BLADES_EXTRA_TOOLS=canon` adds `recall`, `narr_show`, `dossier`, `retcon`, `ledger`, `check_draft`.
Dashboard: canon search with expandable context (`/api/recall`, `/api/narr`), Open business, Corrections, an NPC
dossier on click (`/api/dossier`).

Template play/CLAUDE.md gained "Table manners" (beats, no off-screen resolution unless skip/montage, end on a
decision point, never decide/roll for PCs, recall before asserting, recaps cite open business) and a style anchor of
two verbatim session-1 exchanges; the blades-gm skill gained a Canon section.

Bug fix (I): passive heat was only applied inside the entanglement roll, so a downtime without a score never shed
heat. It now applies once per downtime: at the entanglement roll, or at downtime start / the first activity when no
entanglement is pending. `test_rules::test_indulge_lowest_attribute_and_overindulge` was updated (it had encoded the
bug: heat now drops 2 → 0 at downtime start, so the brag ends at 2, not 4).

Evaluation: [`canonlab/RESULTS.md`](../canonlab/RESULTS.md). Tests: `tests/test_round14.py` (30).

## Run

```bash
cd blades_mcp
uv sync                                   # .venv with mcp + pytest
uv run blades-mcp import lantern_tide     # create campaigns/lantern_tide from seeds/lantern_tide.json
uv run blades-mcp export lantern_tide     # write campaigns/lantern_tide/status.md
uv run blades-mcp serve                   # stdio MCP server (what mcp-config.json launches)
```

Data dir: `--campaigns-dir DIR` or env `BLADES_CAMPAIGNS_DIR` (default `blades_mcp/campaigns`).
Use a copy for playtests: `BLADES_CAMPAIGNS_DIR=/tmp/bt uv run blades-mcp import lantern_tide`.
`BLADES_SEED=<int>` makes server dice reproducible; without it dice use `SystemRandom`.
Every dice tool also takes `manual_dice` for physical dice.

With Claude Code:

```bash
claude -p --mcp-config blades_mcp/mcp-config.json --allowedTools 'mcp__blades__*' -- "call get_state for campaign lantern_tide and report Ash's stress"
```

(`--allowedTools` is variadic, so put `--` before the prompt.)

`claude -p` defers MCP tool schemas: until the model loads them with ToolSearch, early calls can come out
without the `mcp__blades__` prefix and fail (a harness behaviour, not a server bug). Recommended line for the
GM prompt: **"Before anything else, load the blades tools via ToolSearch (`select:mcp__blades__session_brief,
mcp__blades__action_roll,mcp__blades__resist,mcp__blades__harm,mcp__blades__score,mcp__blades__downtime,
mcp__blades__clock,mcp__blades__journal,mcp__blades__note,mcp__blades__faction,mcp__blades__adjust,
mcp__blades__advance`) and always call them by their full mcp__blades__ name."**

## Tests

```bash
cd blades_mcp && uv run pytest -q      # 510 tests
```

- `tests/test_dice.py`: 0d, crit, manual dice validation, seeded RNG.
- `tests/test_rules.py`: rules-as-written, run in `strict` mode (so RAW violations still raise): every roll type and edge
  case (push/bargain, assist, setup, group, resist, special armor, trauma at 9, retire at 4, harm bumping, flashback,
  load, engagement + tier gap, payoff, heat→wanted, entanglement modes, downtime costs, indulge/overindulge, recover,
  acquire, project, reduce heat, clocks, advancement, tier/hold, factions, creation).
- `tests/test_helper.py`: default soft mode: warnings, late push/bargain, overrides (+ logging), auto_applied,
  upkeep (paid/owed), engagement tier delta, flashback position, session XP track, batching, reminders, hooks, journal.
- `tests/test_round3.py`: playtest fixes: hook/reminder dedupe + rotation, short next_options, batch narration,
  coin message, pronouns, pre-action warnings, clock pacing, cohort candidates, full tool names.
- `tests/test_round4.py`: keyed reminder dedupe, resist-first harm, rotation only in free play/downtime,
  no empty hooks, element-level list diffs, rolls journaled without narration.
- `tests/test_terse.py` (+ `tests/minisession.py`): terse responses (mini-session average < 800 chars, action_roll
  < 1000), one-call roll + resist + harm, terse/detailed session_brief, `next` only on phase change.
  `uv run python tests/minisession.py [full|terse]` prints per-call sizes.
- `tests/test_features.py`: each flag toggled alone changes only its own response key (and never game state or
  the transcript unless it is an auto/journal flag); auto_* flags checked on state; presets reproduce rounds 1/3/4
  and silent mode; env `BLADES_FEATURES`; resolution order; `configure` tool.
- `tests/test_round5.py`: one dedupe memory across all tools (brief, journal, get_options), entanglement
  mechanics, `journal op=fill`, harness prompt.
- `tests/test_cli.py`, `tests/test_lint.py`, `tests/test_cchooks.py`: Variant B: CLI/MCP parity (same state and
  transcript), parsing, errors, configure, journal fill; lint checks and fixes; hooks fed sample hook JSON with a
  fake session transcript (brief injection, prose into pending roll, narration entry, unlogged rolls, NPC hints,
  lint on hand edits, never failing).
- `tests/test_import_store.py`: status.md ↔ seed ↔ export round trip (every number), atomic writes, log, snapshots, undo.
- `tests/test_mcp_smoke.py`: launches the server over stdio with the MCP client SDK and plays a mini session
  (brief, narrated roll, late push, score with tier gap, one-call payoff, batched downtime, journal, undo); checks
  state.json, log.jsonl and transcript.md on disk.

## Tools (24)

Every tool description contains an example call using the full name (`mcp__blades__<tool>`); the server
instructions tell the model to always call tools that way.

| Tool | What it does |
|---|---|
| `session_brief` | Compact summary to start/resume: crew, PCs, clocks, threads, pending decisions, recent log + journal, reminders. Terse (~1.1k chars) unless `detail=true`; `checklist=true` adds the GM checklist for the phase (data/gm_checklists.json). |
| `journal` | Append narrative prose to transcript.md (tagged with the latest log id). `op='fill', log_ref=N` replaces the "narration pending" placeholder of an auto-journaled roll. |
| `configure` | Get/set/reset the feature flags and preset for a campaign (see Features). |
| `list_campaigns` | Campaigns in the data dir and available seeds. |
| `get_state` | Raw state or a section/character (with computed attributes) + reminders; `log_tail` adds log entries. |
| `get_options` | Phase, legal moves (short labels; `detail=true` for hints/args), reminders, last roll. |
| `reference` | Playbooks, crew types, items, rules config, entanglement table, checklists (JSON data files). |
| `action_roll` | Position/effect, push (dice/effect), devil's bargain, assists, setup, special-armor push, manual dice, `narration`; `amend_last` = push/bargain after the roll (applied with a warning); `consequence`/`harm` -> PENDING consequence with the player's options (`player_chose_resist=true` + `resist` chains it in one call); `expected_dice`; harm penalties auto (`harm_applies`). |
| `consequence` | `list` / `add` (stated after the roll) / `resist` (choice = attribute or armor) / `accept` / `cancel` a pending consequence. |
| `group_action` | Everyone rolls, best counts, leader takes 1 stress per failure. |
| `resist` | Stress = 6 − highest (crit clears 1), or spend special/normal/heavy armor. Never gives XP. |
| `fortune_roll` | Generic fortune roll (0d = 2d keep lowest). |
| `score` | `start` (engagement incl. automatic tier gap, loads, armor recharge), `item`, `flashback` (+`position`), `position`, `payoff` (one call: payoff, heat, upkeep, entanglement, passive heat), `abort`. |
| `downtime` | `start`, `entanglement`, `activity`, `activities` (batch list, per-item `narration`), `end`. Extra activities auto-pay 1 coin (or rep). |
| `harm` | Take harm (slots, bump-up) or clear it; `resist=<attribute|special|normal|heavy>` resists first and lands it one level lower. |
| `clock` | create / tick / freeze / unfreeze / complete / update / remove. |
| `advance` | xp, session_end (per-PC `track`), choose (advance/trauma/overindulge), crew_advance, upgrade/cohort, buy_tier, strengthen_hold. |
| `faction` | Status −3..+3 or a label, notes, facts, pronouns (partial name match). |
| `create_character` | Playbook-driven PC creation. |
| `create_campaign` | From a seed (`lantern_tide`) or empty (+ crew). |
| `note` | Structured memory: NPC facts, threads, session-log lines, assets, sections; `tags` feed hooks. |
| `adjust` | Logged GM change; out-of-range values are clamped with a warning. |
| `undo_last` | Restore the previous snapshot (the journal is not rewound). |
| `export_status` | Render state to `campaigns/<name>/status.md`. |

### Response shape (mutating tools)

Terse (default):

```json
{"result":"🎲 ash prowl 3d [3, 5, 4] -> 5 PARTIAL (risky, standard) | characters.ash.stress 4->5",
 "auto":["..."], "reminders":["only new ones"], "hooks":["..."],
 "next":["1st: harm + resist in one call -> mcp__blades__harm(character='ash', level=2, description='...', resist='prowess')"],
 "phase":"free_play -> score",   // only when it changed
 "journal":"log #4"}
```

Full (`verbosity='full'`):

```json
{
  "result":       {...},            // the roll / change (null and empty fields dropped)
  "changed":      {"characters.ash.stress": [4, 6], ...},   // flat diff (bookkeeping keys hidden; full diff in log.jsonl)
  "phase":        "score",
  "warnings":     ["RAW (push): a push is declared before rolling; applied to the last roll anyway."],  // only if any
  "overrides":    ["..."],          // only if override=true bypassed a rule
  "auto_applied": ["Desperate roll: Ash marked 1 prowess XP (prowl is a prowess action).", ...],
  "reminders":    ["Ash at 8/9 stress: trauma risk ...", "Special armor ready: Ash's Shadow ...", ...],   // ≤6, ranked
  "hooks":        ["Lt. Corve (Spirit Wardens) (enemy): LH payroll 20/mo ...", "[thread t8] Tell Pell about Lt. Corve."],
  "next_options": ["⚠ Ash 8/9: a push (+2), flashback or resist ... may cause trauma; Shadow special armor is ready ...",
                   "resist the consequence -> mcp__blades__resist(character='ash', attribute='prowess')", ...],
  "journal":      {"path": ".../transcript.md", "log_ref": 12}   // when narration= was given
}
```

Hard errors: `Rejected (<rule>): <explanation>` (tool error).

## Data model

```
campaigns/<name>/
  state.json        current state (atomic write: temp file + os.replace)
  log.jsonl         append-only: one line per event {ts, seq, tool, type, reason, dice, ..., changes}
  snapshots/NNNNNN.json   pre-change copies for undo (last 200 kept)
  recent.json       hooks/reminders shown lately (dedupe + rotation; not game state, not undone)
  transcript.md     narrative journal (append-only prose + dice lines, tagged with log ids)
  status.md         export
```

`state.json` top-level keys:

| Key | Content |
|---|---|
| `meta` | schema_version, campaign, seq, title, timestamps |
| `config` | per-campaign overrides of `src/blades_mcp/data/rules.json` (house-rule switches) |
| `phase` | `free_play` \| `score` \| `downtime` |
| `characters.<id>` | name, alias, playbook, player, heritage, background, abilities[{name,note}], friend, rival, vice{type,purveyor}, actions{12}, stress, trauma, traumas[], harm{"1".."4": [..]}, healing, armor{armor_used,heavy_used,special_used}, xp{insight,prowess,resolve,playbook}, pending[] (advance/trauma/overindulge), stash, owes, joined, status, facts[] |
| `crew` | name, type, tier, hold, rep, turf, heat, wanted, coin, xp, advances, upgrade_boxes, abilities[], reputation, lair{description,status}, upgrades[], vehicle, cohorts[], claims[], upkeep[{to,coin,per,note,auto,owed}], notes[], pending[] |
| `factions.<id>` | name, status (−3..+3 or null), label (ally/enemy/...), notes, facts[], pronouns |
| `clocks.<id>` | name, size, filled, kind, owner, frozen, frozen_reason, completed, on_complete, links[] |
| `assets[]` | name, notes, quality?, temporary? |
| `threads[]` | id, text, status open/closed, resolution? |
| `notes[]`, `sections[]` | free notes; titled markdown blocks (e.g. the raid plan) |
| `session_log[]` | numbered log like status.md's Log |
| `score` | current score: name, target, target_tier, plan_type, detail, participants, loadout{id:{load,capacity,items}}, engagement, position, effect, flashbacks, setups, rolls |
| `downtime` | entanglement_pending, entanglement, passive_heat_applied, actions{id:{used,paid,log,trained}} |
| `last_roll`, `history[]` | last roll summary (for amend_last); finished scores/downtimes/sessions |
| `session` | n, rolls, actions{id:{action:n}}, desperate{id:n}, clock_ticks{clock:n} - drives XP-trigger and pacing reminders; reset by session_end |

Attribute ratings are computed (count of actions with ≥1 dot), never stored.

Game data lives in JSON, not code: `src/blades_mcp/data/{rules,playbooks,crews,entanglements,gm_checklists}.json`.
The Lantern Tide seed is `seeds/lantern_tide.json` (built by `scripts/build_seed.py`, a hand transcription of `../status.md`).

## Code layout

- `dice.py` — `Dice` (seedable / SystemRandom), `FixedDice` (tests), `roll_pool` (manual dice).
- `engine.py` — pure rules engine over a state dict; no I/O. `check()` = soft rule (warn / strict raise / override),
  `announce()` = auto_applied.
- `reminders.py` — ranked reminders and keyword/tag hooks.
- `options.py` — next_options computation.
- `store.py` — atomic JSON, log, snapshots/undo, `transact()`, journal (transcript.md).
- `export.py` / `importer.py` — markdown render, seed import.
- `server.py` — MCP tool layer. `cli.py` — serve/import/export.

## Rules decisions (configurable in rules.json / state.config)

- `strict` (default false): soft rules vs. hard errors. `max_reminders` 6, `max_hooks` 4, `reminder_stress_at` 7.
- Upkeep (`crew.upkeep`, e.g. Marr 1 coin/week) is charged at every downtime start (`upkeep=false` to skip);
  unpaid amounts become `owed` and are reminded until paid.
- Engagement: base 1d + plan/detail mods + (crew tier − target tier) automatically (`engagement_tier_delta`).
- Flashback may set the score position (`position=`); announced.
- Session-end XP goes to the chosen track per PC (`track`, default playbook).
- Late push / bargain (`amend_last`): adds the die to the shown roll and re-reads it; a 0d roll becomes the new 1d.
- Prowl is a Prowess action (core book), so desperate prowl XP goes to Prowess (comparison.md item 2 is mistaken).

- Trauma when stress reaches 9; stress clears, trauma pick is a pending choice; 4 trauma → `must_retire`.
- Entanglement: `entanglement_dice` = `raw` (dice = wanted, so Wanted 0 = 2d keep lowest), `min_1`, or `wanted_plus_1`.
  Rolled on current heat, then passive heat reduction (Just Passing Through −1, Hidden lair −1, house rule) is applied once.
- Push and devil's bargain +1d do not stack (RAW): warning in soft mode; `allow_push_and_bargain_dice` silences it.
- Downtime: 2 free, extra = 1 coin or 1 rep (auto-picks coin, then rep); coin on a downtime roll = +1d (table rule; RAW is +1 result level).
- Coin never goes negative: a shortfall is charged as far as possible and warned.
- Training the same track twice in a downtime is allowed (table did it); `train_same_track_once_per_downtime` for RAW.
- Recover/project/reduce-heat ticks: 1-3 → 1, 4-5 → 2, 6 → 3, crit → 5. Physicker in the crew gives +1d to treatment.
- Healing clock 4; on fill every harm drops one level, extra ticks carry.
- XP overflow carries over to the next track fill.
- Tier up: full rep + strong hold, cost new tier × 8 coin, hold becomes weak, rep resets. Strengthen hold: full rep, cost configurable (default 0).
- Crew advance: crew XP 8 → choose 2 upgrade boxes or a crew ability. Cohort = 2 boxes.
- Payoff rep = 2 + target tier − crew tier (min 0); heat by profile quiet 0 / standard 2 / loud 4 / chaos 6 + extras.
- Heat 9 → wanted +1, excess heat carries.

## Stubs / TODO

- Entanglement table reconstructed from memory + playtest evidence; verify heat 4-5 / 6+ rows against the book.
- Hound has 7 of 8 abilities; ability texts are paraphrases. Non-Smuggler crew types list ability names only.
- Not modelled: claims/turf map, cohort harm and edges/flaws mechanics, gang scale/quality modifiers, incarceration,
  war effects of −3 status, vice purveyor mechanics beyond indulge, Daredevil/Expertise nuances (Expertise caps group stress).
- Harm penalties are reported, not auto-applied to rolls (GM passes `penalty_dice`).
