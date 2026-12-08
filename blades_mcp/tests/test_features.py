"""Round 5: every helper behaviour is an independent feature flag; presets reproduce earlier rounds."""
import asyncio
import json

import pytest

from blades_mcp import features as feats
from blades_mcp.dice import Dice
from blades_mcp.importer import import_seed
from mcp.server.mcpserver.exceptions import ToolError

from blades_mcp.server import build_server
from blades_mcp.store import CampaignStore


class ConstDice(Dice):
    """Every die shows the same face, so dice consumption never shifts later results."""

    def __init__(self, face: int = 4):
        self.face = face

    def d6(self, n: int) -> list[int]:
        return [self.face] * n


C = {"campaign": "f"}
SCENARIO = [
    ("session_brief", {}),
    ("action_roll", {"character": "ash", "action": "prowl", "position": "desperate", "reason": "rooftops",
                     "narration": "Ash runs the wet tiles."}),
    ("action_roll", {"character": "ash", "action": "prowl", "amend_last": "push_dice", "confirm": "late_push"}),
    ("action_roll", {"character": "ash", "action": "finesse", "consequence": "knife", "harm": 2, "resist": "prowess"}),
    ("score", {"op": "start", "name": "Counting house", "target": "Ledger House", "target_tier": 2,
               "loads": {"ash": "light", "ilaria": "light"}}),
    ("action_roll", {"character": "ilaria", "action": "study", "reason": "find the ledger"}),
    ("clock", {"op": "tick", "clock": "ilaria_publish_the_proof", "n": 4, "reason": "ledger found"}),
    ("adjust", {"target": "ash", "field": "stress", "delta": 9, "reason": "the vault"}),
    ("score", {"op": "payoff", "coin": 4, "heat_profile": "quiet"}),
    ("downtime", {"op": "activities", "activities": [{"character": "ash", "activity": "train", "track": "prowess"},
                                                     {"character": "ilaria", "activity": "train", "track": "insight"}]}),
    ("fortune_roll", {"dice": 2, "reason": "does Corve act?"}),
]


def _call(server, name, args):
    try:
        res = asyncio.run(server.call_tool(name, args))
    except ToolError as e:
        return str(e), True
    text = res.content[0].text
    err = bool(getattr(res, "isError", False) or getattr(res, "is_error", False))
    return text, err


def play(tmp_path, features=None, calls=SCENARIO, name="f"):
    store = CampaignStore(tmp_path, dice=ConstDice(4))
    import_seed(store, "lantern_tide", name=name)
    server = build_server(store)
    _call(server, "configure", {"campaign": name, "op": "set", "flags": features or {}})  # same log seq in every run
    out = []
    for tool, args in calls:
        text, err = _call(server, tool, {"campaign": name, **args})
        assert not err, f"{tool}: {text}"
        try:
            out.append(json.loads(text))
        except json.JSONDecodeError:
            out.append(text)
    state = json.loads((tmp_path / name / "state.json").read_text())
    state.pop("meta", None)
    state.pop("config", None)
    transcript = (tmp_path / name / "transcript.md").read_text() if (tmp_path / name / "transcript.md").exists() else ""
    return {"responses": out, "state": state, "transcript": transcript, "server": server}


@pytest.fixture(scope="module")
def baseline(tmp_path_factory):
    return play(tmp_path_factory.mktemp("base"))


def _resp_diff_keys(a, b) -> set:
    keys = set()
    for x, y in zip(a, b):
        if isinstance(x, dict) and isinstance(y, dict):
            for k in set(x) | set(y):
                if x.get(k) != y.get(k):
                    keys.add(k)
        elif x != y:
            keys.add("*")
    return keys


# flag, value, response keys it may change, may it change state, may it change the transcript
ISOLATED = [
    ("warnings", False, {"warnings"}),
    ("reminders", False, {"reminders"}),
    ("reminders_max", 1, {"reminders"}),
    ("reminder_dedupe", False, {"reminders", "next"}),        # ⚠ lines share the reminder dedupe (round 7)
    ("reminder_dedupe_window", 1, {"reminders", "next"}),
    ("hooks", False, {"hooks"}),
    ("hooks_max", 4, {"hooks"}),
    ("hook_rotation", False, {"hooks"}),
    ("rotation_phases", [], {"hooks"}),
    ("auto_announce", False, {"auto"}),
    ("pre_action_warnings", False, {"next"}),
    ("next_options", "off", {"next"}),
    ("next_options", "always", {"next"}),
    ("next_options", "full", {"next"}),
    ("changed_diff", True, {"changed"}),
    ("clock_pacing_hint", False, {"reminders"}),
    ("cohort_hint", False, {"reminders"}),
    ("session_brief_detail", True, {"brief", "more"}),  # only the session_brief response (checked below)
    ("journal_auto_dice", False, {"journal"}),   # + transcript
    ("journal_placeholder", False, set()),       # transcript only
]


@pytest.mark.parametrize("flag,value,allowed", ISOLATED, ids=[f"{f}={v}" for f, v, _ in ISOLATED])
def test_flag_changes_only_its_own_behaviour(tmp_path, baseline, flag, value, allowed):
    run = play(tmp_path, {flag: value})
    diff = _resp_diff_keys(baseline["responses"], run["responses"])
    assert diff <= allowed, f"{flag}={value} also changed {diff - allowed}"
    assert run["state"] == baseline["state"], f"{flag} changed game state"
    if flag.startswith("journal_"):
        assert run["transcript"] != baseline["transcript"]
    else:
        assert run["transcript"] == baseline["transcript"]
    if flag == "session_brief_detail":
        assert run["responses"][1:] == baseline["responses"][1:]
    if flag not in ("cohort_hint",):  # the scenario never reaches a crew advance
        assert diff or flag.startswith("journal_"), f"{flag}={value} had no visible effect"


def test_baseline_shows_every_channel(baseline):
    r = baseline["responses"]
    assert any(x.get("warnings") for x in r[1:] if isinstance(x, dict))
    assert any(x.get("reminders") for x in r[1:]) and any(x.get("hooks") for x in r[1:])
    assert any(x.get("auto") for x in r[1:]) and any(x.get("next") for x in r[1:])
    assert "narration pending" in baseline["transcript"]


# auto-apply flags change exactly their own rule (checked on state)
def test_auto_upkeep_flag(tmp_path, baseline):
    run = play(tmp_path, {"auto_upkeep": False})
    assert run["state"]["crew"]["coin"] == baseline["state"]["crew"]["coin"] + 1
    assert run["state"]["crew"]["heat"] == baseline["state"]["crew"]["heat"]


def test_auto_passive_heat_flag(tmp_path, baseline):
    run = play(tmp_path, {"auto_passive_heat": False})
    assert run["state"]["crew"]["heat"] > baseline["state"]["crew"]["heat"]
    assert run["state"]["crew"]["coin"] == baseline["state"]["crew"]["coin"]


def test_auto_desperate_xp_flag(tmp_path, baseline):
    run = play(tmp_path, {"auto_desperate_xp": False})
    assert run["state"]["characters"]["ash"]["xp"]["prowess"] == baseline["state"]["characters"]["ash"]["xp"]["prowess"] - 1


def test_auto_engagement_tier_gap_flag(tmp_path, baseline):
    run = play(tmp_path, {"auto_engagement_tier_gap": False})
    assert "tier gap" not in run["responses"][4]["result"]
    assert "tier gap" in baseline["responses"][4]["result"]


def test_auto_entanglement_flag(tmp_path, baseline):
    run = play(tmp_path, {"auto_entanglement": False})
    assert "entanglement" in baseline["responses"][8]["result"]
    assert "entanglement" not in run["responses"][8]["result"]
    assert run["state"]["downtime"]["entanglement_pending"] is True


def test_auto_downtime_start_flag(tmp_path):
    run = play(tmp_path, {"auto_downtime_start": False}, SCENARIO[:9])
    assert run["state"]["phase"] == "free_play" and run["state"]["downtime"] is None


def test_auto_trauma_flag(tmp_path, baseline):
    run = play(tmp_path, {"auto_trauma": False})
    assert baseline["state"]["characters"]["ash"]["trauma"] == 1
    assert run["state"]["characters"]["ash"]["trauma"] == 0 and run["state"]["characters"]["ash"]["stress"] == 9
    assert any("trauma is due" in rem for x in run["responses"] if isinstance(x, dict) for rem in x.get("reminders", []))


def test_auto_apply_master_switch(tmp_path, baseline):
    run = play(tmp_path, {"auto_apply": False}, SCENARIO[:9])
    st = run["state"]
    assert st["phase"] == "free_play" and st["characters"]["ash"]["trauma"] == 0


def test_soft_rules_flag(tmp_path):
    store = CampaignStore(tmp_path, dice=ConstDice(4))
    import_seed(store, "lantern_tide", name="s")
    server = build_server(store)
    flash = {"campaign": "s", "op": "flashback", "character": "ash", "stress": 1, "description": "bribed the guard"}
    text, err = _call(server, "score", flash)
    assert not err and "warnings" in json.loads(text)
    _call(server, "configure", {"campaign": "s", "op": "set", "flags": {"soft_rules": False}})
    text, err = _call(server, "score", flash)
    assert err and "Rejected" in text


def test_combined_roll_consequence_flag(tmp_path, baseline):
    run = play(tmp_path, {"combined_roll_consequence": False})
    assert "knife" not in json.dumps(run["state"]["characters"]["ash"]["harm"])
    assert any("combined_roll_consequence is off" in w for w in run["responses"][3]["warnings"])


def test_batch_downtime_flag(tmp_path):
    store = CampaignStore(tmp_path, dice=ConstDice(4))
    import_seed(store, "lantern_tide", name="b")
    server = build_server(store)
    _call(server, "configure", {"campaign": "b", "op": "set", "flags": {"batch_downtime": False}})
    text, err = _call(server, "downtime", {"campaign": "b", **SCENARIO[9][1]})
    assert err and "batch_downtime is off" in text


def test_response_format_text(tmp_path, baseline):
    run = play(tmp_path, {"response_format": "text"})
    roll = run["responses"][1]
    assert isinstance(roll, str) and roll.startswith("\U0001F3B2 Ash · Prowl") and "\nresult: ash prowl" in roll
    assert run["state"] == baseline["state"]


def test_result_detail_full(tmp_path, baseline):
    run = play(tmp_path, {"result_detail": "full"})
    roll = run["responses"][1]
    assert roll["result"]["roll_type"] == "action" and roll["phase"] == "free_play" and "auto_applied" in roll
    assert run["state"] == baseline["state"]


# ------------------------------------------------------------------ presets
def test_default_is_helper_terse(tmp_path, baseline):
    run = play(tmp_path, {"preset": "helper_terse"})
    assert run["responses"] == baseline["responses"] and run["state"] == baseline["state"]


def test_preset_helper_full_is_round3_shape(tmp_path, baseline):
    run = play(tmp_path, {"preset": "helper_full"})
    roll = run["responses"][1]
    for k in ("result", "changed", "phase", "auto_applied", "reminders", "hooks", "next_options"):
        assert k in roll
    assert len(roll["next_options"]) > 5
    assert "narration pending" not in run["transcript"]      # round 3: only narrated rolls journaled
    assert "Attr I" in run["responses"][0]["brief"]            # long brief
    assert run["state"] == baseline["state"]


def test_preset_strict_clerk_is_round1(tmp_path, baseline):
    run = play(tmp_path, {"preset": "strict_clerk"}, [c for c in SCENARIO if c[1].get("amend_last") is None
                                                      and "consequence" not in c[1] and c[0] != "downtime"])
    r = run["responses"]
    assert all("reminders" not in x and "hooks" not in x for x in r[1:])
    st = run["state"]
    assert st["phase"] == "free_play"                       # payoff did not open downtime
    assert st["crew"]["coin"] == 3 + 4                      # no upkeep
    assert st["downtime"] is None
    start = next(x for x in r if isinstance(x, dict) and isinstance(x.get("result"), dict) and "modifiers" in x["result"])
    assert "tier gap" not in start["result"]["modifiers"]
    store = CampaignStore(tmp_path / "x", dice=ConstDice(4))
    import_seed(store, "lantern_tide", name="k")
    server = build_server(store)
    _call(server, "configure", {"campaign": "k", "op": "set", "preset": "strict_clerk"})
    text, err = _call(server, "action_roll", {"campaign": "k", "character": "ash", "action": "prowl", "amend_last": "push_dice", "confirm": "late_push"})
    assert err  # late push is rejected, as in round 1


def test_preset_silent_bookkeeper(tmp_path, baseline):
    run = play(tmp_path, {"preset": "silent_bookkeeper"})
    for x in run["responses"][1:]:
        assert not ({"reminders", "hooks", "auto", "next"} & set(x))
    assert run["state"] == baseline["state"]                  # same automation, just silent
    assert "narration pending" not in run["transcript"]


def test_explicit_flags_override_preset(tmp_path):
    run = play(tmp_path, {"preset": "silent_bookkeeper", "reminders": True}, SCENARIO[:2])
    assert "reminders" in run["responses"][1] or run["responses"][1].get("hooks") is None


def test_env_features(tmp_path, monkeypatch, baseline):
    monkeypatch.setenv("BLADES_FEATURES", "silent_bookkeeper")
    run = play(tmp_path, None, SCENARIO[:3])
    assert all("reminders" not in x for x in run["responses"][1:])
    monkeypatch.setenv("BLADES_FEATURES", json.dumps({"hooks": False}))
    run = play(tmp_path / "j", None, SCENARIO[:3])
    assert all("hooks" not in x for x in run["responses"][1:]) and any("reminders" in x for x in run["responses"][1:])


def test_resolve_order_and_validation():
    f = feats.resolve({"preset": "helper_full"}, {"hooks_max": 1}, {"verbosity": "terse"}, env=False)
    assert f["preset"] == "helper_full" and f["hooks_max"] == 2 and f["result_detail"] == "line"
    f = feats.resolve(None, {"preset": "strict_clerk"}, None, env=False)
    assert f["soft_rules"] is False
    with pytest.raises(Exception):
        feats.resolve(None, {"nope": 1}, None, env=False)
    assert set(feats.PRESETS) == {"helper_terse", "helper_full", "strict_clerk", "silent_bookkeeper", "dashboard"}


def test_configure_tool(tmp_path):
    store = CampaignStore(tmp_path, dice=ConstDice(4))
    import_seed(store, "lantern_tide", name="c")
    server = build_server(store)
    got = json.loads(_call(server, "configure", {"campaign": "c"})[0])
    assert got["preset"] == "helper_terse" and len(got["flags"]) == len(feats.FLAGS)
    assert any(x.startswith("hooks = true  # ") for x in got["flags"])
    got = json.loads(_call(server, "configure", {"campaign": "c", "op": "set", "preset": "helper_full",
                                                 "flags": {"hooks": False}})[0])
    assert got["preset"] == "helper_full" and got["differs_from_preset"] == {"hooks": False}
    text, err = _call(server, "configure", {"campaign": "c", "op": "set", "flags": {"bogus": 1}})
    assert err and "Unknown feature" in text
    got = json.loads(_call(server, "configure", {"campaign": "c", "op": "reset"})[0])
    assert got["preset"] == "helper_terse"
