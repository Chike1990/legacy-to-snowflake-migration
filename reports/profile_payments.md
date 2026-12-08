# Profile: payments

Row count: **691**

| Column | Nulls | Null % | Distinct | Min | Max |
|---|---|---|---|---|---|
| batch_id | 0 | 0.0% | 3 | B1 | B3 |
| payment_id | 0 | 0.0% | 600 | 10001 | 10600 |
| revision_number | 0 | 0.0% | 2 | 1 | 2 |
| case_id | 7 | 1.0% | 320 | 1.0 | 399.0 |
| amount_cents | 0 | 0.0% | 680 | -51826 | 66444 |
| payment_date | 0 | 0.0% | 420 | 01-02-2026 | 31/05/2026 |

## payment_date patterns found

| Pattern | Count |
|---|---|
| MM-DD-YYYY | 258 |
| DD/MM/YYYY | 219 |
| YYYY-MM-DD | 204 |
| unparseable | 10 |

## amount_cents sanity

- Negative values: 4
- Zero values: 0
