"""Create a campaign from a JSON seed (e.g. seeds/lantern_tide.json)."""
from __future__ import annotations

import json
from pathlib import Path

from .errors import RuleError
from .export import render_status
from .store import CampaignStore

SEEDS_DIR = Path(__file__).resolve().parents[2] / "seeds"


def seed_path(seed: str) -> Path:
    p = Path(seed)
    if p.suffix == ".json" and p.exists():
        return p
    p = SEEDS_DIR / f"{seed}.json"
    if not p.exists():
        avail = sorted(x.stem for x in SEEDS_DIR.glob("*.json"))  # raw-io: seed files
        raise RuleError(f"No seed '{seed}'. Available seeds: {avail}.", rule="import")
    return p


def import_seed(store: CampaignStore, seed: str, name: str | None = None, overwrite: bool = False) -> dict:
    p = seed_path(seed)
    state = json.loads(p.read_text(encoding="utf-8"))  # raw-io: seed file (package data)
    name = name or state.get("meta", {}).get("campaign") or p.stem
    state.setdefault("meta", {}).setdefault("seed", p.stem)
    store.create(name, state, overwrite=overwrite, reason=f"imported from {p.name}")
    return {"campaign": name, "seed": str(p), "state_path": str(store.state_path(name))}


def export_markdown(store: CampaignStore, name: str) -> dict:
    state = store.load(name)
    md = render_status(state)
    out = store.dir(name) / "status.md"
    store.space(name).write_text("status.md", md)
    return {"path": str(out), "markdown": md}
