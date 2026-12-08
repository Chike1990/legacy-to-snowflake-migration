# Source-to-target mapping (readable version)

The authoritative, machine-readable mapping lives in `mappings/*.yaml` —
this is a readable summary of the same rules, suitable for a business
analyst to review and sign off on without reading YAML or SQL.

## Clients

One row per **person**, not per source row — duplicate records for the
same person are merged into one. Two records are considered the same
person if their name (ignoring case and extra spaces) and date of birth
match exactly; when they do, the oldest-assigned client ID wins and the
other is marked as a duplicate, not deleted.

Region is cleaned up from free text (`"Wgtn"`, `"WELLINGTON"`, `" auckland "`,
etc. — 25 distinct spellings were observed across 8 real regions) to one
consistent value per region, using a known list of how the legacy system
spelled each one.

A record with no client ID at all can't be matched or merged — it's
rejected and flagged for a human to look at.

## Cases

One row per case. A case must belong to a real client — if it references
a client ID that doesn't exist anywhere in the source, it's rejected as
an orphan record.

## Payments

This is where the business impact is: **money**. One row per payment,
tracked over all its revisions and corrections.

- A payment needs a valid case, a positive amount, and a readable date
  (the system has stored dates in three different formats over the
  years — all three are understood automatically).
- If a correction for a payment arrives, it replaces the previous amount
  — but **only if it's actually newer**. A correction that turns out to
  be older than what's already on file is recorded for audit but never
  allowed to overwrite the newer, correct figure.
- The exact same payment record landing twice (a re-sent file, for
  example) is recognized and only counted once.
- Every payment that fails a check is kept, with the specific reason
  written down — nothing is silently dropped.

## What "done" looks like

Every single row from the legacy system ends up in exactly one of four
buckets: accepted, rejected (with a reason), duplicate, or stale. The
counts always add up: source rows in = the four buckets' rows out, for
every table, every time this runs.
