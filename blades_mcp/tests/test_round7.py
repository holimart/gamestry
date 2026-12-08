"""Round 7: fixes from the live CLI runs (G1/G2)."""
import json
import re
from pathlib import Path

import pytest

from blades_mcp import bcli
from blades_mcp.dice import Dice, FixedDice
from blades_mcp.errors import RuleError
from blades_mcp.importer import import_seed
from blades_mcp.store import CampaignStore
from conftest import fixed

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def cli(tmp_path, monkeypatch):
    monkeypatch.delenv("BLADES_CLI_PREFIX", raising=False)
    store = CampaignStore(tmp_path, dice=Dice(seed=3))
    import_seed(store, "lantern_tide", name="r")

    def run(*argv):
        return bcli.run(list(argv), store=store)
    run.store = store
    run.state = lambda: json.loads((tmp_path / "r" / "state.json").read_text())
    run.transcript = lambda: (tmp_path / "r" / "transcript.md").read_text()
    return run


# 1. advance session_end: every form the model tried
@pytest.mark.parametrize("argv,ash,ilaria,crew", [
    (["--xp", "ash=prowess:2", "--xp", "ilaria=insight:2", "--crew-xp", "2"], ("prowess", 2), ("insight", 3), 4),
    (["--characters-xp", '{"ash":{"prowess":2},"ilaria":{"insight":2}}', "--crew-xp=2"], ("prowess", 2), ("insight", 3), 4),
    (["--characters-xp", '{"ash":{"track":"prowess","xp":2},"ilaria":{"track":"insight","xp":2}}', "crew_xp=2"],
     ("prowess", 2), ("insight", 3), 4),
    (["characters_xp=" + '{"ash":{"prowess":2}}', "crew_xp=1"], ("prowess", 2), ("insight", 1), 3),
    (["--xp", "ash=prowess:1+insight:1"], ("insight", 1), ("insight", 1), 2),
])
def test_session_end_forms(cli, argv, ash, ilaria, crew):
    cli("configure", "--set", "session_end_gate=false")  # parsing only; the gate has its own tests
    code, text = cli("advance", "session_end", *argv, "--waive", "threads,missed_xp")
    assert code == 0, text
    st = cli.state()
    assert st["characters"]["ash"]["xp"][ash[0]] == ash[1]
    assert st["characters"]["ilaria"]["xp"][ilaria[0]] == ilaria[1]
    assert st["crew"]["xp"] == crew
    assert "not a standard session trigger" not in text


def test_double_session_end_needs_force(cli):
    assert cli("advance", "session_end", "--crew-xp", "1", "--waive", "threads")[0] == 0
    code, text = cli("advance", "session_end", "--crew-xp", "1")
    assert code == 1 and "already closed" in text and "--force" in text
    assert cli.state()["crew"]["xp"] == 3
    code, text = cli("advance", "session_end", "--crew-xp", "1", "--force")
    assert code == 0 and cli.state()["crew"]["xp"] == 4
    cli("roll", "ash", "prowl", "--narr", "Ash goes over the roof, quick and quiet, as the bells ring.")  # no guard
    assert cli("advance", "session_end", "--waive", "threads,missed_xp")[0] == 0


def test_parse_error_prints_usage_and_examples(cli):
    code, text = cli("advance", "session_end", "--xp", "ash")
    assert code == 2 and "usage: blades advance" in text and text.count("e.g. blades") == 2
    code, text = cli("roll", "ash", "prowl", "--nope", "1")
    assert "usage: blades roll" in text


@pytest.mark.parametrize("cmd", [c for c in bcli.USAGE])
def test_every_subcommand_has_help(cli, cmd):
    code, text = cli(cmd, "--help")
    assert code == 0 and text.startswith(f"usage: blades {cmd.split()[0]}") and text.count("e.g.") == 2


# 2. cheat-sheet commands all exist as just recipes
def test_cheatsheet_commands_are_recipes():
    recipes = set(re.findall(r"^([a-z_]+)(?: \*args)?:", (ROOT / "harness" / "play.just").read_text(), re.M))
    for cmd in bcli.COMMANDS:
        assert cmd in recipes, f"just {cmd} missing"
    # optional add-ons (round 11: lore) live in their own importable just files
    for extra in ("extras.just", "lore.just"):
        recipes |= set(re.findall(r"^([a-z_]+)(?: \*args)?:", (ROOT / "harness" / extra).read_text(), re.M))
        assert re.search(rf"\b{cmd}\b", bcli.HELP), f"{cmd} not in the cheat-sheet"
    for word in re.findall(r"^(?:[A-Z]+\s+)?([a-z]+) ", bcli.HELP, re.M):
        if word in ("blades", "options", "one", "output", "dice", "prose"):
            continue
        assert word in recipes, f"cheat-sheet command '{word}' has no recipe"


# 3. placeholder spelled for the interface
def test_placeholder_matches_interface(cli, monkeypatch):
    code, text = cli("fortune", "1", "rain")
    n = text.split("journal: log #")[1].split()[0]
    assert f'blades journal fill {n} "..."' in cli.transcript()
    monkeypatch.setenv("BLADES_CLI_PREFIX", "just")
    code, text = cli("fortune", "1", "wind")
    n = text.split("journal: log #")[1].split()[0]
    assert f'just journal fill {n} "..."' in cli.transcript()
    assert "-> just consequence add ash" in cli("roll", "ash", "prowl", "--dice", "4,2,1")[1]
    from blades_mcp.server import placeholder_text
    assert "mcp__blades__journal(op='fill', log_ref=7" in placeholder_text(7)


# 5. undo strikes the undone entries
def test_undo_strikes_journal(cli):
    cli("roll", "ash", "prowl", "--narr", "Ash goes over the roof.")
    code, text = cli("undo")
    assert code == 0 and "struck 1 journal entry" in text and "{" not in text.split("\n")[0]
    tr = cli.transcript()
    assert "### ~~ash: prowl~~ <sub>(log #1, free_play; undone)</sub>" in tr and "> ~~\U0001F3B2 ash prowl" in tr
    code, text = cli("fortune", "1", "rain")
    cli("undo")
    assert "narration pending" not in cli.transcript()
    assert "lint: r OK" in cli("lint", "--fix")[1] or "pending" not in cli("lint")[1]


# 6. pending choices can be cancelled; adjust allowlist is wider
def test_cancel_pending_and_adjust(cli):
    st_path = cli.store.state_path("r")
    st = cli.state()
    st["characters"]["ash"]["pending"] = [{"type": "trauma", "options": ["Cold"]}, {"type": "overindulge", "options": []}]
    st_path.write_text(json.dumps(st, indent=2))
    code, text = cli("advance", "choose", "ash", "--cancel", "overindulge")
    assert code == 0 and [p["type"] for p in cli.state()["characters"]["ash"]["pending"]] == ["trauma"]
    code, text = cli("advance", "choose", "ash", "--cancel")
    assert code == 0 and cli.state()["characters"]["ash"]["pending"] == []
    assert cli("advance", "choose", "ash", "--cancel")[0] == 1
    st = cli.state()
    st["characters"]["ash"]["pending"] = [{"type": "trauma", "options": ["Cold"]}]
    st_path.write_text(json.dumps(st, indent=2))
    assert cli("adjust", "ash", "pending", "=clear", "undo", "left", "it")[0] == 0
    assert cli.state()["characters"]["ash"]["pending"] == []
    assert cli("adjust", "ash", "armor.special_used", "=false", "GM", "ruling")[0] == 0
    assert cli.state()["characters"]["ash"]["armor"]["special_used"] is False
    code, text = cli("adjust", "ash", "healing", "+9", "rest")
    assert code == 0 and cli.state()["characters"]["ash"]["healing"] == 4 and "clamped" in text
    code, text = cli("adjust", "ash", "nonsense.field", "+1", "x")
    assert code == 1 and "no field" in text
    log = [json.loads(l) for l in cli.store.log_path("r").read_text().splitlines()]
    assert any(e.get("type") == "pending_cancelled" for e in log) and any(e.get("field") == "pending" for e in log)


# 7. late push paid with special armor
def test_amend_push_with_special_armor(eng):
    eng.start_score("job", manual=[4])
    fixed(eng, 2, 2, 1).action_roll("ash", "prowl")
    stress = eng.char("ash")["stress"]
    r = fixed(eng, 5).amend_last_roll("push_dice", push_with_special_armor=True, confirm="late_push")
    assert eng.char("ash")["stress"] == stress and r["stress"] is None
    assert eng.char("ash")["armor"]["special_used"] and r["outcome"] == "partial"


# 8. ⚠ lines deduped; rotation only in downtime, at most once per 5
def test_warning_lines_deduped(cli):
    st = cli.state()
    st["characters"]["ash"]["stress"] = 8
    cli.store.state_path("r").write_text(json.dumps(st, indent=2))
    outs = [cli("clock", "tick", "Ledger House falls", "0")[1] for _ in range(4)]
    assert sum(o.count("⚠ Ash 8/9") for o in outs) == 1


def test_rotation_downtime_only_and_throttled(cli):
    free = [cli("fortune", "1", "x")[1] for _ in range(4)]
    assert not any("[rotate" in o for o in free)
    cli("downtime", "start")
    dt = [cli("fortune", "1", "x")[1] for _ in range(10)]
    hits = [i for i, o in enumerate(dt) if "[rotate" in o]
    assert hits and all(b - a >= 5 for a, b in zip(hits, hits[1:]))


# 9. long_term_project without action
def test_ltp_defaults_action(eng):
    eng.start_downtime(upkeep=False)
    r = fixed(eng, 4, 4, 4).downtime_activity("ilaria", "long_term_project", clock="ilaria_publish_the_proof")
    assert r["roll"]["dice"]
    assert any("without action" in w and "study" in w for w in eng.warnings)
    eng.cfg["strict"] = True
    with pytest.raises(RuleError):
        eng.downtime_activity("ash", "long_term_project", clock="ilaria_publish_the_proof")


def test_ltp_in_batch_without_action(cli):
    cli("downtime", "start")
    code, text = cli("downtime", "batch", '[{"character":"ilaria","activity":"long_term_project","clock":"Ilaria: Publish the proof"}]')
    assert code == 0 and "without action" in text
