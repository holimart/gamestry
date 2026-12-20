"""Round 16 (world layers): lore tools at the voice table, far facts on lore answers, hidden truths (prep / secret),
the praise check, and training once per track per downtime (+ house rules). Temp campaigns only; both backends."""
import asyncio
import json
import random

import pytest

from blades_mcp import bcli, dashboard, gameservice, praise
from blades_mcp.canon import NarrationLog
from blades_mcp.canon.secrets import Secrets, add_checked, prep
from blades_mcp.dice import Dice
from blades_mcp.engine import Engine
from blades_mcp.errors import RuleError
from blades_mcp.importer import import_seed
from blades_mcp.lore import far
from blades_mcp.lore.campaign import lore_dir
from blades_mcp.lore.store import LoreStore
from blades_mcp.server import build_server
from blades_mcp.store import CampaignStore
from test_round11 import _clean_env
from test_round14 import ev_asst, ev_user, write_jsonl


@pytest.fixture
def camp(tmp_path, monkeypatch):
    _clean_env(monkeypatch)
    for v in ("BLADES_FAR_FACTS", "BLADES_FAR_SEED", "BLADES_CAMPAIGNS_DIR"):
        monkeypatch.delenv(v, raising=False)
    root = tmp_path / "table" / "campaigns"
    monkeypatch.setenv("BLADES_CAMPAIGNS_DIR", str(root))
    monkeypatch.setenv("BLADES_CAMPAIGN", "lt")
    store = CampaignStore(root, dice=Dice(seed=3))
    import_seed(store, "lantern_tide", name="lt")
    lo = LoreStore(lore_dir(store, "lt"))
    # a small world: Silas -- Collector -- Uncle Brann (near), Mara Quill -- Hollow Lantern (far), Pip alone
    for n, t in (("Silas Venn", "npc"), ("The Collector", "npc"), ("Uncle Brann", "npc"), ("Mara Quill", "npc"),
                 ("Hollow Lantern", "location"), ("Pip Mott", "npc"), ("Grey Tobin", "npc")):
        lo.add_entity(n, t)
    lo.add_fact("silas_venn", "relation", "works for The Collector", kind="relation", obj="the_collector")
    lo.add_fact("the_collector", "relation", "pays Uncle Brann", kind="relation", obj="uncle_brann")
    lo.add_fact("uncle_brann", "wants", "his niece married into the Ledger House by spring", kind="wants")
    lo.add_fact("mara_quill", "wants", "to reopen the Hollow Lantern as a gambling den", kind="wants")
    lo.add_fact("hollow_lantern", "note", "a burned tavern on the Dusk canal, haunted by its old cook", kind="event")
    lo.add_fact("pip_mott", "role", "a lamplighter who sells rumours by the word")
    lo.add_fact("grey_tobin", "status", "dead, drowned in the Dusk canal")
    lo.add_fact("grey_tobin", "pronouns", "he/him")
    lo.save_entities(); lo.recompute(); lo.save_facts()
    return store


def lore(store):
    return LoreStore(lore_dir(store, "lt"))


def call(server, tool, **args):
    try:
        res = asyncio.run(server.call_tool(tool, args))
    except Exception as e:  # noqa: BLE001 - in-process calls raise ToolError
        return True, str(e)
    err = bool(getattr(res, "isError", False) or getattr(res, "is_error", False))
    return err, (res.content[0].text if res.content else "")


# ------------------------------------------------------------------ 1. lore tools at the voice table
def test_voice_table_has_the_lore_tools(camp):
    assert "lore" in gameservice.VOICE_EXTRAS
    names = {t.name for t in asyncio.run(build_server(camp, extra_tools=gameservice.VOICE_EXTRAS).list_tools())}
    assert {"lore_who", "lore_scene", "lore_related", "lore_check", "lore_add", "lore_search", "prep", "secret"} <= names
    srv = build_server(camp, extra_tools=gameservice.VOICE_EXTRAS)
    err, out = call(srv, "lore_who", name="Silas Venn")
    assert not err and "Silas Venn" in out and "works for The Collector" in out
    err, out = call(srv, "lore_add", entity="Silas Venn", attr="hair", value="oiled black")
    assert not err and out.startswith("added")
    err, out = call(srv, "lore_check", draft="Grey Tobin waves from the bridge.")
    assert not err and "DEAD" in out


# ------------------------------------------------------------------ 2. far facts
def test_far_block_skips_near_entities_and_is_seedable(camp):
    st = lore(camp)
    a = far.far_block(st, ["silas_venn"], rng=random.Random(7), n=3)
    b = far.far_block(st, ["silas_venn"], rng=random.Random(7), n=3)
    assert a == b and a.startswith(far.GM_ONLY)
    listed = [l for l in a.splitlines() if l.startswith("- ") and "Faction on its own" not in l]
    assert listed and not any(n in l for l in listed for n in ("The Collector", "Uncle Brann", "Silas Venn"))
    assert "Tactic this time" in a and "Keep these unconnected" in a and "lore related / lore search" in a
    assert far.distances(far.graph(st), ["silas_venn"]).get("uncle_brann") == 2
    # each tactic can be forced; "nothing" is one of them
    assert "No device this time" in far.far_block(st, ["silas_venn"], rng=random.Random(1), tactic="nothing")


def test_far_prefers_entities_not_seen_recently(camp):
    st = lore(camp)
    recent = "Mara Quill " * 30 + " Hollow Lantern " * 30

    def mara(rec):
        return sum("- Mara Quill" in far.far_block(st, ["silas_venn"], recent=rec, rng=random.Random(i), n=1)
                   for i in range(60))
    assert mara(recent) * 3 < mara("")  # often mentioned lately -> rarely offered as a far fact


def test_far_footer_on_lore_answers_and_switches(camp, monkeypatch):
    srv = build_server(camp, extra_tools=["lore"])
    monkeypatch.setenv("BLADES_FAR_SEED", "3")
    for tool, arg in (("lore_who", {"name": "Silas Venn"}), ("lore_related", {"entity": "Silas Venn"}),
                      ("lore_search", {"text": "Collector"}), ("lore_scene", {"text": "Silas Venn at the bar"})):
        err, out = call(srv, tool, **arg)
        assert not err and "The world beyond" in out, (tool, out)
    code, out = bcli.run(["-c", "lt", "lore", "who", "Silas Venn"], store=camp)
    assert code == 0 and "The world beyond Silas Venn" in out
    code, out = bcli.run(["-c", "lt", "lore", "who", "Silas Venn", "--no-far"], store=camp)
    assert code == 0 and "The world beyond" not in out
    monkeypatch.setenv("BLADES_FAR_FACTS", "0")
    assert "The world beyond" not in call(srv, "lore_who", name="Silas Venn")[1]
    monkeypatch.delenv("BLADES_FAR_FACTS")
    code, out = bcli.run(["-c", "lt", "configure", "--set", "far_facts=false"], store=camp)
    assert code == 0, out
    assert "The world beyond" not in call(srv, "lore_who", name="Silas Venn")[1]


# ------------------------------------------------------------------ 3. hidden truths
def test_secret_add_list_reveal_drop_and_canon_check(camp):
    cdir = camp.dir("lt")
    out = add_checked(cdir, "Silas Venn", ["want: to sell the ledger before the Watch finds it",
                                           "lie: says he never met Uncle Brann"])
    assert out.startswith(praise.GM_ONLY) and "recorded H1" in out and "recorded H2" in out
    # contradicting canon: a dead man acting, wrong pronouns
    out = add_checked(cdir, "Grey Tobin", ["want: Grey Tobin buys a boat tomorrow"])
    assert "REFUSED" in out and "DEAD" in out and "never contradict canon" in out
    out = add_checked(cdir, "Grey Tobin", ["secret: Grey Tobin hid her savings in the canal wall"])
    assert "REFUSED" in out and "PRONOUN" in out
    out = add_checked(cdir, "Grey Tobin", ["secret: Grey Tobin buys a boat"], force=True)
    assert "recorded H3" in out and "forced past" in out
    s = Secrets(cdir)
    items = {i["sid"]: i for i in s.items()}
    assert items["H1"]["slot"] == "want" and items["H1"]["status"] == "hidden" and items["H1"]["subject"] == "Silas Venn"
    s.reveal("H1", "Pip overheard the sale")
    s.drop("H3", "retired")
    assert [i["sid"] for i in s.about("Silas")] == ["H2"]
    assert {i["sid"]: i["status"] for i in s.items()} == {"H1": "revealed", "H2": "hidden", "H3": "dropped"}
    code, out = bcli.run(["-c", "lt", "secret", "list", "Silas Venn", "--all"], store=camp)
    assert code == 0 and "REVEALED: Pip overheard" in out and "H2" in out
    with pytest.raises(KeyError):
        s.reveal("H9")
    # the player's OOC peek shows everything; the dashboard never does
    code, out = bcli.run(["-c", "lt", "secrets"], store=camp)
    assert code == 0 and out.startswith("OOC") and "never met Uncle Brann" in out and "1 still hidden" in out
    seen = json.dumps([dashboard.snapshot(camp, "lt"), dashboard.lore_search(camp, "lt", "Silas Venn"),
                       dashboard.canon_dossier(camp, "lt", "Silas Venn")], default=str)
    assert "never met Uncle Brann" not in seen and "Hidden truths" not in seen and "The world beyond" not in seen
    # stored through the campaign storage (gm_secret table on SQLite)
    sp = camp.space("lt")
    assert sp.exists("canon/secrets.jsonl") and len(sp.read_jsonl("canon/secrets.jsonl")) == 5
    if sp.kind == "sqlite":
        from blades_mcp import storage

        assert storage.route("canon/secrets.jsonl") == ("gm_secret", storage.LINES)


def test_secret_provenance_and_gm_lookups(camp):
    cdir = camp.dir("lt")
    log = NarrationLog(cdir)
    log.init()
    log.append("player", "We go and see Silas Venn at the Hollow Lantern.", session=4)
    log.append("gm", "Silas Venn waits by the cold hearth; he works for the Collector.", session=4)
    add_checked(cdir, "Silas Venn", ["secret: he skims a tenth of every Collector payment"])
    it = Secrets(cdir).items()[0]
    assert it["session"] == 4 and it["ref"].startswith("s4.t")
    code, out = bcli.run(["-c", "lt", "dossier", "Silas Venn"], store=camp)
    assert code == 0 and "Hidden truths you already set" in out and "skims a tenth" in out
    srv = build_server(camp, extra_tools=["lore"])
    err, out = call(srv, "lore_who", name="Silas Venn")
    assert not err and "skims a tenth" in out
    # recall (verbatim canon) never carries hidden truths
    code, out = bcli.run(["-c", "lt", "recall", "Silas Venn"], store=camp)
    assert code == 0 and "skims a tenth" not in out


def test_prep_lists_canon_far_facts_and_slots(camp, monkeypatch):
    monkeypatch.setenv("BLADES_FAR_SEED", "5")
    cdir = camp.dir("lt")
    add_checked(cdir, "Silas Venn", ["want: to sell the ledger"])
    out = prep(cdir, "Silas Venn", "npc")
    assert out.startswith(praise.GM_ONLY) and "What canon already says" in out and "works for The Collector" in out
    assert "Hidden truths already set" in out and "sell the ledger" in out
    assert "The world beyond" in out
    for slot in ("- want:", "- secret:", "- lie:", "- if_ignored:", "- tie:"):
        assert slot in out
    out = prep(cdir, "Mirela Dask", "npc")
    assert "Nothing yet about Mirela Dask" in out
    out = prep(cdir, "who burned the Hollow Lantern", "mystery")
    assert "- truth:" in out and "- clues:" in out and "- misread:" in out
    srv = build_server(camp, extra_tools=["canon"])
    err, out = call(srv, "prep", campaign="lt", subject="Silas Venn", kind="job")
    assert not err and "- real_reason:" in out and "- opposition:" in out
    err, out = call(srv, "secret", campaign="lt", op="add", subject="Mara Quill",
                    truths=["want: the deed to the Hollow Lantern", "tie: none"])
    assert not err and "recorded H2" in out and "recorded H3" in out
    err, out = call(srv, "secret", campaign="lt", op="list")
    assert not err and "H2 [Mara Quill] want: the deed" in out
    err, out = call(srv, "secret", campaign="lt", op="reveal", sid="H2", how="she showed the deed")
    assert not err and "revealed H2" in out
    err, out = call(srv, "secret", campaign="lt", op="reveal", sid="H42")
    assert err and "no hidden truth H42" in out


# ------------------------------------------------------------------ 4. praise check
@pytest.mark.parametrize("text", [
    "Yes, you've read Silas right. He flinches.",
    "You've judged her well: she hesitates.",
    "You're right. The door is trapped.",
    "You're right to be careful.",
    "Good idea. The canal is quiet tonight.",
    "Exactly. The ledger was never in the safe.",
    "Your instincts are right: the lamp is a signal.",
])
def test_praise_found(text):
    assert praise.find(text), text


@pytest.mark.parametrize("text", [
    'Silas laughs. "You\'re right, I owe you," he says.',
    '[[voice:silas_venn]]"Good idea, girl."[[/voice]] He turns away.',
    "The right-hand door is locked. What does Ash do?",
    "Rain on the canal. The ledger is exactly where Pell said it would be.",
])
def test_praise_not_found(text):
    assert not praise.find(text), text


def test_praise_queues_gm_note_from_both_paths(camp, tmp_path, monkeypatch):
    assert not gameservice.praise_check(camp, "lt", "I think Silas lies", "Rain falls. What does Ash do?")
    assert not gameservice.praise_check(camp, "lt", "OOC: am I right?", "You're right.")
    assert gameservice.praise_check(camp, "lt", "Silas is lying, isn't he?", "You're right. He is.")
    hs = camp.space("lt").hook_state()
    assert hs["praise"]["count"] == 1 and hs["praise"]["total"] == 1
    notes = camp.load_recent("lt")["pending_notes"]
    assert notes and notes[-1].startswith(praise.GM_ONLY) and "Praise check" in notes[-1]
    # Claude Code: the Stop hook reads the turn from the session JSONL
    from blades_mcp import cchooks

    tx = write_jsonl(tmp_path / "s.jsonl", [
        ev_user("Kestrel is hiding something.", "u1", "2026-12-20T10:00:00Z"),
        ev_asst([{"type": "text", "text": "Good thinking. Kestrel's hands shake."}], "a1", "2026-12-20T10:00:05Z"),
    ])
    cchooks.praise_nudge(camp, "lt", {"transcript_path": str(tx)})
    assert camp.space("lt").hook_state()["praise"]["count"] == 2
    # the table can switch it off
    code, out = bcli.run(["-c", "lt", "configure", "--set", "praise_check=false"], store=camp)
    assert code == 0, out
    assert not gameservice.praise_check(camp, "lt", "x", "You're right.")


# ------------------------------------------------------------------ 5. training once per track; house rules
def test_train_once_per_track_by_the_book_and_house_rule(camp):
    eng = Engine(camp.load("lt"), camp.dice)
    eng.start_downtime(upkeep=False)
    eng.downtime_activity("ash", "train", track="playbook")
    with pytest.raises(RuleError, match="already trained playbook this downtime") as e:
        eng.downtime_activity("ash", "train", track="playbook")
    assert "insight" in str(e.value) and "train_same_track_once_per_downtime=false" in str(e.value)
    eng.downtime_activity("ash", "train", track="insight")  # another track is fine
    code, out = bcli.run(["-c", "lt", "configure", "--house", "train_same_track_once_per_downtime=false"], store=camp)
    assert code == 0, out
    assert camp.load("lt")["config"]["train_same_track_once_per_downtime"] is False
    eng = Engine(camp.load("lt"), camp.dice)
    eng.start_downtime(upkeep=False)
    eng.downtime_activity("ash", "train", track="playbook")
    eng.downtime_activity("ash", "train", track="playbook")
    code, out = bcli.run(["-c", "lt", "configure", "--house", "bogus=true"], store=camp)
    assert code != 0 and "unknown house rule" in out


def test_xp_at_downtime_house_rule(camp):
    eng = Engine(camp.load("lt"), camp.dice)
    assert eng.cfg["xp_at_downtime"] is False
    res = eng.start_downtime(upkeep=False)
    assert "xp_now" not in res
    srv = build_server(camp)
    err, out = call(srv, "configure", campaign="lt", op="set", house_rules={"xp_at_downtime": True})
    assert not err and "xp_at_downtime" in out, out
    err, out = call(srv, "configure", campaign="lt")
    assert not err and "house_rules" in out
    eng = Engine(camp.load("lt"), camp.dice)
    eng.state["phase"] = "free_play"
    res = eng.start_downtime(upkeep=False)
    assert "House rule: XP at each downtime" in res["xp_now"]
    r = eng.session_end(characters={}, crew=0, dry_run=True)
    text = json.dumps(r, default=str)
    assert "phase is still downtime" not in text


def test_brief_lists_house_rules_and_hidden_truth_count(camp):
    srv = build_server(camp)
    err, out = call(srv, "session_brief", campaign="lt")
    assert not err and "House rules" not in out and "hidden truth" not in out
    call(srv, "configure", campaign="lt", op="set", house_rules={"xp_at_downtime": "true"})
    add_checked(camp.dir("lt"), "Silas Venn", ["want: the ledger"])
    err, out = call(srv, "session_brief", campaign="lt")
    assert not err and "House rules: xp_at_downtime=true" in out and "1 hidden truth(s) in play" in out
    assert "the ledger" not in out  # the count only; the truth itself stays in the lookups
