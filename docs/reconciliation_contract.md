# Reconciliation contract

## Grain

One row in, exactly one disposition out. Every row ever extracted from the
legacy source — client, case, or payment — ends in exactly one of:

- **accepted** — passed every rule, applied to the target.
- **rejected** — failed a hard data-quality rule. Written to `REJECTS` with
  the rule name and reason. Never silently dropped.
- **duplicate** — an exact repeat of a row already accepted (same natural
  key, identical values). Collapses to the one already-accepted row.
- **stale** — a genuinely older revision of something that has already been
  superseded by a newer revision. Recorded, but never applied — an older
  revision must never overwrite a newer one, regardless of the order the
  two arrive in.

`count(source rows) = count(accepted) + count(rejected) + count(duplicate) + count(stale)`
for every table, every batch. This is the first reconciliation check.

## Clients: duplicate matching rule

Two client rows are considered the same person if, after normalizing
(trim, collapse internal whitespace, uppercase) their `full_name`, the
normalized names are equal **and** their `date_of_birth` matches exactly.
This is a deterministic rule, not probabilistic matching — free-text noise
in unrelated fields (region spelling, for example) never affects the
match.

When two or more raw client rows match, the row with the **lowest
`client_id`** is canonical and survives into the target; the others get
disposition `duplicate`.

A client row with a missing `client_id` is `rejected` outright — there is
no natural key to match or merge on.

## Payments: revisions, corrections, and staleness

Each payment has a stable `payment_id` and a `revision_number` that
increments on every correction. "Current" for a `payment_id` is whichever
accepted revision has the **highest `revision_number` seen so far**, not
the most recently *arrived* row — a revision can arrive late, after a
newer one has already been processed.

- The first time a `payment_id` is seen (any revision), if it passes data
  quality rules, it is **accepted** and becomes current.
- A later revision with a **higher** `revision_number` than the current
  one is **accepted** and supersedes it.
- A later revision with a **lower or equal** `revision_number` than the
  current one is **stale** — recorded, never applied. The target's
  current amount for that `payment_id` does not change.
- An exact duplicate of an already-accepted row (same `payment_id`,
  `revision_number`, and values) is **duplicate**, not a new acceptance.

## Hard rejection rules (payments)

A payment row is `rejected`, with a named reason, if any of:

| Reason | Rule |
|---|---|
| `missing case_id` | `case_id` is null |
| `orphan case reference` | `case_id` does not resolve to a client that exists in the target |
| `negative amount` | `amount_cents <= 0` |
| `unparseable date` | `payment_date` does not match any of the three known source formats (`YYYY-MM-DD`, `DD/MM/YYYY`, `MM-DD-YYYY`) |

Three real-world date formats are expected and must all parse correctly —
only a date matching none of them is a rejection.

## Money

All amounts are stored as **integer cents**, never floats, so aggregated
totals never drift from floating-point rounding.

## Reconciliation checks

A batch is only released to the target schema if every check below
passes. Any failure stops the batch — nothing partial is ever released.

1. **Row accounting**: `source rows = accepted + rejected + duplicate + stale`, per table, per batch.
2. **Signed amount reconciliation**: the sum of every *accepted* row's
   contribution to the running total — a brand-new `payment_id`
   contributes its full amount; a correction contributes the **delta**
   between its amount and the amount it superseded — must equal the
   target's final total exactly, to the cent.
3. **Row-level hash comparison** on normalized key columns (trimmed,
   upper-cased, dates normalized to ISO) between what was accepted and
   what landed in the target.
4. **No orphan foreign keys** in the target — every accepted payment's
   `case_id` resolves to a case whose `client_id` resolves to a client
   that exists in the target.

## Idempotency

Replaying the same batch must produce the same result: the same
dispositions, the same target totals, every time. A batch is reprocessed
by deleting its prior output and reinserting, inside one transaction —
never by appending on top of a previous run.
