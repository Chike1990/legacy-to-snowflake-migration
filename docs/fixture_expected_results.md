# Fixture: hand-calculated expected results

Worked by hand from `fixtures/*.csv`, before any code exists. Every rule
in `docs/reconciliation_contract.md` is deliberately exercised at least
once.

## Clients

| client_id | full_name | DOB | Disposition | Reason |
|---|---|---|---|---|
| 1 | John Smith | 1980-05-01 | **accepted** | canonical (lowest id in the match group) |
| 2 | JOHN SMITH | 1980-05-01 | **duplicate** | normalizes to the same name + DOB as client 1 |
| 3 | Mary Jones | 1975-03-12 | **accepted** | no match |
| 4 | Peter Lee | 1990-11-20 | **accepted** | messy region text, but name/DOB don't match anyone — not a duplicate |
| *(blank)* | Nameless Case | 2000-01-01 | **rejected** | missing client_id |

Target clients: **3** (1, 3, 4). Client 2 merges into client 1.

## Cases

| case_id | client_id | Disposition | Reason |
|---|---|---|---|
| 100 | 1 | accepted | |
| 101 | 3 | accepted | |
| 102 | 4 | accepted | |
| 103 | 999 | **rejected** | client_id 999 does not exist |

## Payments, processed in batch order (B1, then B2, then B3)

| Batch | payment_id | rev | case_id | amount_cents | payment_date (raw) | Disposition | Why |
|---|---|---|---|---|---|---|---|
| B1 | 5001 | 1 | 100 | 10000 | `2026-01-10` (ISO) | **accepted** | first time seen |
| B1 | 5002 | 1 | 101 | 20000 | `10/02/2026` (DD/MM/YYYY → 2026-02-10) | **accepted** | first time seen |
| B1 | 5003 | 2 | 102 | 30000 | `2026-03-05` (ISO) | **accepted** | first time seen, current revision = 2 |
| B1 | 5004 | 1 | 103 | 15000 | `2026-01-20` | **rejected** | case 103's client doesn't exist (orphan) |
| B1 | 5005 | 1 | 100 | -500 | `2026-01-11` | **rejected** | negative amount |
| B1 | 5007 | 1 | 101 | 12000 | `2026-13-45` | **rejected** | unparseable date (month 13) |
| B2 | 5006 | 1 | 100 | 9000 | `03-15-2026` (MM-DD-YYYY → 2026-03-15) | **accepted** | first time seen |
| B2 | 5008 | 1 | *(null)* | 7000 | `2026-02-20` | **rejected** | missing case_id |
| B2 | 5001 | 1 | 100 | 10000 | `2026-01-10` | **duplicate** | exact repeat of the B1 row already accepted |
| B3 | 5003 | 1 | 102 | 28000 | `2026-03-05` | **stale** | revision 1 arrives after revision 2 is already current — must not overwrite |
| B3 | 5002 | 2 | 101 | 25000 | `10/02/2026` | **accepted** | revision 2 supersedes the current revision 1 |

**Disposition counts**: accepted = 5, rejected = 4, duplicate = 1, stale = 1.
Total raw rows = 11. `5 + 4 + 1 + 1 = 11` ✓.

## Target state (current revision per payment_id, after all 3 batches)

| payment_id | current revision | amount_cents |
|---|---|---|
| 5001 | 1 | 10000 |
| 5002 | 2 | 25000 |
| 5003 | 2 | 30000 |
| 5006 | 1 | 9000 |

**Target total: 10000 + 25000 + 30000 + 9000 = 74000 cents = $740.00**

## Signed delta reconciliation

Each *accepted* row's contribution to the running total — a brand-new
`payment_id` contributes its full amount, a correction contributes only
the **delta** versus what it replaced:

| payment_id | rev | contribution |
|---|---|---|
| 5001 | 1 | +10000 (new) |
| 5002 | 1 | +20000 (new) |
| 5003 | 2 | +30000 (new) |
| 5006 | 1 | +9000 (new) |
| 5002 | 2 | +5000 (delta: 25000 − 20000) |

Sum of deltas = 10000 + 20000 + 30000 + 9000 + 5000 = **74000** — matches
the target total exactly. (5003's stale revision contributes nothing,
correctly.)
