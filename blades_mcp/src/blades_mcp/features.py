"""Independently tunable helper behaviours ("features") and presets.

Resolution, later layers win:
  rules.json "features"  <  campaign state.config.features  <  env BLADES_FEATURES  <  per-call features
Each layer is a dict of flags; it may also carry "preset" (resets to that preset before its own flags) and
"verbosity" (a convenience mini-preset: terse/full). Env BLADES_FEATURES is a preset name or JSON.
Legacy env BLADES_VERBOSITY=terse|full still works (as an env-layer verbosity).
"""
from __future__ import annotations

import json
import os
from typing import Any

from .errors import RuleError

# flag -> (default, one-line description, allowed values or type)
FLAGS: dict[str, tuple[Any, str, Any]] = {
    "soft_rules": (True, "RAW deviations are applied with a warning (off = strict: they are rejected)", bool),
    "warnings": (True, "show `warnings` in responses (always logged)", bool),
    "reminders": (True, "ranked reminders in responses", bool),
    "reminders_max": (3, "max reminders per response", int),
    "reminder_dedupe": (True, "a reminder key shown recently stays quiet", bool),
    "reminder_dedupe_window": (6, "responses a reminder key stays quiet (x2 for low priority)", int),
    "hooks": (True, "related NPC facts / threads / clocks in responses", bool),
    "hooks_max": (2, "max hooks per response", int),
    "hook_rotation": (True, "one hook slot rotates in a neglected NPC/thread", bool),
    "rotation_phases": (["downtime"], "phases where a neglected NPC/thread may rotate in", list),
    "rotation_every": (5, "at most one rotation per N responses", int),
    "auto_apply": (True, "master switch for the auto_* rules below", bool),
    "auto_passive_heat": (True, "passive heat reduction (lair features) when the entanglement is rolled", bool),
    "auto_upkeep": (True, "charge upkeep at downtime start", bool),
    "auto_desperate_xp": (True, "desperate roll marks attribute XP", bool),
    "auto_engagement_tier_gap": (True, "engagement dice adjusted by crew tier vs target tier", bool),
    "auto_entanglement": (True, "payoff rolls the entanglement", bool),
    "auto_downtime_start": (True, "payoff opens downtime (else back to free play)", bool),
    "auto_trauma": (True, "stress at max -> trauma + stress cleared (else stress caps and the GM is told)", bool),
    "auto_clock_archive": (True, "lifecycle events archive clocks: completed ones and scene clocks at a scene end / "
                           "phase change, score clocks at payoff/abort, session clocks at session end, linked "
                           "clocks when their thread closes (undo restores; clock restore brings one back)", bool),
    "auto_announce": (True, "list automatic effects (`auto`/`auto_applied`); off = silent (still logged)", bool),
    "pre_action_warnings": (True, "warning lines before risky calls (overindulge, trauma risk, no coin); deduped like reminders", bool),
    "next_options": ("phase_change", "off | phase_change (+ warnings and resist hint) | always (short list) | full",
                     ("off", "phase_change", "always", "full")),
    "changed_diff": (False, "include the `changed` diff dict (always in log.jsonl)", bool),
    "result_detail": ("line", "line = one-line result | full = the whole result object", ("line", "full")),
    "journal_auto_dice": (True, "journal every roll even without narration=", bool),
    "journal_placeholder": (True, "auto-journaled rolls get a 'narration pending' placeholder", bool),
    "combined_roll_consequence": (True, "action_roll accepts consequence/resist/harm in one call", bool),
    "consequence_consent": (True, "a consequence on a partial/fail becomes PENDING with resist options; resist/harm in the "
                            "same call only with player_chose_resist=true (off = old one-call behaviour)", bool),
    "auto_harm_penalties": (True, "action_roll applies harm penalties (L1 less effect, L2 -1d, L3 needs help); "
                            "harm_applies=false skips for an unrelated roll", bool),
    "roll_guard": (True, "reject (unless confirm=true) a 0-rated action when a rated one fits the intent, late "
                   "pushes, a crit's effect carried over, menu-style consequence text", bool),
    "oracle_nudges": (False, "score start / downtime start responses carry one oracle idea", bool),
    "enforce_load": (True, "an item over the declared load is rejected unless override=true", bool),
    "session_end_gate": (True, "session_end lists blockers (decision threads, placeholders, pending, phase, unsaved NPCs, "
                         "crew XP) and applies only with force=true", bool),
    "fill_quality": (True, "journal fill rejects filler ('see summary', < 40 chars) unless override=true", bool),
    "batch_downtime": (True, "downtime op=activities accepts a list", bool),
    "clock_pacing_hint": (True, "reminder when a long clock moved half or more this session", bool),
    "cohort_hint": (True, "reminder listing cohort candidates at crew advance", bool),
    "session_brief_detail": (False, "session_brief long form by default", bool),
    "response_format": ("json", "json = compact one-line JSON | text = plain lines", ("json", "text")),
    "dashboard_mode": (False, "the live dashboard (blades dashboard) shows everything: chat gets 1 reminder, 1 hook and "
                              "one auto line (+N more)", bool),
    # round 14: canon (narration log). All inert until campaigns/<c>/narration/ exists (narr init / bootstrap).
    "narration_capture": (True, "hooks store the player's prompt verbatim and the full GM reply in the narration log",
                          bool),
    "capture_guard": (True, "a command run inside Claude Code while this table's hooks are silent says so", bool),
    "recall_inject": (False, "UserPromptSubmit injects canon dossiers of the entities the PLAYER named", bool),
    "recall_inject_max": (3, "max entities injected per player prompt", int),
    "canon_check": ("off", "off | errata (post-hoc check, next turn corrects) | gated (check-draft rule when known "
                           "NPCs are named + post-hoc fallback) | full (check-draft every reply) | ideate (full + "
                           "ideate for new scenes)", ("off", "errata", "gated", "full", "ideate")),
    "errata_inject": (True, "SessionStart/next prompt inject new errata (auditor/checker) and open business", bool),
    "compact_reinject": (True, "after a context compaction, re-inject the current scene + its NPC dossiers", bool),
    # round 15: the player's hands (table settings the player toggles: `just voice on|off`, `just guard block|warn|off`)
    "player_roll_guard": ("block", "a roll/resist/downtime command the player did not pick is stopped before it runs "
                                   "(block) | allowed with a note (warn) | off", ("block", "warn", "off")),
    "gm_voices_pcs": (True, "the GM may give the PCs short lines and small actions to tell a whole scene (off = the "
                            "GM never voices or moves a PC; the stop hook blocks quoted PC speech)", bool),
    # round 16: world layers (lore answers carry far facts; hidden truths; praise check)
    "far_facts": (True, "lore who/search/scene/related (and dossier) end with a GM-only block of far, unconnected facts, "
                        "a faction agenda and one tactic (env BLADES_FAR_FACTS=0 turns it off everywhere)", bool),
    "praise_check": (True, "a GM reply that praises or confirms a player's guess ('You're right', 'Good idea') gets a "
                           "GM-only note on the next turn", bool),
    "verbosity": ("terse", "convenience preset: terse | full (sets maxes, next_options, diff, detail)", ("terse", "full")),
}
DEFAULTS = {k: v[0] for k, v in FLAGS.items()}

# round 16: table house rules = rules.json values a campaign overrides (stored in state.config, the rules layer).
# key -> one-line description (the default is in rules.json; by the book unless the note there says otherwise)
HOUSE_RULES: dict[str, str] = {
    "train_same_track_once_per_downtime": "true = by the book: a PC trains a given XP track once per downtime "
                                          "(false = house rule: the same track may be trained again)",
    "xp_at_downtime": "false = by the book: XP triggers are awarded at session end; true = house rule: award them at "
                      "each downtime (advance session_end works during downtime, and downtime start reminds you)",
    "xp_downtime_cap": "with xp_at_downtime: the most XP one trigger gives at a downtime award (1 = scaled: about two "
                       "downtimes per evening ~ one book session; 2 = no scaling)",
}
HOUSE_INT = {"xp_downtime_cap": (1, 2)}


def coerce_house(key: str, value: Any) -> Any:
    if key not in HOUSE_RULES:
        raise RuleError(f"unknown house rule '{key}'. House rules: {', '.join(HOUSE_RULES)}.", rule="input")
    if key in HOUSE_INT:
        lo, hi = HOUSE_INT[key]
        try:
            n = int(str(value).strip())
        except ValueError:
            n = None
        if n is None or not lo <= n <= hi:
            raise RuleError(f"house rule {key} is a number {lo}-{hi} (got {value!r}).", rule="input")
        return n
    if isinstance(value, bool):
        return value
    v = str(value).strip().lower()
    if v in ("1", "true", "yes", "on", "raw", "book"):
        return True
    if v in ("0", "false", "no", "off", "house"):
        return False
    raise RuleError(f"house rule {key} is true or false (got {value!r}).", rule="input")

VERBOSITY = {
    "terse": {"verbosity": "terse", "reminders_max": 3, "hooks_max": 2, "next_options": "phase_change",
              "changed_diff": False, "result_detail": "line", "session_brief_detail": False},
    "full": {"verbosity": "full", "reminders_max": 6, "hooks_max": 4, "next_options": "full",
             "changed_diff": True, "result_detail": "full", "session_brief_detail": True},
}

PRESETS: dict[str, dict[str, Any]] = {
    # current default (round 4)
    "helper_terse": {},
    # round 3: rich responses, journal only when narrated
    "helper_full": {**VERBOSITY["full"], "journal_auto_dice": False, "rotation_phases": ["free_play", "downtime"],
                    "rotation_every": 1},
    # round 1: the rules gatekeeper - strict, no helper layer, no round-2+ automation
    "strict_clerk": {**VERBOSITY["full"], "soft_rules": False, "reminders": False, "hooks": False,
                     "hook_rotation": False, "pre_action_warnings": False, "auto_passive_heat": False,
                     "auto_upkeep": False, "auto_engagement_tier_gap": False, "auto_entanglement": False,
                     "auto_downtime_start": False, "journal_auto_dice": False, "combined_roll_consequence": False,
                     "batch_downtime": False, "clock_pacing_hint": False, "cohort_hint": False},
    # automation only: numbers kept silently, nothing else said
    # round 13: the browser dashboard carries the details; chat stays quiet
    "dashboard": {"dashboard_mode": True},
    "silent_bookkeeper": {"reminders": False, "hooks": False, "hook_rotation": False, "auto_announce": False,
                          "pre_action_warnings": False, "next_options": "off", "journal_auto_dice": False,
                          "clock_pacing_hint": False, "cohort_hint": False},
}
DEFAULT_PRESET = "helper_terse"


def describe() -> dict[str, str]:
    return {k: v[1] for k, v in FLAGS.items()}


def _coerce(name: str, value: Any) -> Any:
    if name not in FLAGS:
        raise RuleError(f"Unknown feature '{name}'. Known: {sorted(FLAGS)}.", rule="input")
    kind = FLAGS[name][2]
    if kind is bool:
        if isinstance(value, str):
            if value.lower() in ("true", "on", "1", "yes"):
                return True
            if value.lower() in ("false", "off", "0", "no"):
                return False
        if isinstance(value, bool):
            return value
        raise RuleError(f"Feature '{name}' is true/false.", rule="input")
    if kind is int:
        try:
            return int(value)
        except (TypeError, ValueError):
            raise RuleError(f"Feature '{name}' is an integer.", rule="input") from None
    if kind is list:
        if isinstance(value, str):
            value = [x.strip() for x in value.split(",") if x.strip()]
        return list(value)
    if value not in kind:
        raise RuleError(f"Feature '{name}' is one of {kind}.", rule="input")
    return value


def parse_layer(layer: Any) -> dict:
    """A layer is a preset name, a JSON string, or a dict of flags (+ optional preset / verbosity)."""
    if not layer:
        return {}
    if isinstance(layer, str):
        s = layer.strip()
        if s.startswith("{"):
            layer = json.loads(s)
        else:
            layer = {"preset": s}
    if not isinstance(layer, dict):
        raise RuleError("features must be a preset name or an object of flags.", rule="input")
    return layer


def apply_layer(feat: dict, layer: Any) -> dict:
    layer = parse_layer(layer)
    if layer.get("preset"):
        p = layer["preset"]
        if p not in PRESETS:
            raise RuleError(f"Unknown preset '{p}'. Presets: {sorted(PRESETS)}.", rule="input")
        feat = {**DEFAULTS, **PRESETS[p], "preset": p}
    if layer.get("verbosity"):
        v = _coerce("verbosity", layer["verbosity"])
        feat.update(VERBOSITY[v])
    for k, v in layer.items():
        if k in ("preset", "verbosity"):
            continue
        feat[k] = _coerce(k, v)
    return feat


def env_layers() -> list[Any]:
    out: list[Any] = []
    if os.environ.get("BLADES_VERBOSITY"):
        out.append({"verbosity": os.environ["BLADES_VERBOSITY"]})
    if os.environ.get("BLADES_FEATURES"):
        out.append(os.environ["BLADES_FEATURES"])
    return out


def resolve(rules_layer: Any = None, campaign_layer: Any = None, call_layer: Any = None,
            env: bool = True) -> dict:
    feat = {**DEFAULTS, **PRESETS[DEFAULT_PRESET], "preset": DEFAULT_PRESET}
    layers = [rules_layer, campaign_layer] + (env_layers() if env else []) + [call_layer]
    for layer in layers:
        feat = apply_layer(feat, layer)
    if feat.get("dashboard_mode"):
        feat["reminders_max"] = min(feat.get("reminders_max", 1), 1)
        feat["hooks_max"] = min(feat.get("hooks_max", 1), 1)
    return feat


def custom_flags(feat: dict) -> dict:
    """Flags that differ from the active preset (for display)."""
    base = {**DEFAULTS, **PRESETS.get(feat.get("preset", DEFAULT_PRESET), {})}
    return {k: v for k, v in feat.items() if k in FLAGS and base.get(k) != v}
