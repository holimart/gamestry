"""Aggregate scores.json files into a markdown table.  usage: python checker/report.py RUNS_DIR [RUNS_DIR...]"""
import glob
import json
import os
import sys

rows = {}
for d in sys.argv[1:]:
    for f in sorted(glob.glob(f"{d}/*/scores.json")):
        s = json.load(open(f))
        name = os.path.basename(os.path.dirname(f))
        key = (os.path.basename(os.path.normpath(d)) + "/" if len(sys.argv) > 2 else "") + name.replace("_quiz", "").replace("_play", "")
        rows.setdefault(key, {})[s["mode"]] = s

print("| Strategy | Quiz recall | Proactive use (play) | Contradictions (q+p) | Hallucinations (q+p) | Unprompted key facts | "
      "GM $/session (q / p) | Tool calls (q / p) | Mean ctx tokens | Max ctx |")
print("|---|---|---|---|---|---|---|---|---|---|")
for k, r in rows.items():
    q, p = r.get("quiz", {}), r.get("play", {})
    def g(x, f, d="–"):
        return x.get(f, d) if x else d
    pct = lambda v: f"{100 * v:.0f}%" if isinstance(v, (int, float)) else v
    print(f"| {k} | {pct(g(q, 'score'))} | {pct(g(p, 'score'))} | {g(q, 'contradictions', 0) + g(p, 'contradictions', 0)} "
          f"({g(q, 'contradictions')}+{g(p, 'contradictions')}) | {g(q, 'hallucinations', 0) + g(p, 'hallucinations', 0)} "
          f"({g(q, 'hallucinations')}+{g(p, 'hallucinations')}) | {g(q, 'unprompted', 0) + g(p, 'unprompted', 0)} | "
          f"{g(q, 'gm_cost')} / {g(p, 'gm_cost')} | {g(q, 'tool_calls')} / {g(p, 'tool_calls')} | "
          f"{round((g(q, 'ctx_mean', 0) + g(p, 'ctx_mean', 0)) / (2 if q and p else 1))} | {max(g(q, 'ctx_max', 0), g(p, 'ctx_max', 0))} |")
print()
print("By fact type (quiz recall):")
types = sorted({t for r in rows.values() for t in r.get("quiz", {}).get("by_type", {})})
print("| Strategy | " + " | ".join(types) + " |")
print("|---|" + "---|" * len(types))
for k, r in rows.items():
    bt = r.get("quiz", {}).get("by_type", {})
    print(f"| {k} | " + " | ".join(f"{100 * bt[t]:.0f}%" if t in bt else "–" for t in types) + " |")
