"""Round 15: the player's hands. Deterministic checks (regex, no LLM) used by the Claude Code hooks.

roll guard  (PreToolUse Bash, flag player_roll_guard = block | warn | off)
    A dice command the player did not pick is stopped before it runs. "Picked" means the player's last message
    names it (the action, resist / armor / accept, the downtime activity, push, flashback...), or says "roll it"
    / "you pick", or answers an offer from the GM's previous reply (an option letter or number, or yes / ok) that
    named it. Fortune rolls, payoffs and entanglements are the GM's and never stopped.

PC voice    (Stop, flag gm_voices_pcs = true | false)
    With the flag off, a reply that gives a PC quoted speech the player didn't write is blocked once.
"""
from __future__ import annotations

import json
import re
import shlex
from pathlib import Path
from typing import Any

RUNNERS = {"just", "blades", "$J", "${J}", '"$J"'}
SKIP_WITH_ARG = {"-f", "-d", "-c", "--justfile", "--working-directory", "--campaign", "--campaigns-dir"}

ACTION_WORDS: dict[str, str] = {
    "hunt": r"hunt|track|shoot|snipe|aim",
    "study": r"stud(y|ies)|research|read|examine|analy[sz]|autopsy|investigat",
    "survey": r"survey|scout|look|search|watch|observe|spot|case\b|check (the|for|out)",
    "tinker": r"tinker|craft|brew|build|fix|repair|pack|rig|forge|pick the lock|lockpick",
    "finesse": r"finesse|sleight|pickpocket|lift|palm|plant|slip|nimbl|drive|steer|cut the rope",
    "prowl": r"prowl|sneak|stealth|hid(e|den|ing)|creep|climb|unseen|quiet|shadow|tail|follow|swing",
    "skirmish": r"skirmish|fight|attack|punch|stab|brawl|wrestl|grab|tackle",
    "wreck": r"wreck|smash|break|blow|burn|explod|sabotag|destroy",
    "attune": r"attune|ghost|spirit|soul|ritual|occult|whisper|calm the room|sens",
    "command": r"command|order|intimidat|threat|demand",
    "consort": r"consort|talk|chat|befriend|social|charm|whisper(ing)? (to|that)|reassur|calm (him|her|them)",
    "sway": r"sway|persuad|convinc|lie\b|lying|bluff|lean on|con\b|trick|seduc",
}
ACTIVITY_WORDS: dict[str, str] = {
    "indulge": r"indulg|destress|de-stress|vice|relax|drink|gambl|stupor|card|unwind|stress",
    "train": r"train|xp|learn|practi[cs]e",
    "recover": r"recover|heal|rest|doctor|medic",
    "acquire_asset": r"acquir|buy|get (a|an|some)|asset|purchase",
    "long_term_project": r"project|thesis|work on|research|ltp|long[- ]term|proof|name the",
    "reduce_heat": r"heat|lay low|lie low|cool (it|things) down",
    "other": r".",
}
RESIST_WORDS = r"resist|armou?r|special|shadow|fortitude|ghost ?veil|accept|take (it|the hit|the harm)|insight|" \
               r"prowess|resolve|no harm|absorb|protect"
GENERIC_GO = re.compile(r"\b(roll(s|ing)?( it| that| for it| the dice)?|go for it|do it|let'?s go|go ahead|yes|yep|yeah|"
                        r"ok(ay)?|sure|please|sounds good|that one|agreed|fine|you (pick|choose|decide)|your call|"
                        r"dice)\b", re.I)
CHOICE = re.compile(r"(^|[\s(\[,;:])(option\s*)?([A-D]|[1-4])(?=$|[\s).,;:!?\]])|\b(one|two|three|four|first|second|"
                    r"third|fourth|both|all)\b")
SPEECH_VERBS = r"says?|said|asks?|asked|answers?|answered|repl(y|ies|ied)|tells?|told|whispers?|whispered|murmurs?|" \
               r"murmured|snaps?|snapped|calls?|called|shouts?|shouted|adds?|added|explains?|explained|offers?|" \
               r"offered|lies|lied|agrees?|agreed|insists?|insisted|mutters?|muttered|breathes|breathed|continues?"


def _strip(text: str) -> str:
    text = re.sub(r"<(system-reminder|local-command[^>]*|command-[a-z]+)>.*?</\1>", " ", text or "", flags=re.S)
    return re.sub(r"<[^>]+>", " ", text)


def _segments(command: str) -> list[list[str]]:
    out = []
    for seg in re.split(r"(?:&&|\|\||;|\n|\|)", command or ""):
        seg = seg.strip()
        if not seg:
            continue
        try:
            toks = shlex.split(seg)
        except ValueError:
            toks = seg.split()
        out.append(toks)
    return out


def _after_runner(toks: list[str]) -> list[str] | None:
    for i, t in enumerate(toks):
        if t in RUNNERS or t.endswith("/blades") or t.endswith("/just"):
            rest = toks[i + 1:]
            j = 0
            while j < len(rest) and rest[j].startswith("-"):
                j += 2 if rest[j] in SKIP_WITH_ARG else 1
            rest = rest[j:]
            if rest and rest[0] == "b":  # `just b roll ...`
                rest = rest[1:]
            return rest
    return None


def _opts(args: list[str]) -> tuple[list[str], dict[str, str]]:
    pos, opts = [], {}
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("--"):
            k = a[2:].replace("-", "_")
            if "=" in k:
                k, v = k.split("=", 1)
            elif i + 1 < len(args) and not args[i + 1].startswith("--"):
                v = args[i + 1]
                i += 1
            else:
                v = "true"
            opts[k] = v
        else:
            pos.append(a)
        i += 1
    return pos, opts


def dice_commands(command: str) -> list[dict[str, Any]]:
    """The player-owned dice moves in a shell command: [{kind, pc, what, raw}]. kind: action | resist | activity |
    choose | engagement | flashback | push."""
    found: list[dict[str, Any]] = []
    for toks in _segments(command):
        rest = _after_runner(toks)
        if not rest:
            continue
        sub, args = rest[0], rest[1:]
        if sub == "call" and args:
            tool, kv = args[0], dict(a.split("=", 1) for a in args[1:] if "=" in a)
            sub = {"action_roll": "roll", "group_action": "group", "resist": "resist", "downtime": "downtime",
                   "consequence": "consequence", "score": "score", "advance": "advance"}.get(tool, tool)
            args = [kv.get("op", "")] if sub in ("downtime", "score", "advance", "consequence") else []
            if sub in ("roll", "group"):
                args = [kv.get("character", kv.get("leader", "")), kv.get("action", "")]
            elif sub == "resist":
                args = [kv.get("character", ""), kv.get("attribute", kv.get("armor", ""))]
            elif sub == "consequence":
                args = [kv.get("character", kv.get("ref", "")), kv.get("choice", kv.get("op", ""))]
            elif sub == "downtime" and kv.get("character"):
                args = [kv["character"], kv.get("activity", "")]
            elif sub == "advance":
                args = [kv.get("op", ""), kv.get("character", ""), kv.get("choice", "")]
            elif sub == "score":
                args = [kv.get("op", "")]
        pos, opts = _opts(args)
        raw = " ".join(rest)[:160]
        manual = "manual_dice" in opts or "dice" in opts
        if sub in ("roll", "group") and len(pos) >= 2:
            if "amend" in opts:
                found.append({"kind": "push", "pc": pos[0], "what": opts["amend"], "raw": raw})
            else:
                found.append({"kind": "action", "pc": pos[0], "what": pos[1].lower(), "raw": raw, "manual": manual})
                if opts.get("player_resist") in ("true", "1", "yes"):
                    found.append({"kind": "resist", "pc": pos[0], "what": opts.get("resist", ""), "raw": raw})
                if "push" in opts or "bargain" in opts:
                    found.append({"kind": "push", "pc": pos[0], "what": opts.get("push") or "bargain", "raw": raw})
        elif sub == "resist" and pos:
            found.append({"kind": "resist", "pc": pos[0], "what": (pos[1] if len(pos) > 1 else "").lower(), "raw": raw})
        elif sub == "consequence" and len(pos) >= 2 and pos[0] not in ("list", "add") \
                and pos[1].lower() not in ("cancel", "protect"):
            found.append({"kind": "resist", "pc": pos[0], "what": pos[1].lower(), "raw": raw})
        elif sub == "harm" and "resist" in opts:
            found.append({"kind": "resist", "pc": pos[0] if pos else "", "what": opts["resist"], "raw": raw})
        elif sub == "downtime" and pos and pos[0] in ("batch", "activities"):
            try:
                items = json.loads(pos[1]) if len(pos) > 1 else []
            except json.JSONDecodeError:
                items = []
            for it in items if isinstance(items, list) else []:
                if isinstance(it, dict):
                    found.append({"kind": "activity", "pc": it.get("character", ""),
                                  "what": str(it.get("activity", "")).lower(), "raw": raw})
        elif sub == "downtime" and len(pos) >= 2 and pos[0] not in ("start", "end", "entanglement"):
            found.append({"kind": "activity", "pc": pos[0], "what": pos[1].lower(), "raw": raw})
        elif sub == "advance" and pos and pos[0] == "choose" and "cancel" not in opts:
            found.append({"kind": "choose", "pc": pos[1] if len(pos) > 1 else "", "what": " ".join(pos[2:]).lower(),
                          "raw": raw})
        elif sub == "score" and pos and pos[0] == "start":
            found.append({"kind": "engagement", "pc": "", "what": opts.get("plan", ""), "raw": raw})
        elif sub == "score" and pos and pos[0] == "flashback":
            found.append({"kind": "flashback", "pc": pos[1] if len(pos) > 1 else "", "what": "flashback", "raw": raw})
    return found


def _mentions(text: str, pattern: str) -> bool:
    return bool(re.search(rf"\b(?:{pattern})", text or "", re.I))


def authorized(move: dict, prompt: str, prev: str) -> bool:
    """Did the player pick this move? prompt = the player's last message, prev = the GM's reply before it."""
    p = _strip(prompt)
    pl = p.lower()
    if not pl.strip():
        return False
    if move.get("manual"):
        return True  # physical dice: the player rolled them
    generic = bool(GENERIC_GO.search(pl))
    choice = bool(CHOICE.search(p))
    answer = generic or choice
    kind, what = move["kind"], (move.get("what") or "").lower()
    if kind == "action":
        pat = ACTION_WORDS.get(what, re.escape(what))
        if _mentions(pl, re.escape(what)) or _mentions(pl, pat):
            return True
        if re.search(r"\broll(s|ing)? (it|that|for it|the dice)\b|\byou (pick|choose|decide)\b|\byour call\b", pl):
            return True
        return answer and bool(re.search(rf"\b{re.escape(what)}\b", prev or "", re.I))
    if kind == "resist":
        if _mentions(pl, RESIST_WORDS):
            return True
        return answer and _mentions(prev, RESIST_WORDS)
    if kind == "activity":
        pat = ACTIVITY_WORDS.get(what, re.escape(what))
        if what == "other" or _mentions(pl, pat) or _mentions(pl, re.escape(what.replace("_", " "))):
            return True
        return answer and _mentions(prev, pat)
    if kind == "choose":
        words = [w for w in re.findall(r"[a-z]{4,}", what) if w not in ("your", "about", "with", "from")]
        if any(w in pl for w in words) or _mentions(pl, r"pick|choose|take|ability|trauma|brag|heat|trouble|tapped|lost"):
            return True
        return answer
    if kind == "engagement":
        return answer or _mentions(pl, r"plan|stealth|assault|decept|occult|social|transport|load|score|job|go\b|"
                                       r"let'?s|start|approach|flashback|enter|break in")
    if kind == "flashback":
        return _mentions(pl, r"flashback|earlier|prepared|planted|beforehand|last night") or \
            (answer and _mentions(prev, r"flashback"))
    if kind == "push":
        return _mentions(pl, r"push|bargain|devil|extra die|\+1d|more effect") or (answer and _mentions(prev, r"push|bargain"))
    return True


def describe(move: dict) -> str:
    k = move["kind"]
    if k == "action":
        return f"{move['pc']} {move['what']} roll"
    if k == "resist":
        return f"{move['pc']} resist ({move.get('what') or 'resist'})"
    if k == "activity":
        return f"{move['pc']} downtime {move['what']}"
    if k == "choose":
        return f"{move['pc']} choice '{move['what'][:40]}'"
    return {"engagement": "the engagement roll (score start)", "flashback": f"{move['pc']} flashback",
            "push": f"{move['pc']} push/bargain"}.get(k, k)


def unpicked(command: str, prompt: str, prev: str) -> list[dict]:
    return [m for m in dice_commands(command) if not authorized(m, prompt, prev)]


# ------------------------------------------------------------------ transcript
def _text_of(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def _is_prompt(ev: dict) -> bool:
    if ev.get("type") != "user" or ev.get("isMeta"):
        return False
    c = (ev.get("message") or {}).get("content")
    if isinstance(c, str):
        return bool(c.strip())
    return isinstance(c, list) and any(isinstance(b, dict) and b.get("type") == "text" for b in c) \
        and not any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c)


def last_exchange(path: str | None) -> tuple[str, str, list[str]]:
    """(the player's last prompt, the GM's reply text before it, the GM's texts since the prompt)."""
    prompt, prev, cur = "", [], []
    last_reply: list[str] = []
    if not path:
        return "", "", []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()  # raw-io: Claude Code session JSONL
    except OSError:
        return "", "", []
    for line in lines:
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if _is_prompt(ev):
            txt = _strip(_text_of((ev.get("message") or {}).get("content"))).strip()
            if not txt or txt.startswith("Caveat:"):
                continue
            prompt = txt
            last_reply = cur or last_reply
            cur = []
            continue
        if ev.get("type") == "assistant":
            t = _text_of((ev.get("message") or {}).get("content"))
            if t.strip():
                cur.append(t)
    prev = last_reply
    return prompt, "\n".join(prev), cur


# ------------------------------------------------------------------ PC voice
def pc_names(state: dict) -> list[str]:
    names: list[str] = []
    for c in (state.get("characters") or {}).values():
        for n in (c.get("name"), c.get("alias"), c.get("real_name")):
            if n:
                names += [w for w in str(n).split() if len(w) >= 3]
    return list(dict.fromkeys(names))


QUOTE = r"[\"“”«»]"


def pc_speech(texts: list[str], names: list[str], prompt: str = "") -> list[str]:
    """Quoted lines the GM put in a PC's mouth this turn (and the player didn't write)."""
    if not names:
        return []
    nm = "|".join(re.escape(n) for n in names)
    pl = re.sub(r"[^\w\s]", "", (prompt or "").lower())
    hits: list[str] = []
    pats = [
        rf"{QUOTE}([^\"“”«»\n]{{4,}}){QUOTE}[,.!?]?\s*(?:{nm})\s+(?:{SPEECH_VERBS})\b",       # "..." Ash says
        rf"\b(?:{nm})\s+(?:{SPEECH_VERBS})\b[^\"“”«»\n]{{0,40}}{QUOTE}([^\"“”«»\n]{{4,}}){QUOTE}",  # Ash says, "..."
        rf"\b(?:{nm})\s*:\s*{QUOTE}([^\"“”«»\n]{{4,}}){QUOTE}",                                # Ash: "..."
    ]
    for t in texts:
        body = re.sub(r"```.*?```", "", t or "", flags=re.S)
        for pat in pats:
            for m in re.finditer(pat, body):
                q = m.group(1).strip()
                if re.sub(r"[^\w\s]", "", q.lower())[:40].strip() in pl:
                    continue
                hits.append(q[:80])
        # a blockquote of speech right after a line that hands it to a PC ("Ash leans in:" / "Ash answers.")
        for m in re.finditer(rf"^[^\n]*\b(?:{nm})\s+(?:\w+\s+){{0,2}}(?:{SPEECH_VERBS})\b[^\n]*\n+>\s*{QUOTE}?([^\n]{{4,}})",
                             body, re.M):
            q = m.group(1).strip().strip("\"“”*_")
            if re.sub(r"[^\w\s]", "", q.lower())[:40].strip() not in pl and not q.startswith("*"):
                hits.append(q[:80])
    return list(dict.fromkeys(hits))


# ------------------------------------------------------------------ voice table: the same checks inside the tools
def tool_moves(tool: str, args: dict) -> list[dict]:
    """The player-owned moves of one MCP tool call (same kinds as dice_commands)."""
    a = args or {}
    raw = f"{tool} " + " ".join(f"{k}={v}" for k, v in a.items() if k not in ("campaign", "narration"))[:150]
    manual = bool(a.get("manual_dice"))
    out: list[dict] = []
    if tool in ("action_roll", "group_action"):
        pc = a.get("character") or a.get("leader") or ""
        if a.get("amend_last"):
            return [{"kind": "push", "pc": pc, "what": a["amend_last"], "raw": raw}]
        out.append({"kind": "action", "pc": pc, "what": str(a.get("action") or "").lower(), "raw": raw,
                    "manual": manual})
        if a.get("player_chose_resist"):
            out.append({"kind": "resist", "pc": pc, "what": str(a.get("resist") or ""), "raw": raw})
        if a.get("push") or a.get("devils_bargain"):
            out.append({"kind": "push", "pc": pc, "what": a.get("push") or "bargain", "raw": raw})
    elif tool == "resist":
        out.append({"kind": "resist", "pc": a.get("character", ""),
                    "what": str(a.get("attribute") or a.get("armor") or "").lower(), "raw": raw, "manual": manual})
    elif tool == "consequence" and a.get("op") in ("resist", "accept"):
        out.append({"kind": "resist", "pc": a.get("character") or a.get("ref") or "",
                    "what": str(a.get("choice") or a.get("op")).lower(), "raw": raw, "manual": manual})
    elif tool == "harm" and a.get("resist"):
        out.append({"kind": "resist", "pc": a.get("character", ""), "what": str(a["resist"]), "raw": raw})
    elif tool == "downtime" and a.get("op") == "activity" and a.get("character"):
        out.append({"kind": "activity", "pc": a["character"], "what": str(a.get("activity") or "").lower(),
                    "raw": raw, "manual": manual})
    elif tool == "downtime" and a.get("op") == "activities":
        for it in a.get("activities") or []:
            if isinstance(it, dict):
                out.append({"kind": "activity", "pc": it.get("character", ""),
                            "what": str(it.get("activity", "")).lower(), "raw": raw})
    elif tool == "advance" and a.get("op") == "choose" and not a.get("cancel"):
        out.append({"kind": "choose", "pc": a.get("character") or "", "what": str(a.get("choice") or "").lower(),
                    "raw": raw})
    elif tool == "score" and a.get("op") == "start":
        out.append({"kind": "engagement", "pc": "", "what": a.get("plan_type", ""), "raw": raw, "manual": manual})
    elif tool == "score" and a.get("op") == "flashback":
        out.append({"kind": "flashback", "pc": a.get("character") or "", "what": "flashback", "raw": raw})
    return out


GUARDED_TOOLS = {"action_roll", "group_action", "resist", "consequence", "harm", "downtime", "advance", "score"}

# advisory prompt framing: `[HH:MM:SS] text <!-- advise-seg:id -->`, `[heard ...]` / `[amend ...]` metadata lines
_TS = re.compile(r"^\s*\[\d{1,2}:\d{2}(?::\d{2})?\]\s*")
_META = re.compile(r"^\s*\[(?:heard|amend)\b[^\n]*\]\s*$")


def player_text(prompt: str) -> str:
    """The words the player said or typed, without advisory's framing (timestamps, segment ids, metadata)."""
    text = re.sub(r"<!--.*?-->", " ", prompt or "", flags=re.S)
    lines = [_TS.sub("", l).rstrip() for l in text.splitlines() if not _META.match(l)]
    return "\n".join(l for l in lines if l.strip()).strip()
