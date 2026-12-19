"""Loads the JSON game data (rules config, playbooks, crews, entanglements)."""
from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"


@lru_cache(maxsize=None)
def _load(name: str) -> dict:
    with open(DATA_DIR / f"{name}.json", encoding="utf-8") as f:  # raw-io: package data
        return json.load(f)  # raw-io: package data


def load(name: str) -> dict:
    """Return a deep copy of data/<name>.json (callers may mutate)."""
    return copy.deepcopy(_load(name))


def rules_config(overrides: dict | None = None) -> dict:
    cfg = {k: v for k, v in load("rules").items() if not k.startswith("_")}
    if overrides:
        cfg.update(overrides)
    return cfg
