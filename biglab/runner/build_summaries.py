"""S4 view: rolling summaries. Haiku summarises each session (log + transcripts), then compresses them into
previously_on.md (size cap), and writes a short summary per entity from the lore store dossiers (entities.md).

usage: python runner/build_summaries.py [--cap 9000] [--entity-cap 320]
"""
import concurrent.futures as cf
import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "blades_lore"))
from strategies import BIGLAB, CORPUS, BUILD  # noqa
from blades_lore.ingest import _claude  # noqa
from blades_lore.store import LoreStore  # noqa
from blades_lore.query import dossier  # noqa

CAP = int(sys.argv[sys.argv.index("--cap") + 1]) if "--cap" in sys.argv else 9000
ECAP = int(sys.argv[sys.argv.index("--entity-cap") + 1]) if "--entity-cap" in sys.argv else 320
OUT = f"{BUILD}/memory"
os.makedirs(f"{OUT}/sessions", exist_ok=True)
cost = 0.0

SESS_SYS = ("You keep a GM's campaign memory. Summarise this session in <= 1800 characters of dense bullets: who the crew met, "
            "what was promised/owed/lied/confided, distinctive details of NPCs, deaths, thefts, retcons, clock changes. "
            "Keep names exact. No preamble.")


def sess(s):
    p = f"{OUT}/sessions/s{s:02d}.md"
    if os.path.exists(p):
        return open(p).read(), 0
    d = f"{CORPUS}/sessions/s{s:02d}"
    txt = "".join(f"=== {fn} ===\n" + open(f"{d}/{fn}").read() for fn in sorted(os.listdir(d)))
    extra = [f"{CORPUS}/downtime/s{s:02d}.md"] + [f"{CORPUS}/errata/{f}" for f in os.listdir(f"{CORPUS}/errata") if f.endswith(f"s{s:02d}.md")]
    txt += "".join(f"=== {os.path.basename(e)} ===\n" + open(e).read() for e in extra if os.path.exists(e))
    out, c = _claude(f"Session {s}:\n\n{txt}", SESS_SYS, "haiku", timeout=400)
    open(p, "w").write(f"# Session {s}\n{out.strip()}\n")
    return out, c


with cf.ThreadPoolExecutor(int(os.environ.get("WORKERS", "2"))) as ex:
    for out, c in ex.map(sess, range(1, 35)):
        cost += c
allsum = "\n\n".join(open(f"{OUT}/sessions/s{s:02d}.md").read() for s in range(1, 35))
PO_SYS = ("From these 34 session summaries write the GM's CURRENT STATE of the campaign in at most 3500 characters: "
          "who is dead, who leads which faction now, who holds which item, clock values at the end, open promises/debts, "
          "lies the crew told and to whom, secrets learned, retcons. Bullets, exact names. No preamble.")
state, c = _claude(allsum, PO_SYS, "haiku", timeout=600); cost += c
state = state.strip()[:3800]
# recent sessions verbatim (newest first) until the cap is reached: rolling summary keeps the latest in detail
recent, used = [], len(state)
for s in range(34, 0, -1):
    t = open(f"{OUT}/sessions/s{s:02d}.md").read().strip()
    if used + len(t) > CAP:
        break
    recent.append(t); used += len(t)
po = state + "\n\n## Recent sessions (newest first)\n\n" + "\n\n".join(recent)
open(f"{OUT}/previously_on.md", "w").write("# Previously on Brine & Ember (sessions 1-34)\n\n## Current state\n\n" + po + "\n")

st = LoreStore(f"{BUILD}/lore_full")
ents = [e for e in st.entities if len(st.about(e)) >= 2]
ES = (f"For each entity below write ONE line '- **Name** (type): summary' of at most {ECAP} characters: the most "
      "important current facts for keeping a GM consistent (pronouns, role/faction, distinctive look, status, what they "
      "owe/are owed, lies told to them, secrets). Skip outdated values. Output only the lines.")


def ebatch(chunk):
    body = "\n\n".join(dossier(st, e, 1200, events=3) for e in chunk)
    out, c = _claude(body, ES, "haiku", timeout=400)
    return out, c


if os.path.exists(f"{OUT}/entities.md") and "--redo-entities" not in sys.argv:
    print(json.dumps({"cost": cost, "previously_on_chars": len(po)})); sys.exit(0)
chunks = [ents[i:i + 20] for i in range(0, len(ents), 20)]
lines = []
with cf.ThreadPoolExecutor(int(os.environ.get("WORKERS", "2"))) as ex:
    for out, c in ex.map(ebatch, chunks):
        cost += c
        lines += [l for l in out.splitlines() if l.startswith("- ")]
lines.sort(key=lambda l: l.lower())
open(f"{OUT}/entities.md", "w").write("# Entity summaries (compact)\n\n" + "\n".join(lines) + "\n")
json.dump({"cost": cost, "entities": len(lines), "previously_on_chars": len(po)}, open(f"{OUT}/build_stats.json", "w"))
print(json.dumps({"cost": cost, "entities": len(lines), "previously_on_chars": len(po)}))
