# Reconciliation report — target: snowflake
**Overall: PASS**


## 1. Row accounting (source = accepted + rejected + duplicate + stale): PASS
- `clients`: landing=318, dispositions=318 -> PASS
- `cases`: landing=400, dispositions=400 -> PASS
- `payments` batch `B1`: landing=600, dispositions=600 -> PASS
- `payments` batch `B2`: landing=46, dispositions=46 -> PASS
- `payments` batch `B3`: landing=45, dispositions=45 -> PASS

## 2. Signed amount reconciliation: PASS
- signed delta sum = 18934768, target total = 18934768 -> PASS

## 3. Row-level hash comparison: PASS
- target.payments rows with no matching accepted landing row: 0 -> PASS

## 4. No orphan foreign keys: PASS
- target.payments with no matching target.cases row: 0 -> PASS
- target.cases with no matching target.clients row: 0 -> PASS

