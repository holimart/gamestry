"""The music composer (a small LLM step with a fake LLM here), the music placeholder repair (the real s4.t56
failure: the GM put the picture's id into the music link), and the dice-shown check reading advisory narration."""
import json

import pytest

from blades_mcp import cchooks, composer, media
from blades_mcp.canon import NarrationLog
from blades_mcp.dice import FixedDice
from blades_mcp.server import build_server
from test_round8 import write_session
from test_voice_table import call, camp, fakes  # noqa: F401 - fixtures

STORY = [
    ("player", "Ilaria gives the steward the words 'the Collector's table'."),
    ("gm", "## The Collector's table\n\n![The Collector's table](media:img1)\n\nThe Collector waits at the corner "
           "table, grey whiskers, an hourglass of black sand by his glass. Master Dalan Esrin's name hangs in the air. "
           "What does Ilaria do?"),
]


class FakeLLM:
    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = []

    def __call__(self, system, user, timeout):
        self.calls.append(json.loads(user.split("\n", 1)[1]))
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a if isinstance(a, str) else json.dumps(a)


def _story(store, turns=STORY):
    log = NarrationLog(store.dir("lt"))
    log.init()
    for sp, text in turns:
        log.append(sp, text, session=4)


def _answer(prompt, caption="Glass and sand", motifs=()):
    return {"caption": caption, "prompt": prompt, "motifs": [{"entity": e, "motif": m} for e, m in motifs]}


def test_compose_brief_has_story_state_recent_prompts_and_keeps_leitmotifs(camp):
    _story(camp)
    st = camp.load("lt")
    eid = "master_dalan_esrin"
    st.setdefault("npcs", {})[eid] = {"id": eid, "name": "Master Dalan Esrin", "desc": "Ilaria's teacher"}
    camp.save("lt", st)
    media.append_index(camp, "lt", {"ref": "old1", "kind": "music", "status": "ready",
                                    "prompt": "candlelit intrigue, a slow waltz with a dangerous undertone"})
    llm = FakeLLM([_answer("glass harmonica over a ticking clock, 72 bpm, D dorian, sparse " + "x" * 600,
                           motifs=[(eid, "a slow breath-knot figure on cello"), ("nobody_here", "tuba")]),
                   _answer("cello and harp, 60 bpm, A minor, the breath-knot figure fragmented",
                           motifs=[(eid, "ignored: already registered")])])
    out = composer.compose(camp, "lt", "score", mood="candlelit intrigue", title="The Collector's table",
                           llm=llm, state=st)
    assert out and len(out["prompt"]) == composer.PROMPT_MAX and out["caption"] == "Glass and sand"
    b = llm.calls[0]
    assert b["gm_mood"] == "candlelit intrigue" and b["scene_title"] == "The Collector's table"
    assert any("hourglass of black sand" in t for t in b["story_so_far"]) and "media:" not in json.dumps(b)
    assert b["recent_prompts"] == ["candlelit intrigue, a slow waltz with a dangerous undertone"]
    assert eid in [p["id"] for p in b["present"]] and set(b["pcs"]) >= {"ash", "ilaria"}
    assert out["motifs"] == [eid]  # an unknown entity is not registered
    reg = composer.load_registry(camp, "lt")
    assert reg[eid]["motif"] == "a slow breath-knot figure on cello" and reg[eid]["uses"] == 1
    out2 = composer.compose(camp, "lt", "music", mood="grief", llm=llm, state=st)
    assert llm.calls[1]["leitmotifs"][eid]["motif"] == "a slow breath-knot figure on cello"  # the sound is kept
    reg = composer.load_registry(camp, "lt")
    assert out2["motifs"] == [eid] and reg[eid]["uses"] == 2 and reg[eid]["motif"].startswith("a slow")


@pytest.mark.parametrize("answer", [RuntimeError("timeout"), "not json at all", {"caption": "x", "prompt": ""}])
def test_compose_falls_back_on_errors(camp, answer):
    assert composer.compose(camp, "lt", "music", mood="rain", llm=FakeLLM([answer])) is None


def test_compose_off_without_switch_or_key(camp, monkeypatch):
    monkeypatch.delenv("BLADES_MUSIC_COMPOSER", raising=False)
    assert composer.compose(camp, "lt", "music", mood="rain") is None
    monkeypatch.setenv("BLADES_MUSIC_COMPOSER", "1")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert composer.compose(camp, "lt", "music", mood="rain") is None


def test_auto_cue_and_music_tool_use_the_composer(camp, fakes, monkeypatch):
    av, _ = fakes
    _story(camp)
    monkeypatch.setenv("BLADES_AUTO_MUSIC", "1")
    monkeypatch.setenv("BLADES_MUSIC_COMPOSER", "1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    llm = FakeLLM([_answer("muted brass and a ticking clock, 84 bpm, E phrygian", caption="The empty chair"),
                   _answer("solo viola over rain, 66 bpm, F minor", caption="After the Quill"),
                   RuntimeError("down")])
    monkeypatch.setattr(composer, "anthropic_llm", llm)
    srv = build_server(camp, extra_tools=["media"])
    err, text = call(srv, "score", op="start", name="Counting house", target="Ledger House", target_tier=2,
                     plan_type="social", detail="the invitation")
    assert not err, text
    assert "places itself" in text and "media:" not in text  # the GM writes no link for an automatic cue
    job = av.jobs["j0001"]["params"]["caption"]
    assert job == media.MUSIC_STYLE + "muted brass and a ticking clock, 84 bpm, E phrygian"
    b = llm.calls[0]
    assert b["cue"] == "score" and "slow waltz" in b["gm_mood"] and b["score"]["target"] == "Ledger House"
    rec = media.read_index(camp.dir("lt") / "media")["j0001"]
    assert rec["caption"] == "Counting house: The empty chair" and rec["composer"] is True
    assert "slow waltz" in rec["mood"] and rec["cue"].startswith("score:")
    err, text = call(srv, "music", mood="quiet grief")
    assert not err and text.startswith("[♪ After the Quill](media:j0002)")
    assert llm.calls[1]["gm_mood"] == "quiet grief"
    assert "muted brass" in llm.calls[1]["recent_prompts"][-1]
    err, text = call(srv, "music", mood="tense chase", caption="Pursuit")  # composer down: the GM's mood is used
    assert not err and text.startswith("[♪ Pursuit](media:j0003)")
    assert av.jobs["j0003"]["params"]["caption"] == media.MUSIC_STYLE + "tense chase"


# ------------------------------------------------------------------ the music link can't be wrong
REAL_S4_T56 = """## The Collector's table

![The Collector's table](media:20261219-211003-cc422d)

[♪ The Collector's table](media:20261219-211003-cc422d)

🎲 Engagement 3d [6,1,4] → controlled start

**Pip** sits on the Quill's kitchen steps with a stolen bread roll, counting carriages."""


def _idx(store, *recs):
    for r in recs:
        media.append_index(store, "lt", {"status": "pending", **r})


def test_place_music_repairs_the_real_s4_failure(camp):
    t0 = media._now()
    _idx(camp, {"ref": "20261219-210955-6f6fa0", "kind": "music", "caption": "The Collector's table",
                "cue": "score:s4:the-collector-s-table"},
         {"ref": "20261219-211003-cc422d", "kind": "image", "caption": "The Collector's table"})
    fixed, notes = media.place_music(camp, "lt", REAL_S4_T56, since=t0)
    assert "![The Collector's table](media:20261219-211003-cc422d)" in fixed
    assert "[♪ The Collector's table](media:20261219-210955-6f6fa0)" in fixed
    assert fixed.count("media:20261219-211003-cc422d") == 1 and notes and "6f6fa0" in notes[0]


def test_place_music_inserts_unlinked_cues_and_drops_dead_links(camp):
    _idx(camp, {"ref": "old", "kind": "music", "caption": "Before", "ts": "2000-01-01T00:00:00+00:00"})
    t0 = media._now()
    _idx(camp, {"ref": "img", "kind": "image", "caption": "Docks"},
         {"ref": "m1", "kind": "music", "caption": "Downtime: Ashes"})
    text = "## Docks\n\n![Docks](media:img)\n\nGulls. What now?"
    fixed, _ = media.place_music(camp, "lt", text, since=t0)
    assert fixed.split("\n\n")[:3] == ["## Docks", "![Docks](media:img)", "[♪ Downtime: Ashes](media:m1)"]
    assert "media:old" not in fixed  # older music stays where it was
    assert media.place_music(camp, "lt", fixed, since=t0)[0] == fixed  # placed once
    dead = "[♪ Rain](media:img)\n\nRain falls."
    fixed2, notes = media.place_music(camp, "lt", dead, since="2999-01-01")
    assert fixed2 == "Rain falls." and notes
    ok = "Gulls.\n\n[♪ Ashes](media:m1)"
    assert media.place_music(camp, "lt", ok, since=t0) == (ok, [])


def test_turn_webhook_captures_the_repaired_answer(camp, monkeypatch, tmp_path):
    from starlette.testclient import TestClient

    from blades_mcp.gameservice import build_app

    monkeypatch.setenv("BLADES_PLAY", "1")
    NarrationLog(camp.dir("lt")).init()
    app = build_app(camp, "lt", tmp_path / "state")
    with TestClient(app) as c:
        c.post("/turn", json={"event": "turn.start", "prompt": "go", "turn_id": "T1"})
        _idx(camp, {"ref": "mus", "kind": "music", "caption": "The Collector's table", "cue": "score:s4:x"},
             {"ref": "pic", "kind": "image", "caption": "The Collector's table"})
        r = c.post("/turn", json={"event": "turn.end", "prompt": "go", "turn_id": "T1",
                                  "answer": "![T](media:pic)\n\n[♪ T](media:pic)\n\nPip counts carriages."})
        assert r.json()["saved"] and r.json()["music_fixed"]
    gm = NarrationLog(camp.dir("lt")).entries[-1]["text"]
    assert "[♪ T](media:mus)" in gm and gm.count("media:pic") == 1


# ------------------------------------------------------------------ dice shown in advisory replies
def test_unshown_rolls_sees_dice_in_advisory_narration(camp, tmp_path, monkeypatch):
    monkeypatch.setenv("BLADES_CAMPAIGNS_DIR", str(camp.root))
    from blades_mcp import bcli

    log = NarrationLog(camp.dir("lt"))
    log.init()
    bcli.run(["roll", "ash", "prowl", "--narr", "Over the roof."], store=camp)
    path = write_session(tmp_path / "s.jsonl", ("prompt", "go"))
    assert cchooks.handle("prompt_lite", {"transcript_path": path}) == {}  # baseline
    camp.dice = FixedDice([1, 3])
    bcli.run(["roll", "ilaria", "attune", "--confirm", "zero_d", "--narr", "The veil."], store=camp)
    camp.dice = FixedDice([4, 2, 1])
    bcli.run(["roll", "ash", "prowl", "--narr", "The gutter."], store=camp)
    # the app's reply (advisory webhook capture) shows the attune roll; the Claude Code transcript has neither
    log.append("gm", "🎲 Ilaria · Attune 2d (risky/standard) [1,3] → 3 failure\n\nThe veil tears.", session=4,
               src={"type": "advisory", "session_id": "ses_x", "turn_id": "msg_1"})
    out = cchooks.handle("prompt_lite", {"transcript_path": path})
    ctx = out["hookSpecificOutput"]["additionalContext"]
    assert "never saw these rolls" in ctx and "[4, 2, 1]" in ctx and "[1, 3]" not in ctx
