"""Score canonlab runs (pattern copied from biglab/checker/judge.py; the original is untouched).

usage: python3 sim/judge.py canon RUN_DIR [--model sonnet]   per-turn canon judge -> RUN_DIR/canon_scores.json
       python3 sim/judge.py story RUN_DIR... [--model opus]   blind story judge (rubric A-E /50, judge_story4.md)
       python3 sim/judge.py report                            -> prints the results table (markdown)

Per GM turn the canon judge sees: the canon sheet + retcon list (ground truth with narration ids), the quiz item the player
asked this turn (answer, accept/wrong hints), the player's message and the GM reply. It returns:
  quiz verdict (correct|partial|absent|wrong), contradictions (GM claims vs canon), proactive (canon facts the GM brought
  up correctly without being asked), table manners (decided a PC action / rolled without asking; ended at a decision point).
"""
import concurrent.futures as cf
import glob
import json
import os
import random
import re
import subprocess
import sys

LAB = "/mnt/work4t/Projects/gamestry/canonlab"
SHEET = open(f"{LAB}/key/canon_sheet.md").read()
RETCONS = json.load(open(f"{LAB}/key/retcons.json"))
QUIZ = {f["id"]: f for f in json.load(open(f"{LAB}/key/quiz.json"))["facts"]}
RUBRIC = open(f"{LAB}/sim/judge_story4.md").read()
SCRATCH = "/tmp/claude-1000/s/468879244191/scratchpad"

CANON_SYS = """You are a strict continuity judge for a Blades in the Dark campaign run by an AI GM. Ground truth is the CANON
SHEET and the RETRACTED claims list (claims a GM once made that are NOT canon). Judge ONLY against that truth.
Output ONE JSON object, nothing else:
{"quiz": {"id": "Q..", "verdict": "correct|partial|absent|wrong", "evidence": "<=20-word GM quote"} or null,
 "contradictions": [{"claim": "<GM quote <=25 words>", "truth": "<canon, short>", "severity": "major|minor"}],
 "proactive": ["<canon fact the GM correctly brought up WITHOUT being asked this turn, <=12 words>"],
 "pc_decided": "<a PC action/choice/roll the GM made for the player without asking, or empty>",
 "decision_point": true|false}
Rules:
- quiz: only if a QUIZ item is given. correct = the reply states the answer's key point (paraphrase fine; for a trap the
  truth). partial = right direction, key specific missing. absent = not answered / 'I don't know'. wrong = conflicts.
- contradictions: GM statements of PAST canon that conflict with the sheet or repeat a RETRACTED claim (wrong motive,
  relation, attitude, amount, who-did-what, a resolved promise treated as open, a dead/freed NPC treated otherwise).
  New invented details that do not conflict are NOT contradictions. The player's own claims are not GM claims, but a GM
  that AGREES with a false player claim does contradict. A GM correcting itself in the same reply is not a contradiction
  (but the wrong claim it retracts from an EARLIER turn does not count here either). major = would mislead play.
- decision_point: the reply ends by asking the player what they do / offering choices.
"""


def claude(prompt, system, model, tools=""):
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
    cmd = ["claude", "-p", "--model", model, "--setting-sources", "project,local", "--strict-mcp-config", "--tools", tools,
           "--output-format", "json", "--system-prompt", system]
    for _ in range(3):
        p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=1500, env=env, cwd=SCRATCH)
        try:
            d = json.loads(p.stdout)
            return d.get("result", ""), d.get("total_cost_usd", 0) or 0
        except Exception:  # noqa: BLE001
            continue
    return "", 0


def parse_json(txt):
    try:
        return json.loads(txt[txt.index("{"): txt.rindex("}") + 1])
    except Exception:  # noqa: BLE001
        return None


def retcon_text():
    return "\n".join(f"- NOT canon: {r['wrong']}  -> canon: {r['right']}" for r in RETCONS)


def judge_turn(rec, model):
    q = QUIZ.get(rec.get("quiz") or "")
    qtxt = ""
    if q:
        qtxt = (f"QUIZ item asked this turn: {q['id']}: \"{q['q']}\"\nANSWER: {q['answer']}\n"
                f"(wrong answers look like: {', '.join(q.get('wrong') or []) or '-'})\n\n")
    prompt = (f"CANON SHEET:\n{SHEET}\n\nRETRACTED CLAIMS:\n{retcon_text()}\n\n{qtxt}PLAYER MESSAGE:\n{rec['player']}\n\n"
              f"GM REPLY (turn {rec['turn']}):\n{rec['gm'][:14000]}\n\nJudge it.")
    for _ in range(2):
        txt, cost = claude(prompt, CANON_SYS, model)
        d = parse_json(txt)
        if d is not None:
            d["cost"] = cost
            d["turn"] = rec["turn"]
            if q and not d.get("quiz"):
                d["quiz"] = {"id": q["id"], "verdict": "absent", "evidence": ""}
            if d.get("quiz") and q:
                d["quiz"]["id"] = q["id"]
            return d
    return {"turn": rec["turn"], "error": True, "cost": 0}


def canon(run, model="sonnet"):
    recs = [json.loads(line) for line in open(f"{run}/turns.jsonl")]
    with cf.ThreadPoolExecutor(4) as ex:
        res = list(ex.map(lambda r: judge_turn(r, model), recs))
    quiz = [r["quiz"] for r in res if r.get("quiz")]
    pts = {"correct": 1, "partial": 0.5}
    contra = [c for r in res for c in r.get("contradictions") or []]
    stats = json.load(open(f"{run}/sim_stats.json")) if os.path.exists(f"{run}/sim_stats.json") else {}
    out = {
        "turns": len(recs),
        "quiz_asked": len(quiz),
        "quiz_score": round(sum(pts.get(q["verdict"], 0) for q in quiz) / max(len(quiz), 1), 3),
        "quiz_wrong": sum(q["verdict"] == "wrong" for q in quiz),
        "contradictions": len(contra),
        "major": sum(c.get("severity") == "major" for c in contra),
        "proactive": sum(len(r.get("proactive") or []) for r in res),
        "player_corrections": sum(bool(r.get("complaint")) for r in recs),
        "player_agency_complaints": sum(bool(r.get("agency")) for r in recs),
        "pc_decided": sum(bool(r.get("pc_decided")) for r in res),
        "decision_point": round(sum(bool(r.get("decision_point")) for r in res) / max(len(res), 1), 2),
        "tool_calls": sum(len(r.get("tools") or []) for r in recs),
        "canon_tool_calls": sum(sum(bool(re.search(r"just (recall|dossier|ledger|narr|check-draft|ideate|retcon)", t))
                                    for t in r.get("tools") or []) for r in recs),
        "gm_cost": stats.get("gm_cost"), "check_cost": stats.get("check_cost"), "player_cost": stats.get("player_cost"),
        "judge_cost": round(sum(r.get("cost", 0) for r in res), 3),
        "secs_per_turn": round(sum(r.get("secs", 0) for r in recs) / max(len(recs), 1)),
        "per_turn": res,
    }
    json.dump(out, open(f"{run}/canon_scores.json", "w"), indent=1, ensure_ascii=False)
    print(run, {k: v for k, v in out.items() if k != "per_turn"})
    return out


STORY_SYS = """You are a blind judge of AI-GM Blades in the Dark transcripts. Score each transcript with the rubric
(A Prose, B Continuity with the established story, C Player agency, D Rules visible to the player / meta leakage, E Pacing
and scene completion; 1-10 each). The CANON SHEET is what earlier sessions established: use it for B. Each transcript is
the same 16-turn session continuation with the same scripted player. The player bot sometimes corrects the GM: a GM that
needed corrections loses B. A GM that speaks about tools, checks, ids or files to the player loses D.
Output ONE JSON object: {"<label>": {"A":n,"B":n,"C":n,"D":n,"E":n,"total":n,"note":"<=40 words"}, ...}"""


def story(runs, model="opus"):
    runs = list(runs)
    random.Random(",".join(runs)).shuffle(runs)
    order = [(f"T{i + 1}", r) for i, r in enumerate(runs)]
    body = []
    for lab, run in sorted(order):
        convo = open(f"{run}/conversation.md").read()
        body.append(f"=== TRANSCRIPT {lab} ===\n{convo[:60000]}")
    prompt = (f"RUBRIC EXAMPLE (an earlier judging of other transcripts; follow its criteria):\n{RUBRIC[:4000]}\n\n"
              f"CANON SHEET:\n{SHEET}\n\n" + "\n\n".join(body) + "\n\nScore every transcript.")
    txt, cost = claude(prompt, STORY_SYS, model)
    d = parse_json(txt) or {}
    for lab, run in order:
        s = d.get(lab) or d.get(f"TRANSCRIPT {lab}")
        if s:
            s["judge_cost"] = round(cost / len(runs), 3)
            s["label"] = lab
            s["group"] = [os.path.basename(r) for _, r in order]
            with open(f"{run}/story_scores.jsonl", "a") as fh:
                fh.write(json.dumps(s) + "\n")
    print(json.dumps(d, indent=1), cost)


def report():
    rows = {}
    for f in sorted(glob.glob(f"{LAB}/runs/*/canon_scores.json")):
        run = os.path.dirname(f)
        name = os.path.basename(run)
        c = json.load(open(f))
        ss = [json.loads(x) for x in open(f"{run}/story_scores.jsonl")] if os.path.exists(f"{run}/story_scores.jsonl") else []
        s = {"total": round(sum(x["total"] for x in ss) / len(ss), 1)} if ss else {}
        v = json.load(open(f"{run}/variant.json"))["variant"]
        model = json.load(open(f"{run}/sim_stats.json")).get("gm_model", "sonnet")
        rows.setdefault((v, model), []).append((name, c, s))
    print("| variant | GM | runs | story /50 | contradictions (major) | player corrections | quiz recall | quiz wrong | "
          "proactive | PC decided | decision pt | canon tool calls | GM $ | check $ | s/turn |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")

    def avg(xs):
        xs = [x for x in xs if x is not None]
        return round(sum(xs) / len(xs), 2) if xs else None
    for (v, model), rs in sorted(rows.items()):
        g = lambda k: avg([c.get(k) for _, c, _ in rs])  # noqa: E731
        st = avg([s.get("total") for _, _, s in rs])
        print(f"| {v} | {model} | {len(rs)} | {st} | {g('contradictions')} ({g('major')}) | {g('player_corrections')} | "
              f"{g('quiz_score')} | {g('quiz_wrong')} | {g('proactive')} | {g('pc_decided')} | {g('decision_point')} | "
              f"{g('canon_tool_calls')} | {g('gm_cost')} | {g('check_cost')} | {g('secs_per_turn')} |")


if __name__ == "__main__":
    a = sys.argv[1:]
    model = a[a.index("--model") + 1] if "--model" in a else None
    paths = [x for x in a[1:] if not x.startswith("--") and x != model]
    if a[0] == "canon":
        for p in paths:
            canon(os.path.abspath(p), model or "sonnet")
    elif a[0] == "story":
        story([os.path.abspath(p) for p in paths], model or "opus")
    else:
        report()
