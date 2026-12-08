"""
Load the generated CSVs into the legacy Postgres container, with explicit
column types rather than relying on pandas/SQLAlchemy type inference —
the lesson learned the hard way in nz-social-services-dwh (write_pandas
silently mis-serialized an inferred date column). payment_date is
deliberately TEXT, not DATE: this legacy system really does store dates
as free text in three different formats (plus the occasional garbage
string), and parsing them is the migration framework's job, not the raw
layer's.

Requires the Postgres container to be running:
  cd docker && docker compose up -d

Run:
  python seed/load_into_postgres.py
"""
import os
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = ROOT / "seed" / "output"

DB_HOST = os.environ.get("LEGACY_PG_HOST", "localhost")
DB_PORT = os.environ.get("LEGACY_PG_PORT", "5433")
DB_USER = os.environ.get("LEGACY_PG_USER", "legacy_admin")
DB_PASSWORD = os.environ.get("LEGACY_PG_PASSWORD", "legacy_local_dev_only")
DB_NAME = os.environ.get("LEGACY_PG_DB", "legacy_case_management")

DDL = """
drop table if exists payments;
drop table if exists cases;
drop table if exists clients;

create table clients (
    row_id serial primary key,
    client_id integer,
    full_name text,
    date_of_birth date,
    region text
);

create table cases (
    row_id serial primary key,
    case_id integer not null,
    client_id integer not null,
    opened_date date
);

create table payments (
    row_id serial primary key,
    batch_id text not null,
    payment_id integer not null,
    revision_number integer not null,
    case_id integer,
    amount_cents integer not null,
    payment_date text not null
);
"""


def main() -> None:
    engine = create_engine(
        f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    )

    with engine.begin() as conn:
        conn.execute(text(DDL))

    clients = pd.read_csv(OUTPUT_DIR / "clients.csv", dtype={"client_id": "Int64"})
    cases = pd.read_csv(OUTPUT_DIR / "cases.csv")
    payments = pd.read_csv(
        OUTPUT_DIR / "payments.csv", dtype={"case_id": "Int64", "payment_date": str}
    )

    clients.to_sql("clients", engine, if_exists="append", index=False)
    cases.to_sql("cases", engine, if_exists="append", index=False)
    payments.to_sql("payments", engine, if_exists="append", index=False)

    with engine.connect() as conn:
        for table in ("clients", "cases", "payments"):
            count = conn.execute(text(f"select count(*) from {table}")).scalar()
            print(f"  {table:<10} {count} rows")


if __name__ == "__main__":
    main()
