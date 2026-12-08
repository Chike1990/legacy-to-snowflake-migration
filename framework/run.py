"""
The migration runner. Extracts from the source, loads into LANDING,
executes the generated transform SQL, and records everything in
audit.run_log — all inside one transaction, so a failure partway leaves
no partial state behind.

Run:
  python -m framework.run --source fixture --target fixture --table clients
  python -m framework.run --source fixture --target fixture --table cases
  python -m framework.run --source fixture --target fixture --batch B1
  python -m framework.run --source postgres --target snowflake --batch B2
"""
import argparse
import os
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text

from framework.common import (
    ensure_schema,
    get_engine,
    next_run_id,
    parse_date,
)

ROOT = Path(__file__).resolve().parent.parent
GENERATED_DIR = ROOT / "generated"
FIXTURES_DIR = ROOT / "fixtures"

PG_HOST = os.environ.get("LEGACY_PG_HOST", "localhost")
PG_PORT = os.environ.get("LEGACY_PG_PORT", "5433")
PG_USER = os.environ.get("LEGACY_PG_USER", "legacy_admin")
PG_PASSWORD = os.environ.get("LEGACY_PG_PASSWORD", "legacy_local_dev_only")
PG_DB = os.environ.get("LEGACY_PG_DB", "legacy_case_management")


def get_postgres_engine():
    return create_engine(f"postgresql+psycopg2://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{PG_DB}")


def extract_full_table(source: str, table: str) -> pd.DataFrame:
    if source == "fixture":
        return pd.read_csv(FIXTURES_DIR / f"{table}_raw.csv", dtype={"client_id": "Int64"} if table == "clients" else None)
    engine = get_postgres_engine()
    return pd.read_sql(f"select * from {table}", engine)


def extract_batch(source: str, batch: str) -> pd.DataFrame:
    if source == "fixture":
        df = pd.read_csv(FIXTURES_DIR / "payments_raw.csv", dtype={"case_id": "Int64"})
        df = df.reset_index(drop=False).rename(columns={"index": "row_id"})
        df["row_id"] = df["row_id"] + 1
        return df[df["batch_id"] == batch].copy()
    engine = get_postgres_engine()
    return pd.read_sql(text("select * from payments where batch_id = :batch"), engine, params={"batch": batch})


def run_statements(conn, sql_path: Path, params: dict) -> None:
    # batch_id is substituted as a literal, not bound as a SQLAlchemy
    # parameter: under SQLAlchemy 1.4 (what Airflow's own dependency
    # constraints pin it to — Airflow 2.9 doesn't support SQLAlchemy 2.x),
    # duckdb_engine double-binds even a single `:batch_id` occurrence
    # against its one placeholder, raising a count-mismatch error. This is
    # a real duckdb_engine/SQLAlchemy-version incompatibility, not
    # something fixable by how the params dict is shaped. Substitution is
    # safe here because batch_id is constrained to a fixed small set by
    # argparse (choices=["B1", "B2", "B3"]) before it ever reaches this
    # function — never arbitrary user input — and the assert below
    # enforces that even if this function is ever called another way.
    sql = sql_path.read_text()
    batch_id = params.get("batch_id")
    if batch_id is not None:
        assert batch_id in ("B1", "B2", "B3"), f"unexpected batch_id: {batch_id!r}"
        sql = sql.replace(":batch_id", f"'{batch_id}'")
    for stmt in sql.split(";"):
        stmt = stmt.strip()
        if stmt:
            conn.execute(text(stmt))


def load_full_table(conn, table: str, df: pd.DataFrame) -> None:
    conn.execute(text(f"delete from landing.{table}"))
    if "row_id" not in df.columns:
        df = df.reset_index(drop=False).rename(columns={"index": "row_id"})
        df["row_id"] = df["row_id"] + 1
    df.to_sql(table, conn, schema="landing", if_exists="append", index=False)


def run_table(conn, table: str, source: str) -> dict:
    df = extract_full_table(source, table)
    rows_in = len(df)
    load_full_table(conn, table, df)
    run_statements(conn, GENERATED_DIR / f"{table}_transform.sql", {"batch_id": None})
    counts = conn.execute(
        text("select disposition, count(*) from audit.row_dispositions where source_table = :t group by 1"),
        {"t": table},
    ).fetchall()
    return {"rows_in": rows_in, "counts": dict(counts)}


def run_batch(conn, batch: str, source: str) -> dict:
    df = extract_batch(source, batch)
    df["payment_date_raw"] = df["payment_date"]
    df["payment_date"] = df["payment_date_raw"].apply(parse_date)
    rows_in = len(df)

    conn.execute(text("delete from landing.payments where batch_id = :batch"), {"batch": batch})
    df[["row_id", "batch_id", "payment_id", "revision_number", "case_id",
        "amount_cents", "payment_date_raw", "payment_date"]].to_sql(
        "payments", conn, schema="landing", if_exists="append", index=False
    )

    run_statements(conn, GENERATED_DIR / "payments_transform.sql", {"batch_id": batch})
    counts = conn.execute(
        text("select disposition, count(*) from audit.row_dispositions "
             "where source_table = 'payments' and batch_id = :batch group by 1"),
        {"batch": batch},
    ).fetchall()
    return {"rows_in": rows_in, "counts": dict(counts)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", choices=["postgres", "fixture"], required=True)
    parser.add_argument("--target", choices=["fixture", "dev", "snowflake"], required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--table", choices=["clients", "cases"])
    group.add_argument("--batch", choices=["B1", "B2", "B3"])
    parser.add_argument(
        "--inject-failure", action="store_true",
        help="Test-only: raise an error after loading LANDING but before the transform commits, "
             "to prove a failure leaves TARGET untouched and is recorded in audit.run_log.",
    )
    args = parser.parse_args()

    engine = get_engine(args.target)
    started_at = datetime.now(UTC)
    source_table = args.table or "payments"
    batch_id = args.batch

    try:
        with engine.begin() as conn:
            ensure_schema(conn)
            if args.table:
                result = run_table(conn, args.table, args.source)
            else:
                result = run_batch(conn, args.batch, args.source)

            if args.inject_failure:
                raise RuntimeError("injected failure (--inject-failure) for testing rollback")

            counts = result["counts"]
            run_id = next_run_id(conn)
            conn.execute(
                text(
                    "insert into audit.run_log (run_id, source_table, batch_id, started_at, ended_at, "
                    "rows_in, rows_accepted, rows_rejected, rows_duplicate, rows_stale, status) "
                    "values (:run_id, :source_table, :batch_id, :started_at, :ended_at, "
                    ":rows_in, :accepted, :rejected, :duplicate, :stale, 'SUCCESS')"
                ),
                {
                    "run_id": run_id, "source_table": source_table, "batch_id": batch_id,
                    "started_at": started_at, "ended_at": datetime.now(UTC),
                    "rows_in": result["rows_in"],
                    "accepted": counts.get("accepted", 0), "rejected": counts.get("rejected", 0),
                    "duplicate": counts.get("duplicate", 0), "stale": counts.get("stale", 0),
                },
            )
    except Exception as exc:  # noqa: BLE001 — deliberately broad: any failure here must roll back and be logged
        # Everything inside the transaction above (LANDING changes, the
        # transform, TARGET changes) has already been rolled back by this
        # point — `with engine.begin()` rolls back automatically on an
        # exception. Record the failure itself in a brand-new transaction,
        # so there's always a findable audit trail entry for a failed run,
        # not just silence.
        with engine.begin() as conn:
            ensure_schema(conn)
            run_id = next_run_id(conn)
            conn.execute(
                text(
                    "insert into audit.run_log (run_id, source_table, batch_id, started_at, ended_at, "
                    "rows_in, rows_accepted, rows_rejected, rows_duplicate, rows_stale, status) "
                    "values (:run_id, :source_table, :batch_id, :started_at, :ended_at, "
                    "0, 0, 0, 0, 0, 'FAILED')"
                ),
                {
                    "run_id": run_id, "source_table": source_table, "batch_id": batch_id,
                    "started_at": started_at, "ended_at": datetime.now(UTC),
                },
            )
        print(f"Run FAILED ({exc}) — rolled back, recorded in audit.run_log as FAILED")
        raise SystemExit(1)

    label = f"table={args.table}" if args.table else f"batch={args.batch}"
    print(f"Run complete ({label}, source={args.source}, target={args.target})")
    print(f"  rows in   : {result['rows_in']}")
    for disposition in ("accepted", "rejected", "duplicate", "stale"):
        print(f"  {disposition:<10}: {counts.get(disposition, 0)}")


if __name__ == "__main__":
    main()
