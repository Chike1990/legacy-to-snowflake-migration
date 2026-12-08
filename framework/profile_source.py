"""
Profile the legacy Postgres tables: row counts, null rates, distinct
counts, min/max, top values, and — for payment_date specifically — which
text patterns actually appear in the data. This is what a source-to-target
mapping should be based on: observed reality, not assumption.

Requires the Postgres container to be running:
  cd docker && docker compose up -d

Run: python framework/profile_source.py
Output: reports/profile_<table>.md
"""
import os
from datetime import datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parent.parent
REPORTS_DIR = ROOT / "reports"

DB_HOST = os.environ.get("LEGACY_PG_HOST", "localhost")
DB_PORT = os.environ.get("LEGACY_PG_PORT", "5433")
DB_USER = os.environ.get("LEGACY_PG_USER", "legacy_admin")
DB_PASSWORD = os.environ.get("LEGACY_PG_PASSWORD", "legacy_local_dev_only")
DB_NAME = os.environ.get("LEGACY_PG_DB", "legacy_case_management")

TABLES = ["clients", "cases", "payments"]

DATE_FORMATS = {"%Y-%m-%d": "YYYY-MM-DD", "%d/%m/%Y": "DD/MM/YYYY", "%m-%d-%Y": "MM-DD-YYYY"}


def classify_date_pattern(value: str) -> str:
    # A real parse attempt, not a shape regex: "2026-13-45" has the right
    # digit-group shape for YYYY-MM-DD but isn't a real date (month 13),
    # and must be classified as unparseable, not silently miscounted as
    # a valid ISO date.
    for fmt, label in DATE_FORMATS.items():
        try:
            datetime.strptime(str(value), fmt)
            return label
        except ValueError:
            continue
    return "unparseable"


def profile_table(engine, table: str) -> str:
    df = pd.read_sql(f"select * from {table}", engine)
    lines = [f"# Profile: {table}", "", f"Row count: **{len(df)}**", ""]

    lines.append("| Column | Nulls | Null % | Distinct | Min | Max |")
    lines.append("|---|---|---|---|---|---|")
    for col in df.columns:
        if col == "row_id":
            continue
        nulls = df[col].isna().sum()
        null_pct = 100 * nulls / len(df) if len(df) else 0
        distinct = df[col].nunique(dropna=True)
        try:
            col_min, col_max = df[col].min(), df[col].max()
        except TypeError:
            col_min, col_max = "", ""
        lines.append(f"| {col} | {nulls} | {null_pct:.1f}% | {distinct} | {col_min} | {col_max} |")

    if table == "payments":
        pattern_counts = df["payment_date"].apply(classify_date_pattern).value_counts()
        lines += ["", "## payment_date patterns found", "", "| Pattern | Count |", "|---|---|"]
        for pattern, count in pattern_counts.items():
            lines.append(f"| {pattern} | {count} |")

        top_regions = None  # not applicable here
        lines += ["", "## amount_cents sanity", "",
                   f"- Negative values: {(df['amount_cents'] < 0).sum()}",
                   f"- Zero values: {(df['amount_cents'] == 0).sum()}"]

    if table == "clients":
        lines += ["", "## region values observed", "", "| Region text | Count |", "|---|---|"]
        for region, count in df["region"].value_counts().items():
            lines.append(f"| `{region}` | {count} |")

    return "\n".join(lines) + "\n"


def main() -> None:
    engine = create_engine(
        f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    )
    REPORTS_DIR.mkdir(exist_ok=True)

    for table in TABLES:
        report = profile_table(engine, table)
        out_path = REPORTS_DIR / f"profile_{table}.md"
        out_path.write_text(report)
        print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
