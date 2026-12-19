import copy
import json
from pathlib import Path

import pytest

from blades_mcp.dice import Dice, FixedDice
from blades_mcp.engine import Engine

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _play_session(monkeypatch):
    """Hooks save the story only in a play launch (just play / just resume set BLADES_PLAY=1)."""
    monkeypatch.setenv("BLADES_PLAY", "1")
SEED = ROOT / "seeds" / "lantern_tide.json"
STATUS_MD = ROOT.parent / "status.md"


@pytest.fixture
def seed_state():
    return json.loads(SEED.read_text(encoding="utf-8"))


@pytest.fixture
def eng(seed_state):
    """Engine over a fresh copy of the lantern_tide seed, with a seeded RNG."""
    return Engine(copy.deepcopy(seed_state), Dice(seed=1))


def fixed(eng, *vals):
    eng.dice = FixedDice(vals)
    return eng
