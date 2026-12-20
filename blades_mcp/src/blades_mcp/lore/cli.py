"""`lore` CLI. Usage: blades lore <command> [args]   (lore dir: --dir or $LORE_DIR or ./lore)

  ingest <paths...> [--llm] [--base DIR]   deterministic parse + FTS index (+ Haiku extraction with --llm)
  who <npc> | what <thing> | where <place> | timeline <entity> | related <entity>
  search <text> | recall <text>             facts+passages | raw passages only (BM25)
                                            (who/related/search/scene end with GM-only far facts; --no-far drops them)
  promises [who] | lies [who] | debts [who] | secrets [who]
  conflicts [--all]                         open contradictions for the GM to rule on
  scene "<who/where/what>" [--budget N]     size-capped dossier for a scene
  check "<draft>" [--llm]                   flag contradictions / unknown names in a draft reply
  add <entity> <attr> <value...> [--kind K] [--session N] [--retcon] [--source "<note>"]
  merge <from> <into> [--source ..]          <from> becomes an alias of <into> (facts move, assets follow)
  hide <entity> [--reason ..] | unhide <entity>   hidden: out of character lists (still resolves)
  retype <entity> <person|faction|place|spirit|...>   rename <entity> "<display name>"  (the id stays)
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
from .far import gm_footer as far_footer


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
    no_far = _flag(rest, "--no-far")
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
        out = Q.who(st, text) + far_footer(st, text, far=not no_far)
    elif cmd == "where":
        out = Q.where(st, text)
    elif cmd == "timeline":
        out = Q.timeline(st, text)
    elif cmd == "related":
        out = Q.related(st, text) + far_footer(st, text, far=not no_far)
    elif cmd == "search":
        out = Q.search(st, text) + far_footer(st, text, far=not no_far)
    elif cmd == "recall":
        out = Q.recall(st, text)
    elif cmd in ("promises", "lies", "debts", "secrets", "claims"):
        kinds = {"promises": ("promise",), "lies": ("lie",), "debts": ("debt",), "secrets": ("secret",), "claims": ("claim",)}[cmd]
        out = Q.by_kind(st, kinds, text or None)
    elif cmd == "conflicts":
        out = Q.conflicts(st, _flag(rest, "--all"))
    elif cmd == "scene":
        b = _opt(rest, "--budget", 3500, int)
        out = Q.scene(st, " ".join(rest), b) + far_footer(st, " ".join(rest), far=not no_far)
    elif cmd == "check":
        from .check import check
        llm = _flag(rest, "--llm")
        out = check(st, " ".join(rest), llm=llm)
    elif cmd == "add":
        kind = _opt(rest, "--kind", "trait"); sess = _opt(rest, "--session", None, int); ret = _flag(rest, "--retcon")
        source = _opt(rest, "--source", "manual")
        if len(rest) < 3:
            print("usage: add <entity> <attr> <value...> [--kind K] [--session N] [--retcon] [--source ..]"); return 2
        eid = st.resolve(rest[0]) or st.add_entity(rest[0])
        f = st.add_fact(eid, rest[1], " ".join(rest[2:]), kind=kind, session=sess, retcon=ret, origin="manual", source=source)
        st.save_entities(); st.recompute(); st.save_facts()
        out = f"added {f['id']}" if f else "already known"
    elif cmd in ("merge", "hide", "unhide", "retype", "rename"):
        source = _opt(rest, "--source", "")
        reason = _opt(rest, "--reason", "")
        need = {"merge": 2, "hide": 1, "unhide": 1, "retype": 2, "rename": 2}[cmd]
        if len(rest) < need:
            print(f"usage: {cmd} " + {"merge": "<from> <into>", "hide": "<entity> [--reason ..]", "unhide": "<entity>",
                                      "retype": "<entity> <type>", "rename": '<entity> "<display name>"'}[cmd]); return 2
        try:
            if cmd == "merge":
                r = st.merge(rest[0], rest[1], source)
                out = (f"merged {r['from']} into {r['into']}: {r['facts_moved']} facts moved"
                       + (f"; aliases added: {', '.join(r['aliases_added'])}" if r["aliases_added"] else ""))
            elif cmd in ("hide", "unhide"):
                eid = st.hide(rest[0], reason, source, hidden=cmd == "hide")
                out = f"{cmd} {eid}" + (f" ({reason})" if reason and cmd == "hide" else "")
                out = out.replace("hide ", "hidden ", 1) if cmd == "hide" else out.replace("unhide ", "unhidden ", 1)
            elif cmd == "retype":
                eid, old, new = st.retype(rest[0], rest[1], source)
                out = f"retyped {eid}: {old or '?'} -> {new}"
            else:
                eid, old, new = st.rename(rest[0], " ".join(rest[1:]), source)
                out = f"renamed {eid}: {old} -> {new} (the old name stays an alias)"
        except (KeyError, ValueError) as e:
            print(f"ERROR: {e.args[0] if e.args else e}"); return 1
        st.save_entities(); st.recompute(); st.save_facts()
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
