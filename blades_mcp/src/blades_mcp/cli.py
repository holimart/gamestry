"""Command line: serve the MCP server, import a seed, export markdown.

    blades-mcp serve [--campaigns-dir DIR] [--http [--host 127.0.0.1] [--port 8771]]
    blades-mcp service [--port 8771] [--dashboard-port 8777] [--dev]   (voice table game service: gameservice.py)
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
    srv = sub.add_parser("serve")
    srv.add_argument("--http", action="store_true", help="streamable HTTP at /mcp instead of stdio")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=8771)
    sub.add_parser("service", add_help=False)
    imp = sub.add_parser("import")
    imp.add_argument("seed")
    imp.add_argument("--name")
    imp.add_argument("--overwrite", action="store_true")
    exp = sub.add_parser("export")
    exp.add_argument("campaign")
    args, rest = ap.parse_known_args(argv)
    if args.cmd == "service":
        if args.campaigns_dir:
            os.environ["BLADES_CAMPAIGNS_DIR"] = os.path.abspath(args.campaigns_dir)
        from .gameservice import main as service_main

        raise SystemExit(service_main(rest))
    if rest:
        ap.error(f"unrecognized arguments: {' '.join(rest)}")
    if args.campaigns_dir:
        os.environ["BLADES_CAMPAIGNS_DIR"] = os.path.abspath(args.campaigns_dir)

    from .store import CampaignStore

    if args.cmd in (None, "serve"):
        from .server import build_server

        if getattr(args, "http", False):
            build_server().run("streamable-http", host=args.host, port=args.port)
        else:
            # a play launch (BLADES_PLAY=1, e.g. the MCP server started by a `just play` session): the roll guard
            # inside the tools reads the Claude Code transcript the table's hooks last saw
            source = None
            if os.environ.get("BLADES_PLAY", "") not in ("", "0", "false", "no"):
                from .playerturns import ClaudeTranscriptSource
                from .server import _dice

                store = CampaignStore(dice=_dice())

                def campaign_of():
                    names = store.list()
                    return os.environ.get("BLADES_CAMPAIGN") or (names[0] if len(names) == 1 else None)
                source = ClaudeTranscriptSource(store, campaign_of)
                build_server(store, player_source=source).run("stdio")
                return
            build_server().run("stdio")
    elif args.cmd == "import":
        from .importer import import_seed

        print(json.dumps(import_seed(CampaignStore(), args.seed, args.name, args.overwrite), indent=2))
    elif args.cmd == "export":
        from .importer import export_markdown

        print(export_markdown(CampaignStore(), args.campaign)["path"])


if __name__ == "__main__":
    main()
