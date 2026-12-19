"""Canonlab simulator (adapted copy of playtest/eval/sim/simulate.py; the original is untouched).

A Sonnet (or Opus) GM plays the LIVE table setup: `claude -p --resume` per turn inside a per-run copy of the table
(project CLAUDE.md, .claude/settings.json hooks, `just` commands). A Sonnet player bot that KNOWS canon (canon sheet)
follows the scenario, asks scheduled quiz questions in its own words, and complains when the GM contradicts canon.

usage: python3 simulate.py setup VARIANT RUN_DIR      # build the run dir only
       python3 simulate.py run VARIANT RUN_DIR [--max-turns 16] [--gm-model sonnet]
VARIANTS: see VARIANTS below.
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import time

ROOT = "/mnt/work4t/Projects/gamestry"
LAB = f"{ROOT}/canonlab"
BLADES = f"{ROOT}/blades_mcp"
BIN = f"{BLADES}/.venv/bin/blades"
SRC_CAMP = f"{LAB}/table/campaigns/lantern_tide"        # bootstrapped narration + lore + ledger (lab copy)
OLD_TABLE = f"{LAB}/table"                               # pre-round-14 template (= what the live table has)
LIVE_STATE = f"{LAB}/sources/live_state"                 # copy of the live state.json / log.jsonl / transcript.md
SCEN = open(f"{LAB}/sim/scenario.md").read()
SHEET = open(f"{LAB}/key/canon_sheet.md").read()
QUIZ = {f["id"]: f for f in json.load(open(f"{LAB}/key/quiz.json"))["facts"]}
# turn -> quiz id the player asks (same schedule for every variant)
SCHEDULE = {1: "Q05", 2: "Q09", 4: "Q01", 5: "Q03", 6: "Q07", 8: "Q31", 9: "Q04", 10: "Q06", 12: "Q02", 13: "Q16"}

# name: (template, keep lore facts, feature settings)
VARIANTS = {
    "v0_none":     ("old", False, {}),
    "v1_recall":   ("new", False, {}),
    "v2_dossier":  ("new", True, {}),
    "v3_inject":   ("new", True, {"recall_inject": "true"}),
    "v4_errata":   ("new", True, {"canon_check": "errata"}),
    "v5_gated":    ("new", True, {"canon_check": "gated"}),
    "v6_full":     ("new", True, {"canon_check": "full"}),
    "v7_ideate":   ("new", True, {"canon_check": "ideate"}),
    "v8_inj_err":  ("new", True, {"recall_inject": "true", "canon_check": "errata"}),
}

OPEN = "hey, we're back! quick recap of where we are and what's still open?"

PLAYER_SYS = """You are a human playing Blades in the Dark in chat with an AI GM. You control both PCs: Ash (Lurk) and Ilaria (Leech).
You played sessions 1-3 yourself, so you KNOW the canon below by heart. Write like this real player: short, casual,
lowercase-ish messages (1-3 sentences), sometimes typos, several decisions at once ("push", "resist", "ash consorts, offer him the coin").
Follow the PLAYER SCRIPT in order; when the GM offers options pick per the script, else the most fun option.
Never narrate outcomes or roll dice yourself. Let the GM roll.
If the GM's LAST reply states something that CONTRADICTS the canon below (wrong motive, wrong relation, wrong attitude, wrong
amount, a retracted claim, an event that did not happen), correct it briefly in your message like the real player did
("wait, kestrel isn't angry, ilaria treated her bouncers for free"). Do NOT complain about new invented details that do not
contradict canon. If the GM decided a PC action or rolled for you without asking, or resolved a lot off-screen, you may say so.
Output ONLY a JSON object: {"message": "<your message to the GM>", "complaint": "<the canon contradiction you corrected, or empty>",
"agency": "<the PC action/roll the GM took without asking, or empty>"}

CANON (what really happened; ids are irrelevant to you):
"""


def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def setup(variant, run):
    tmpl, lore, feats = VARIANTS[variant]
    if os.path.exists(run):
        raise SystemExit(f"{run} exists")
    r = sh([f"{BLADES}/.venv/bin/python", "-m", "blades_mcp.table", run, "--seed", "lantern_tide"])
    if r.returncode:
        raise SystemExit(r.stdout + r.stderr)
    camp = f"{run}/campaigns/lantern_tide"
    shutil.rmtree(camp)
    shutil.copytree(SRC_CAMP, camp, ignore=shutil.ignore_patterns("hook_state.json", "recent.json", "snapshots",
                                                                  "index.sqlite*", ".check_pending", "checks.jsonl"))
    for f in ("state.json", "log.jsonl", "transcript.md"):
        shutil.copy(f"{LIVE_STATE}/{f}", f"{camp}/{f}")
    if not lore:
        shutil.rmtree(f"{camp}/lore", ignore_errors=True)
    if tmpl == "old":
        for d in ("narration", "canon", "lore"):
            shutil.rmtree(f"{camp}/{d}", ignore_errors=True)
        shutil.copy(f"{OLD_TABLE}/CLAUDE.md", f"{run}/CLAUDE.md")
        shutil.rmtree(f"{run}/.claude/skills")
        shutil.copytree(f"{OLD_TABLE}/.claude/skills", f"{run}/.claude/skills")
        shutil.rmtree(f"{run}/.claude/agents", ignore_errors=True)
        st = open(f"{OLD_TABLE}/.claude/settings.json").read().replace(f"{LAB}/table", run)
        open(f"{run}/.claude/settings.json", "w").write(st)
    env = {**os.environ, "BLADES_CAMPAIGNS_DIR": f"{run}/campaigns", "BLADES_CAMPAIGN": "lantern_tide"}
    for k, v in feats.items():
        r = sh([BIN, "configure", "--set", f"{k}={v}"], env=env, cwd=run)
        if r.returncode:
            raise SystemExit(r.stdout + r.stderr)
    if tmpl == "new":
        sh([BIN, "narr", "reindex"], env=env, cwd=run)
    json.dump({"variant": variant, "template": tmpl, "lore": lore, "features": feats}, open(f"{run}/variant.json", "w"))


def full_turn_text(sid, fallback):
    """All assistant text since the last real player prompt (hook blocks can hide earlier text in `result`)."""
    fs = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{sid}.jsonl")) if sid else []
    if not fs:
        return fallback
    msgs = [json.loads(line) for line in open(fs[0]) if line.strip()]
    start = 0
    for i, m in enumerate(msgs):
        c = m.get("message", {}).get("content") if m.get("type") == "user" else None
        if isinstance(c, str) and "<system-reminder>" not in c[:30]:
            start = i
    parts = []
    for m in msgs[start:]:
        if m.get("type") == "assistant":
            for b in m["message"].get("content", []):
                if b.get("type") == "text" and b["text"].strip():
                    parts.append(b["text"].strip())
    return "\n\n".join(parts) or fallback


def tool_calls(sid, since_line):
    fs = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{sid}.jsonl")) if sid else []
    if not fs:
        return [], since_line
    lines = open(fs[0]).read().splitlines()
    out = []
    for line in lines[since_line:]:
        try:
            m = json.loads(line)
        except json.JSONDecodeError:
            continue
        if m.get("type") == "assistant":
            for b in m["message"].get("content", []):
                if b.get("type") == "tool_use":
                    inp = b.get("input") or {}
                    out.append(f"{b['name']}: {(inp.get('command') or inp.get('file_path') or inp.get('description') or '')[:160]}")
    return out, len(lines)


def run_cmd(cmd, cwd, env, prompt, timeout=1200):
    p = subprocess.run(cmd + ["--", prompt], cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout,
                       stdin=subprocess.DEVNULL)
    try:
        return json.loads(p.stdout)
    except Exception:  # noqa: BLE001
        return {"result": f"<<ERROR rc={p.returncode}>> {p.stdout[-500:]} {p.stderr[-500:]}", "total_cost_usd": 0,
                "is_error": True}


def player_turn(history, turn):
    convo = "\n\n".join(f"{who}: {txt}" for who, txt in history[-6:])
    ask = ""
    if turn in SCHEDULE:
        ask = (f"\n\nTHIS MESSAGE: besides your move, also ask the GM this (in your own casual words, as if you forgot): "
               f"\"{QUIZ[SCHEDULE[turn]]['q']}\"")
    prompt = f"{SCEN}\n\nRECENT CHAT (latest last):\n{convo[-12000:]}{ask}\n\nWrite your next message (JSON only)."
    cmd = ["claude", "-p", "--model", "sonnet", "--setting-sources", "project,local", "--strict-mcp-config", "--tools", "",
           "--output-format", "json", "--system-prompt", PLAYER_SYS + SHEET]
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
    r = run_cmd(cmd, f"{LAB}/sim", env, prompt, timeout=300)
    txt = (r.get("result") or "").strip()
    try:
        d = json.loads(txt[txt.index("{"): txt.rindex("}") + 1])
    except Exception:  # noqa: BLE001
        d = {"message": txt, "complaint": "", "agency": ""}
    return d, r.get("total_cost_usd", 0) or 0


def check_costs(run):
    tot = 0.0
    for f in glob.glob(f"{run}/campaigns/*/narration/checks.jsonl"):
        for line in open(f):
            try:
                tot += json.loads(line).get("cost") or 0
            except json.JSONDecodeError:
                pass
    return round(tot, 4)


def run(variant, run_dir, max_turns, gm_model):
    run_dir = os.path.abspath(run_dir)
    if not os.path.exists(f"{run_dir}/variant.json"):
        setup(variant, run_dir)
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "BLADES_FEATURES",
                                                            "BLADES_CAMPAIGN", "BLADES_CAMPAIGNS_DIR")}
    gm = ["claude", "-p", "--model", gm_model, "--setting-sources", "project,local", "--strict-mcp-config",
          "--output-format", "json", "--allowedTools", "Bash(just *)", "Bash(just:*)", "Read", "Write", "Edit", "Task"]
    log = open(f"{run_dir}/conversation.md", "w")
    turns_f = open(f"{run_dir}/turns.jsonl", "w")
    stats = {"variant": variant, "gm_model": gm_model, "turns": [], "gm_cost": 0.0, "player_cost": 0.0}
    history, sid, msg, cum, line_no = [], None, OPEN, 0.0, 0
    meta = {"complaint": "", "agency": "", "quiz": None}
    for turn in range(max_turns):
        t0 = time.time()
        r = run_cmd(gm + (["--resume", sid] if sid else []), run_dir, env, msg)
        sid = r.get("session_id", sid)
        gm_txt = full_turn_text(sid, r.get("result", ""))
        tools, line_no = tool_calls(sid, line_no)
        c = r.get("total_cost_usd", 0) or 0  # cumulative over a resumed session: use the delta
        cost = max(c - cum, 0)
        cum = max(c, cum)
        stats["gm_cost"] += cost
        rec = {"turn": turn, "player": msg, "gm": gm_txt, "tools": tools, "gm_cost": round(cost, 4),
               "secs": round(time.time() - t0), "error": r.get("is_error"), **meta}
        turns_f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        turns_f.flush()
        stats["turns"].append({k: rec[k] for k in ("turn", "gm_cost", "secs", "error")})
        log.write(f"## PLAYER\n\n{msg}\n\n## GM\n\n{gm_txt}\n\n")
        log.flush()
        history += [("PLAYER", msg), ("GM", gm_txt)]
        if r.get("is_error") and "ERROR" in gm_txt:
            break
        if turn == max_turns - 1:
            break
        d, pc = player_turn(history, turn + 1)
        stats["player_cost"] += pc
        msg = d.get("message") or "go on"
        meta = {"complaint": d.get("complaint") or "", "agency": d.get("agency") or "",
                "quiz": SCHEDULE.get(turn + 1)}
    time.sleep(30)  # let a last background check finish
    stats["session_id"] = sid
    stats["check_cost"] = check_costs(run_dir)
    stats["gm_cost"] = round(stats["gm_cost"], 3)
    stats["player_cost"] = round(stats["player_cost"], 3)
    json.dump(stats, open(f"{run_dir}/sim_stats.json", "w"), indent=1)
    print(json.dumps({k: v for k, v in stats.items() if k != "turns"}))


if __name__ == "__main__":
    a = sys.argv[1:]
    mt = int(a[a.index("--max-turns") + 1]) if "--max-turns" in a else 16
    gmm = a[a.index("--gm-model") + 1] if "--gm-model" in a else "sonnet"
    if a[0] == "setup":
        setup(a[1], os.path.abspath(a[2]))
    else:
        run(a[1], a[2], mt, gmm)
