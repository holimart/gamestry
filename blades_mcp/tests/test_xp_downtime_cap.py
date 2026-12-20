"""House rule xp_at_downtime + xp_downtime_cap: XP at each downtime, scaled to 1 per trigger by default."""
import pytest

from blades_mcp.errors import RuleError
from blades_mcp.features import coerce_house


def test_cap_coerces_to_int_in_range():
    assert coerce_house("xp_downtime_cap", "2") == 2
    with pytest.raises(RuleError):
        coerce_house("xp_downtime_cap", "3")


def _downtime(eng):
    eng.cfg["xp_at_downtime"] = True
    eng.state["phase"] = "downtime"


def test_cap_only_in_downtime_with_house_rule(eng):
    assert eng._downtime_xp_cap() is None
    _downtime(eng)
    assert eng._downtime_xp_cap() == 1
    eng.cfg["xp_downtime_cap"] = 2
    assert eng._downtime_xp_cap() == 2


def test_trigger_over_cap_is_refused(eng):
    _downtime(eng)
    pc = "ash"
    with pytest.raises(RuleError, match="xp_downtime_cap"):
        eng.session_end(characters={pc: {"beliefs": 2, "why": "x"}}, dry_run=True)
    with pytest.raises(RuleError, match="xp_downtime_cap"):
        eng.session_end(crew={"contraband": 2}, dry_run=True)
