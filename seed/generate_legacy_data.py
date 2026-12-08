"""
Generate a synthetic "legacy case-management system" dataset with
deliberately planted defects: duplicate clients, missing ids, orphan
foreign keys, negative amounts, unparseable dates, exact-duplicate rows,
in-order corrections, and late out-of-order corrections.

All data is synthetic (Faker), seeded for reproducibility. No real client
or payment data is used anywhere in this project.

Every defect planted is logged to a ground-truth ledger as it's created,
and docs/planted_defects.md is written directly from that ledger — it is
not a hand-maintained estimate.

Run: python seed/generate_legacy_data.py [--n-clients 300] [--seed 42]
Output: CSVs under seed/output/, and docs/planted_defects.md
"""
import argparse
import random
from collections import Counter
from pathlib import Path

import pandas as pd
from faker import Faker

REGION_VARIANTS = {
    "Northland": ["Northland", "NORTHLAND", "Nthld"],
    "Auckland": ["Auckland", "AUCKLAND", "AKL", " auckland "],
    "Waikato": ["Waikato", "WAIKATO", "Wko"],
    "Bay of Plenty": ["Bay of Plenty", "BAY OF PLENTY", "BOP"],
    "Wellington": ["Wellington", "WELLINGTON", "Wgtn"],
    "Canterbury": ["Canterbury", "CANTERBURY", "Cant"],
    "Otago": ["Otago", "OTAGO", "Otgo"],
    "Southland": ["Southland", "SOUTHLAND", "Sthld"],
}
REGIONS = list(REGION_VARIANTS.keys())

DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%m-%d-%Y"]
PAYMENT_DATE_START = pd.Timestamp("2025-11-01")
PAYMENT_DATE_END = pd.Timestamp("2026-08-01")
BATCHES = ["B1", "B2", "B3"]


def random_date(start: pd.Timestamp, end: pd.Timestamp) -> pd.Timestamp:
    delta_days = (end - start).days
    return start + pd.Timedelta(days=random.randint(0, delta_days))


def format_date(ts: pd.Timestamp) -> str:
    fmt = random.choice(DATE_FORMATS)
    return ts.strftime(fmt)


def generate_clients(fake: Faker, n_clients: int, ledger: Counter):
    rows = []
    client_id = 1
    for _ in range(n_clients):
        full_name = fake.name()
        dob = fake.date_of_birth(minimum_age=18, maximum_age=90)
        region = random.choice(REGION_VARIANTS[random.choice(REGIONS)])
        rows.append({"client_id": client_id, "full_name": full_name,
                      "date_of_birth": dob, "region": region})

        if random.random() < 0.05:
            # Planted defect: duplicate client, name-cased/spaced differently,
            # same date of birth, a brand new client_id.
            dup_name = full_name.upper() if random.random() < 0.5 else f"  {full_name}  "
            client_id += 1
            rows.append({
                "client_id": client_id, "full_name": dup_name,
                "date_of_birth": dob,
                "region": random.choice(REGION_VARIANTS[random.choice(REGIONS)]),
            })
            ledger["duplicate_clients"] += 1

        client_id += 1

    # Planted defect: a handful of rows with no client_id at all.
    n_missing = max(1, int(n_clients * 0.01))
    for _ in range(n_missing):
        rows.append({
            "client_id": None, "full_name": fake.name(),
            "date_of_birth": fake.date_of_birth(minimum_age=18, maximum_age=90),
            "region": random.choice(REGION_VARIANTS[random.choice(REGIONS)]),
        })
    ledger["clients_missing_id"] += n_missing

    df = pd.DataFrame(rows)
    valid_client_ids = df["client_id"].dropna().astype(int).tolist()
    return df, valid_client_ids


def generate_cases(n_cases: int, valid_client_ids: list, ledger: Counter):
    rows = []
    orphan_sentinel_start = max(valid_client_ids) + 1000
    for case_id in range(1, n_cases + 1):
        if random.random() < 0.02:
            client_id = orphan_sentinel_start + case_id  # guaranteed not to exist
            ledger["orphan_cases"] += 1
        else:
            client_id = random.choice(valid_client_ids)
        rows.append({
            "case_id": case_id, "client_id": client_id,
            "opened_date": random_date(PAYMENT_DATE_START, PAYMENT_DATE_END).date(),
        })
    df = pd.DataFrame(rows)
    valid_case_ids = df.loc[df["client_id"].isin(valid_client_ids), "case_id"].tolist()
    return df, valid_case_ids


def generate_payments(n_payments: int, valid_case_ids: list, all_case_ids: list, ledger: Counter):
    rows = []
    payment_id = 10000

    for _ in range(n_payments):
        payment_id += 1
        roll = random.random()

        if roll < 0.02:
            case_id = random.choice([c for c in all_case_ids if c not in valid_case_ids] or [999999])
            amount = random.randint(5000, 60000)
            date_str = format_date(random_date(PAYMENT_DATE_START, PAYMENT_DATE_END))
            rows.append({"batch_id": "B1", "payment_id": payment_id, "revision_number": 1,
                         "case_id": case_id, "amount_cents": amount, "payment_date": date_str})
            ledger["orphan_payments"] += 1
            continue

        if roll < 0.03:
            amount = random.randint(5000, 60000)
            date_str = format_date(random_date(PAYMENT_DATE_START, PAYMENT_DATE_END))
            rows.append({"batch_id": "B1", "payment_id": payment_id, "revision_number": 1,
                         "case_id": None, "amount_cents": amount, "payment_date": date_str})
            ledger["payments_missing_case_id"] += 1
            continue

        if roll < 0.04:
            case_id = random.choice(valid_case_ids)
            amount = -random.randint(100, 60000)
            date_str = format_date(random_date(PAYMENT_DATE_START, PAYMENT_DATE_END))
            rows.append({"batch_id": "B1", "payment_id": payment_id, "revision_number": 1,
                         "case_id": case_id, "amount_cents": amount, "payment_date": date_str})
            ledger["negative_amounts"] += 1
            continue

        if roll < 0.05:
            case_id = random.choice(valid_case_ids)
            amount = random.randint(5000, 60000)
            rows.append({"batch_id": "B1", "payment_id": payment_id, "revision_number": 1,
                         "case_id": case_id, "amount_cents": amount, "payment_date": "2026-13-45"})
            ledger["unparseable_dates"] += 1
            continue

        # Valid, accepted base payment.
        case_id = random.choice(valid_case_ids)
        amount = random.randint(5000, 60000)
        payment_date_ts = random_date(PAYMENT_DATE_START, PAYMENT_DATE_END)
        date_str = format_date(payment_date_ts)

        if random.random() < 0.02:
            # Planted defect: late, out-of-order correction. Revision 2 is
            # what's seen first (B1); the "missing" revision 1 surfaces
            # later (B3) after revision 2 is already current, and must be
            # rejected as stale.
            rows.append({"batch_id": "B1", "payment_id": payment_id, "revision_number": 2,
                         "case_id": case_id, "amount_cents": amount, "payment_date": date_str})
            rows.append({"batch_id": "B3", "payment_id": payment_id, "revision_number": 1,
                         "case_id": case_id, "amount_cents": amount - random.randint(500, 5000),
                         "payment_date": date_str})
            ledger["late_out_of_order_corrections"] += 1
            continue

        rows.append({"batch_id": "B1", "payment_id": payment_id, "revision_number": 1,
                     "case_id": case_id, "amount_cents": amount, "payment_date": date_str})

        if random.random() < 0.12:
            # Planted defect: an in-order correction, arriving in a later batch.
            new_amount = max(100, amount + random.choice([-1, 1]) * random.randint(500, 10000))
            rows.append({"batch_id": random.choice(["B2", "B3"]), "payment_id": payment_id,
                         "revision_number": 2, "case_id": case_id, "amount_cents": new_amount,
                         "payment_date": date_str})
            ledger["in_order_corrections"] += 1

    payments = pd.DataFrame(rows)

    # Planted defect: exact-duplicate rows (same payment_id, revision,
    # case_id, amount, date), re-sent byte-for-byte in a later batch.
    n_duplicates = max(1, int(len(payments) * 0.01))
    duplicate_rows = payments.sample(n=n_duplicates, random_state=2).copy()
    duplicate_rows["batch_id"] = "B2"
    ledger["exact_duplicate_rows"] += n_duplicates

    payments_with_dupes = pd.concat([payments, duplicate_rows], ignore_index=True)
    batch_order = {b: i for i, b in enumerate(BATCHES)}
    payments_with_dupes = payments_with_dupes.sort_values(
        by="batch_id", key=lambda s: s.map(batch_order), kind="stable"
    ).reset_index(drop=True)
    return payments_with_dupes


def write_planted_defects_doc(out_path: Path, ledger: Counter, n_clients, n_cases, n_payment_rows):
    lines = [
        "# Planted defects: the answer key",
        "",
        "Generated directly from `seed/generate_legacy_data.py`'s own ground-truth",
        "ledger — these are exact counts of what was actually planted in the last",
        "generation run, not estimates.",
        "",
        f"- Clients generated (incl. duplicates and missing-id rows): **{n_clients}**",
        f"- Cases generated: **{n_cases}**",
        f"- Payment rows generated (incl. corrections and duplicates): **{n_payment_rows}**",
        "",
        "| Defect | Count |",
        "|---|---|",
        f"| Duplicate clients (same name/DOB, different client_id) | {ledger['duplicate_clients']} |",
        f"| Clients with a missing client_id | {ledger['clients_missing_id']} |",
        f"| Cases referencing a client_id that doesn't exist (orphan) | {ledger['orphan_cases']} |",
        f"| Payments referencing an orphan case | {ledger['orphan_payments']} |",
        f"| Payments with a missing case_id | {ledger['payments_missing_case_id']} |",
        f"| Payments with a negative amount | {ledger['negative_amounts']} |",
        f"| Payments with an unparseable date | {ledger['unparseable_dates']} |",
        f"| In-order corrections (revision N+1 arrives after revision N) | {ledger['in_order_corrections']} |",
        f"| Late, out-of-order corrections (an older revision arrives after a newer one is already current) | {ledger['late_out_of_order_corrections']} |",
        f"| Exact-duplicate rows (same payment_id/revision/values, re-sent) | {ledger['exact_duplicate_rows']} |",
        "",
        "The framework must find, correctly resolve, or quarantine every one of",
        "these — see `docs/reconciliation_contract.md` for the exact rules, and",
        "`reports/` for the reconciliation evidence that it did.",
    ]
    out_path.write_text("\n".join(lines) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n-clients", type=int, default=300)
    parser.add_argument("--n-cases", type=int, default=400)
    parser.add_argument("--n-payments", type=int, default=600)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out-dir", type=str, default=None)
    args = parser.parse_args()

    random.seed(args.seed)
    fake = Faker()
    Faker.seed(args.seed)

    out_dir = Path(args.out_dir) if args.out_dir else Path(__file__).resolve().parent / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    docs_dir = Path(__file__).resolve().parent.parent / "docs"

    ledger = Counter()

    clients, valid_client_ids = generate_clients(fake, args.n_clients, ledger)
    cases, valid_case_ids = generate_cases(args.n_cases, valid_client_ids, ledger)
    payments = generate_payments(args.n_payments, valid_case_ids, cases["case_id"].tolist(), ledger)

    clients.to_csv(out_dir / "clients.csv", index=False)
    cases.to_csv(out_dir / "cases.csv", index=False)
    payments.to_csv(out_dir / "payments.csv", index=False)

    write_planted_defects_doc(docs_dir / "planted_defects.md", ledger, len(clients), len(cases), len(payments))

    print(f"Wrote CSVs to {out_dir}")
    print(f"  clients  : {len(clients)} rows ({ledger['duplicate_clients']} duplicates, {ledger['clients_missing_id']} missing id)")
    print(f"  cases    : {len(cases)} rows ({ledger['orphan_cases']} orphan)")
    print(f"  payments : {len(payments)} rows")
    for key, count in sorted(ledger.items()):
        if key.startswith(("orphan_payments", "payments_", "negative", "unparseable", "in_order", "late_", "exact_")):
            print(f"    {key}: {count}")
    print(f"Wrote {docs_dir / 'planted_defects.md'}")


if __name__ == "__main__":
    main()
