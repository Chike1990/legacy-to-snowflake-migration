"""Tests for the reconciliation checks themselves, called directly as
functions (not via the CLI) against the fixture warehouse."""
import subprocess
import sys
from pathlib import Path

from sqlalchemy import text

from framework.reconcile import (
    check_no_orphans,
    check_row_accounting,
    check_row_hashes,
    check_signed_deltas,
)

ROOT = Path(__file__).resolve().parent.parent


def test_row_accounting_passes(conn):
    passed, _ = check_row_accounting(conn)
    assert passed


def test_signed_deltas_pass(conn):
    passed, _ = check_signed_deltas(conn)
    assert passed


def test_row_hashes_pass(conn):
    passed, _ = check_row_hashes(conn)
    assert passed


def test_no_orphans(conn):
    passed, _ = check_no_orphans(conn)
    assert passed


def test_replay_is_idempotent(engine):
    # Each connection is opened and closed around its query, never held
    # open while the subprocess runs — DuckDB allows only one writer
    # connection to a file at a time, across processes.
    with engine.connect() as c:
        total_before = c.execute(text("select sum(amount_cents) from target.payments")).scalar()
        count_before = c.execute(text("select count(*) from target.payments")).scalar()

    # SQLAlchemy pools the underlying DuckDB connection even after the
    # `with` block exits — the file lock isn't released until the pool
    # itself is disposed, which would otherwise conflict with the
    # subprocess below touching the same file.
    engine.dispose()

    subprocess.run(
        [sys.executable, "-m", "framework.run", "--source", "fixture", "--target", "fixture", "--batch", "B1"],
        cwd=ROOT, check=True,
    )

    with engine.connect() as c:
        total_after = c.execute(text("select sum(amount_cents) from target.payments")).scalar()
        count_after = c.execute(text("select count(*) from target.payments")).scalar()

    assert total_after == total_before
    assert count_after == count_before
