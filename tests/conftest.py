"""
Session-wide fixture: rebuild the fixture warehouse from scratch once,
the same way a CI run would, so every test runs against a known-clean
state rather than whatever was left over from manual local runs.
"""
import subprocess
import sys
from pathlib import Path

import pytest

from framework.common import get_engine

ROOT = Path(__file__).resolve().parent.parent


def _run(args):
    subprocess.run([sys.executable, "-m", "framework.run", *args], cwd=ROOT, check=True)


@pytest.fixture(scope="session", autouse=True)
def fixture_warehouse():
    (ROOT / "warehouse" / "fixture.duckdb").unlink(missing_ok=True)
    subprocess.run([sys.executable, "framework/generate.py"], cwd=ROOT, check=True)
    _run(["--source", "fixture", "--target", "fixture", "--table", "clients"])
    _run(["--source", "fixture", "--target", "fixture", "--table", "cases"])
    _run(["--source", "fixture", "--target", "fixture", "--batch", "B1"])
    _run(["--source", "fixture", "--target", "fixture", "--batch", "B2"])
    _run(["--source", "fixture", "--target", "fixture", "--batch", "B3"])
    yield


@pytest.fixture(scope="session")
def engine():
    return get_engine("fixture")


@pytest.fixture
def conn(engine):
    with engine.connect() as c:
        yield c
