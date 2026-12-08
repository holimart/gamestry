"""Run a batch: strategies x modes, N in parallel (each run = 1 GM process at a time + its player bot), then judge.

usage: python runner/batch.py OUTDIR [--par 3] [--turns 12] [--only S1_wiki,S2_store] [--modes quiz,play] [--gm-model sonnet]
Skips runs that already have sim_stats.json / scores.json.
"""
import concurrent.futures as cf
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(__file__))
from strategies import STRATEGIES, BIGLAB  # noqa

PY = "/mnt/work4t/Projects/gamestry/blades_mcp/.venv/bin/python"


def arg(flag, default):
    return sys.argv[sys.argv.index(flag) + 1] if flag in sys.argv else default


out = os.path.abspath(sys.argv[1])
par = int(arg("--par", 3)); turns = arg("--turns", "12")
only = arg("--only", ",".join(STRATEGIES)).split(","); modes = arg("--modes", "quiz,play").split(",")
model = arg("--gm-model", "sonnet")
os.makedirs(out, exist_ok=True)
jobs = [(s, m) for m in modes for s in only]


def one(job):
    s, m = job
    run = f"{out}/{s}_{m}" + ("" if model == "sonnet" else f"_{model}")
    if not os.path.exists(f"{run}/sim_stats.json"):
        with open(f"{run}.log", "w") as fh:
            subprocess.run([PY, f"{BIGLAB}/runner/simulate.py", s, m, run, "--turns", turns, "--gm-model", model], stdout=fh, stderr=subprocess.STDOUT)
    if os.path.exists(f"{run}/sim_stats.json") and not os.path.exists(f"{run}/scores.json"):
        with open(f"{run}.judge.log", "w") as fh:
            subprocess.run([PY, f"{BIGLAB}/checker/judge.py", run], stdout=fh, stderr=subprocess.STDOUT)
    return run


with cf.ThreadPoolExecutor(par) as ex:
    for r in ex.map(one, jobs):
        print("done", r, flush=True)
