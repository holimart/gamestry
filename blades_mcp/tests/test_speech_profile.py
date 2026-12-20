"""Golden tests for the voice table's speech text profile (blades_mcp/voice/speech/blades.json).

avis owns the engine (avis/speechtext.py), advisory the parent profile (server/tts/speech-profiles/advisory.json);
both are found like voicetable.py finds them (AVIS_ROOT / ADVISORY_ROOT, default ../avis and ../advisory). The
lines are real GM text from lantern_tide session 4.
"""
import importlib.util
import os
from pathlib import Path

import pytest

BLADES = Path(__file__).resolve().parents[1]
REPO = BLADES.parent
AVIS = Path(os.environ.get("AVIS_ROOT") or REPO.parent / "avis")
ADVISORY = Path(os.environ.get("ADVISORY_ROOT") or REPO.parent / "advisory")
ENGINE = AVIS / "avis" / "speechtext.py"
PARENT_DIR = ADVISORY / "server" / "tts" / "speech-profiles"
PROFILE_DIR = BLADES / "voice" / "speech"

pytestmark = pytest.mark.skipif(not ENGINE.is_file() or not (PARENT_DIR / "advisory.json").is_file(),
                                reason="needs avis with avis/speechtext.py and advisory with its advisory profile")


@pytest.fixture(scope="module")
def st():
    spec = importlib.util.spec_from_file_location("avis_speechtext", ENGINE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.BUILTIN_DIR = AVIS / "avis" / "data" / "speech"
    return mod


@pytest.fixture(scope="module")
def sp(st):
    reg = st.Registry(dirs=[PARENT_DIR, PROFILE_DIR], env={})
    reg.dirs[0] = AVIS / "avis" / "data" / "speech"
    return st.Speech(reg)


def say(sp, st, text, **opts):
    return st.clean(text, sp.registry.get("blades"), opts or None)


def test_profile_chain(sp):
    p = sp.registry.get("blades")
    assert p.chain == ["blades", "advisory", "plain"]
    assert p.options["tables"] == "first_cell" and p.options["images"] == "drop"
    assert p.options["transforms"]["paths"] is False  # "risky/standard", "Ash/Ilaria" are not file paths


@pytest.mark.parametrize("line, spoken", [
    ("🎲 Ash · Consort 2d (controlled/standard) [6,2] → 6 success", "Ash, Consort, two dice: six, success."),
    ("🎲 Ilaria · Attune 3d (risky/great) [5,6,6] → 6 critical success", "Ilaria, Attune, three dice: six, critical success."),
    ("🎲 Ilaria · Study 1d (controlled/standard) [4] → 4 partial success", "Ilaria, Study, one die: four, partial success."),
    ("🎲 Ilaria resists with Insight [4,1] → 2 stress", "Ilaria resists with Insight: two stress."),
    ("🎲 Ash resists with Prowess [6,2] → 0 stress", "Ash resists with Prowess: zero stress."),
    ("🎲 Engagement 3d [6,5,1] → controlled start", "Engagement: controlled start."),
    ("🎲 Ilaria · Indulge [4] → 4", "Ilaria indulges: four."),
    ("🎲 Entanglement [1,3] → 1 · **The Usual Suspects**", "Entanglement: The Usual Suspects."),
    ("🎲 Fortune 2d [6,5] → 6", "Fortune: six."),
    ("🎲 Ash · Acquire Asset [1] → 1", "Ash, Acquire Asset: one."),
])
def test_dice_lines(sp, st, line, spoken):
    assert say(sp, st, line) == spoken


@pytest.mark.parametrize("text, spoken", [
    ("Ilaria is at **stress 1/9**. What does she do?", "Ilaria is at stress one. What does she do?"),
    ("**Ash: stress 1/9.**", "Ash: stress one."),
    ("Ilaria's stress is now 5/9.", "Ilaria's stress is now five of nine."),
    ("Ilaria is at **6/9** stress and Ash at **3/9**.", "Ilaria is at six stress and Ash at three stress."),
    ("**Playbook 8/8. She earns a new ability!**", "Playbook full. She earns a new ability!"),
    ("🕐 **Finish Venn's paper: 2/8.**", "Venn's paper: two of eight."),
    ("🕐 **The listener learns the barge's names: 1/4.** If it fills, the Collector knows.",
     "The listener learns the barge's names: one of four. If it fills, the Collector knows."),
    ("Crew XP is at **7/8**.", "Crew XP is at seven of eight."),
    ("**Heat 1 → 2.** You'll see her tonight.", "Heat one, now two. You'll see her tonight."),
    ("**Stress 5 → 1.**", "Stress five, now one."),
    ("It costs **1 coin**, so coin goes 12 → 11.", "It costs 1 coin, so coin goes twelve, now eleven."),
    ("**Ilaria · Tinker 2d + 1d (Greyfen helps) = 3d, controlled.**",
     "Ilaria, Tinker two dice plus one die (Greyfen helps) makes three dice, controlled."),
    ("Sway 0d: smoother, but 2 dice keep the lower.", "Sway zero dice: smoother, but 2 dice keep the lower."),
    ("**4–5: success with a consequence.** It costs 1–2 coin.", "four to five: success with a consequence. It costs one to two coin."),
    ("Ash: Finesse 2d, risky/standard. ⚠", "Ash: Finesse two dice, risky, standard effect."),
    ("- 📕 **A slim black purchase book** in **Silas's round hand.**", "A slim black purchase book in Silas's round hand."),
    ("Indulge (Ash, 3/9) / acquire asset", "Indulge (Ash, three of nine) or acquire asset"),
    ("**⚠ 25% chance of trauma** (she's at 6/9)", "25 percent chance of trauma (she's at six stress)"),
])
def test_numbers_arrows_emoji(sp, st, text, spoken):
    assert say(sp, st, text) == spoken


OPTIONS = """| # | Option | Cost |
|---|---|---|
| **1** | **Buy extra downtime now.** Train, a project or lay low. Ilaria is **one tick from her playbook advance (7/8)**. | **1 coin per action** (coin 9) |
| **2** | **Lay low.** Cut the **3 heat** before the Gilded Quill. | 1 coin + a roll |
| **3** | **Free scene: the rite for the sixteen.** Ines and Pell send the named souls on. | free |
| **4** | **Move on** to preparing for the Collector: Pip, Nyelle and Hask. | — |"""

STATUS = """| | |
|---|---|
| **Coin** | 9 + 4, minus 1 for Old Marr's weekly toll → **12** |
| **Rep** | **5/12** |
| **Heat** | **3 → 1**. Your two passives took off −2. |
| **Ash** | stress **1/9** |
| **Ilaria** | stress **5/9** |"""

RESIST = """| Option | Cost |
|---|---|
| **Resist with Insight 2d** | about 1.5 stress on average, with a 31% chance of no stress. |
| **Resist with Resolve 1d** | about 2.5 stress on average. |
| **Accept** | She takes the harm and keeps the cold. |"""


def test_tables(sp, st):
    assert say(sp, st, OPTIONS) == ("Option one: Buy extra downtime now. Option two: Lay low. "
                                    "Option three: Free scene: the rite for the sixteen. Option four: Move on.")
    assert say(sp, st, OPTIONS, tables="on_screen") == "Options on screen."
    assert say(sp, st, OPTIONS, tables="skip") == ""
    read = say(sp, st, OPTIONS, tables="read")
    assert read.startswith("Option one: Buy extra downtime now. Train, a project or lay low.")
    assert "|" not in read and "---" not in read and "—" not in read
    assert say(sp, st, STATUS) == "Details on screen."
    assert say(sp, st, RESIST) == "Resist with Insight two dice. Resist with Resolve one die. Accept."


def test_recap_sections(sp, st):
    recap = ("---\n\n**What you now know:**\n- **The Collector** is an old Warden rumor.\n"
             "- **The hourglass mark** was scratched on some of Edric's jars.\n")
    assert say(sp, st, recap) == "Details on screen."
    for title in ("What you're holding:", "What you learned:", "Where everyone is:", "What you walked out with:"):
        assert say(sp, st, "**%s**\n- one\n- two" % title) == "Details on screen.", title
    # a bold title without a list is read
    assert say(sp, st, "**What's left, if you want it:**") == "What's left, if you want it:"


SCENE = """## Sixteen candles

![Sixteen candles](media:20261219-194734-f96200)

[♪ Sixteen candles: quiet farewell, slow low strings and a distant chapel bell, gentle and sad](media:20261219-194734-a36786)

**Sixteen candles**

The cold room under the Warden chapel smells of salt and lamp-oil. Sixteen jars stand on the iron rail.

> [[voice:pell]]"Brack won't speak to me." He rubs his face. "...Sixteen. Plus the seven at the Kellis house. Worth it."[[/voice]]

---

**What next?**"""


def test_scene_opening_said_once_with_pauses(sp, st):
    chunks = sp.dry_run(SCENE, "blades")
    said = [(c["text"], c["boundary"], c["pause_ms"]) for c in chunks if not c["skip"]]
    assert said == [
        ("Sixteen candles.", "heading", 900),
        ("The cold room under the Warden chapel smells of salt and lamp-oil. Sixteen jars stand on the iron rail.",
         "paragraph", 600),
        ('"Brack won\'t speak to me." He rubs his face. "...Sixteen. Plus the seven at the Kellis house. Worth it."',
         "paragraph", 600),
        ("What next?", "end", 0),
    ]
    assert [c["skip"] for c in chunks if c["skip"]] == ["empty", "empty", "duplicate", "empty"]


def test_dedupe_is_per_turn(sp):
    a = sp.prepare("## The Collector's table", "blades", context="turn-a", boundary="paragraph", line_id="1")
    b = sp.prepare("**The Collector's table**", "blades", context="turn-a", boundary="paragraph", line_id="2")
    c = sp.prepare("**The Collector's table**", "blades", context="turn-b", boundary="paragraph", line_id="3")
    assert (a["skip"], b["skip"], c["skip"]) == (None, "duplicate", None)
    assert a["boundary"] == "heading" and a["pause_ms"] == 900
