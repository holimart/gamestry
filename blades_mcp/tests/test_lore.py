import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from blades_mcp.lore.store import LoreStore  # noqa: E402
from blades_mcp.lore import query as Q  # noqa: E402
from blades_mcp.lore.check import check  # noqa: E402
from blades_mcp.lore.ingest import deterministic, chunks_of, session_of, parse_jsonl  # noqa: E402
from blades_mcp.lore import hooks  # noqa: E402
from blades_mcp.lore.bridge import link  # noqa: E402
from blades_mcp.lore.wiki import render  # noqa: E402
from blades_mcp.lore.cli import main as cli  # noqa: E402


def mk(tmp_path):
    c = tmp_path / "corpus"
    (c / "npcs").mkdir(parents=True)
    (c / "sessions" / "s03").mkdir(parents=True)
    (c / "sessions" / "s20").mkdir(parents=True)
    (c / "errata").mkdir()
    (c / "npcs" / "marta_vell.md").write_text(
        "---\nid: marta_vell\nname: Marta Vell\npronouns: she/her\nwritten: session 2\n---\n# Marta Vell\n\n"
        "- Role: fence\n- Looks: wiry, grey hair, brown eyes, wears an apron\n- From: Doskvol; lives near the Salt Kettle\n")
    (c / "npcs" / "dace_juniper.md").write_text(
        "---\nid: dace_juniper\nname: Dace Juniper\npronouns: he/him\nwritten: session 3\n---\n# Dace Juniper\n\n- Role: boatman\n")
    (c / "sessions" / "s03" / "log.md").write_text(
        "# Session 3 log\n\n## NPCs met\n- Marta Vell (she/her) — fence, The Eelmongers\n\n## Clocks\n- Coil's investigation: 2/8\n")
    (c / "sessions" / "s20" / "log.md").write_text("# Session 20 log\n\n## Clocks\n- Coil's investigation: 5/8\n")
    (c / "sessions" / "s03" / "transcript-1.md").write_text(
        "# Session 3 transcript\n\n### Scene 1\n**GM:** Marta Vell has a burn scar across the back of her left hand.\n")
    (c / "errata" / "retcons-after-s18.md").write_text(
        "# Retcons\n\nThese supersede older notes.\n\n- **Pronouns:** Dace Juniper uses they/them from now on.\n"
        "- **Eyes:** Marta Vell's eyes are green, not brown.\n")
    st = LoreStore(tmp_path / "lore")
    deterministic(st, [c], base=c)
    return st


def test_session_of():
    assert session_of("sessions/s07/log.md", "") == 7
    assert session_of("errata/retcons-after-s18.md", "") == 18
    assert session_of("npcs/x.md", "---\nwritten: session 4\n---") == 4


def test_ingest_entities_and_traits(tmp_path):
    st = mk(tmp_path)
    assert st.resolve("Marta Vell") == "marta_vell"
    assert st.resolve("Marta") == "marta_vell"       # unique first name
    assert st.resolve("Vell") == "marta_vell"
    out = Q.who(st, "Marta Vell")
    assert "fence" in out


def test_clock_supersession(tmp_path):
    st = mk(tmp_path)
    cur = [f for f in st.facts if f["entity"].startswith("clock_") and f["status"] == "current"]
    assert [f["value"] for f in cur] == ["5/8"]
    assert "SUPERSEDED" in Q.timeline(st, "Coil's investigation")


def test_retcon_wins_and_is_listed(tmp_path):
    st = mk(tmp_path)
    cur = [f for f in st.facts if f["entity"] == "dace_juniper" and f["attr"] == "pronouns" and f["status"] == "current"]
    assert len(cur) == 1 and "they/them" in cur[0]["value"] and cur[0]["retcon"]
    assert "outdated" in Q.who(st, "Dace Juniper")
    assert "No open conflicts" in Q.conflicts(st)
    assert "retconned" in Q.conflicts(st, show_resolved=True)


def test_same_session_conflict_flagged(tmp_path):
    st = LoreStore(tmp_path / "l")
    e = st.add_entity("Ox Brine")
    st.add_fact(e, "eyes", "blue", session=5, source="a")
    st.add_fact(e, "eyes", "green", session=5, source="b")
    st.recompute()
    assert "same session" in Q.conflicts(st)


def test_claim_vs_fact_conflict(tmp_path):
    st = LoreStore(tmp_path / "l")
    e = st.add_entity("Ox Brine")
    st.add_fact(e, "location", "Gallery", session=5, source="log")
    st.add_fact(e, "location", "the Mill", kind="claim", session=4, source="tx")
    assert "possible lie" in Q.conflicts(st)


def test_obligations_and_scene(tmp_path):
    st = mk(tmp_path)
    st.add_fact("marta_vell", "promise", "the crew promised Marta a favor", kind="promise", session=7, source="tx")
    st.add_fact("marta_vell", "lie", "Ash told Marta she was in Severos on the 12th", kind="lie", session=8, source="tx")
    st.add_fact("marta_vell", "mark", "burn scar on her left hand", kind="mark", session=3, source="tx")
    assert "favor" in Q.by_kind(st, ("promise",))
    assert "Severos" in Q.by_kind(st, ("lie",), "Marta")
    sc = Q.scene(st, "We go see Marta at the Salt Kettle", budget=800)
    assert "LIE" in sc and "PROMISE" in sc and len(sc) <= 900
    # lies/promises come before plain events in the dossier
    assert sc.index("LIE") < sc.index("burn scar")


def test_check_flags(tmp_path):
    st = mk(tmp_path)
    st.add_fact("marta_vell", "mark", "burn scar across the back of her left hand", kind="mark", session=3, source="tx")
    out = check(st, "Dace Juniper nods. He pours the tea without a word.")
    assert "PRONOUN" in out
    out = check(st, "Marta Vell raises her right hand; the burn scar shines.")
    assert "SIDE" in out
    out = check(st, "Marta Vell looks at you with brown eyes, steady.")
    assert "OUTDATED" in out
    out = check(st, "Then Bartholomew Quince walks in.")
    assert "UNKNOWN" in out and "Bartholomew Quince" in out
    st.add_fact("marta_vell", "status", "dead (found in canal)", session=30, source="log")
    st.recompute()
    assert "DEAD" in check(st, "Marta Vell waves.")


def test_check_clean(tmp_path):
    st = mk(tmp_path)
    assert check(st, "Dace Juniper nods; they pour the tea.").startswith("OK")


def test_search_and_recall(tmp_path):
    st = mk(tmp_path)
    assert "[burn] [scar]" in Q.search(st, "burn scar")
    assert "transcript-1" in Q.recall(st, "burn scar hand")


def test_inject_hook_budget_and_cooldown(tmp_path, monkeypatch):
    st = mk(tmp_path)
    monkeypatch.setenv("LORE_INJECT_BUDGET", "600")
    out = hooks.inject(st, {"prompt": "We visit Marta Vell and Dace Juniper"})
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert "Marta Vell" in ctx and "Dace Juniper" in ctx and len(ctx) < 900
    assert hooks.inject(st, {"prompt": "nothing here"}) is None


def test_capture_and_accept(tmp_path):
    st = mk(tmp_path)
    tr = tmp_path / "t.jsonl"
    msg = {"type": "assistant", "message": {"content": [{"type": "text", "text":
           "Marta Vell swore she owes the Gondoliers nothing. Then Bartholomew Quince arrives."}]}}
    tr.write_text(json.dumps(msg) + "\n")
    n = hooks.capture(st, {"transcript_path": str(tr)})
    assert n >= 2
    kinds = {p["kind"] for p in st.pending()}
    assert "entity" in kinds
    assert "accepted" in hooks.accept(st, ["all"])
    assert st.resolve("Bartholomew Quince")
    assert not st.pending()


def test_bridge_blades_wins(tmp_path):
    st = mk(tmp_path)
    state = {"factions": {"marta_vell": {"id": "marta_vell", "name": "Marta Vell (fence)", "status": 2, "pronouns": "they/them",
                                         "notes": "ally"}}}
    p = tmp_path / "state.json"
    p.write_text(json.dumps(state))
    assert "linked 1" in link(st, str(p))
    cur = [f for f in st.facts if f["entity"] == "marta_vell" and f["attr"] == "pronouns" and f["status"] == "current"]
    assert cur[0]["value"] == "they/them" and cur[0]["origin"] == "blades"
    assert "[blades:marta_vell]" in Q.who(st, "Marta")


def test_wiki_and_cli(tmp_path, capsys):
    st = mk(tmp_path)
    n = render(st, str(tmp_path / "wiki"))
    assert n >= 2 and (tmp_path / "wiki" / "index.md").exists()
    assert (tmp_path / "wiki" / "npcs" / "marta_vell.md").read_text().startswith("---\nid: marta_vell")
    cli(["--dir", str(tmp_path / "lore"), "who", "Marta"])
    assert "Marta Vell" in capsys.readouterr().out


def test_parse_jsonl_and_chunks():
    items = parse_jsonl('noise\n{"e":"A","a":"b","v":"c"},\n{bad\n{"e":"B","a":"x","v":"y"}')
    assert [i["e"] for i in items] == ["A", "B"]
    text = "### A\n" + "x\n" * 2000
    assert all(len(c) < 2200 for c in chunks_of(text, 1400))


def test_longest_match_and_pc_guard(tmp_path):
    st = LoreStore(tmp_path / "l")
    st.add_entity("Hilde Tallow")
    st.add_entity("The Tallow Mill", "location")
    st.add_entity("Ilaria's proof clock", "npc")
    assert st.find_mentions("We meet at the Tallow Mill.") == ["the_tallow_mill"]
    assert st.find_mentions("Ask Tallow about it") == ["hilde_tallow"]
    assert st.resolve("Ilaria") == "ilaria"


def test_capture_skips_restatements(tmp_path):
    st = mk(tmp_path)
    st.add_fact("marta_vell", "promise", "the crew promised Marta Vell a favor at the Salt Kettle", kind="promise", session=7, source="tx")
    tr = tmp_path / "t.jsonl"
    msg = {"type": "assistant", "message": {"content": [{"type": "text", "text":
           "Marta Vell reminds you: the crew promised her a favor at the Salt Kettle."}]}}
    tr.write_text(json.dumps(msg) + "\n")
    hooks.capture(st, {"transcript_path": str(tr)})
    assert not [p for p in st.pending() if p["kind"] == "promise"]
