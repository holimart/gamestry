"""Scaffold a play directory for interactive Claude Code play.

    python -m blades_mcp.table <dir> [--seed lantern_tide | --from-campaign PATH] [--name NAME] [--force]
    just new-table <dir> [...]

Copies blades_mcp/play/ (CLAUDE.md, justfile, .claude/settings.json with hooks + permissions, the blades-gm skill),
fills in the table path and campaign name, and creates <dir>/campaigns/<name> from a seed or an existing campaign.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[2] / "play"


def new_table(target: str | Path, seed: str | None = "lantern_tide", from_campaign: str | None = None,
              name: str | None = None, force: bool = False) -> dict:
    target = Path(target).resolve()
    if target.exists() and any(target.iterdir()) and not force:  # raw-io: table scaffold
        raise SystemExit(f"{target} is not empty (use --force)")
    target.mkdir(parents=True, exist_ok=True)  # raw-io: table scaffold
    shutil.copytree(TEMPLATE, target, dirs_exist_ok=True)  # raw-io: table scaffold (template)
    camp_root = target / "campaigns"
    camp_root.mkdir(exist_ok=True)  # raw-io: table scaffold
    if from_campaign:
        src = Path(from_campaign).resolve()
        name = name or src.name
        from .storage import copy_campaign, space_for_dir, storage_kind

        if storage_kind() == "files":
            shutil.copytree(src, camp_root / name, dirs_exist_ok=force,  # raw-io: files backend: copy the campaign dir as is
                            ignore=shutil.ignore_patterns("snapshots", "hook_state.json", "recent.json"))
        else:  # D10: copy the campaign between stores (media bytes stay files)
            copy_campaign(space_for_dir(src), space_for_dir(camp_root / name),
                          skip=("snapshots/", "hook_state.json", "recent.json"))
            if (src / "media").is_dir():  # raw-io: media bytes
                shutil.copytree(src / "media", camp_root / name / "media", dirs_exist_ok=True)  # raw-io: media bytes
    else:
        from .importer import import_seed
        from .store import CampaignStore

        name = name or seed
        import_seed(CampaignStore(camp_root), seed, name, overwrite=force)
    # round 14: every new table gets a narration log, so the hooks capture play from the first prompt
    from .canon.log import NarrationLog

    NarrationLog(camp_root / name).init()
    sp = target / ".claude" / "settings.json"
    sp.write_text(sp.read_text(encoding="utf-8").replace("{{TABLE_DIR}}", str(target)).replace("{{CAMPAIGN}}", name),  # raw-io: table settings
                  encoding="utf-8")
    return {"dir": str(target), "campaign": name}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="new-table")
    ap.add_argument("dir")
    ap.add_argument("--seed", default="lantern_tide")
    ap.add_argument("--from-campaign")
    ap.add_argument("--name")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(sys.argv[1:] if argv is None else argv)
    r = new_table(a.dir, a.seed, a.from_campaign, a.name, a.force)
    print(f"table ready: {r['dir']} (campaign {r['campaign']}). cd there and run `claude` "
          "(or `just play` = dashboard in the background + claude).")
    print("dashboard: run `just dashboard` in a second terminal and open http://127.0.0.1:8777")


if __name__ == "__main__":
    main()
