"""
The reconciliation gate. Checks, for a given target warehouse:

1. Row accounting: source rows = accepted + rejected + duplicate + stale,
   per table (and per batch, for payments).
2. Signed amount reconciliation: the sum of every accepted payment's
   contribution (new payments contribute their full amount, corrections
   contribute only the delta versus what they replaced) equals the
   target's final total, to the cent.
3. Row-level hash comparison: every row currently in target.payments
   matches, field for field, the landing row that was accepted for it.
4. No orphan foreign keys: every target.payments.case_id resolves to a
   target.cases row, and every target.cases.client_id resolves to a
   target.clients row.

Writes reports/reconciliation_<target>.md with PASS/FAIL per check. A
batch (or a full run) is only safe to call "released" if every check
here passes.

Run: python -m framework.reconcile --target {fixture,dev,snowflake}
"""
import argparse
from pathlib import Path

from sqlalchemy import text

from framework.common import get_engine

ROOT = Path(__file__).resolve().parent.parent
REPORTS_DIR = ROOT / "reports"


def check_row_accounting(conn) -> tuple[bool, list[str]]:
    lines = []
    all_passed = True

    for table in ("clients", "cases"):
        source_count = conn.execute(text(f"select count(*) from landing.{table}")).scalar()
        disposition_count = conn.execute(
            text("select count(*) from audit.row_dispositions where source_table = :t"), {"t": table}
        ).scalar()
        passed = source_count == disposition_count
        all_passed &= passed
        lines.append(f"- `{table}`: landing={source_count}, dispositions={disposition_count} "
                     f"-> {'PASS' if passed else 'FAIL'}")

    batches = conn.execute(text("select distinct batch_id from landing.payments")).fetchall()
    for (batch,) in batches:
        source_count = conn.execute(
            text("select count(*) from landing.payments where batch_id = :b"), {"b": batch}
        ).scalar()
        disposition_count = conn.execute(
            text("select count(*) from audit.row_dispositions where source_table = 'payments' and batch_id = :b"),
            {"b": batch},
        ).scalar()
        passed = source_count == disposition_count
        all_passed &= passed
        lines.append(f"- `payments` batch `{batch}`: landing={source_count}, "
                     f"dispositions={disposition_count} -> {'PASS' if passed else 'FAIL'}")

    return all_passed, lines


def check_signed_deltas(conn) -> tuple[bool, list[str]]:
    delta_sum = conn.execute(
        text(
            """
            with ordered as (
                select
                    payment_id, amount_cents,
                    lag(amount_cents) over (partition by payment_id order by batch_id) as prev_amount
                from target.payments_history
            )
            select sum(coalesce(amount_cents - prev_amount, amount_cents)) from ordered
            """
        )
    ).scalar() or 0
    target_total = conn.execute(text("select sum(amount_cents) from target.payments")).scalar() or 0
    passed = delta_sum == target_total
    lines = [(f"- signed delta sum = {delta_sum}, target total = {target_total} -> "
              f"{'PASS' if passed else 'FAIL'}")]
    return passed, lines


def check_row_hashes(conn) -> tuple[bool, list[str]]:
    mismatches = conn.execute(
        text(
            """
            select count(*)
            from target.payments t
            left join landing.payments l
              on l.payment_id = t.payment_id
             and l.revision_number = t.revision_number
             and l.case_id = t.case_id
             and l.amount_cents = t.amount_cents
             and l.payment_date = t.payment_date
            where l.row_id is null
            """
        )
    ).scalar()
    passed = mismatches == 0
    lines = [(f"- target.payments rows with no matching accepted landing row: {mismatches} -> "
              f"{'PASS' if passed else 'FAIL'}")]
    return passed, lines


def check_no_orphans(conn) -> tuple[bool, list[str]]:
    orphan_cases_in_payments = conn.execute(
        text("select count(*) from target.payments p left join target.cases c on c.case_id = p.case_id "
             "where c.case_id is null")
    ).scalar()
    orphan_clients_in_cases = conn.execute(
        text("select count(*) from target.cases c left join target.clients cl on cl.client_id = c.client_id "
             "where cl.client_id is null")
    ).scalar()
    passed = orphan_cases_in_payments == 0 and orphan_clients_in_cases == 0
    lines = [
        (f"- target.payments with no matching target.cases row: {orphan_cases_in_payments} -> "
         f"{'PASS' if orphan_cases_in_payments == 0 else 'FAIL'}"),
        (f"- target.cases with no matching target.clients row: {orphan_clients_in_cases} -> "
         f"{'PASS' if orphan_clients_in_cases == 0 else 'FAIL'}"),
    ]
    return passed, lines


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", choices=["fixture", "dev", "snowflake"], required=True)
    args = parser.parse_args()

    engine = get_engine(args.target)
    REPORTS_DIR.mkdir(exist_ok=True)

    report_lines = [f"# Reconciliation report — target: {args.target}", ""]
    overall_pass = True

    with engine.connect() as conn:
        for title, check_fn in [
            ("1. Row accounting (source = accepted + rejected + duplicate + stale)", check_row_accounting),
            ("2. Signed amount reconciliation", check_signed_deltas),
            ("3. Row-level hash comparison", check_row_hashes),
            ("4. No orphan foreign keys", check_no_orphans),
        ]:
            passed, lines = check_fn(conn)
            overall_pass &= passed
            report_lines.append(f"## {title}: {'PASS' if passed else 'FAIL'}")
            report_lines.extend(lines)
            report_lines.append("")

    report_lines.insert(1, f"**Overall: {'PASS' if overall_pass else 'FAIL'}**")
    report_lines.insert(2, "")

    out_path = REPORTS_DIR / f"reconciliation_{args.target}.md"
    out_path.write_text("\n".join(report_lines) + "\n")
    print(f"Wrote {out_path}")
    print(f"Overall: {'PASS' if overall_pass else 'FAIL'}")
    if not overall_pass:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
