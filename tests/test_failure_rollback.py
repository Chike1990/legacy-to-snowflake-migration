"""
A failure injected before commit must leave TARGET completely untouched,
and must still be recorded in audit.run_log (as FAILED), not silently
swallowed. Then a normal rerun must succeed and recover.
"""
import subprocess
import sys
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parent.parent


def _run(args, expect_success=True):
    result = subprocess.run(
        [sys.executable, "-m", "framework.run", *args], cwd=ROOT, check=False, capture_output=True, text=True
    )
    if expect_success:
        assert result.returncode == 0, result.stderr
    return result


def test_injected_failure_leaves_target_unchanged_and_logs_failed(engine):
    with engine.connect() as c:
        total_before = c.execute(text("select sum(amount_cents) from target.payments")).scalar()
        run_log_count_before = c.execute(text("select count(*) from audit.run_log")).scalar()
    engine.dispose()

    result = _run(
        ["--source", "fixture", "--target", "fixture", "--batch", "B1", "--inject-failure"],
        expect_success=False,
    )
    assert result.returncode == 1

    with engine.connect() as c:
        total_after = c.execute(text("select sum(amount_cents) from target.payments")).scalar()
        latest = c.execute(
            text("select status from audit.run_log order by run_id desc limit 1")
        ).scalar()
        run_log_count_after = c.execute(text("select count(*) from audit.run_log")).scalar()
    engine.dispose()

    assert total_after == total_before, "target.payments must be unchanged by a failed run"
    assert latest == "FAILED"
    assert run_log_count_after == run_log_count_before + 1

    # Fix (remove --inject-failure) and rerun: must succeed and recover.
    _run(["--source", "fixture", "--target", "fixture", "--batch", "B1"])

    with engine.connect() as c:
        total_recovered = c.execute(text("select sum(amount_cents) from target.payments")).scalar()
        latest_after_fix = c.execute(
            text("select status from audit.run_log order by run_id desc limit 1")
        ).scalar()
    assert total_recovered == total_before
    assert latest_after_fix == "SUCCESS"
