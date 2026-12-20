"""Canon commands (`blades <cmd>` / `just <cmd>`; or python -m blades_mcp.canon.cli --dir <campaign dir> <cmd>).

NARRATION (the append-only source log)
  narr init                                   create campaigns/<c>/narration/ (switches capture on for this table)
  narr import <file.jsonl|.md|.txt> [--session N] [--since ISO] [--until ISO] [--lines A:B] [--turns A:B]
                                              [--speaker gm]   (re-import is a no-op: dedupe by key/content hash)
  narr show <id> [--before N] [--after N]     an entry with its neighbours (and the corrections pointing at it)
  narr list [--session N] [--tail 20]         narr sessions        narr stats
  narr add <player|gm|system> "<text>"        a manual entry (e.g. from a table without hooks)
  narr verify                                 hash chain / tamper check     narr reindex     narr render
  narr ooc <id|sN.tA-B>... [--reason ..]      mark entries out of character (kept, left out of recall/checks/index)
                                              (a prompt starting with OOC / dev / meta is never captured at all)
  narr ingest [--llm] [--session N] [--model haiku]   facts + dossiers + open business from the narration (Haiku)
  narr claims [--since-seq N]                 E: extract new GM claims as canon facts (Haiku), then lore conflicts
  narr bootstrap <source...> [--session-map file=N] [--since file=ISO] [--retcons retcons.json] [--llm]
RECALL
  recall "<query>" [--context N] [--k 5]      verbatim snippets + ids, corrections first, facts, open business
  dossier "<name>"                            what canon says about an NPC/faction (every line cites ids)
  retcon "<wrong>" "<right>" [--ref s2.t12]   append a correction (auto-finds the wrong turn without --ref)
  ledger [--all] | ledger add "<text>" [--who X] [--kind offer|promise|debt|favor|choice] [--ref id]
         | ledger settle L3 "<how>" [--ref id] | ledger reopen L3 "<why>" | ledger reconcile (LLM: close stale items)
HIDDEN TRUTHS (GM-only; never shown to the player)
  prep "<subject>" [--kind npc|faction|place|mystery|job|scene]   canon + far facts + the slots to commit to
  secret add "<subject>" "want: ..." "secret: ..." [--kind npc] [--force] [--llm]   (checked against canon first;
                                              --llm adds the canon draft check, an LLM call)
  secret [list] [<subject>] [--all] | secret reveal H3 "<how>" [--ref id] | secret drop H3 "<why>"
  secrets                                     OOC: the player peeks behind the screen (every truth, spoilers)
CHECKS
  check-draft "<draft>" | --file F [--model haiku]   D1: contradictions with canon (quotes + ids) before you send
  ideate "<situation>"                        D2: ideator + grounder
  audit-session [N] [--model sonnet]          H: audit a session against earlier canon -> errata entries
  capture [--days 3] [--dry-run] [--file F...]  sweep recent Claude Code sessions that played this table
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .ops import Canon


class CanonError(Exception):
    pass


def _opt(args: list[str], flag: str, default=None, cast=str):
    for f in (flag, flag.replace("-", "_")):
        if f in args:
            i = args.index(f)
            if i + 1 >= len(args):
                raise CanonError(f"{flag} needs a value")
            v = args[i + 1]
            del args[i:i + 2]
            return cast(v)
        pref = [a for a in args if a.startswith(f + "=")]
        if pref:
            args.remove(pref[0])
            return cast(pref[0].split("=", 1)[1])
    return default


def _flag(args: list[str], flag: str) -> bool:
    if flag in args:
        args.remove(flag)
        return True
    return False


def _range(s: str | None) -> tuple[int, int] | None:
    if not s:
        return None
    a, _, b = s.partition(":")
    return int(a or 0), int(b or 10 ** 9)


def _cost_log(c, what: str, r: dict) -> None:
    """Append LLM-call cost to narration/checks.jsonl (derived, not canon; lets a table see what checks cost)."""
    import time

    try:
        c.log.space.append_jsonl("narration/checks.jsonl", [
            {"ts": time.time(), "via": what, "issues": r.get("issues"), "cost": r.get("cost", 0),
             "error": r.get("error")}])
    except OSError:
        pass


def run(cdir: str | Path, argv: list[str], table_dir: str | Path | None = None) -> tuple[int, str]:
    args = list(argv)
    if not args or args[0] in ("help", "-h", "--help"):
        return 0, __doc__ or ""
    cmd, rest = args[0], args[1:]
    c = Canon(cdir)
    try:
        if cmd == "narr":
            return narr(c, rest, table_dir)
        if cmd == "recall":
            ctx = _opt(rest, "--context", 0, int)
            k = _opt(rest, "--k", 5, int)
            _need(c)
            return 0, c.recall(" ".join(rest), context=ctx, k=k)
        if cmd == "dossier":
            no_far = _flag(rest, "--no-far")
            _need(c)
            out = c.dossier(" ".join(rest))
            if c.lore is not None:
                from ..lore.far import gm_footer

                out += gm_footer(c.lore, " ".join(rest), far=not no_far)
            else:
                from .secrets import gm_block

                out += gm_block(c.cdir, [" ".join(rest)], space=c.space)
            return 0, out
        if cmd == "retcon":
            refs = _opt(rest, "--ref", None)
            if len(rest) < 2:
                raise CanonError('usage: retcon "<wrong>" "<right>" [--ref s2.t12]')
            e = c.retcon(rest[0], " ".join(rest[1:]), refs=[r.strip() for r in refs.split(",")] if refs else None)
            return 0, f"recorded [{e['id']}] {e['text']}" + (f" (corrects {', '.join(e['refs'])})" if e.get("refs")
                                                             else " (no matching turn found; pass --ref <id>)")
        if cmd == "ledger":
            return ledger(c, rest)
        if cmd == "prep":
            from .secrets import prep

            kind = _opt(rest, "--kind", "npc")
            return 0, prep(c.cdir, " ".join(rest), kind=kind)
        if cmd == "secret":
            return secret(c, rest)
        if cmd == "secrets":  # OOC: the player looks behind the screen
            from .secrets import peek

            return 0, peek(c.cdir)
        if cmd == "check-draft":
            _need(c)
            f = _opt(rest, "--file")
            model = _opt(rest, "--model", None)
            draft = Path(f).read_text(encoding="utf-8") if f else " ".join(rest)  # raw-io: draft file given on the command line
            if not draft.strip():
                raise CanonError('usage: check-draft "<draft reply>" | --file draft.txt')
            r = c.check_draft(draft, model=model)
            _cost_log(c, "check-draft", r)
            if r.get("error"):
                return 0, f"(check unavailable: {r['error'][:200]}) Send your reply, but recall what you assert."
            if r["ok"]:
                return 0, "OK: no contradiction with canon found." + (f" (checked: {', '.join(r['names'])})"
                                                                     if r["names"] else "")
            lines = ["Fix these before you send (canon wins; quote = what canon says):"]
            for i in r["issues"]:
                lines.append(f"- {i['type']}: \"{i['claim']}\" -> canon: \"{i['canon']}\"" + (f" [{i['ref']}]" if i.get('ref') else ""))
            return 0, "\n".join(lines)
        if cmd == "ideate":
            _need(c)
            r = c.ideate(" ".join(rest), model=_opt(rest, "--model", None))
            _cost_log(c, "ideate", r)
            return 0, r["grounded"]
        if cmd == "audit-session":
            _need(c)
            model = _opt(rest, "--model", "sonnet")
            n = int(rest[0]) if rest else max(c.log.sessions() or [0])
            r = c.audit_session(n, model=model)
            return 0, f"session {n}: {r['errata']} errata appended (cost ${r.get('cost', 0):.3f})\n{r.get('text', '')}"
        if cmd == "capture":
            from .capture import sweep

            c.log.init()
            days = _opt(rest, "--days", 3.0, float)
            files = []
            while "--file" in rest:
                files.append(_opt(rest, "--file"))
            r = sweep(c.log, table_dir or c.cdir.parent.parent, days=days, files=files or None,
                      dry_run=_flag(rest, "--dry-run"))
            lines = [f"capture: {r['added']} new entries from {len(r['sessions'])} session(s)"]
            for s in r["sessions"]:
                lines.append(f"- {Path(s['file']).name}: {s.get('turns')} turns, "
                             + (f"{s['new_utterances']} new (dry run)" if "new_utterances" in s else
                                f"+{s.get('added', 0)} ({s.get('first') or '-'}..{s.get('last') or '-'})"))
            return 0, "\n".join(lines)
        if cmd == "bg-check":
            from .hooks import bg_check

            r = bg_check(str(c.cdir), rest[0], rest[1])
            return 0, json.dumps({"issues": r.get("issues"), "cost": r.get("cost")})
        raise CanonError(f"unknown canon command '{cmd}'")
    except (CanonError, ValueError, KeyError) as e:
        return 2, f"ERROR: {e}"


def _need(c: Canon) -> None:
    if not c.enabled:
        raise CanonError("this campaign has no narration log yet: `just narr init` or `just narr bootstrap ...`")


def narr(c: Canon, rest: list[str], table_dir=None) -> tuple[int, str]:
    if not rest:
        return 0, __doc__ or ""
    sub, rest = rest[0], rest[1:]
    log = c.log
    if sub == "init":
        new = log.init()
        return 0, ("created " if new else "already there: ") + str(log.dir)
    if sub == "import":
        from .importers import import_file

        sess = _opt(rest, "--session", None, int)
        since, until = _opt(rest, "--since"), _opt(rest, "--until")
        lines, turns = _range(_opt(rest, "--lines")), _range(_opt(rest, "--turns"))
        speaker = _opt(rest, "--speaker", "gm")
        out = []
        for f in rest:
            r = import_file(log, f, session=sess, since=since, until=until, lines=lines, speaker=speaker, turns=turns)
            out.append(f"{Path(f).name}: {r['utterances']} utterances, +{r['added']} new "
                       f"({r['first'] or '-'}..{r['last'] or '-'}), {r['skipped']} already there")
        from .index import Index

        Index(log).ensure()
        return 0, "\n".join(out)
    if sub == "show":
        _need(c)
        b = _opt(rest, "--before", 0, int)
        a = _opt(rest, "--after", 0, int)
        ctx = _opt(rest, "--context", None, int)
        if ctx is not None:
            a = b = ctx
        if not rest:
            raise CanonError("usage: narr show <id> [--before N] [--after N]")
        return 0, c.show(rest[0], b, a)
    if sub == "list":
        _need(c)
        s = _opt(rest, "--session", None, int)
        n = _opt(rest, "--tail", 20, int)
        ents = [e for e in log.entries if s is None or e.get("session") == s][-n:]
        from .log import label

        return 0, "\n".join(f"[{e['id']}] {label(e)}: {e['text'][:140].replace(chr(10), ' ')}" for e in ents) or "empty"
    if sub == "sessions":
        _need(c)
        return 0, "\n".join(f"s{k}: {v['entries']} entries {str(v['first'])[:16]} → {str(v['last'])[:16]} "
                            f"({v['first_id']}..{v.get('last_id')}) {', '.join(Path(x).name for x in v['sources'])[:120]}"
                            for k, v in sorted(log.sessions().items())) or "no sessions"
    if sub == "stats":
        _need(c)
        from collections import Counter

        return 0, json.dumps({"entries": len(log.entries), "sessions": len(log.sessions()),
                              "speakers": Counter(e.get("speaker") for e in log.entries),
                              "kinds": Counter(e.get("kind") for e in log.entries),
                              "retcons": len(log.retcons()), "errata": len(log.errata()),
                              "open_business": len(c.ledger.open_items()),
                              "facts": len(c.lore.facts) if c.lore else 0}, default=str)
    if sub == "add":
        if len(rest) < 2:
            raise CanonError('usage: narr add <player|gm|system> "<text>"')
        log.init()
        e = log.append(rest[0], " ".join(rest[1:]), src={"type": "manual", "via": "cli"})
        return 0, f"added [{e['id']}]" if e else "already in the log"
    if sub == "ooc":  # round 15: mark entries out of character (table talk, dev chat): kept, but not canon
        _need(c)
        reason = _opt(rest, "--reason", "out of character")
        ids: list[str] = []
        for r in rest:
            m = __import__("re").fullmatch(r"s(\d+)\.t(\d+)(?:-(?:s\d+\.)?t?(\d+))?", r)
            if not m:
                continue
            if m.group(3):
                ids += [f"s{m.group(1)}.t{t}" for t in range(int(m.group(2)), int(m.group(3)) + 1)]
            else:
                ids.append(r)
        known = [i for i in ids if log.get(i)]
        if not known:
            raise CanonError("usage: narr ooc <id|sN.tA-B> ... [--reason \"dev chat\"]  (ids from narr list)")
        e = log.append("system", f"OUT OF CHARACTER (not canon): {', '.join(known)} - {reason}", kind="note",
                       refs=known, extra={"ooc": True, "reason": reason}, src={"type": "manual", "via": "cli"})
        from .index import Index

        Index(log).rebuild()
        return 0, f"marked {len(known)} entr{'y' if len(known) == 1 else 'ies'} out of character [{e['id'] if e else '-'}]"
    if sub == "verify":
        _need(c)
        p = log.verify()
        return (1 if p else 0), ("TAMPERED: " + "; ".join(p[:8])) if p else \
            f"OK: {len(log.entries)} entries, hash chain intact"
    if sub == "reindex":
        _need(c)
        from .index import Index

        r = Index(log).rebuild()
        c.sync_retcons_to_lore()
        return 0, f"reindexed: {r['indexed_paragraphs']} paragraphs from {r['entries']} entries"
    if sub == "render":
        _need(c)
        from .log import render_all

        ps = render_all(log)
        return 0, "rendered " + ", ".join(p.name for p in ps)
    if sub in ("ingest", "claims"):
        _need(c)
        model = _opt(rest, "--model", "haiku")
        sessions = _opt(rest, "--session", None)
        sess = [int(x) for x in sessions.split(",")] if sessions else None
        since = _opt(rest, "--since-seq", 0, int)
        llm = _flag(rest, "--llm") or sub == "claims"
        if not llm:
            c.lore_store()
            c.sync_retcons_to_lore()
            return 0, "linked the blades state and retcons into the fact store (add --llm for extraction)"
        if sub == "claims" and not since:
            since = (c.log.space.load_json("canon/claims_state.json") or {}).get("seq", 0)
        r = c.extract(sess, since_seq=since, model=model, origin="claim" if sub == "claims" else "llm",
                      gm_only_claims=sub == "claims", log=lambda m: print(m, file=sys.stderr))
        if sub == "claims":
            c.log.space.write_text("canon/claims_state.json",
                                   json.dumps({"seq": log.entries[-1]["seq"] if log.entries else 0}))
            from ..lore.query import conflicts

            r["conflicts"] = conflicts(c.lore)
        return 0, json.dumps(r, default=str)
    if sub == "bootstrap":
        from .bootstrap import bootstrap

        return 0, bootstrap(c, rest, table_dir)
    raise CanonError(f"unknown narr command '{sub}'")


def ledger(c: Canon, rest: list[str]) -> tuple[int, str]:
    L = c.ledger
    if not rest or rest[0] in ("--all", "list"):
        return 0, L.render(include_settled="--all" in rest)
    sub, rest = rest[0], rest[1:]
    if sub == "reconcile":
        r = c.reconcile_ledger(model=_opt(rest, "--model", "haiku"))
        return 0, f"ledger reconcile: {r['settled']} of {r['checked']} open items settled/obsolete (${r['cost']:.3f})"
    if sub == "add":
        who = _opt(rest, "--who", "")
        kind = _opt(rest, "--kind", "other")
        ref = _opt(rest, "--ref", None)
        it = L.add(" ".join(rest), who=who, kind=kind, refs=ref.split(",") if ref else [], dedupe=False)
        return 0, f"added {it['lid']}"
    if sub in ("settle", "reopen"):
        ref = _opt(rest, "--ref", None)
        if not rest:
            raise CanonError(f"usage: ledger {sub} L3 \"<how>\"")
        fn = L.settle if sub == "settle" else L.reopen
        fn(rest[0], " ".join(rest[1:]), refs=ref.split(",") if ref else [])
        return 0, f"{sub}d {rest[0]}"
    raise CanonError(f"unknown ledger command '{sub}'")


def secret(c: Canon, rest: list[str]) -> tuple[int, str]:
    from .secrets import Secrets, add_checked

    S = Secrets(c.cdir, space=c.space)
    if not rest or rest[0] in ("list", "--all"):
        allx = "--all" in rest
        rest = [a for a in rest[1:] if a != "--all"] if rest and rest[0] == "list" else []
        return 0, S.render(" ".join(rest), include_all=allx)
    sub, rest = rest[0], rest[1:]
    if sub == "add":
        kind = _opt(rest, "--kind", "npc")
        force = _flag(rest, "--force")
        llm = _flag(rest, "--llm")
        if len(rest) < 2:
            raise CanonError('usage: secret add "<subject>" "want: ..." ["secret: ..." ...] [--kind npc] [--force]')
        try:
            return 0, add_checked(c.cdir, rest[0], rest[1:], kind=kind, force=force, llm=llm)
        except ValueError as e:
            raise CanonError(str(e)) from None
    if sub in ("reveal", "drop"):
        ref = _opt(rest, "--ref", "")
        if not rest:
            raise CanonError(f'usage: secret {sub} H3 "<how/why>"')
        try:
            if sub == "reveal":
                S.reveal(rest[0], " ".join(rest[1:]), ref=ref)
            else:
                S.drop(rest[0], " ".join(rest[1:]))
        except KeyError as e:
            raise CanonError(str(e.args[0])) from None
        return 0, f"{'revealed' if sub == 'reveal' else 'dropped'} {rest[0]}"
    raise CanonError(f"unknown secret command '{sub}'")


def main(argv: list[str] | None = None) -> None:
    args = list(sys.argv[1:] if argv is None else argv)
    d = _opt(args, "--dir", ".")
    table = _opt(args, "--table", None)
    code, text = run(d, args, table)
    print(text)
    sys.exit(code)


if __name__ == "__main__":
    main()
