"""Command line: serve the MCP server, import a seed, export markdown.

    blades-mcp serve [--campaigns-dir DIR]
    blades-mcp import lantern_tide [--name NAME] [--overwrite]
    blades-mcp export lantern_tide
"""
from __future__ import annotations

import argparse
import json
import os


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="blades-mcp")
    ap.add_argument("--campaigns-dir", help="campaign data dir (default: $BLADES_CAMPAIGNS_DIR or blades_mcp/campaigns)")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("serve")
    imp = sub.add_parser("import")
    imp.add_argument("seed")
    imp.add_argument("--name")
    imp.add_argument("--overwrite", action="store_true")
    exp = sub.add_parser("export")
    exp.add_argument("campaign")
    args = ap.parse_args(argv)
    if args.campaigns_dir:
        os.environ["BLADES_CAMPAIGNS_DIR"] = os.path.abspath(args.campaigns_dir)

    from .store import CampaignStore

    if args.cmd in (None, "serve"):
        from .server import build_server

        build_server().run("stdio")
    elif args.cmd == "import":
        from .importer import import_seed

        print(json.dumps(import_seed(CampaignStore(), args.seed, args.name, args.overwrite), indent=2))
    elif args.cmd == "export":
        from .importer import export_markdown

        print(export_markdown(CampaignStore(), args.campaign)["path"])


if __name__ == "__main__":
    main()
