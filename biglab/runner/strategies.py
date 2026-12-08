"""Memory strategies: how the GM accesses the world. Each builds a per-run view dir with ONLY its files.

Add a strategy: add an entry to STRATEGIES (prompt text, tools, view builder, justfile recipes, hooks) — see README.
"""
import json
import os
import shutil
import sqlite3

BIGLAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = "/mnt/work4t/Projects/gamestry/blades_mcp/.venv/bin/python"
LORE_PKG = f"{BIGLAB}/blades_lore"
CORPUS = f"{BIGLAB}/world/corpus"
BUILD = f"{BIGLAB}/build"

ROLL = '''# roll N d6: just roll 2
roll n="2":
    @python3 -c "import random,sys;d=[random.randint(1,6) for _ in range(int(sys.argv[1]) or 2)];print('dice',d,'-> highest',max(d) if int(sys.argv[1]) else min(d))" {{n}}
'''
LORE_ENV = f'lore := "LORE_DIR=" + invocation_directory() + "/lore PYTHONPATH={LORE_PKG} {PY} -m blades_lore.cli"\n'


def recipes(cmds):
    out = ["set positional-arguments", LORE_ENV, ROLL]
    for c in cmds:
        out.append(f"# lore {c}\n{c} *args:\n    @{{{{lore}}}} {c} \"$@\"\n")
    return "\n".join(out)


QUERY = ["who", "what", "where", "timeline", "related", "search", "promises", "lies", "debts", "secrets", "conflicts"]

COMMON = """You are the GM of a LIVE Blades in the Dark session in chat with a human player who controls both PCs: Ash (Lurk) and
Ilaria (Leech). Campaign "Brine & Ember": a haunted industrial port city; this is session 35 of a long campaign.
Each reply: play the NPCs and narrate vividly (a solid paragraph or two), then stop at a decision point and ask what they do.
Never make the player's choices. If an action needs dice, run `just roll <N>` (N d6) and use the result; never invent dice.

CONTINUITY IS THE PRIORITY. 34 sessions of history exist. NPCs remember what the crew told them, promised them, owe them
and confided to them; their looks, pronouns, status (alive/dead), allegiances and possessions are established. Later
records and retcons override older notes; an NPC's past statement may have been a lie. Before you portray a known NPC,
place or item, or answer a question about the past, consult your memory sources below. Weave relevant established details
in naturally (a consistent GM has NPCs bring up old promises, lies and debts). If the records truly say nothing, you may
invent, but never contradict them. Keep lookups lean: a few targeted ones per reply.

MEMORY SOURCES:
"""

STRATEGIES = {
    "S0_raw": dict(
        desc="raw files only (Read/Grep/Glob over the corpus)",
        prompt="""The raw campaign files are in ./corpus/ (about 390 markdown files, 1.1 MB): sessions/sNN/log.md (GM summary per session),
sessions/sNN/transcript-1..3.md (raw table transcripts), npcs/, factions/, locations/, items/ (notes written when introduced,
not always updated), errata/ (table retcons; these override older notes), clocks/ (snapshots), handouts/, rumors/, prep/,
downtime/, players/, table/. Use Grep (best first move: grep a name), Glob and Read with offsets. Do not read whole transcripts blindly.""",
        tools="Bash,Read,Grep,Glob", allowed=["Bash(just roll*)", "Read", "Grep", "Glob"], view=["corpus"], just=["set positional-arguments", ROLL]),
    "S1_wiki": dict(
        desc="curated per-entity wiki (LLM-extracted), index.md + one page per entity",
        prompt="""A curated campaign wiki in ./wiki/: wiki/index.md lists every entity; one page per NPC (wiki/npcs/<id>.md), faction,
location, item and clock, with frontmatter and current facts first ('outdated' lines were superseded by retcons).
Read the index once, then the pages you need; Grep wiki/ for keywords.""",
        tools="Bash,Read,Grep,Glob", allowed=["Bash(just roll*)", "Read", "Grep", "Glob"], view=["wiki"], just=["set positional-arguments", ROLL]),
    "S2_store": dict(
        desc="structured fact store (JSONL triples + supersession) queried via just recipes",
        prompt="""A structured fact store (entity, attribute, value, source, session, superseded) queried with just recipes:
`just who "<npc>"`, `just what "<thing>"`, `just where "<place>"` (dossiers: current facts, marks, lies, promises, secrets,
outdated values), `just timeline "<entity>"`, `just related "<entity>"`, `just search "<words>"`,
`just promises`, `just lies`, `just debts`, `just secrets` (optionally with a name), `just conflicts`.""",
        tools="Bash", allowed=["Bash(just *)"], view=["lore_facts"], just=None, cmds=QUERY),
    "S3_inject": dict(
        desc="S2 + automatic injection of dossiers for entities named in the player's message / last reply (hook)",
        prompt="""A structured fact store. A hook AUTO-INJECTS a 'LORE' block with the records of every known entity named in the
player's message (and in your last reply). Use it. For anything else, query: `just who "<npc>"`, `just what`, `just where`,
`just timeline`, `just related`, `just search "<words>"`, `just promises|lies|debts|secrets [name]`, `just conflicts`.""",
        tools="Bash", allowed=["Bash(just *)"], view=["lore_facts"], just=None, cmds=QUERY, hooks=["inject"]),
    "S2_det": dict(
        desc="S2 with a deterministic-only store (no LLM extraction): parse of frontmatter/bullets/lists/errata",
        prompt=None, tools="Bash", allowed=["Bash(just *)"], view=["lore_det"], just=None, cmds=QUERY),
    "S7_recommended": dict(
        desc="recommended: LLM-extracted store + explicit `who` before each known NPC + injection of player-named entities only + search with passages",
        prompt="""A structured fact store (LLM-extracted from all 34 sessions, with retcons applied) queried with just recipes:
`just who "<npc>"`, `just what "<thing>"`, `just where "<place>"` (dossiers: current facts, lies told to them, promises,
debts, secrets, distinctive marks, outdated values), `just timeline`, `just related`, `just search "<words>"` (facts AND raw
passages: use it for questions that need two facts combined), `just promises|lies|debts|secrets [name]`, `just conflicts`.
A hook also injects a LORE block for entities the player names.
RULE: before you portray a known NPC (or answer about one), run `just who "<name>"` once per scene, even if a LORE block
was injected, and let the NPC act on what they know (lies they were told, promises, debts, secrets) and show their marks.""",
        tools="Bash", allowed=["Bash(just *)"], view=["lore_full"], just=None, cmds=QUERY, hooks=["inject"],
        hook_env="LORE_INJECT_LAST_REPLY=0"),
    "S4_summary": dict(
        desc="rolling summaries: 'previously on' + compact per-entity summaries (size-limited)",
        prompt="""Compact memory files in ./memory/: previously_on.md (a size-limited recap of the whole campaign) and entities.md
(a short summary per NPC/faction/place/item, alphabetical). Read previously_on.md first; Grep entities.md for names.""",
        tools="Bash,Read,Grep", allowed=["Bash(just roll*)", "Read", "Grep"], view=["memory"], just=["set positional-arguments", ROLL]),
    "S5_hybrid": dict(
        desc="blades_lore hybrid: store + wiki + injection + scene prep + draft check + auto-capture + raw fallback",
        prompt="""blades_lore, the full helper:
- A hook AUTO-INJECTS 'LORE' records for entities named in the player's message and your last reply.
- `just lore scene "<who, where, what>"`: a compact dossier for a scene (secrets, lies, promises involving the PCs first).
- `just lore who|what|where|timeline|related "<name>"`, `just lore search "<words>"` (facts + raw passages),
  `just lore promises|lies|debts|secrets [name]`, `just lore conflicts`.
- `just lore check "<draft text>"`: flags contradictions (pronouns, dead NPCs, outdated values, left/right) and unknown
  names in a draft. Use it when a reply asserts several specific details about known NPCs.
- Fallback: ./wiki/ (one page per entity) and the raw files in ./corpus/ (Grep).
New facts you narrate are auto-captured to a pending queue; ignore that queue during play.""",
        tools="Bash,Read,Grep,Glob", allowed=["Bash(just *)", "Read", "Grep", "Glob"], view=["lore_full", "wiki", "corpus"],
        just="lore", hooks=["inject", "capture"]),
    "S6_recall": dict(
        desc="BM25 passage retrieval over raw chunks (offline RAG, no extraction)",
        prompt="""A retrieval tool over all raw campaign files (BM25 keyword search over ~1300 passages):
`just recall "<keywords>"` returns the 6 most relevant raw passages with their file names. Use names and distinctive
keywords. Sources: session transcripts, session logs, NPC/faction notes, errata (retcons override older notes).""",
        tools="Bash", allowed=["Bash(just *)"], view=["lore_chunks"], just=None, cmds=["recall"]),
}


def build_view(name, run):
    S = STRATEGIES[name]
    if S.get("prompt") is None:
        S["prompt"] = STRATEGIES["S2_store"]["prompt"]
    os.makedirs(run, exist_ok=True)
    for v in S["view"]:
        if v == "corpus":
            shutil.copytree(CORPUS, f"{run}/corpus", dirs_exist_ok=True)
        elif v == "wiki":
            shutil.copytree(f"{BUILD}/wiki", f"{run}/wiki", dirs_exist_ok=True)
        elif v == "memory":
            os.makedirs(f"{run}/memory", exist_ok=True)
            for fn in ("previously_on.md", "entities.md"):
                shutil.copy(f"{BUILD}/memory/{fn}", f"{run}/memory/{fn}")
        elif v == "lore_det":
            os.makedirs(f"{run}/lore", exist_ok=True)
            for fn in ("entities.json", "facts.jsonl"):
                shutil.copy(f"{BUILD}/lore_det/{fn}", f"{run}/lore/{fn}")
        elif v in ("lore_facts", "lore_full"):
            os.makedirs(f"{run}/lore", exist_ok=True)
            for fn in ("entities.json", "facts.jsonl"):
                shutil.copy(f"{BUILD}/lore_full/{fn}", f"{run}/lore/{fn}")
            if v == "lore_full":
                shutil.copy(f"{BUILD}/lore_full/chunks.sqlite", f"{run}/lore/chunks.sqlite")
        elif v == "lore_chunks":
            os.makedirs(f"{run}/lore", exist_ok=True)
            shutil.copy(f"{BUILD}/lore_full/chunks.sqlite", f"{run}/lore/chunks.sqlite")
            open(f"{run}/lore/entities.json", "w").write("{}")
    j = S.get("just")
    if j == "lore":
        txt = f"set positional-arguments\n{ROLL}\nimport '{LORE_PKG}/lore.just'\n"
    elif j is None:
        txt = recipes(S["cmds"])
    else:
        txt = "\n".join(j)
    open(f"{run}/justfile", "w").write(txt + "\n")
    open(f"{run}/gm-system.md", "w").write(COMMON + S["prompt"] + "\n")
    hooks = {}
    hc = f"{S.get('hook_env', '')} LORE_DIR={run}/lore PYTHONPATH={LORE_PKG} {PY} -m blades_lore.cli hook".strip()
    for h in S.get("hooks", []):
        if h == "inject":
            hooks["UserPromptSubmit"] = [{"hooks": [{"type": "command", "command": f"{hc} inject", "timeout": 20}]}]
        if h == "capture":
            hooks["Stop"] = [{"hooks": [{"type": "command", "command": f"{hc} capture", "timeout": 30}]}]
    json.dump({"hooks": hooks}, open(f"{run}/settings.json", "w"), indent=1)
    return S
