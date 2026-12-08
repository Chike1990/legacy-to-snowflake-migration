# Tiny fixture: the answer key

5 clients, 4 cases, 11 raw payment rows across 3 arrival batches. Small
enough to check by hand, built to exercise every rule in
`docs/reconciliation_contract.md` at least once.

| File | Role |
|---|---|
| `clients_raw.csv` | 5 client rows: one duplicate pair, one messy-but-distinct record, one missing id |
| `cases_raw.csv` | 4 cases, one referencing a client that doesn't exist (orphan) |
| `payments_raw.csv` | 11 payment rows across batches `B1` (baseline), `B2` (incremental), `B3` (corrections) — processed in that order |

## What's planted, and why

1. **A duplicate client** — rows 1 and 2 are the same person (`JOHN
   SMITH` vs `John Smith`, same date of birth). Client 1 is canonical
   (lowest `client_id`); client 2 is `duplicate`.
2. **A messy-but-distinct client** — row 4's region (`" auckland "`) is
   noisy text, but nothing about matching depends on region. It must
   **not** get merged with client 3, who happens to share the same real
   region.
3. **A missing client id** — the fifth row has no `client_id` at all.
   `rejected`, not silently dropped.
4. **An orphan case** — case 103 references `client_id=999`, which
   doesn't exist anywhere in `clients_raw.csv`. `rejected`.
5. **Three date formats, all must parse** — `2026-01-10` (ISO),
   `10/02/2026` (`DD/MM/YYYY`), `03-15-2026` (`MM-DD-YYYY`) all appear and
   must all resolve to the correct, accepted date. A fourth date,
   `2026-13-45`, matches none of the three formats and must be
   `rejected`.
6. **An orphan payment** — payment 5004 references case 103, itself
   orphaned. `rejected`.
7. **A negative amount** — payment 5005. `rejected`.
8. **A missing case_id** — payment 5008. `rejected`.
9. **An exact duplicate row** — payment 5001/revision 1 is re-sent
   byte-for-byte in batch `B2`. `duplicate`, not double-counted.
10. **An in-order correction** — payment 5002 arrives as revision 1 in
    `B1`, then a genuine revision 2 arrives later in `B3`. The later,
    higher revision correctly supersedes the earlier one.
11. **A late, out-of-order correction** — payment 5003 arrives as
    revision **2** in `B1` (no revision 1 ever precedes it) and is
    accepted as current. Then, in `B3`, revision **1** shows up — older
    than what's already current. This must be `stale`: recorded, but
    never applied. The target's amount for payment 5003 must stay at
    revision 2's value.

Expected dispositions and the final target state are worked out by hand
in `docs/fixture_expected_results.md`, and independently re-derived by
`scripts/verify_fixture_arithmetic.py` so a hand-arithmetic mistake
doesn't become the reference answer. Every later milestone's pipeline
output is checked against these same numbers.
