"""Keep-what-works baseline (voice table P0). These pin today's Claude Code play so later work (voice table, storage
refactor) cannot change it unnoticed. Already pinned elsewhere and not repeated here:
  roll guard blocks an unpicked roll         test_round15.test_roll_guard_blocks_unpicked_roll / _warn_and_off
  a dev session (BLADES_PLAY unset) saves nothing   test_round15.test_dev_session_saves_nothing
Golden files: tests/data/golden_scene/. Regenerate only on purpose: BLADES_UPDATE_GOLDEN=1 pytest tests/test_baseline.py
"""
import json
import os
import re
import sys
from pathlib import Path

import pytest

from blades_mcp import bcli, cchooks
from blades_mcp.canon import NarrationLog
from blades_mcp.dice import Dice
from blades_mcp.importer import import_seed
from blades_mcp.store import CampaignStore
from test_round11 import _clean_env
from test_round14 import ev_asst, ev_user, write_jsonl

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parent
GOLDEN = Path(__file__).parent / "data" / "golden_scene"


@pytest.fixture
def camp(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.setenv("BLADES_CAMPAIGNS_DIR", str(tmp_path / "table" / "campaigns"))
    monkeypatch.setenv("BLADES_CAMPAIGN", "lt")
    store = CampaignStore(tmp_path / "table" / "campaigns", dice=Dice(seed=3))
    import_seed(store, "lantern_tide", name="lt")
    return store


def cli(store, *args):
    return bcli.run(["-c", "lt", *args], store=store)


# ------------------------------------------------------------------ launch env
def _recipe(text: str, name: str) -> str:
    m = re.search(rf"^{name}[^\n]*:\n((?:    [^\n]*\n)+)", text, re.M)
    assert m, name
    return m.group(1)


def test_play_and_resume_launch_with_blades_play():
    pj = (ROOT / "harness" / "play.just").read_text()
    play = _recipe(pj, "play")
    assert "BLADES_PLAY=1 claude" in play and "dashboard" in play
    resume = _recipe(pj, "resume sid")
    assert "resume.sh" in resume
    sh = (ROOT / "harness" / "resume.sh").read_text()
    last = [l for l in sh.splitlines() if l.strip() and not l.startswith("#")][-1]
    assert last.startswith('BLADES_PLAY=1 claude "${args[@]}"'), last


def test_table_justfile_and_hooks_unchanged_shape():
    jf = (REPO / "table" / "justfile").read_text()
    for part in ("play.just", "extras.just", "lore.just"):
        assert f"blades_mcp/harness/{part}" in jf
    s = json.loads((REPO / "table" / ".claude" / "settings.json").read_text())
    kinds = {h["command"].rsplit(" ", 1)[-1] for ev in s["hooks"].values() for m in ev for h in m["hooks"]}
    assert kinds == {"session_start", "prompt_lite", "pre_bash", "post_write", "post_bash", "stop", "precompact"}
    assert s["env"]["BLADES_CLI_PREFIX"] == "just"
    # the developer CLAUDE.md at the repo root never reaches the GM
    assert any(p.endswith("/gamestry/CLAUDE.md") for p in s.get("claudeMdExcludes", []))


def test_gm_rules_generated_files_do_not_drift():
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import gen_rules
    finally:
        sys.path.pop(0)
    assert gen_rules.drift() == [], "run `just gen-rules` in blades_mcp/"
    t = gen_rules.targets()
    claude = t[REPO / "table" / "CLAUDE.md"]
    agents = t[REPO / "table" / "AGENTS.md"]
    assert "just recall" in claude and "blades_" not in claude and "@@" not in claude
    assert "blades_recall" in agents and "just recall" not in agents and "@@" not in agents
    assert "blades_scene" in agents and "media:" in agents
    cfg = json.loads(t[ROOT / "voice" / "config" / "opencode.base.json"])
    assert cfg["default_agent"] == "gm" and "AGENTS.md" in cfg["agent"]["gm"]["prompt"]
    assert len(cfg["agent"]["gm"]["prompt"]) < 400  # opencode loads table/AGENTS.md itself: no second copy
    with pytest.raises(ValueError):
        gen_rules.render("@@claude\nx\n", "claude")


# ------------------------------------------------------------------ CLI golden dice lines
GOLDEN_DICE = [
    (["roll", "ash", "prowl", "--pos", "risky", "--dice", "4,2,6"],
     "🎲 Ash · Prowl 3d (risky/standard) [4,2,6] → 6 success"),
    (["fortune", "2", "does", "the", "guard", "notice", "--dice", "3,5"], "🎲 Fortune 2d [3,5] → 5"),
    (["roll", "ash", "survey", "--pos", "controlled", "--eff", "great", "--dice", "6,6"],
     "🎲 Ash · Survey 2d (controlled/extreme) [6,6] → 6 critical success"),
]


def _dice_line(out: str) -> str:
    return next(l for l in out.splitlines() if l.lstrip("*_> ").startswith("🎲"))


@pytest.mark.parametrize("args,line", GOLDEN_DICE)
def test_cli_golden_dice_lines(camp, args, line):
    code, out = cli(camp, *args)
    assert code == 0, out
    assert _dice_line(out) == line


# ------------------------------------------------------------------ scripted scene byte golden
ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?")


def normalise(text: str, tmp: Path) -> str:
    text = text.replace(str(tmp), "<TMP>")
    text = ISO.sub("<TS>", text)
    text = re.sub(r'"(h|prev)": "[0-9a-f]+"', r'"\1": "<H>"', text)
    return text


def play_scene(tmp_path: Path, store: CampaignStore) -> dict[str, str]:
    """A small scene the Claude Code way: hooks capture the prompt, `just` commands roll, the Stop hook captures the
    reply. Returns the normalised bytes of state.json, log.jsonl and narration.jsonl."""
    NarrationLog(store.dir("lt")).init()
    prompt = "Ash sneaks along the roof to the skylight. Prowl, roll it."
    reply = ("Rain hisses on the slates. Ash keeps low along the ridge, and the skylight's brass catch glints.\n\n"
             "🎲 Ash · Prowl 3d (risky/standard) [5,3,1] → 5 partial success\n\nWhat does Ash do?")
    evs = [ev_user(prompt, "u1", "2026-12-16T10:01:00Z", pid="p1"),
           ev_asst([{"type": "text", "text": reply}], "a1", "2026-12-16T10:01:30Z")]
    path = str(write_jsonl(tmp_path / "s.jsonl", evs))
    base = {"session_id": "S1", "transcript_path": path}
    cchooks.handle("prompt_lite", {**base, "prompt": prompt, "prompt_id": "p1", "hook_event_name": "UserPromptSubmit"})
    steps = [
        ["roll", "ash", "prowl", "--pos", "risky", "--dice", "5,3,1", "--narr",
         "Rain hisses on the slates. Ash keeps low along the ridge."],
        ["clock", "tick", "Ledger House falls", "1"],
        ["note", "npc", "Brannock Hale", "watchman with a bad knee"],
        ["fortune", "1", "is", "the", "skylight", "latched", "--dice", "4"],
        ["journal", "The skylight's catch is old brass, green with the damp.", "--title", "Rooftop"],
    ]
    for s in steps:
        code, out = cli(store, *s)
        assert code == 0, (s, out)
    cchooks.handle("stop", {**base, "hook_event_name": "Stop"})
    d = store.dir("lt")
    return {name: normalise((d / rel).read_text(encoding="utf-8"), tmp_path)
            for name, rel in (("state.json", "state.json"), ("log.jsonl", "log.jsonl"),
                              ("narration.jsonl", "narration/narration.jsonl"))}


def test_scripted_scene_bytes_match_golden(tmp_path, camp):
    got = play_scene(tmp_path, camp)
    assert '"speaker": "player"' in got["narration.jsonl"] and '"speaker": "gm"' in got["narration.jsonl"]
    if os.environ.get("BLADES_UPDATE_GOLDEN"):
        GOLDEN.mkdir(parents=True, exist_ok=True)
        for name, text in got.items():
            (GOLDEN / name).write_text(text, encoding="utf-8")
    for name, text in got.items():
        want = (GOLDEN / name).read_text(encoding="utf-8")
        assert text == want, f"{name} differs from the golden (storage/format change?)"
