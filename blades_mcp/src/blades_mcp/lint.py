"""`blades lint [--fix]`: validate and normalise a campaign directory.

state.json   ranges (stress, trauma, harm slots, xp, coin/heat/wanted/rep), clocks, references (score participants,
             clock links/owners, thread ids), stable pretty format.
log.jsonl    every line parses, seq never goes backwards, no blank lines.
transcript.md  headings, dice-line format (`> 🎲 ...`), trailing spaces, blank-line runs, pending placeholders.
status.md    trailing spaces; stale against state.json (fix: re-export).
Only formatting and clear-cut range clamps are fixed; everything else is reported.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import data as gamedata
from .store import PLACEHOLDER_PREFIX

DICE_MARKS = ("\U0001F3B2", "\U0001F6E1", "\U0001F4B0")


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def check_state(st: dict, fix: bool) -> tuple[list[str], list[str]]:
    """(errors, fixes). Fixes clamp numbers into range when fix=True."""
    cfg = gamedata.rules_config(st.get("config"))
    errors: list[str] = []
    fixes: list[str] = []

    def rng(obj: dict, key: str, lo: int, hi: int | None, where: str) -> None:
        v = obj.get(key)
        if v is None:
            return
        if not isinstance(v, int) or isinstance(v, bool):
            errors.append(f"{where}.{key} = {v!r} is not an integer")
            return
        if v < lo or (hi is not None and v > hi):
            if fix:
                nv = max(lo, v if hi is None else min(hi, v))
                obj[key] = nv
                fixes.append(f"{where}.{key} {v} -> {nv} (clamped to {lo}..{hi if hi is not None else ''})")
            else:
                errors.append(f"{where}.{key} = {v} outside {lo}..{hi if hi is not None else ''}")

    for k in ("characters", "clocks", "factions", "threads"):
        if k not in st:
            errors.append(f"missing top-level '{k}'")
    if st.get("phase") not in ("free_play", "score", "downtime"):
        errors.append(f"phase = {st.get('phase')!r} (free_play|score|downtime)")
    chars = st.get("characters", {})
    for cid, ch in chars.items():
        w = f"characters.{cid}"
        if ch.get("id", cid) != cid:
            errors.append(f"{w}.id = {ch.get('id')!r} does not match its key")
        rng(ch, "stress", 0, cfg["stress_max"], w)
        rng(ch, "trauma", 0, cfg["trauma_max"], w)
        for t, mx in (("insight", 6), ("prowess", 6), ("resolve", 6), ("playbook", 8)):
            rng(ch.get("xp", {}), t, 0, mx, f"{w}.xp")
        for a in list((ch.get("actions") or {}).keys()):
            rng(ch["actions"], a, 0, 4, f"{w}.actions")
        for lvl, items in (ch.get("harm") or {}).items():
            cap = cfg["harm_slots"].get(str(lvl))
            if cap is not None and len(items) > cap:
                errors.append(f"{w}.harm.{lvl} has {len(items)} entries (max {cap})")
    crew = st.get("crew") or {}
    if crew:
        rng(crew, "coin", 0, None, "crew")
        rng(crew, "heat", 0, cfg["heat_max"] - 1, "crew")
        rng(crew, "wanted", 0, cfg["wanted_max"], "crew")
        rng(crew, "rep", 0, cfg["rep_track"], "crew")
        rng(crew, "tier", 0, 4, "crew")
    clocks = st.get("clocks", {})
    fids = set(st.get("factions", {}))
    fnames = {f.get("name", "").lower() for f in st.get("factions", {}).values()}
    for cid, c in clocks.items():
        w = f"clocks.{cid}"
        if not isinstance(c.get("size"), int) or c["size"] <= 0:
            errors.append(f"{w}.size = {c.get('size')!r}")
            continue
        rng(c, "filled", 0, c["size"], w)
        tids = {t.get("id") for t in st.get("threads", [])}
        for link in c.get("links") or []:
            if link not in clocks and link not in tids and link not in (st.get("archived_clocks") or {}):
                errors.append(f"{w}.links -> unknown clock '{link}' (nor a thread)")
        if c.get("scope") not in (None, "scene", "score", "session", "long"):
            errors.append(f"{w}.scope = {c.get('scope')!r} (scene | score | session | long)")
        owner = c.get("owner")
        if owner and owner not in chars and owner not in fids and owner.lower() not in fnames and owner != "crew":
            errors.append(f"{w}.owner -> unknown '{owner}' (not a PC, faction id or name)")
        if c.get("filled") == c["size"] and not c.get("completed"):
            errors.append(f"{w} is full but not marked completed (clock op=complete)")
    sc = st.get("score")
    if sc:
        for p in sc.get("participants", []):
            if p not in chars:
                errors.append(f"score.participants -> unknown character '{p}'")
    tids = [t.get("id") for t in st.get("threads", [])]
    dup = {t for t in tids if tids.count(t) > 1}
    if dup:
        errors.append(f"duplicate thread ids: {sorted(dup)}")
    return errors, fixes


def check_log(text: str, fix: bool) -> tuple[list[str], list[str], str]:
    errors, fixes, keep = [], [], []
    last = -1
    blank = 0
    for i, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            blank += 1
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError as e:
            errors.append(f"log.jsonl line {i}: does not parse ({e.msg})")
            keep.append(line)
            continue
        seq = ev.get("seq")
        if isinstance(seq, int):
            if seq < last:
                errors.append(f"log.jsonl line {i}: seq {seq} after {last} (not monotonic)")
            last = max(last, seq)
        keep.append(line.rstrip())
    if blank and fix:
        fixes.append(f"log.jsonl: removed {blank} blank line(s)")
    elif blank:
        errors.append(f"log.jsonl: {blank} blank line(s)")
    return errors, fixes, "\n".join(keep) + ("\n" if keep else "")


HEAD = re.compile(r"^(#{1,6})([^#\s])")
DICE_LINE = re.compile(r"^\s*(?:>\s*)?(" + "|".join(DICE_MARKS) + r")")


def check_transcript(text: str) -> tuple[list[str], list[str], str, list[str]]:
    """(errors, fixes, new text, pending refs)."""
    fixes: list[str] = []
    out: list[str] = []
    pending: list[str] = []
    current = ""
    counts = {"heading": 0, "dice": 0, "trailing": 0, "blank": 0}
    for line in text.splitlines():
        new = line.rstrip()
        if new != line:
            counts["trailing"] += 1
        m = HEAD.match(new)
        if m:
            new = f"{m.group(1)} {new[len(m.group(1)):]}"
            counts["heading"] += 1
        if new.startswith("###"):
            current = new
        if DICE_LINE.match(new) and not new.startswith("> "):
            new = "> " + new.lstrip("> ").lstrip()
            counts["dice"] += 1
        if new.startswith(PLACEHOLDER_PREFIX):
            ref = re.search(r"log #(\d+(?:\.\d+)?)", current)
            pending.append(f"#{ref.group(1)}" if ref else current[:40])
        if not new and out and not out[-1]:
            if len(out) > 1 and not out[-2]:
                counts["blank"] += 1
                continue
        out.append(new)
    names = {"heading": "heading(s) missing a space", "dice": "dice line(s) not quoted as '> 🎲'",
             "trailing": "line(s) with trailing spaces", "blank": "extra blank line(s)"}
    for k, n in counts.items():
        if n:
            fixes.append(f"transcript.md: {n} {names[k]}")
    new_text = "\n".join(out).rstrip("\n") + "\n" if out else ""
    return [], fixes, new_text, pending


def lint_campaign(cdir: Path | str, fix: bool = False) -> dict:
    from .storage import space_for_dir

    cdir = Path(cdir)
    space = space_for_dir(cdir)
    errors: list[str] = []
    fixed: list[str] = []
    notes: list[str] = []
    sp = cdir / "state.json"
    state = None
    raw = space.read_text("state.json")
    if raw is None:
        errors.append(f"{sp} missing")
    else:
        try:
            state = json.loads(raw)
        except json.JSONDecodeError as e:
            errors.append(f"state.json does not parse: {e.msg} at line {e.lineno} col {e.colno}")
        if state is not None:
            e, f = check_state(state, fix)
            errors += e
            if fix:
                fixed += f
                if canonical_json(state) != raw:
                    if not f:
                        fixed.append("state.json: reformatted (stable 2-space JSON)")
                    space.save_json("state.json", state)
            elif canonical_json(state) != raw:
                errors.append("state.json: not in canonical format (lint --fix)")
    raw = space.read_text("log.jsonl")
    if raw is not None:
        e, f, new = check_log(raw, fix)
        errors += e
        if fix and new != raw:
            fixed += f or ["log.jsonl: normalised"]
            space.write_text("log.jsonl", new)
    raw = space.read_text("transcript.md")
    if raw is not None:
        _, f, new, pending = check_transcript(raw)
        if fix and new != raw:
            fixed += f
            space.write_text("transcript.md", new)
        elif new != raw:
            errors += [x + " (lint --fix)" for x in f]
        if pending:
            notes.append(f"transcript.md: {len(pending)} roll(s) still 'narration pending' ({', '.join(pending[:8])}): "
                         "blades journal fill <log#> \"...\"")
    have = space.read_text("status.md")
    if have is not None and state is not None:
        from .export import render_status

        want = render_status(state)
        if have != want:
            if fix:
                space.write_text("status.md", want)
                fixed.append("status.md: re-exported from state.json (was stale or hand-edited)")
            else:
                errors.append("status.md differs from state.json (lint --fix re-exports it)")
    if space.exists("narration/narration.jsonl"):  # round 14: the append-only narration log is never fixed
        from .canon.log import NarrationLog

        errors += [f"narration.jsonl tampered: {p}" for p in NarrationLog(cdir, space=space).verify()[:5]]
    lines = []
    lines += [f"FIXED {x}" for x in fixed]
    lines += [f"ERROR {x}" for x in errors]
    lines += [f"NOTE {x}" for x in notes]
    if not lines:
        lines.append(f"lint: {cdir.name} OK")
    return {"errors": errors, "fixed": fixed, "notes": notes, "text": "\n".join(lines)}
