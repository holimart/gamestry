"""`blades history export|import`: carry the story so far into a new chat (the voice table's opencode GM).

    blades history export [--turns N] [--budget-tokens 40000] [--digest-tokens 16000] [--digest-file F]
                          [--with-errata] [--json|--md] [--out FILE]
    blades history import [--url http://127.0.0.1:8750] [--token T] [--dry-run] [--force] [--no-activate] [same options]

SOURCE is the canonical narration log (never raw Claude Code transcripts): player entries become user messages, GM
entries assistant messages with that turn's dice lines in front, verbatim. Out-of-character turns (`narr ooc`, or a
player line starting with OOC / dev / meta) are left out. Corrections are not applied to the verbatim pages (canon
is never rewritten); every retcon goes into a "Corrections" block of the seed (checker errata only with --with-errata:
they are automated and often stale on numbers, which the seed's state block gives).

The transcript starts with ONE seed user message, "Previously on <crew>": a deterministic digest of everything before
the verbatim window (story outline from the session log, earlier exchanges in a sentence or two each, the cast, the
current state, open business, corrections and the pending character choices), or a hand/LLM-written digest
(--digest-file) plus the same state block. Then the last exchanges verbatim, within the token budget (chars / 4),
always beginning and ending with a GM page.

`import` POSTs it to advisory's `POST /api/sessions/import` (ADVISORY_SESSION_IMPORT=1; contract C6): opencode gets
real user/assistant messages, the book view gets the pages. Read-only on the campaign. A second import of the same
campaign is refused unless --force.
"""
from __future__ import annotations

import asyncio
import copy
import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

from .canon.capture import OOC_RE
from .canon.ledger import Ledger
from .canon.log import NarrationLog

CHARS_PER_TOKEN = 4
DEFAULT_BUDGET = 40000
DEFAULT_DIGEST = 16000
DEFAULT_TURNS = 40          # advisory's book view loads the newest 50 pages
DEFAULT_URL = "http://127.0.0.1:8750"
SEED_MARK = "Previously on"


def tokens(text: str) -> int:
    return (len(text) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN


# ---------------------------------------------------------------- the message stream
def _dice_lines(text: str) -> list[str]:
    out = []
    for line in (text or "").splitlines():
        s = line.strip()
        if s:
            out.append(s if s.startswith("🎲") else "🎲 " + s)
    return out


def stream(log: NarrationLog) -> list[dict]:
    """Every in-character exchange as chat messages: [{role, text, eid, eids, ts}], in log order."""
    msgs: list[dict] = []
    dice: list[str] = []
    skipping = False
    for e in log.canon_entries:
        if e.get("kind") != "say" or "_bad" in e:
            continue
        sp, text = e.get("speaker"), (e.get("text") or "").strip()
        if not text:
            continue
        if sp == "player":
            skipping = bool(OOC_RE.match(text))
            dice = []
            if skipping:
                continue
            if msgs and msgs[-1]["role"] == "user":
                msgs[-1]["text"] += "\n\n" + text
                msgs[-1]["eids"].append(e["id"])
                continue
            msgs.append({"role": "user", "text": text, "eid": e["id"], "eids": [e["id"]], "ts": e.get("ts")})
        elif skipping:
            continue
        elif sp == "dice":
            dice += _dice_lines(text)
        elif sp == "gm":
            lines = [d for d in dice if d not in text]
            body = ("\n".join(lines) + "\n\n" + text) if lines else text
            dice = []
            if msgs and msgs[-1]["role"] == "assistant":
                msgs[-1]["text"] += "\n\n" + body
                msgs[-1]["eids"].append(e["id"])
                continue
            msgs.append({"role": "assistant", "text": body, "eid": e["id"], "eids": [e["id"]], "ts": e.get("ts")})
    return msgs


def window(msgs: list[dict], budget_tokens: int, turns: int | None) -> int:
    """Index of the first verbatim message: as many of the newest messages as fit, at most `turns` player messages,
    starting on a GM page (the seed is the user message before it) and ending on the last message."""
    if not msgs:
        return 0
    end = len(msgs)
    while end > 0 and msgs[end - 1]["role"] != "assistant":
        end -= 1          # a trailing player line without an answer stays out (the table answers it live)
    used, users, start = 0, 0, end
    for i in range(end - 1, -1, -1):
        cost = tokens(msgs[i]["text"])
        if used + cost > budget_tokens:
            break
        if msgs[i]["role"] == "user":
            if turns is not None and users >= turns:
                break
            users += 1
        used += cost
        start = i
    while start < end and msgs[start]["role"] != "assistant":
        start += 1
    return start


# ---------------------------------------------------------------- the digest
_MD = re.compile(r"(\*\*|__|`|^#+\s*|^>\s*|^\s*[-*]\s+)", re.M)


def _plain(text: str) -> str:
    lines = [l for l in (text or "").splitlines() if l.strip() and not l.lstrip().startswith("|")
             and not l.lstrip().startswith("🎲")]
    return re.sub(r"\s+", " ", _MD.sub("", " ".join(lines))).strip()


def _clip(text: str, n: int) -> str:
    t = _plain(text)
    if len(t) <= n:
        return t
    cut = t[:n]
    m = re.search(r"^(.*[.!?])\s", cut)
    return (m.group(1) if m and len(m.group(1)) > n // 2 else cut.rstrip()) + " …"


def outline(msgs: list[dict], max_chars: int) -> list[str]:
    """Earlier exchanges in a line each: what the player did, then what the GM narrated (first sentences)."""
    if not msgs or max_chars <= 0:
        return []
    pairs: list[tuple[str, str, str]] = []   # (eid, player, gm)
    cur = None
    for m in msgs:
        if m["role"] == "user":
            cur = [m["eid"], m["text"], ""]
            pairs.append(cur)   # type: ignore[arg-type]
        else:
            if cur is None:
                cur = [m["eid"], "", ""]
                pairs.append(cur)  # type: ignore[arg-type]
            cur[2] += (" " if cur[2] else "") + m["text"]
    per = max(60, max_chars // max(1, len(pairs)) - 20)
    p_share, g_share = max(30, per // 3), max(40, per - per // 3)
    out, session = [], None
    for eid, player, gm in pairs:
        s = eid.split(".")[0]
        if s != session:
            out.append(f"\n### Session {s[1:]}")
            session = s
        line = f"- [{eid}]"
        if player:
            line += f" Player: {_clip(player, p_share)}"
        if gm:
            line += f" → GM: {_clip(gm, g_share)}"
        out.append(line)
    return out


def _state_block(store, name: str) -> tuple[str, list[str]]:
    """(current state text, pending character choices). Read-only: the brief's dedupe memory is not saved."""
    from .engine import Engine, is_decision_thread
    from .server import build_server

    ro = copy.copy(store)
    ro.save_recent = lambda *a, **k: None  # type: ignore[method-assign]
    srv = build_server(ro, interface="cli")
    res = asyncio.run(srv.call_tool("session_brief", {"campaign": name, "detail": True, "journal_lines": 1}))
    raw = res.content[0].text if res.content else "{}"
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError:
        obj = {"brief": raw}
    keep, skip = [], False
    for line in str(obj.get("brief", "")).splitlines():
        if line.startswith("Recent journal:"):
            skip = True
            continue
        if skip and line.startswith("> "):
            continue
        skip = False
        if line.startswith("[GM-only"):
            continue
        keep.append(line)
    eng = Engine(store.load(name), store.dice)
    st = eng.state
    pend: list[str] = []
    for c in st["characters"].values():
        for p in c.get("pending") or []:
            t = p.get("type")
            what = {"advance": f"a {p.get('track', 'playbook')} advance: pick a new special ability",
                    "trauma": "a trauma: pick the trauma condition",
                    "overindulge": "an overindulge result: pick it"}.get(t, t)
            pend.append(f"{c['name']}: {what}")
    for p in st.get("pending_consequences") or []:
        pend.append(f"{p.get('character')}: consequence {p.get('id')} '{p.get('text')}' (resist, armor or accept)")
    for t in st.get("threads") or []:
        if t.get("status") == "open" and is_decision_thread(t):
            pend.append(f"decision {t['id']}: {t['text'][:160]}")
    return "\n".join(keep).strip(), pend


def _cast(st: dict, max_chars: int) -> list[str]:
    out = []
    for n in (st.get("npcs") or {}).values():
        out.append(f"- {n.get('name')}: {_clip(n.get('desc') or '', 220)}")
    for f in (st.get("factions") or {}).values():
        bits = [f"status {f.get('status')}" if f.get("status") is not None else "", f.get("label") or "",
                _clip(f.get("notes") or "", 160)]
        out.append(f"- {f.get('name')} (faction): " + "; ".join(b for b in bits if b))
    for p in (st.get("places") or {}).values():
        out.append(f"- {p.get('name')} (place): {_clip(p.get('desc') or '', 160)}")
    text, kept = 0, []
    for line in out:
        if text + len(line) > max_chars:
            kept.append(f"- … {len(out) - len(kept)} more in the campaign notes")
            break
        kept.append(line)
        text += len(line) + 1
    return kept


def corrections(log: NarrationLog, verbatim_eids: set[str], with_errata: bool = False) -> list[str]:
    """Every retcon (the player's corrections). Checker errata only on request, and only those on verbatim pages:
    they are automated and often stale on numbers, which the state block already gives."""
    out = []
    for e in log.entries:
        if e.get("kind") == "retcon":
            out.append(f"- [{e['id']}] {e.get('text', '').strip()}")
        elif with_errata and e.get("kind") == "errata" and verbatim_eids & set(e.get("refs") or []):
            out.append(f"- [{e['id']}] (checker, on {', '.join(e.get('refs') or [])}) {_clip(e.get('text', ''), 400)}")
    return out


def digest(store, name: str, log: NarrationLog, earlier: list[dict], verbatim: list[dict], digest_tokens: int,
           digest_file: str | None = None, with_errata: bool = False) -> str:
    eng_state = store.load(name)
    crew = (eng_state.get("crew") or {}).get("name") or name
    camp_title = name.replace("_", " ").title()
    state_text, pend = _state_block(store, name)
    ledger = Ledger(store.dir(name), space=store.space(name)).render()
    first = verbatim[0]["eid"] if verbatim else "-"
    last = verbatim[-1]["eids"][-1] if verbatim else "-"
    head = [
        f"# {SEED_MARK} {camp_title}",
        "",
        "[Table note, not the player's words.] This conversation continues the campaign the player has been playing "
        "with you at another table. You are the same GM: keep the same voice, the same NPC voices and the same table "
        f"manners. Below is the story so far; after this note come the most recent pages verbatim ({first} to {last}). "
        "Do not recap again: when the player speaks, settle the pending character choices first (list them with the "
        "real options and wait), then pick up from the last page.",
    ]
    tail = ["", "## Where things stand now (authoritative numbers)", state_text or "(no state)"]
    if pend:
        tail += ["", "## Pending character choices (ask before the first scene)"] + [f"- {p}" for p in pend]
    if ledger and "nothing open" not in ledger.lower():
        tail += ["", "## Open business", ledger.strip()]
    corr = corrections(log, {eid for m in verbatim for eid in m["eids"]}, with_errata)
    if corr:
        tail += ["", "## Corrections (these win over anything older, including the verbatim pages)"] + corr
    tail_text = "\n".join(tail)
    budget = digest_tokens * CHARS_PER_TOKEN - len("\n".join(head)) - len(tail_text)
    body: list[str] = []
    if digest_file:
        with open(digest_file, encoding="utf-8") as fh:  # raw-io: a digest written by hand or by an LLM
            body = ["", "## The story so far", fh.read().strip()]
    else:
        st = eng_state
        jobs = [f"{e.get('n')}. {e.get('text')}" for e in st.get("session_log") or []]
        if jobs:
            body += ["", "## The story so far (jobs and downtimes, in order)"] + jobs
        cast = _cast(st, max(800, budget // 4))
        if cast:
            body += ["", "## The cast"] + cast
        room = budget - len("\n".join(body)) - 200
        lines = outline(earlier, room)
        if lines:
            body += ["", f"## Earlier play, exchange by exchange (before {first})"] + lines
    return "\n".join(head + body) + "\n" + tail_text + "\n"


# ---------------------------------------------------------------- export / import
def build(store, name: str, turns: int | None = DEFAULT_TURNS, budget_tokens: int = DEFAULT_BUDGET,
          digest_tokens: int = DEFAULT_DIGEST, digest_file: str | None = None, with_errata: bool = False) -> dict:
    log = NarrationLog(store.dir(name), space=store.space(name))
    if not log.exists():
        raise ValueError(f"campaign '{name}' has no narration log (just narr init / narr bootstrap)")
    msgs = stream(log)
    start = window(msgs, budget_tokens, turns)
    end = len(msgs)
    while end > start and msgs[end - 1]["role"] != "assistant":
        end -= 1
    earlier, verbatim = msgs[:start], msgs[start:end]
    seed = digest(store, name, log, earlier, verbatim, digest_tokens, digest_file, with_errata)
    camp_title = name.replace("_", " ").title()
    out_msgs = [{"role": "user", "text": seed, "eid": None, "ts": None,
                 "display": f"{SEED_MARK} {camp_title}: the story so far ({len(earlier)} earlier messages, "
                            f"{len(verbatim)} pages follow)"}]
    out_msgs += [{"role": m["role"], "text": m["text"], "eid": m["eid"], "ts": m["ts"]} for m in verbatim]
    return {
        "campaign": name,
        "title": f"{camp_title} — continued",
        "key": f"gamestry:{name}:history",
        "metadata": {"source": "gamestry narration log", "campaign": name,
                     "window": [verbatim[0]["eid"], verbatim[-1]["eid"]] if verbatim else None,
                     "earlier": len(earlier), "verbatim": len(verbatim)},
        "messages": out_msgs,
        "stats": {"digest_tokens": tokens(seed), "verbatim_tokens": sum(tokens(m["text"]) for m in verbatim),
                  "earlier_messages": len(earlier), "verbatim_messages": len(verbatim),
                  "first": verbatim[0]["eid"] if verbatim else None, "last": verbatim[-1]["eid"] if verbatim else None},
    }


def to_markdown(t: dict) -> str:
    out = [f"<!-- {t['title']}: {json.dumps(t['stats'])} -->"]
    for m in t["messages"]:
        who = "PLAYER" if m["role"] == "user" else "GM"
        out.append(f"\n---\n## {who}" + (f" [{m['eid']}]" if m.get("eid") else " (seed)") + "\n\n" + m["text"])
    return "\n".join(out) + "\n"


def payload(t: dict, *, activate: bool = True, force: bool = False, dry_run: bool = False) -> dict:
    msgs = [{k: v for k, v in (("role", m["role"]), ("text", m["text"]), ("display", m.get("display")),
                                ("createdAt", m.get("ts"))) if v} for m in t["messages"]]
    return {"title": t["title"], "key": t["key"], "metadata": t["metadata"], "activate": activate, "force": force,
            "dryRun": dry_run, "messages": msgs}


def post(url: str, body: dict, token: str | None = None, timeout: float = 120.0) -> tuple[int, dict]:
    headers = {"content-type": "application/json"}
    if token:
        headers["x-advisory-service-token"] = token
    req = urllib.request.Request(url.rstrip("/") + "/api/sessions/import", data=json.dumps(body).encode("utf-8"),
                                 headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except json.JSONDecodeError:
            return e.code, {"error": f"HTTP {e.code}"}
    except (urllib.error.URLError, OSError) as e:
        return 0, {"error": "UNREACHABLE", "message": f"{url}: {getattr(e, 'reason', e)} (is the voice table running?)"}


def _opt(rest: list[str], flag: str, default=None, cast=str):
    if flag in rest:
        i = rest.index(flag)
        val = rest[i + 1] if i + 1 < len(rest) else None
        del rest[i:i + 2]
        return cast(val) if val is not None else default
    return default


def _flag(rest: list[str], flag: str) -> bool:
    if flag in rest:
        rest.remove(flag)
        return True
    return False


def run(rest: list[str], store, name: str) -> tuple[int, str]:
    rest = list(rest)
    sub = rest.pop(0) if rest else "help"
    if sub in ("help", "-h", "--help"):
        return 0, __doc__ or ""
    turns = _opt(rest, "--turns", DEFAULT_TURNS, int)
    budget = _opt(rest, "--budget-tokens", DEFAULT_BUDGET, int)
    dtok = _opt(rest, "--digest-tokens", DEFAULT_DIGEST, int)
    dfile = _opt(rest, "--digest-file")
    out = _opt(rest, "--out")
    errata = _flag(rest, "--with-errata")
    t = build(store, name, turns=turns or None, budget_tokens=budget, digest_tokens=dtok, digest_file=dfile,
              with_errata=errata)
    s = t["stats"]
    summary = (f"{t['title']}: seed {s['digest_tokens']} tok (covers {s['earlier_messages']} earlier messages) + "
               f"{s['verbatim_messages']} verbatim messages {s['first']}..{s['last']} ({s['verbatim_tokens']} tok)")
    if sub == "export":
        text = to_markdown(t) if _flag(rest, "--md") else json.dumps(t, ensure_ascii=False, indent=1)
        _flag(rest, "--json")
        if out:
            with open(out, "w", encoding="utf-8") as fh:  # raw-io: export file named on the command line
                fh.write(text)
            return 0, f"wrote {out}\n{summary}"
        return 0, text
    if sub == "import":
        url = _opt(rest, "--url", os.environ.get("BLADES_ADVISORY_URL") or DEFAULT_URL)
        token = _opt(rest, "--token", os.environ.get("ADVISORY_SERVICE_TOKEN") or None)
        dry, force, activate = _flag(rest, "--dry-run"), _flag(rest, "--force"), not _flag(rest, "--no-activate")
        status, res = post(url, payload(t, activate=activate, force=force, dry_run=dry), token)
        if status in (200, 201):
            if res.get("dryRun"):
                ex = res.get("existing")
                return 0, (f"dry run OK ({url}): {summary}\n"
                           + (f"already imported as {ex['sessionId']} ('{ex['title']}'): add --force to import again"
                              if ex else "not imported yet"))
            return 0, (f"imported into {url}: session {res.get('sessionId')} '{res.get('title')}', {res.get('turns')} "
                       f"pages{', now the active conversation' if res.get('activated') else ''}\n{summary}")
        if status == 404:
            return 1, (f"ERROR: {url} has no /api/sessions/import (start advisory with ADVISORY_SESSION_IMPORT=1; "
                       "`just voice-table` sets it)")
        if status in (401, 403):
            return 1, f"ERROR: {url} refused the request ({status}): pass --token or set ADVISORY_SERVICE_TOKEN"
        return 1, f"ERROR: {status} {res.get('error')}: {res.get('message')}"
    return 2, f"ERROR: history {sub}: use export | import\n" + (__doc__ or "")
