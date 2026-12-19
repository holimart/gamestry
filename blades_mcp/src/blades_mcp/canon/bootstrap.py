"""`narr bootstrap`: migrate an existing table to the narration log in one step.

    narr bootstrap <source[@since[..until]]> ... [--retcons FILE] [--ledger FILE] [--llm] [--model haiku]

Each source (Claude Code session JSONL, chat .md, .txt) becomes its own narration session, in the order given;
`@since..until` limits a JSONL to an ISO time range (e.g. file.jsonl@2026-12-06T16:20..2026-12-06T21:30).
Then: build the index, render sessions/*.md, link the blades state into the fact store, append the known retcons
(JSON list of {"wrong", "right", "ref"?}), seed open business (JSON list of {"text", "who", "kind", "ref"?, "settled"?})
and optionally run the LLM extraction (dossiers + ledger). Safe to re-run: imports dedupe, retcons dedupe.
"""
from __future__ import annotations

import json
from pathlib import Path

from .importers import import_file
from .index import Index
from .log import render_all
from .ops import Canon


def parse_source(s: str) -> tuple[str, str | None, str | None]:
    if "@" not in s:
        return s, None, None
    path, rng = s.rsplit("@", 1)
    since, _, until = rng.partition("..")
    return path, since or None, until or None


def bootstrap(c: Canon, args: list[str], table_dir=None) -> str:
    from .cli import _flag, _opt

    retcons = _opt(args, "--retcons")
    ledger = _opt(args, "--ledger")
    llm = _flag(args, "--llm")
    model = _opt(args, "--model", "haiku")
    out = []
    c.log.init()
    for s in args:
        path, since, until = parse_source(s)
        if not Path(path).exists():
            out.append(f"skip {path}: not found")
            continue
        r = import_file(c.log, path, since=since, until=until)
        out.append(f"import {Path(path).name}{' ' + since if since else ''}{'..' + until if until else ''}: "
                   f"+{r['added']} ({r['first'] or '-'}..{r['last'] or '-'}), {r['skipped']} already there")
    r = Index(c.log).ensure()
    out.append(f"index: +{r['indexed_paragraphs']} paragraphs")
    c.lore_store()
    if retcons:
        items = json.loads(Path(retcons).read_text(encoding="utf-8"))  # raw-io: import file
        n = 0
        for it in items:
            try:
                refs = it.get("ref")
                c.retcon(it["wrong"], it["right"], refs=[refs] if isinstance(refs, str) else refs)
                n += 1
            except ValueError:
                pass
        out.append(f"retcons: +{n} of {len(items)}")
    if ledger:
        items = json.loads(Path(ledger).read_text(encoding="utf-8"))  # raw-io: import file
        n = 0
        for it in items:
            ref = it.get("ref")
            added = c.ledger.add(it["text"], who=it.get("who", ""), kind=it.get("kind", "other"),
                                 refs=[ref] if isinstance(ref, str) else (ref or []), origin="bootstrap")
            if added:
                n += 1
                if it.get("settled"):
                    c.ledger.settle(added["lid"], it["settled"], refs=it.get("settled_refs") or [])
        out.append(f"ledger: +{n} of {len(items)}")
    c.sync_retcons_to_lore()
    if llm:
        r = c.extract(model=model)
        out.append(f"llm extraction: {r['facts']} facts, {r['ledger']} ledger items, ${r['cost']:.3f}, "
                   f"{r['errors']} errors")
        r = c.reconcile_ledger(model=model)
        out.append(f"ledger reconcile: {r['settled']} of {r['checked']} closed (${r['cost']:.3f})")
    ps = render_all(c.log)
    out.append(f"rendered {len(ps)} session file(s) in {c.log.dir / 'sessions'}")
    probs = c.log.verify()
    out.append("verify: OK" if not probs else "verify: " + "; ".join(probs[:3]))
    return "\n".join(out)
