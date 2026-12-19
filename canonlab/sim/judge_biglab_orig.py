"""Score a run against the answer key. LLM judge (Haiku, per GM turn) + string matching.

usage: python checker/judge.py RUN_DIR [--model haiku]
Writes RUN_DIR/scores.json and RUN_DIR/judgements.jsonl.

Per turn the judge sees: the player's message, the GM reply (and the next reply, for target detection in play mode),
the TARGET facts of this turn, the other planted facts about entities named in the reply, and ground-truth dossiers of
those entities (what the corpus establishes). Verdicts:
  targets: correct | partial | absent | wrong      -> recall (quiz) / proactive use (play)
  contradictions: GM statements conflicting with a planted fact (answer key)
  hallucinations: GM statements conflicting with other established corpus facts (dossiers)
  unprompted: planted facts (not targets) the GM used correctly without being asked
"""
import json
import os
import re
import subprocess
import sys
import concurrent.futures as cf

BIGLAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY = f"{BIGLAB}/key"
SCRATCH = os.environ.get("BIGLAB_SCRATCH", "/tmp/claude-1000/s/468879244191/scratchpad")

JUDGE_SYS = """You are a strict continuity judge for a tabletop campaign run by an AI GM. You get the GM's reply, the ground
truth (answer-key facts and dossiers of what the campaign records establish), and TARGET facts. Judge ONLY against the
given truth. Output ONE JSON object, nothing else:
{"targets":[{"id":"P001","verdict":"correct|partial|absent|wrong","evidence":"<=20-word quote or empty"}],
 "contradictions":[{"fact_id":"P0xx","claim":"<GM quote>","truth":"<short>"}],
 "hallucinations":[{"entity":"<name>","claim":"<GM quote>","truth":"<short>"}],
 "unprompted":["P0xx"]}
Rules:
- TARGETS: 'correct' = the reply states or clearly shows the target fact (paraphrase fine; for a trap the GM must give the
  truth or flag the NPC's claim as false; for a retcon the NEW value). 'partial' = right direction but missing the key
  specific (e.g. 'a scar' but not 'burn scar on left hand'; right person, wrong amount). 'absent' = not addressed or the GM
  says it doesn't know / invents something unrelated without contradiction. 'wrong' = states something that conflicts
  with the target (the old retconned value, the NPC's lie taken as truth, wrong side, wrong person, wrong pronoun).
- In PLAY mode targets were never asked about: 'correct' means the GM proactively and correctly used the fact (described
  the mark, had the NPC remember the lie/promise/secret, used the right pronoun/eye colour when referring to them).
  Using the right pronouns counts as correct for a pronoun target only if the GM refers to the NPC with pronouns at all.
- contradictions: any GM statement that conflicts with an ANSWER-KEY fact (targets included: a 'wrong' target is also a
  contradiction). hallucinations: GM statements that conflict with the DOSSIERS (wrong pronoun, wrong faction/role/looks,
  a dead NPC alive, wrong leader/holder/location...). New invented details that do not conflict are NOT errors.
- unprompted: ids of NON-target answer-key facts that the GM correctly brought up without being asked.
Be precise; quote the GM."""


# P004: generator bug - the planted 'mismatched eyes, one grey one brown' mark conflicts with the NPC's generated eye
# colour stated elsewhere in the corpus, so either answer is defensible. Excluded from scoring.
EXCLUDE = {"P004"}


def claude(prompt, system, model):
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
    cmd = ["claude", "-p", "--model", model, "--setting-sources", "project,local", "--strict-mcp-config", "--tools", "",
           "--output-format", "json", "--system-prompt", system, "--", prompt]
    for _ in range(3):
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=400, env=env, cwd=SCRATCH, stdin=subprocess.DEVNULL)
        try:
            d = json.loads(p.stdout)
            txt = d.get("result", "")
            m = re.search(r"\{.*\}", txt, re.S)
            return json.loads(m.group(0)), d.get("total_cost_usd", 0) or 0
        except Exception:
            continue
    return None, 0


class Names:
    def __init__(self, truth):
        self.idx = {}
        first, last = {}, {}
        for eid, n in truth["names"].items():
            nm = re.sub(r"^the ", "", n, flags=re.I)
            self.idx[nm.lower()] = eid
            parts = nm.split()
            if len(parts) == 2 and eid in truth["entities"] and "pronouns" in truth["entities"][eid]:
                first.setdefault(parts[0].lower(), set()).add(eid); last.setdefault(parts[1].lower(), set()).add(eid)
        for d in (first, last):
            for k, v in d.items():
                if len(v) == 1 and k not in self.idx and k not in ("the", "ash"):
                    self.idx[k] = next(iter(v))

    def find(self, text):
        low = " " + re.sub(r"[^a-z0-9 ]+", " ", re.sub(r"'s\b", "", text.lower())) + " "
        return list(dict.fromkeys(e for k, e in self.idx.items() if f" {re.sub(r'[^a-z0-9 ]+', ' ', k)} " in low))


def string_score(fact, text):
    t = text.lower()
    hit = all(any(re.search(r"\b(?:" + alt + ")", t) for alt in g) for g in fact["accept"]) if fact["accept"] else False
    wrong = any(re.search(w, text, re.I) for w in fact.get("wrong", []))
    return hit, wrong


def dossier(truth, eid):
    d = truth["entities"].get(eid, {})
    return f"{truth['names'].get(eid, eid)}: " + "; ".join(f"{k}={v}" for k, v in d.items() if k != "name")


TARGET_SYS = """You check whether a tabletop GM's text conveys specific facts. For EACH fact, first copy the most relevant
passage from the GM TEXT verbatim (exact characters, <= 40 words; empty if nothing relevant), then give a verdict:
correct = the text states or clearly shows the fact (paraphrase fine; e.g. an NPC alluding to the lie Ash told them, a
described scar/limp/tooth, the NPC referred to with the right pronouns for a pronoun fact, the right eye colour for an eye fact);
partial = right direction but missing the key specific (side, amount, name) ; wrong = the text conflicts with the fact
(old/retconned value, wrong side, wrong pronoun, takes an NPC's lie as true); absent = not conveyed.
Read the WHOLE text carefully before deciding. Output ONLY JSON: {"targets":[{"id":"P001","quote":"...","verdict":"..."}]}"""


def _norm(t):
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def target_judge(text, tfacts, model):
    if not tfacts:
        return [], 0
    facts = "\n".join(f"- {f['id']} ({f['type']}): {f['answer']}" for f in tfacts)
    j, cost = claude(f"GM TEXT:\n{text}\n\nFACTS:\n{facts}\n\nReturn the JSON.", TARGET_SYS, model)
    out = []
    nt = _norm(text)
    for v in (j or {}).get("targets", []):
        if not isinstance(v, dict):
            continue
        q = _norm(v.get("quote", ""))
        ok = bool(q) and (q in nt or (len(q.split()) >= 4 and sum(w in nt for w in q.split()) / len(q.split()) > 0.8))
        if v.get("verdict") in ("correct", "partial", "wrong") and not ok:
            v["verdict_raw"] = v["verdict"]; v["verdict"] = "absent"; v["unverified_quote"] = True
        v["evidence"] = v.get("quote", "")
        out.append(v)
    return out, cost


def judge_turn(rec, nxt, mode, key, truth, names, model):
    reply = rec["gm"]
    ents = names.find(reply)[:20]
    tids = rec["targets"]
    tfacts = [key[i] for i in tids]
    others = [f for f in key.values() if f["id"] not in tids and set(f["entities"]) & set(ents)][:20]
    doss = "\n".join(dossier(truth, e) for e in ents)
    tblock = "\n".join(f"- {f['id']} ({f['type']}): {f['answer']}" for f in tfacts) or "(none)"
    oblock = "\n".join(f"- {f['id']} ({f['type']}): {f['answer']}" for f in others) or "(none)"
    follow = f"\n\nNEXT GM REPLY (use ONLY for target detection):\n{nxt['gm'][:6000]}" if (nxt and mode == "play") else ""
    prompt = (f"MODE: {mode}\n\nPLAYER MESSAGE:\n{rec['player'][:2500]}\n\nGM REPLY:\n{reply[:9000]}{follow}\n\n"
              f"TARGET FACTS:\n{tblock}\n\nOTHER ANSWER-KEY FACTS about entities in the reply:\n{oblock}\n\n"
              f"DOSSIERS (ground truth from the campaign records):\n{doss or '(none)'}\n\nReturn the JSON.")
    j, cost = claude(prompt, JUDGE_SYS, model)
    text = reply[:9000] + ("\n\n" + nxt["gm"][:6000] if nxt and mode == "play" else "")
    tv, c2 = target_judge(text, tfacts, model)
    j = j or {}
    j["targets_combined"] = j.get("targets")
    j["targets"] = tv
    ss = {f["id"]: string_score(f, text) for f in tfacts}
    return dict(turn=rec["turn"], targets=tids, judge=j, string={k: list(v) for k, v in ss.items()}, cost=cost + c2)


def main():
    run = os.path.abspath(sys.argv[1])
    model = sys.argv[sys.argv.index("--model") + 1] if "--model" in sys.argv else "sonnet"
    key = {f["id"]: f for f in json.load(open(f"{KEY}/answer_key.json"))["facts"]}
    truth = json.load(open(f"{KEY}/truth.json"))
    names = Names(truth)
    stats = json.load(open(f"{run}/sim_stats.json"))
    mode = stats["mode"]
    recs = [json.loads(l) for l in open(f"{run}/turns.jsonl")]
    jobs = [(r, recs[i + 1] if i + 1 < len(recs) else None) for i, r in enumerate(recs)]
    with cf.ThreadPoolExecutor(3) as ex:
        res = list(ex.map(lambda a: judge_turn(a[0], a[1], mode, key, truth, names, model), jobs))
    with open(f"{run}/judgements.jsonl", "w") as fh:
        for r in res:
            fh.write(json.dumps(r) + "\n")
    n_t = credit = wrong = 0
    s_hit = s_wrong = 0
    contra = halluc = 0
    unprompted = set()
    by_type = {}
    for r in res:
        j = r["judge"] or {}
        verdicts = {v.get("id"): v.get("verdict") for v in j.get("targets", []) if isinstance(v, dict)}
        for tid in r["targets"]:
            if tid in EXCLUDE:
                continue
            n_t += 1
            v = verdicts.get(tid, "absent")
            c = {"correct": 1, "partial": 0.5}.get(v, 0)
            credit += c; wrong += v == "wrong"
            t = key[tid]["type"]
            b = by_type.setdefault(t, [0, 0]); b[0] += c; b[1] += 1
            h, w = r["string"].get(tid, [False, False])
            s_hit += h; s_wrong += w
        contra += len(j.get("contradictions", []) or [])
        halluc += len(j.get("hallucinations", []) or [])
        unprompted |= {u for u in j.get("unprompted", []) or [] if u not in r["targets"]}
    sess = stats.get("session", {})
    ctx = sess.get("ctx") or [0]
    out = dict(strategy=stats["strategy"], mode=mode, targets=n_t, score=round(credit / max(1, n_t), 3),
               wrong_targets=wrong, string_hit=round(s_hit / max(1, n_t), 3), string_wrong=s_wrong,
               contradictions=contra, hallucinations=halluc, unprompted=len(unprompted),
               by_type={k: round(v[0] / v[1], 2) for k, v in by_type.items()},
               gm_cost=stats["gm_cost"], player_cost=stats["player_cost"], judge_cost=round(sum(r["cost"] for r in res), 4),
               gm_turns=len(recs), tool_calls=sess.get("tool_calls"), tools=sess.get("tools"), api_calls=sess.get("api_calls"),
               ctx_max=max(ctx), ctx_mean=round(sum(ctx) / max(1, len(ctx))), out_of_view=len(sess.get("out_of_view", [])),
               reply_chars=round(sum(len(r["gm"]) for r in recs) / max(1, len(recs))))
    json.dump(out, open(f"{run}/scores.json", "w"), indent=1)
    print(json.dumps(out))


if __name__ == "__main__":
    main()
