"""`lore` CLI. Usage: python -m blades_lore.cli <command> [args]   (lore dir: --dir or $LORE_DIR or ./lore)

  ingest <paths...> [--llm] [--base DIR]   deterministic parse + FTS index (+ Haiku extraction with --llm)
  who <npc> | what <thing> | where <place> | timeline <entity> | related <entity>
  search <text> | recall <text>             facts+passages | raw passages only (BM25)
  promises [who] | lies [who] | debts [who] | secrets [who]
  conflicts [--all]                         open contradictions for the GM to rule on
  scene "<who/where/what>" [--budget N]     size-capped dossier for a scene
  check "<draft>" [--llm]                   flag contradictions / unknown names in a draft reply
  add <entity> <attr> <value...> [--kind K] [--session N] [--retcon]
  pending | accept <pid...|all> | reject <pid...|all>
  link <blades state.json>                  link lore entities to blades_mcp state (read-only)
  wiki <outdir>                             render a per-entity markdown wiki
  hook inject|capture                       Claude Code hooks (read JSON on stdin)
  stats
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .store import LoreStore
from . import query as Q


def _opt(args, flag, default=None, cast=str):
    if flag in args:
        i = args.index(flag)
        v = args[i + 1]
        del args[i:i + 2]
        return cast(v)
    return default


def _flag(args, flag):
    if flag in args:
        args.remove(flag); return True
    return False


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    d = _opt(args, "--dir")
    if d:
        os.environ["LORE_DIR"] = d
    if not args or args[0] in ("-h", "--help", "help"):
        print(__doc__); return 0
    cmd, rest = args[0], args[1:]
    if cmd == "hook":
        from .hooks import main_hook
        main_hook(rest[0]); return 0
    st = LoreStore()
    text = " ".join(rest)
    out = ""
    if cmd == "ingest":
        from .ingest import deterministic, llm_extract
        llm = _flag(rest, "--llm")
        no_facts = _flag(rest, "--chunks-only")
        base = _opt(rest, "--base")
        base = Path(base) if base else None
        s = deterministic(st, rest, base=base, facts=not no_facts)
        out = json.dumps(s)
        if llm:
            out += "\n" + json.dumps(llm_extract(st, rest, base=base, log=lambda m: print(m, file=sys.stderr)))
    elif cmd in ("who", "what"):
        out = Q.who(st, text)
    elif cmd == "where":
        out = Q.where(st, text)
    elif cmd == "timeline":
        out = Q.timeline(st, text)
    elif cmd == "related":
        out = Q.related(st, text)
    elif cmd == "search":
        out = Q.search(st, text)
    elif cmd == "recall":
        out = Q.recall(st, text)
    elif cmd in ("promises", "lies", "debts", "secrets", "claims"):
        kinds = {"promises": ("promise",), "lies": ("lie",), "debts": ("debt",), "secrets": ("secret",), "claims": ("claim",)}[cmd]
        out = Q.by_kind(st, kinds, text or None)
    elif cmd == "conflicts":
        out = Q.conflicts(st, _flag(rest, "--all"))
    elif cmd == "scene":
        b = _opt(rest, "--budget", 3500, int)
        out = Q.scene(st, " ".join(rest), b)
    elif cmd == "check":
        from .check import check
        llm = _flag(rest, "--llm")
        out = check(st, " ".join(rest), llm=llm)
    elif cmd == "add":
        kind = _opt(rest, "--kind", "trait"); sess = _opt(rest, "--session", None, int); ret = _flag(rest, "--retcon")
        eid = st.resolve(rest[0]) or st.add_entity(rest[0])
        f = st.add_fact(eid, rest[1], " ".join(rest[2:]), kind=kind, session=sess, retcon=ret, origin="manual", source="manual")
        st.save_entities(); st.recompute(); st.save_facts()
        out = f"added {f['id']}" if f else "already known"
    elif cmd == "pending":
        p = st.pending()
        out = "\n".join(f"{x['pid']}: [{x['kind']}] {st.name(x['entity']) if x.get('entity') else ''} {x['value'][:160]}" for x in p) or "No pending facts."
    elif cmd == "accept":
        from .hooks import accept
        out = accept(st, rest)
    elif cmd == "reject":
        from .hooks import reject
        out = reject(st, rest)
    elif cmd == "link":
        from .bridge import link
        out = link(st, rest[0])
    elif cmd == "wiki":
        from .wiki import render
        out = f"wrote {render(st, rest[0])} pages to {rest[0]}"
    elif cmd == "stats":
        from collections import Counter
        out = json.dumps(dict(entities=len(st.entities), facts=len(st.facts), kinds=Counter(f["kind"] for f in st.facts),
                              origins=Counter(f.get("origin") for f in st.facts), status=Counter(f["status"] for f in st.facts),
                              pending=len(st.pending())), default=str)
    else:
        print(f"unknown command {cmd}\n{__doc__}"); return 2
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
