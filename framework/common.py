"""
Shared helpers for the migration framework: date parsing (one
implementation, reused by profiling, extract/load, and the fixture
verification script, so they can never drift apart), target-engine
connections, and schema DDL.

Two local DuckDB targets (fixture, dev) and one real target (snowflake)
all share the exact same LANDING / TARGET / AUDIT schema and the exact
same generated transform SQL.
"""
import os
from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parent.parent
WAREHOUSE_DIR = ROOT / "warehouse"

DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%m-%d-%Y"]


def parse_date(raw):
    if raw is None:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(str(raw), fmt).date()
        except ValueError:
            continue
    return None


def get_engine(target: str):
    if target in ("fixture", "dev"):
        WAREHOUSE_DIR.mkdir(exist_ok=True)
        return create_engine(f"duckdb:///{WAREHOUSE_DIR / f'{target}.duckdb'}")
    if target == "snowflake":
        required = ["SNOWFLAKE_ACCOUNT", "SNOWFLAKE_USER", "SNOWFLAKE_PASSWORD"]
        missing = [v for v in required if not os.environ.get(v)]
        if missing:
            raise SystemExit(f"Missing required environment variable(s): {', '.join(missing)}")
        account = os.environ["SNOWFLAKE_ACCOUNT"]
        user = os.environ["SNOWFLAKE_USER"]
        password = os.environ["SNOWFLAKE_PASSWORD"]
        role = os.environ.get("SNOWFLAKE_ROLE", "SYSADMIN")
        warehouse = os.environ.get("SNOWFLAKE_WAREHOUSE", "COMPUTE_WH")
        database = os.environ.get("SNOWFLAKE_DATABASE", "MIGRATION")
        return create_engine(
            f"snowflake://{user}:{password}@{account}/{database}"
            f"?warehouse={warehouse}&role={role}"
        )
    raise ValueError(f"unknown target: {target}")


DDL_STATEMENTS = [
    "create schema if not exists landing",
    "create schema if not exists target",
    "create schema if not exists audit",
    """create table if not exists landing.clients (
        row_id integer, client_id integer, full_name text,
        date_of_birth date, region text
    )""",
    """create table if not exists landing.cases (
        row_id integer, case_id integer, client_id integer, opened_date date
    )""",
    """create table if not exists landing.payments (
        row_id integer, batch_id text, payment_id integer, revision_number integer,
        case_id integer, amount_cents bigint, payment_date_raw text, payment_date date
    )""",
    """create table if not exists target.clients (
        client_id integer, full_name text, date_of_birth date, region text
    )""",
    """create table if not exists target.cases (
        case_id integer, client_id integer, opened_date date
    )""",
    """create table if not exists target.payments (
        payment_id integer, revision_number integer, case_id integer,
        amount_cents bigint, payment_date date
    )""",
    """create table if not exists target.payments_history (
        payment_id integer, revision_number integer, case_id integer,
        amount_cents bigint, payment_date date, batch_id text
    )""",
    """create table if not exists audit.client_canonical_map (
        client_id integer, canonical_client_id integer
    )""",
    """create table if not exists audit.row_dispositions (
        source_table text, row_id integer, batch_id text, disposition text, reason text
    )""",
    """create table if not exists audit.run_log (
        run_id integer, source_table text, batch_id text,
        started_at timestamp, ended_at timestamp,
        rows_in integer, rows_accepted integer, rows_rejected integer,
        rows_duplicate integer, rows_stale integer, status text
    )""",
]


def ensure_schema(conn) -> None:
    for stmt in DDL_STATEMENTS:
        conn.execute(text(stmt))


def next_run_id(conn) -> int:
    result = conn.execute(text("select max(run_id) from audit.run_log")).scalar()
    return (result or 0) + 1
