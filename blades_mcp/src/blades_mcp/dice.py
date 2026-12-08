"""Dice: injectable RNG, real randomness, or manual (physical) dice.

All rolls go through ``roll_pool``. A pool of 0 or less rolls 2d and keeps the
lowest (and can never crit). Otherwise the highest die counts and two or more
6s is a critical.
"""
from __future__ import annotations

import random
from typing import Iterable, Sequence

from .errors import RuleError


class Dice:
    """Wraps a ``random.Random``. Pass ``seed`` for reproducible tests."""

    def __init__(self, seed: int | None = None, rng: random.Random | None = None):
        if rng is not None:
            self.rng = rng
        elif seed is not None:
            self.rng = random.Random(seed)
        else:
            self.rng = random.SystemRandom()

    def d6(self, n: int) -> list[int]:
        return [self.rng.randint(1, 6) for _ in range(n)]


class FixedDice(Dice):
    """Returns preset values in order (for tests). Raises when exhausted."""

    def __init__(self, values: Iterable[int]):
        self.values = list(values)

    def d6(self, n: int) -> list[int]:
        if len(self.values) < n:
            raise RuntimeError(f"FixedDice exhausted: need {n}, have {self.values}")
        out, self.values = self.values[:n], self.values[n:]
        return out


def outcome_of(result: int, crit: bool) -> str:
    if crit:
        return "crit"
    if result == 6:
        return "success"
    if result >= 4:
        return "partial"
    return "fail"


def dice_needed(pool: int) -> int:
    return 2 if pool <= 0 else pool


def roll_pool(dice: Dice, pool: int, manual: Sequence[int] | None = None) -> dict:
    """Roll ``pool`` d6. ``manual`` supplies the physical dice instead.

    Returns dict(pool, dice, zero_d, result, crit, outcome, manual).
    """
    zero = pool <= 0
    count = dice_needed(pool)
    if manual is not None:
        vals = [int(v) for v in manual]
        if len(vals) != count:
            why = "a 0d (or negative) pool rolls 2 dice and keeps the lowest" if zero else f"the pool is {pool}d"
            raise RuleError(f"Manual dice: expected {count} dice, got {len(vals)} ({why}).", rule="dice")
        if any(v < 1 or v > 6 for v in vals):
            raise RuleError("Manual dice must be d6 values 1-6.", rule="dice")
    else:
        vals = dice.d6(count)
    if zero:
        result, crit = min(vals), False
    else:
        result, crit = max(vals), vals.count(6) >= 2
    return {
        "pool": pool,
        "dice": vals,
        "zero_d": zero,
        "result": result,
        "crit": crit,
        "outcome": outcome_of(result, crit),
        "manual": manual is not None,
    }
