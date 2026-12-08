"""
Independently recompute the fixture's expected dispositions and totals
straight from the raw CSVs, and assert they match the numbers hand-worked
in docs/fixture_expected_results.md.

This script does not use Postgres, Snowflake, or any generated SQL. Its
only job is to catch a mistake in the hand arithmetic before that mistake
becomes the reference answer later milestones are tested against.

Run: python scripts/verify_fixture_arithmetic.py
"""
import re
from datetime import datetime
from pathlib import Path

import pandas as pd

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"

DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%m-%d-%Y"]


def parse_date(raw: str):
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


def normalize_name(name: str) -> str:
    return re.sub(r"\s+", " ", name.strip()).upper()


def resolve_clients(clients: pd.DataFrame):
    dispositions = {}
    canonical_of = {}

    missing_id_mask = clients["client_id"].isna()
    for idx in clients[missing_id_mask].index:
        dispositions[("missing", idx)] = "rejected"

    present = clients[~missing_id_mask].copy()
    present["client_id"] = present["client_id"].astype(int)
    present["match_key"] = present["full_name"].apply(normalize_name) + "|" + present["date_of_birth"]

    for _, group in present.groupby("match_key"):
        ids_sorted = sorted(group["client_id"])
        canonical = ids_sorted[0]
        for cid in ids_sorted:
            canonical_of[cid] = canonical
            dispositions[cid] = "accepted" if cid == canonical else "duplicate"

    return dispositions, canonical_of


def resolve_cases(cases: pd.DataFrame, valid_client_ids: set):
    dispositions = {}
    valid_case_ids = set()
    for _, row in cases.iterrows():
        if row["client_id"] in valid_client_ids:
            dispositions[row["case_id"]] = "accepted"
            valid_case_ids.add(row["case_id"])
        else:
            dispositions[row["case_id"]] = "rejected"
    return dispositions, valid_case_ids


def resolve_payments(payments: pd.DataFrame, valid_case_ids: set):
    batch_order = {"B1": 0, "B2": 1, "B3": 2}
    payments = payments.sort_values(
        by="batch_id", key=lambda s: s.map(batch_order), kind="stable"
    ).reset_index(drop=True)

    current = {}  # payment_id -> (revision_number, amount_cents)
    seen_exact = set()
    dispositions = []
    deltas = []

    for _, row in payments.iterrows():
        pid, rev, case_id, amount, raw_date = (
            row["payment_id"], row["revision_number"], row["case_id"],
            row["amount_cents"], row["payment_date"],
        )
        exact_key = (pid, rev, case_id, amount, raw_date)

        if exact_key in seen_exact:
            dispositions.append("duplicate")
            continue

        if pd.isna(case_id):
            dispositions.append("rejected")
            continue
        if int(case_id) not in valid_case_ids:
            dispositions.append("rejected")
            continue
        if amount <= 0:
            dispositions.append("rejected")
            continue
        if parse_date(raw_date) is None:
            dispositions.append("rejected")
            continue

        if pid not in current:
            dispositions.append("accepted")
            deltas.append(amount)
            current[pid] = (rev, amount)
            seen_exact.add(exact_key)
        elif rev > current[pid][0]:
            dispositions.append("accepted")
            deltas.append(amount - current[pid][1])
            current[pid] = (rev, amount)
            seen_exact.add(exact_key)
        else:
            dispositions.append("stale")

    return dispositions, current, deltas


def main() -> None:
    clients = pd.read_csv(FIXTURES / "clients_raw.csv", dtype={"client_id": "Int64"})
    cases = pd.read_csv(FIXTURES / "cases_raw.csv")
    payments = pd.read_csv(
        FIXTURES / "payments_raw.csv",
        dtype={"case_id": "Int64", "amount_cents": "int64"},
        keep_default_na=True,
    )

    client_dispositions, canonical_of = resolve_clients(clients)
    assert sum(1 for v in client_dispositions.values() if v == "accepted") == 3
    assert sum(1 for v in client_dispositions.values() if v == "duplicate") == 1
    assert sum(1 for v in client_dispositions.values() if v == "rejected") == 1

    valid_client_ids = set(canonical_of.keys())
    case_dispositions, valid_case_ids = resolve_cases(cases, valid_client_ids)
    assert case_dispositions[103] == "rejected", "case 103 (orphan client) should be rejected"
    assert valid_case_ids == {100, 101, 102}

    payment_dispositions, current, deltas = resolve_payments(payments, valid_case_ids)

    counts = {d: payment_dispositions.count(d) for d in ("accepted", "rejected", "duplicate", "stale")}
    assert counts == {"accepted": 5, "rejected": 4, "duplicate": 1, "stale": 1}, counts
    assert len(payment_dispositions) == 11

    expected_current = {5001: (1, 10000), 5002: (2, 25000), 5003: (2, 30000), 5006: (1, 9000)}
    assert current == expected_current, current

    target_total = sum(amount for _, amount in current.values())
    assert target_total == 74000, target_total

    delta_sum = sum(deltas)
    assert delta_sum == 74000, delta_sum

    print("All fixture arithmetic checks passed.")
    print(f"  Client dispositions   : 3 accepted, 1 duplicate (client 2 -> canonical 1), 1 rejected (missing id)")
    print(f"  Case dispositions     : case 103 rejected (orphan client 999)")
    print(f"  Payment dispositions  : {counts}")
    print(f"  Target payment state  : {current}")
    print(f"  Target total (cents)  : {target_total} (${target_total/100:.2f})")
    print(f"  Signed delta sum      : {delta_sum} (matches target total)")


if __name__ == "__main__":
    main()
