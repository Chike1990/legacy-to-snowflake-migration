# Reconciliation report — target: fixture
**Overall: PASS**


## 1. Row accounting (source = accepted + rejected + duplicate + stale): PASS
- `clients`: landing=5, dispositions=5 -> PASS
- `cases`: landing=4, dispositions=4 -> PASS
- `payments` batch `B3`: landing=2, dispositions=2 -> PASS
- `payments` batch `B2`: landing=3, dispositions=3 -> PASS
- `payments` batch `B1`: landing=6, dispositions=6 -> PASS

## 2. Signed amount reconciliation: PASS
- signed delta sum = 74000, target total = 74000 -> PASS

## 3. Row-level hash comparison: PASS
- target.payments rows with no matching accepted landing row: 0 -> PASS

## 4. No orphan foreign keys: PASS
- target.payments with no matching target.cases row: 0 -> PASS
- target.cases with no matching target.clients row: 0 -> PASS

