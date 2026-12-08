"""`blades lint [--fix]`."""
import json

from blades_mcp.importer import import_seed
from blades_mcp.lint import lint_campaign
from blades_mcp.store import CampaignStore


def _camp(tmp_path):
    store = CampaignStore(tmp_path)
    import_seed(store, "lantern_tide", name="l")
    return tmp_path / "l"


def test_clean_campaign_ok(tmp_path):
    d = _camp(tmp_path)
    (d / "status.md").unlink(missing_ok=True)
    rep = lint_campaign(d)
    assert not rep["errors"] and rep["text"] == "lint: l OK"


def test_reformat_and_clamp(tmp_path):
    d = _camp(tmp_path)
    st = json.loads((d / "state.json").read_text())
    st["characters"]["ash"]["stress"] = 12
    st["crew"]["coin"] = -2
    (d / "state.json").write_text(json.dumps(st))  # one line, not canonical
    rep = lint_campaign(d)
    assert any("stress = 12" in e for e in rep["errors"]) and any("canonical" in e for e in rep["errors"])
    rep = lint_campaign(d, fix=True)
    assert any("stress 12 -> 9" in f for f in rep["fixed"]) and any("coin -2 -> 0" in f for f in rep["fixed"])
    st2 = json.loads((d / "state.json").read_text())
    assert st2["characters"]["ash"]["stress"] == 9
    assert (d / "state.json").read_text() == json.dumps(st2, indent=2, ensure_ascii=False) + "\n"
    assert lint_campaign(d, fix=True)["fixed"] == []  # idempotent


def test_reference_errors_reported_not_fixed(tmp_path):
    d = _camp(tmp_path)
    st = json.loads((d / "state.json").read_text())
    cid = next(iter(st["clocks"]))
    st["clocks"][cid]["links"] = ["no_such_clock"]
    st["clocks"][cid]["owner"] = "Nobody Atall"
    st["threads"].append(dict(st["threads"][0]))
    (d / "state.json").write_text(json.dumps(st, indent=2, ensure_ascii=False) + "\n")
    rep = lint_campaign(d, fix=True)
    text = "\n".join(rep["errors"])
    assert "unknown clock 'no_such_clock'" in text and "unknown 'Nobody Atall'" in text and "duplicate thread ids" in text


def test_log_checks(tmp_path):
    d = _camp(tmp_path)
    lp = d / "log.jsonl"
    lines = lp.read_text().splitlines()
    lp.write_text("\n".join(lines + ["", '{"seq": 0, "type": "x"}', "not json"]) + "\n")
    rep = lint_campaign(d)
    text = "\n".join(rep["errors"])
    assert "does not parse" in text and "blank line" in text
    lp.write_text("\n".join(lines + ['{"seq": 5}', '{"seq": 3}']) + "\n")
    assert any("not monotonic" in e for e in lint_campaign(d)["errors"])


def test_transcript_normalised(tmp_path):
    d = _camp(tmp_path)
    (d / "transcript.md").write_text("# T\n\n###Roll <sub>(log #3, score)</sub>   \n\U0001F3B2 ash prowl 2d [4, 1] -> 4 PARTIAL\n"
                                    "_(narration pending: fill it)_\n\n\n\n### Next\ntext  \n")
    rep = lint_campaign(d, fix=True)
    t = (d / "transcript.md").read_text()
    assert "### Roll <sub>(log #3, score)</sub>\n> \U0001F3B2 ash prowl" in t
    assert "\n\n\n\n" not in t and "text  " not in t
    assert any("narration pending" in n and "#3" in n for n in rep["notes"])
    assert any("heading" in f for f in rep["fixed"]) and any("dice line" in f for f in rep["fixed"])


def test_status_md_reexported(tmp_path):
    d = _camp(tmp_path)
    (d / "status.md").write_text("hand edited\n")
    assert any("status.md differs" in e for e in lint_campaign(d)["errors"])
    rep = lint_campaign(d, fix=True)
    assert any("status.md" in f for f in rep["fixed"]) and "Lantern Tide" in (d / "status.md").read_text()
