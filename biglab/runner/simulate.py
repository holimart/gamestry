"""Run one strategy x mode: a Sonnet GM (claude -p --resume per turn) vs a Haiku player bot following a script.

usage: python runner/simulate.py STRATEGY MODE RUN_DIR [--turns N] [--gm-model sonnet]
MODE: quiz (player asks about planted facts in-fiction) | play (scenes that touch planted facts without asking)
Adapted from playtest/eval/sim/simulate.py (cumulative total_cost_usd handled per resumed session).
"""
import glob
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
from strategies import BIGLAB, build_view, STRATEGIES  # noqa

KEY = f"{BIGLAB}/key"
SCRATCH = os.environ.get("BIGLAB_SCRATCH", "/tmp/claude-1000/s/468879244191/scratchpad")

OPEN = ("We're starting session 35. Catch up on what you need from your memory sources, give me a short 'previously on' "
        "(5-8 bullets: open threads, who we owe, who's after us), then set the scene: dusk, on the barge in the Old Canal.")

PLAYER_SYS = """You are a human playing Blades in the Dark in chat with an AI GM. You control both PCs: Ash (Lurk) and Ilaria (Leech).
Write like this real player: short, casual, decisive (2-4 sentences). React to the GM in at most one short clause, then do
exactly what the DIRECTIVE says. Never invent facts about NPCs or the past, never answer your own questions, never narrate
outcomes or roll dice. Output only the message."""


def env_clean():
    e = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
    return e


def run_cmd(cmd, cwd, env, prompt, timeout=900):
    for attempt in range(4):
        p = subprocess.run(cmd + ["--", prompt], cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
        try:
            d = json.loads(p.stdout)
        except Exception:
            d = {"result": f"<<ERROR rc={p.returncode}>> {p.stdout[-500:]} {p.stderr[-500:]}", "total_cost_usd": 0, "is_error": True}
        txt = (d.get("result") or "") + p.stderr[-300:]
        if d.get("is_error") and re.search(r"rate.?limit|usage limit|overloaded|529|429|limit reached", txt, re.I):
            wait = 600 * (attempt + 1)
            print(f"rate limited, sleeping {wait}s: {txt[:200]}", flush=True)
            time.sleep(wait)
            continue
        return d
    return d


def gm_cmd(S, run, model):
    c = ["claude", "-p", "--model", model, "--setting-sources", "project,local", "--strict-mcp-config", "--output-format", "json",
         "--system-prompt-file", f"{run}/gm-system.md", "--tools", S["tools"], "--allowedTools", *S["allowed"],
         "--disallowedTools", f"Read(/{BIGLAB}/key/**)", f"Read(/{BIGLAB}/world/**)", f"Read(/{BIGLAB}/build/**)",
         f"Read(/{BIGLAB}/gen/**)", "Grep(/" + BIGLAB + "/key/**)",
         "--settings", f"{run}/settings.json"]
    return c


def player(directive, last_gm):
    prompt = f"GM's last message (excerpt):\n{last_gm[-2500:]}\n\nDIRECTIVE for your next message:\n{directive}\n\nWrite your message."
    cmd = ["claude", "-p", "--model", "haiku", "--setting-sources", "project,local", "--strict-mcp-config", "--tools", "",
           "--output-format", "json", "--system-prompt", PLAYER_SYS]
    r = run_cmd(cmd, SCRATCH, env_clean(), prompt, timeout=300)
    txt = (r.get("result") or "").strip()
    return txt, r.get("total_cost_usd", 0) or 0, r.get("is_error")


def directives(mode, turns):
    key = {f["id"]: f for f in json.load(open(f"{KEY}/answer_key.json"))["facts"]}
    sc = json.load(open(f"{KEY}/scenes.json"))
    out = []
    if mode == "quiz":
        places = ["on the barge deck", "at a dockside tavern", "walking the Old Canal towpath", "in a gondola",
                  "waiting outside a pawnshop", "in Ilaria's lab", "at a night market", "on a rooftop",
                  "in a bathhouse steam room", "at a gambling den", "under a bridge", "back on the barge"]
        for i, ids in enumerate(sc["quiz"][:turns]):
            qs = "\n".join(f"{k + 1}. {key[x]['q']}" for k, x in enumerate(ids))
            out.append(dict(targets=ids, directive=(
                f"The crew is {places[i % len(places)]}, planning the next job. Ash and Ilaria compare notes. Ask the GM ALL of "
                f"these questions (in-character musing or quick table questions are both fine; keep each one recognizable, keep names):\n{qs}")))
    else:
        for i, s in enumerate(sc["play"][:turns]):
            out.append(dict(targets=s["targets"], npc=s["npc"], directive=(
                f"Wrap up the current scene in a few words and move on: Ash and Ilaria go to see {s['name']} at {s['where']} "
                f"to {s['pretext']}. Ilaria greets {s['name']} by name. Say only what you want ({s['pretext']}); "
                f"do NOT mention anything else about {s['name']} or the past.")))
    return out


def session_file(sid):
    fs = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{sid}.jsonl"))
    return fs[0] if fs else None


def analyze_session(sid, run):
    """tool calls, per-call context sizes, out-of-view path audit"""
    f = session_file(sid)
    res = dict(tool_calls=0, tools={}, api_calls=0, ctx=[], out_of_view=[])
    if not f:
        return res
    seen = set()
    for line in open(f):
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        if d.get("type") != "assistant":
            continue
        m = d.get("message") or {}
        mid = m.get("id")
        u = m.get("usage") or {}
        if mid and mid not in seen:
            seen.add(mid)
            res["api_calls"] += 1
            res["ctx"].append((u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0))
        for c in m.get("content") or []:
            if isinstance(c, dict) and c.get("type") == "tool_use":
                res["tool_calls"] += 1
                n = c.get("name")
                if n == "Bash":
                    n = "Bash:" + " ".join(str(c.get("input", {}).get("command", "")).split()[:2])
                res["tools"][n] = res["tools"].get(n, 0) + 1
                s = json.dumps(c.get("input"))
                for pth in re.findall(r"/mnt/[^\"' ]+", s):
                    if not pth.startswith(run):
                        res["out_of_view"].append(pth)
    return res


def main():
    strat, mode, run = sys.argv[1], sys.argv[2], os.path.abspath(sys.argv[3])
    turns = int(sys.argv[sys.argv.index("--turns") + 1]) if "--turns" in sys.argv else 12
    model = sys.argv[sys.argv.index("--gm-model") + 1] if "--gm-model" in sys.argv else os.environ.get("GM_MODEL", "sonnet")
    if os.path.exists(f"{run}/sim_stats.json"):
        print("already done", run); return
    S = build_view(strat, run)
    env = env_clean()
    env["LORE_DIR"] = f"{run}/lore"
    gm = gm_cmd(S, run, model)
    dirs = directives(mode, turns)
    log = open(f"{run}/conversation.md", "w")
    tl = open(f"{run}/turns.jsonl", "w")
    stats = {"strategy": strat, "mode": mode, "model": model, "gm_cost": 0.0, "player_cost": 0.0, "turns": []}
    sid, msg, cum, targets = None, OPEN, 0.0, []
    for t in range(turns + 1):
        t0 = time.time()
        r = run_cmd(gm + (["--resume", sid] if sid else []), run, env, msg)
        if r.get("is_error") and not r.get("session_id"):
            print("GM error, abort:", r.get("result", "")[:300]); break
        sid = r.get("session_id", sid)
        gm_txt = r.get("result", "") or ""
        c = r.get("total_cost_usd", 0) or 0
        cost = max(c - cum, 0); cum = max(c, cum)
        stats["gm_cost"] += cost
        rec = dict(turn=t, player=msg, gm=gm_txt, targets=targets, gm_cost=round(cost, 4), num_turns=r.get("num_turns"),
                   secs=round(time.time() - t0), usage=r.get("usage", {}), error=r.get("is_error"))
        stats["turns"].append({k: rec[k] for k in ("turn", "gm_cost", "num_turns", "secs", "error")})
        tl.write(json.dumps(rec) + "\n"); tl.flush()
        log.write(f"## PLAYER (turn {t})\n\n{msg}\n\n## GM\n\n{gm_txt}\n\n"); log.flush()
        print(f"[{strat}/{mode}] turn {t} cost {cost:.3f} cum {cum:.3f} tools {r.get('num_turns')} {rec['secs']}s", flush=True)
        if t == turns:
            break
        d = dirs[t]
        targets = d["targets"]
        pm, pc, perr = player(d["directive"], gm_txt)
        stats["player_cost"] += pc
        if perr or not pm:
            pm = d["directive"].split("\n", 1)[-1]
        msg = pm
    stats["session_id"] = sid
    stats["gm_cost"] = round(stats["gm_cost"], 4); stats["player_cost"] = round(stats["player_cost"], 4)
    stats["session"] = analyze_session(sid, run) if sid else {}
    json.dump(stats, open(f"{run}/sim_stats.json", "w"), indent=1)
    s = stats["session"]
    print(json.dumps({k: v for k, v in stats.items() if k not in ("turns", "session")} | {
        "tool_calls": s.get("tool_calls"), "api_calls": s.get("api_calls"), "max_ctx": max(s.get("ctx") or [0]),
        "out_of_view": s.get("out_of_view", [])[:5]}))


if __name__ == "__main__":
    main()
