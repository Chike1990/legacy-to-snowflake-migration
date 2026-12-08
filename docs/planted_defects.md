# Planted defects: the answer key

Generated directly from `seed/generate_legacy_data.py`'s own ground-truth
ledger — these are exact counts of what was actually planted in the last
generation run, not estimates.

- Clients generated (incl. duplicates and missing-id rows): **318**
- Cases generated: **400**
- Payment rows generated (incl. corrections and duplicates): **691**

| Defect | Count |
|---|---|
| Duplicate clients (same name/DOB, different client_id) | 15 |
| Clients with a missing client_id | 3 |
| Cases referencing a client_id that doesn't exist (orphan) | 8 |
| Payments referencing an orphan case | 9 |
| Payments with a missing case_id | 7 |
| Payments with a negative amount | 4 |
| Payments with an unparseable date | 10 |
| In-order corrections (revision N+1 arrives after revision N) | 69 |
| Late, out-of-order corrections (an older revision arrives after a newer one is already current) | 16 |
| Exact-duplicate rows (same payment_id/revision/values, re-sent) | 6 |

The framework must find, correctly resolve, or quarantine every one of
these — see `docs/reconciliation_contract.md` for the exact rules, and
`reports/` for the reconciliation evidence that it did.
