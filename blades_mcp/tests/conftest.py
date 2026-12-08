import copy
import json
from pathlib import Path

import pytest

from blades_mcp.dice import Dice, FixedDice
from blades_mcp.engine import Engine

ROOT = Path(__file__).resolve().parents[1]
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
