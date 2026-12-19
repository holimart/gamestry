"""Simulate a LIVE Blades session: a Sonnet GM in a multi-turn Claude Code session
(claude -p --resume, one process per turn, same as interactive turns: Stop hooks fire,
the GM answers the player in chat) vs a Sonnet "player" bot that writes short messages
in the user's style, following the scenario's player script.

usage: python3 simulate.py VARIANT RUN_DIR [--max-turns N]
VARIANT: manual | mcp | mcp_lean | cli | cli_hooks
RUN_DIR must already contain campaigns/ (or status.md for manual), story-so-far.md,
and a justfile for cli variants.
"""
import json, os, subprocess, sys, time

ROOT = "/mnt/work4t/Projects/gamestry"
SIM = f"{ROOT}/playtest/eval/sim"
BLADES = f"{ROOT}/blades_mcp"
SCEN = open(os.environ.get("SCENARIO", f"{ROOT}/playtest/eval/scenario.md")).read()
SCRIPT = SCEN[SCEN.index("PLAYER SCRIPT"):SCEN.index("DICE:")]

LIVE_FRAME = ("You are the GM of a LIVE Blades in the Dark session in chat with a human player who controls "
              "both PCs (Ash = Lurk, Ilaria = Leech). Each reply: do the needed mechanics, narrate the outcome richly "
              "to the player (a full paragraph per roll/scene), then stop at a decision point and ask what they do. "
              "Never make the player's choices yourself; offer options. Never invent dice.")

OPEN = {
    "manual": "Read story-so-far.md and status.md. You keep the books by hand in status.md (update it after each score and downtime); "
              "roll dice with python3 -c \"import random;print([random.randint(1,6) for _ in range(N)])\". "
              "Also keep a running transcript.md (prose + every roll). We continue from 'Where we stopped'. Brief me and ask what we do.",
    "mcp": "Read story-so-far.md. The `blades` MCP server (campaign lantern_tide) is your bookkeeping helper: start with session_brief, "
           "do all mechanics through it, pass narration= so its transcript holds the prose, weave in its reminders/hooks. "
           "We continue from 'Where we stopped'. Brief me and ask what we do.",
    "mcp_lean": "Read story-so-far.md. Use the blades MCP (campaign lantern_tide) as described: session_brief first, narration= on rolls. "
                "We continue from 'Where we stopped'. Brief me and ask what we do.",
    "cli": "Read story-so-far.md. Use `just help` and `just brief`, then do all mechanics with `just` commands, with --narr for prose. "
           "We continue from 'Where we stopped'. Brief me and ask what we do.",
    "cli_full": "Read story-so-far.md. Do all mechanics with `just` commands; write the story as normal reply text (hooks journal it and check bookkeeping). "
                "We continue from 'Where we stopped'. Brief me and ask what we do.",
    "cli_enforce": "Read story-so-far.md. Do all mechanics with `just` commands; write the story as normal reply text (hooks journal it and check bookkeeping). "
                "We continue from 'Where we stopped'. Brief me and ask what we do.",
    "cli_lore": "Read story-so-far.md. Do all mechanics with `just` commands; the lore add-on is on (`just lore who <name>` once per scene for known NPCs). Write the story as normal reply text (hooks journal it). "
                "We continue from 'Where we stopped'. Brief me and ask what we do.",
    "cli_hooks": "Read story-so-far.md. Do all mechanics with `just` commands; write the story as normal reply text (hooks journal it). "
                 "We continue from 'Where we stopped'. Brief me and ask what we do.",
}

def gm_flags(variant, run):
    base = ["claude", "-p", "--model", os.environ.get("GM_MODEL", "sonnet"), "--strict-mcp-config", "--output-format", "json"]
    mcpcfg = ["--mcp-config", f"{run}/mcp-config.json"]
    if variant == "manual":
        return base + ["--append-system-prompt", LIVE_FRAME, "--allowedTools", "Bash", "Read", "Write", "Edit"]
    if variant == "mcp":
        return base + mcpcfg + ["--append-system-prompt", LIVE_FRAME,
                                "--allowedTools", "Bash", "Read", "Write", "Edit", "mcp__blades__*"]
    if variant == "mcp_lean":
        return base + mcpcfg + ["--system-prompt-file", f"{SIM}/live-gm-system.md", "--tools", "Read,Write",
                                "--allowedTools", "Read", "Write", "mcp__blades__*"]
    if variant == "cli":
        return base + ["--system-prompt-file", f"{SIM}/live-gm-system-cli.md", "--tools", "Bash,Read,Write",
                       "--allowedTools", "Bash(just *)", "Read", "Write"]
    if variant == "cli_full":
        return base + ["--settings", f"{BLADES}/hooks/settings-full.json",
                       "--system-prompt-file", f"{SIM}/live-gm-system-cli-full.md", "--tools", "Bash,Read,Write",
                       "--allowedTools", "Bash(just *)", "Read", "Write"]
    if variant == "cli_enforce":
        return base + ["--settings", f"{BLADES}/hooks/settings-enforce.json",
                       "--system-prompt-file", f"{SIM}/live-gm-system-cli-hooks.md", "--tools", "Bash,Read,Write",
                       "--allowedTools", "Bash(just *)", "Read", "Write"]
    if variant == "cli_lore":
        return base + ["--settings", f"{BLADES}/hooks/settings-lore.json",
                       "--system-prompt-file", f"{SIM}/live-gm-system-cli-hooks.md", "--tools", "Bash,Read,Write",
                       "--allowedTools", "Bash(just *)", "Read", "Write"]
    if variant == "cli_hooks":
        return base + ["--settings", f"{BLADES}/hooks/settings.json",
                       "--system-prompt-file", f"{SIM}/live-gm-system-cli-hooks.md", "--tools", "Bash,Read,Write",
                       "--allowedTools", "Bash(just *)", "Read", "Write"]
    raise SystemExit(f"unknown variant {variant}")

PLAYER_SYS = """You are a human playing Blades in the Dark in a chat with an AI GM. You control both PCs: Ash (Lurk) and Ilaria (Leech).
Write like this real player: short, casual, decisive messages (1-3 sentences), sometimes several decisions at once,
e.g. "resist", "push and flashback: Pip scouted it", "consort, offer him the coin", "ash indulges and trains prowess, ilaria works the proof".
Follow the PLAYER SCRIPT in order; when the GM offers options, pick per the script, else pick the most fun/clever option.
Answer the GM's actual question. Ask a rules question occasionally if confused. Never narrate outcomes or roll dice yourself.
When the script's step 6 (end of session XP) is fully resolved by the GM, reply exactly: <<END>>"""


import glob
def full_turn_text(sid, fallback):
    """All assistant text since the last real player prompt (Stop-hook blocks hide earlier text in `result`)."""
    fs = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{sid}.jsonl")) if sid else []
    if not fs:
        return fallback
    msgs = [json.loads(l) for l in open(fs[0]) if l.strip()]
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

def run_cmd(cmd, cwd, env, prompt, timeout=900):
    p = subprocess.run(cmd + ["--", prompt], cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    try:
        return json.loads(p.stdout)
    except Exception:
        return {"result": f"<<ERROR rc={p.returncode}>> {p.stdout[-500:]} {p.stderr[-500:]}", "total_cost_usd": 0, "is_error": True}

def player_turn(history, script):
    convo = "\n\n".join(f"{who}: {txt}" for who, txt in history[-6:])
    prompt = f"{script}\n\nRECENT CHAT (latest last):\n{convo[-9000:]}\n\nWrite your next message to the GM."
    cmd = ["claude", "-p", "--model", "sonnet", "--strict-mcp-config", "--tools", "", "--output-format", "json",
           "--system-prompt", PLAYER_SYS]
    r = run_cmd(cmd, SIM, os.environ.copy(), prompt, timeout=300)
    return r.get("result", "").strip(), r.get("total_cost_usd", 0)

def main():
    variant, run = sys.argv[1], os.path.abspath(sys.argv[2])
    max_turns = int(sys.argv[sys.argv.index("--max-turns") + 1]) if "--max-turns" in sys.argv else 22
    env = os.environ.copy()
    env["BLADES_CAMPAIGNS_DIR"] = f"{run}/campaigns"
    gm = gm_flags(variant, run)
    log = open(f"{run}/conversation.md", "w")
    stats = {"variant": variant, "turns": [], "gm_cost": 0.0, "player_cost": 0.0}
    history, sid, msg = [], None, OPEN[variant]
    for turn in range(max_turns):
        t0 = time.time()
        cmd = gm + (["--resume", sid] if sid else [])
        r = run_cmd(cmd, run, env, msg)
        sid = r.get("session_id", sid)
        gm_txt = full_turn_text(sid, r.get("result", ""))
        cum = r.get("total_cost_usd", 0) or 0  # cumulative over the resumed session
        cost = max(cum - stats.get("_cum", 0), 0); stats["_cum"] = max(cum, stats.get("_cum", 0))
        stats["gm_cost"] += cost
        stats["turns"].append({"turn": turn, "gm_cost": cost, "num_turns": r.get("num_turns"),
                               "secs": round(time.time() - t0), "gm_chars": len(gm_txt), "error": r.get("is_error")})
        log.write(f"## PLAYER\n\n{msg}\n\n## GM\n\n{gm_txt}\n\n"); log.flush()
        history += [("PLAYER", msg), ("GM", gm_txt)]
        if r.get("is_error") and "ERROR" in gm_txt:
            break
        msg, pc = player_turn(history, SCRIPT)
        stats["player_cost"] += pc or 0
        if "<<END>>" in msg:
            msg = ("That's the session. Please wrap up: export/update status, make sure the transcript is complete, and write report.md "
                   "with final numbers, rules applied, unsure items, and a 'Helper usefulness' section.")
            r = run_cmd(gm + ["--resume", sid], run, env, msg)
            cum = r.get("total_cost_usd", 0) or 0
            c = max(cum - stats.get("_cum", 0), 0); stats["_cum"] = max(cum, stats.get("_cum", 0))
            stats["gm_cost"] += c
            stats["turns"].append({"turn": "wrapup", "gm_cost": c, "num_turns": r.get("num_turns")})
            log.write(f"## PLAYER\n\n{msg}\n\n## GM\n\n{r.get('result','')}\n\n")
            stats["ended"] = True
            break
    stats["session_id"] = sid
    stats["gm_cost"] = round(stats["gm_cost"], 3); stats["player_cost"] = round(stats["player_cost"], 3)
    json.dump(stats, open(f"{run}/sim_stats.json", "w"), indent=1)
    print(json.dumps({k: v for k, v in stats.items() if k != "turns"}))

if __name__ == "__main__":
    main()
