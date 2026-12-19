"""Lore / character curation tools: lore merge / hide / unhide / retype / rename, `--source` on lore add and note fact,
the state alias map (alias set / drop, logged, undo), per-person pronouns, avis fx validation on character voices and
unambiguous portrait prompts (marks, portrait_extra). Runs on both storage backends (`--storage sqlite`); temp dirs only."""
import json

import pytest

from blades_mcp import bcli, characters as C, dashboard, storage
from blades_mcp.lore.campaign import lore_dir
from blades_mcp.lore.store import LoreStore, pronoun_for, pronoun_parts
from test_characters import camp, fakes  # noqa: F401 - fixtures


def run(store, *args):
    return bcli.run(["-c", "lt", *args], store=store)


def lore(store):
    return LoreStore(lore_dir(store, "lt"))


# ------------------------------------------------------------------ 1. merge
def test_merge_moves_names_facts_assets_and_round_trips(camp, tmp_path):
    lo = lore(camp)
    lo.add_entity("Marr", "npc")
    lo.add_fact("marr", "hair", "white stubble")
    lo.add_fact("old_marr", "build", "stooped")
    lo.save_entities(); lo.recompute(); lo.save_facts()
    cast = C.Cast(camp, "lt")
    rec = cast.add_asset("marr", "leitmotif", params={"prompt": "accordion"}, status="approved")
    code, out = run(camp, "lore", "merge", "marr", "old_marr", "--source", "cast curation")
    assert code == 0 and "merged marr into old_marr" in out, out
    lo = lore(camp)  # fresh read from the backend
    assert lo.entities["marr"]["merged_into"] == "old_marr" and "Marr" in lo.entities["old_marr"]["aliases"]
    assert lo.resolve("Marr") == lo.resolve("marr") == "old_marr"
    hair = [f for f in lo.facts if f["attr"] == "hair" and f["value"] == "white stubble"]
    assert hair[0]["entity"] == "old_marr" and hair[0]["merged_from"] == "marr"
    ev = [f for f in lo.facts if f["attr"] == "lore_edit"]
    assert ev and "merged marr" in ev[-1]["value"] and ev[-1]["source"] == "cast curation"
    # a later fact about the old id lands on the merged entity
    lo.add_fact("marr", "eyes", "milky")
    assert lo.facts[-1]["entity"] == "old_marr"
    cast = C.Cast(camp, "lt")
    assert cast.resolve("Marr") == "old_marr" and cast.ensure("marr") == "old_marr"
    ids = [r["id"] for r in cast.roster()]
    assert "old_marr" in ids and "marr" not in ids
    card = cast.card("marr")
    assert card["id"] == "old_marr" and card["current"]["leitmotif"] == rec["aid"]
    assert card["facts"]["hair"] == "white stubble" and "Marr" in card["aliases"]
    assert all(r["id"] != "marr" for r in dashboard.characters(camp, "lt"))
    assert dashboard.character_card(camp, "lt", cid="marr")["id"] == "old_marr"
    # merging again, or into itself, is an error
    code, out = run(camp, "lore", "merge", "marr", "old_marr")
    assert code == 1 and "already" in out
    # round trip through the other backend
    sp = camp.space("lt")
    if sp.kind == "sqlite":
        out_dir = tmp_path / "exp"
        code, text = bcli.run(["storage", "export", "--to", "files", "--out", str(out_dir)], store=camp)
        assert code == 0, text
        ents = json.loads((out_dir / "lt" / "lore" / "entities.json").read_bytes().decode())
        assert ents["marr"]["merged_into"] == "old_marr"
    else:
        res = storage.export_campaigns(camp.root, "sqlite", ["lt"], db=str(tmp_path / "rt.db"))[0]
        assert res["diff"] == []
        back = storage.export_campaigns(camp.root, "files", ["lt"], out=str(tmp_path / "back"),
                                        db=str(tmp_path / "rt.db"))[0]
        assert back["diff"] == []
        assert json.loads((tmp_path / "back" / "lt" / "lore" / "entities.json").read_text())["marr"]["merged_into"] \
            == "old_marr"


def test_merge_voice_map_follows(camp, fakes):  # noqa: F811
    lo = lore(camp)
    lo.add_entity("Marr", "npc")
    lo.save_entities()
    r = C.set_voice(camp, "lt", "marr", like="Damien Black", approve=True)
    assert r["asset"]["status"] == "approved"
    assert run(camp, "lore", "merge", "marr", "old_marr")[0] == 0
    vm = C.Cast(camp, "lt").voice_map()
    assert vm["old_marr"] == vm["marr"] == "marr"


# ------------------------------------------------------------------ 2. hide / unhide
def test_hide_and_unhide_a_state_npc(camp):
    assert run(camp, "note", "npc", "Saint Ilvra", "a saint on a medal")[0] == 0
    assert "saint_ilvra" in [r["id"] for r in C.Cast(camp, "lt").roster()]
    code, out = run(camp, "lore", "hide", "Saint Ilvra", "--reason", "a saint on a medal, not a portrait subject")
    assert code == 0 and "hidden saint_ilvra" in out, out
    cast = C.Cast(camp, "lt")
    assert "saint_ilvra" not in [r["id"] for r in cast.roster()]
    assert "saint_ilvra" in [r["id"] for r in cast.roster(include_hidden=True)]
    assert all(r["id"] != "saint_ilvra" for r in dashboard.characters(camp, "lt"))
    assert cast.resolve("Saint Ilvra") == "saint_ilvra" and cast.card("saint_ilvra")["hidden"] is True
    assert lore(camp).resolve("Ilvra") == "saint_ilvra"  # recall still finds her
    assert run(camp, "lore", "unhide", "saint_ilvra")[0] == 0
    assert "saint_ilvra" in [r["id"] for r in C.Cast(camp, "lt").roster()]
    edits = [f["value"] for f in lore(camp).facts if f["attr"] == "lore_edit"]
    assert edits[-2].startswith("hidden: a saint") and edits[-1] == "unhidden"


# ------------------------------------------------------------------ 3. retype / rename
def test_retype_and_rename(camp):
    code, out = run(camp, "lore", "retype", "Pip Mott", "spirit")
    assert code == 0 and "npc -> spirit" in out, out
    assert "pip_mott" in [r["id"] for r in C.Cast(camp, "lt").roster()]  # spirits can have faces and voices
    assert run(camp, "lore", "retype", "pip_mott", "place")[0] == 0
    lo = lore(camp)
    assert lo.entities["pip_mott"]["type"] == "location"
    assert "pip_mott" not in [r["id"] for r in C.Cast(camp, "lt").roster()]
    code, out = run(camp, "lore", "rename", "lady_vanna_strell", "Vanna Strell, Lady of Ash")
    assert code == 0 and "renamed" in out, out
    lo = lore(camp)
    e = lo.entities["lady_vanna_strell"]
    assert e["name"] == "Vanna Strell, Lady of Ash" and "Lady Vanna Strell" in e["aliases"]
    assert lo.resolve("Lady Vanna Strell") == "lady_vanna_strell"
    assert C.Cast(camp, "lt").card("lady_vanna_strell")["name"] == "Vanna Strell, Lady of Ash"
    code, out = run(camp, "lore", "retype", "Nobody Atall", "npc")
    assert code == 1 and "no lore entity" in out


# ------------------------------------------------------------------ 4. --source
def test_source_on_lore_add_and_note_fact(camp):
    code, out = run(camp, "lore", "add", "Old Marr", "mark", "a burn scar", "--source", "session 3 recap")
    assert code == 0 and out.startswith("added"), out
    f = [f for f in lore(camp).facts if f["attr"] == "mark"][-1]
    assert f["source"] == "session 3 recap" and f["origin"] == "manual"
    code, out = run(camp, "note", "fact", "Old Marr", "keeps two ledgers", "--source", "player correction")
    assert code == 0, out
    ev = [json.loads(l) for l in camp.space("lt").read_text("log.jsonl").splitlines() if l.strip()]
    fact = [e for e in ev if e.get("type") == "fact"][-1]
    assert fact["source"] == "player correction" and fact["text"] == "keeps two ledgers"
    # without --source the event is unchanged (no key)
    run(camp, "note", "fact", "Old Marr", "hates the rain")
    ev = [json.loads(l) for l in camp.space("lt").read_text("log.jsonl").splitlines() if l.strip()]
    assert "source" not in [e for e in ev if e.get("type") == "fact"][-1]


# ------------------------------------------------------------------ 5. state alias map
def test_alias_drop_set_logged_and_undo(camp):
    st = camp.load("lt")
    assert st["aliases"]["Baron Glass"] == {"kind": "faction", "id": "mother_kestrel"}
    code, out = run(camp, "alias", "drop", "baron glass", "--reason", "Baron Glass is not Kestrel")
    assert code == 0 and "dropped" in out and "mother_kestrel" in out, out
    st = camp.load("lt")
    assert "Baron Glass" not in st["aliases"] and st["alias_blocked"] == ["Baron Glass"]
    ev = [json.loads(l) for l in camp.space("lt").read_text("log.jsonl").splitlines() if l.strip()][-1]
    assert ev["type"] == "alias" and ev["op"] == "drop" and ev["reason"] == "Baron Glass is not Kestrel"
    # the automatic alias builder (a faction update) does not bring it back
    assert run(camp, "faction", "Mother Kestrel", "--pronouns", "she/her")[0] == 0
    assert "Baron Glass" not in camp.load("lt")["aliases"]
    assert run(camp, "alias", "drop", "Glass")[0] == 0
    assert "Glass" not in camp.load("lt")["aliases"]
    # set: remap to an npc by name or id; a dropped alias may come back by hand
    assert run(camp, "note", "npc", "Baron Otho Glass", "a baron with debts")[0] == 0
    code, out = run(camp, "alias", "set", "Baron Glass", "npc", "Baron Otho Glass")
    assert code == 0 and "npc baron_otho_glass" in out, out
    st = camp.load("lt")
    assert st["aliases"]["Baron Glass"] == {"kind": "npc", "id": "baron_otho_glass"} and "alias_blocked" in st
    assert st["alias_blocked"] == ["Glass"]
    code, out = run(camp, "alias", "set", "Glass", "faction", "no_such_faction")
    assert code == 1 and "no faction" in out
    # undo reverts the last alias change
    assert run(camp, "undo")[0] == 0
    st = camp.load("lt")
    assert "Baron Glass" not in st["aliases"] and "Baron Glass" in st["alias_blocked"]
    code, out = run(camp, "alias", "list", "glass")
    assert code == 0 and "Baron Glass" not in out
    assert "dropped: Baron Glass, Glass" in run(camp, "alias", "list")[1]


# ------------------------------------------------------------------ 6. pronouns
def test_pronoun_strings_parse_per_person():
    assert pronoun_parts("Pell he/him; Sister Ines she/her") == [("Pell", "he/him"), ("Sister Ines", "she/her")]
    assert pronoun_for("Pell he/him; Sister Ines she/her", ["Ines"]) == "she/her"
    assert pronoun_for("Pell he/him; Sister Ines she/her", ["Pell + Sister Ines", "Pell"]) == "he/him"
    assert pronoun_for("Darmot he/him", ["Darmot"]) == "he/him"
    assert pronoun_for("Old Marr he/him", ["Rival smugglers"]) is None
    assert pronoun_for("Old Marr he/him", ["Marr"]) == "he/him"
    assert pronoun_for("she/her", ["Anyone"]) == "she/her"


def test_faction_pronoun_strings_and_manual_pronouns_win(camp):
    lo = lore(camp)
    lo.add_entity("Sister Ines", "npc")
    lo.save_entities()
    assert run(camp, "lore", "link")[0] == 0
    lo = lore(camp)
    darmot = lo.resolve("Darmot")
    cur = [f for f in lo.facts if f["entity"] == darmot and f["attr"] == "pronouns" and f["status"] == "current"]
    assert [f["value"] for f in cur] == ["he/him"]
    cast = C.Cast(camp, "lt")
    assert cast.identity(darmot).startswith("a man") and cast.entry(darmot)["pronouns"] == "he/him"
    assert cast.pronouns("sister_ines") == "she/her"
    pell_ines = lo.resolve("Pell + Sister Ines")
    assert pell_ines != "sister_ines" and cast.pronouns(pell_ines) is None  # two people: no single answer
    # a per-entity lore fact beats the blades string
    assert run(camp, "lore", "add", "Darmot", "pronouns", "they/them")[0] == 0
    assert run(camp, "lore", "link")[0] == 0
    cast = C.Cast(camp, "lt")
    assert cast.pronouns(darmot) == "they/them" and cast.identity(darmot).startswith("a person")


# ------------------------------------------------------------------ 7. avis fx
def test_fx_keys_are_avis_keys_with_validation():
    fx = C.parse_fx("pitch_st=-2,room=small,filters=ghost+radio,eq=200:-3:1+3000:2,bass_db=3,treble=-2,"
                    "reverb=60:0.3,volume_db=-1")
    assert fx == {"pitch_st": -2, "room": "small", "filters": ["ghost", "radio"],
                  "eq": [{"f": 200, "g": -3, "q": 1}, {"f": 3000, "g": 2, "q": 1.0}], "bass_db": 3, "treble_db": -2,
                  "reverb": {"delay_ms": 60, "decay": 0.3}, "volume_db": -1}
    assert C.parse_fx({"filter": "giant", "pitch_st": 1.5}) == {"filters": ["giant"], "pitch_st": 1.5}
    for bad, msg in (("tempo=1.1", "unknown knob"), ("pitch_st=-13", "-12..12"), ("room=closet", "fx.room"),
                     ("filters=robot", "unknown fx filter"), ("eq=10:0", "fx.eq.f"), ("reverb=60", "delay_ms:decay"),
                     ("pitch_st", "key=value"), ("volume_db=loud", "number")):
        with pytest.raises(C.CharacterError, match=msg):
            C.parse_fx(bad)
    with pytest.raises(C.CharacterError, match="0.05..2"):
        C.parse_gen("temperature=3")
    assert C.parse_gen("temp=0.7,top_k=40") == {"temperature": 0.7, "top_k": 40}


def test_character_voice_cli_fx(camp, fakes):  # noqa: F811
    av, _ = fakes
    code, out = run(camp, "character", "voice", "Old Marr", "--like", "Damien Black",
                    "--fx", "pitch_st=-2,room=small,filters=ghost")
    assert code == 0, out
    spec = av.voices["old_marr.v1"]
    assert spec["fx"] == {"pitch_st": -2, "room": "small", "filters": ["ghost"]}
    code, out = run(camp, "character", "voice", "Old Marr", "--like", "Damien Black", "--fx", "filters=robot")
    assert code == 1 and "unknown fx filter robot" in out


# ------------------------------------------------------------------ 8. portrait prompt
def test_portrait_prompt_marks_and_portrait_extra(camp):
    assert run(camp, "lore", "add", "Old Marr", "mark", "one eye")[0] == 0
    assert run(camp, "lore", "add", "Old Marr", "portrait_extra", "an eyepatch over the missing eye")[0] == 0
    cast = C.Cast(camp, "lt")
    p = C.portrait_prompt(cast, "old_marr")
    assert "one eye lost" in p and "two eye sockets" in p and p.endswith("an eyepatch over the missing eye")
    assert "one eye," not in p
    assert C.clarify_mark("missing a hand").startswith("missing one hand")
    assert C.clarify_mark("a burn scar") == "a burn scar"
    # portrait_extra is single-valued: a newer one replaces it
    assert run(camp, "lore", "add", "Old Marr", "portrait_extra", "a black leather eyepatch")[0] == 0
    p = C.portrait_prompt(C.Cast(camp, "lt"), "old_marr")
    assert p.endswith("a black leather eyepatch") and "over the missing eye" not in p
