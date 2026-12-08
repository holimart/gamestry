import pytest

from blades_mcp.dice import Dice, FixedDice, roll_pool
from blades_mcp.errors import RuleError


def test_zero_d_rolls_two_keeps_lowest_never_crits():
    r = roll_pool(FixedDice([6, 6]), 0)
    assert r["dice"] == [6, 6] and r["result"] == 6 and r["zero_d"] and not r["crit"]
    assert r["outcome"] == "success"
    r = roll_pool(FixedDice([5, 2]), 0)
    assert r["result"] == 2 and r["outcome"] == "fail"


def test_negative_pool_is_zero_d():
    r = roll_pool(FixedDice([4, 5]), -2)
    assert r["zero_d"] and r["result"] == 4 and r["outcome"] == "partial"


def test_highest_die_and_crit():
    assert roll_pool(FixedDice([1, 4, 3]), 3)["outcome"] == "partial"
    assert roll_pool(FixedDice([6, 1]), 2)["outcome"] == "success"
    r = roll_pool(FixedDice([6, 6, 1]), 3)
    assert r["crit"] and r["outcome"] == "crit"
    assert roll_pool(FixedDice([3]), 1)["outcome"] == "fail"


def test_manual_dice_validation():
    d = Dice(seed=0)
    assert roll_pool(d, 2, manual=[2, 5])["result"] == 5
    with pytest.raises(RuleError, match="expected 2 dice"):
        roll_pool(d, 0, manual=[3])
    with pytest.raises(RuleError, match="1-6"):
        roll_pool(d, 1, manual=[7])


def test_seeded_rng_reproducible():
    a = [roll_pool(Dice(seed=42), 3)["dice"] for _ in range(1)]
    b = [roll_pool(Dice(seed=42), 3)["dice"] for _ in range(1)]
    assert a == b
