import copy
import json
import os
import sys
from pathlib import Path

import pytest

from blades_mcp.dice import Dice, FixedDice
from blades_mcp.engine import Engine

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _play_session(monkeypatch):
    """Hooks save the story only in a play launch (just play / just resume set BLADES_PLAY=1)."""
    monkeypatch.setenv("BLADES_PLAY", "1")


# ------------------------------------------------------------------ storage backend (masterplan D10)
# The whole suite runs on either backend: `pytest --storage sqlite` (or BLADES_TEST_STORAGE=sqlite). The tests are
# written against campaign files (tmp/<c>/state.json ...); on the SQLite backend the file calls the TEST code makes
# (Path.read_text / write_text / exists / unlink) on paths inside a campaign whose DB exists are served by the
# storage backend, so the same assertions check the DB. Library code is never redirected: it must use the storage.
TESTS_DIR = str(Path(__file__).resolve().parent)


def pytest_addoption(parser):
    parser.addoption("--storage", choices=("files", "sqlite"), default=os.environ.get("BLADES_TEST_STORAGE", "files"),
                     help="campaign storage backend for the whole suite (default files)")


def pytest_report_header(config):
    return f"campaign storage: {config.getoption('--storage')}"


def pytest_configure(config):
    _install_test_path_shim()  # inert unless BLADES_STORAGE=sqlite (test_storage.py switches per test)


@pytest.fixture(autouse=True)
def _storage_backend(request, monkeypatch):
    kind = request.config.getoption("--storage")
    monkeypatch.setenv("BLADES_STORAGE", kind)
    monkeypatch.delenv("BLADES_DB", raising=False)
    return kind


def _campaign_file(path):
    """(space, rel) when a test touches a campaign file that lives in a SQLite campaign store, else None."""
    from blades_mcp import storage

    if os.environ.get("BLADES_STORAGE") != "sqlite":
        return None
    try:
        sp, rel = storage.locate(Path(path))
    except ValueError:
        return None
    if not storage._is_data(rel):
        return None
    if not sp.storage.db.exists():
        # a campaign written as files while the suite runs on SQLite: some process ignored BLADES_STORAGE
        assert str(sp.dir).startswith(str(ROOT.parent)) or not (
            (sp.dir / "state.json").is_file() and (sp.dir / "log.jsonl").is_file()), \
            f"{sp.dir} was written by the files backend in a --storage sqlite run"
        return None
    return sp, rel


def _from_tests() -> bool:
    return sys._getframe(2).f_code.co_filename.startswith(TESTS_DIR)


def _install_test_path_shim():
    orig = {k: getattr(Path, k) for k in ("read_text", "write_text", "exists", "unlink")}

    def read_text(self, *a, **kw):
        hit = _campaign_file(self) if _from_tests() else None
        if hit:
            t = hit[0].read_text(hit[1])
            if t is not None:
                return t
        return orig["read_text"](self, *a, **kw)

    def write_text(self, data, *a, **kw):
        hit = _campaign_file(self) if _from_tests() else None
        if hit:
            hit[0].write_text(hit[1], data)
            return len(data)
        return orig["write_text"](self, data, *a, **kw)

    def exists(self, *a, **kw):
        hit = _campaign_file(self) if _from_tests() else None
        if hit and (hit[0].exists(hit[1]) or hit[0].is_dir(hit[1])):
            return True
        return orig["exists"](self, *a, **kw)

    def unlink(self, missing_ok=False):
        hit = _campaign_file(self) if _from_tests() else None
        if hit and hit[0].delete(hit[1]):
            return None
        return orig["unlink"](self, missing_ok=missing_ok)

    Path.read_text, Path.write_text, Path.exists, Path.unlink = read_text, write_text, exists, unlink
SEED = ROOT / "seeds" / "lantern_tide.json"
STATUS_MD = ROOT.parent / "status.md"


@pytest.fixture
def seed_state():
    return json.loads(SEED.read_text(encoding="utf-8"))


@pytest.fixture
def eng(seed_state):
    """Engine over a fresh copy of the lantern_tide seed, with a seeded RNG."""
    return Engine(copy.deepcopy(seed_state), Dice(seed=1))


def fixed(eng, *vals):
    eng.dice = FixedDice(vals)
    return eng
