"""
The master integration check: confirm the full migration pipeline
(extract -> load -> generated transform SQL) reproduces the hand
calculation in docs/fixture_expected_results.md exactly, after actually
running against the fixture on DuckDB.

Must be run after:
  python framework/generate.py
  python -m framework.run --source fixture --target fixture --table clients
  python -m framework.run --source fixture --target fixture --table cases
  python -m framework.run --source fixture --target fixture --batch B1
  python -m framework.run --source fixture --target fixture --batch B2
  python -m framework.run --source fixture --target fixture --batch B3

Run: python scripts/verify_fixture_pipeline.py
"""
from pathlib import Path

import duckdb

DB_PATH = Path(__file__).resolve().parent.parent / "warehouse" / "fixture.duckdb"


def main() -> None:
    con = duckdb.connect(str(DB_PATH))

    disposition_counts = dict(
        con.execute(
            "select source_table || ':' || disposition, count(*) "
            "from audit.row_dispositions group by 1"
        ).fetchall()
    )

    expected = {
        "clients:accepted": 3, "clients:duplicate": 1, "clients:rejected": 1,
        "cases:accepted": 3, "cases:rejected": 1,
        "payments:accepted": 5, "payments:rejected": 4,
        "payments:duplicate": 1, "payments:stale": 1,
    }
    for key, count in expected.items():
        assert disposition_counts.get(key, 0) == count, (
            f"{key}: expected {count}, got {disposition_counts.get(key, 0)}"
        )

    client_regions = dict(con.execute("select client_id, region from target.clients").fetchall())
    assert client_regions == {1: "Wellington", 3: "Auckland", 4: "Auckland"}, client_regions

    target_payments = dict(
        con.execute("select payment_id, amount_cents from target.payments").fetchall()
    )
    assert target_payments == {5001: 10000, 5002: 25000, 5003: 30000, 5006: 9000}, target_payments

    total = con.execute("select sum(amount_cents) from target.payments").fetchone()[0]
    assert total == 74000, total

    target_cases = con.execute("select case_id, client_id from target.cases order by case_id").fetchall()
    assert target_cases == [(100, 1), (101, 3), (102, 4)], target_cases

    print("All fixture pipeline checks passed — generated SQL matches the hand calc exactly.")
    print(f"  Disposition counts : {disposition_counts}")
    print(f"  Client regions      : {client_regions} (region normalization confirmed)")
    print(f"  Target payments     : {target_payments}")
    print(f"  Target total        : {total} cents (${total/100:.2f})")


if __name__ == "__main__":
    main()
