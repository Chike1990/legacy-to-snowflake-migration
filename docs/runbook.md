# Migration runbook

## Pre-migration checks

1. Confirm the legacy Postgres source is reachable and `seed/generate_legacy_data.py` / `load_into_postgres.py` (or, for a real cutover, the actual legacy extract) has populated `clients`, `cases`, and `payments`.
2. Confirm `generated/*.sql` is up to date with `mappings/`/`templates/` (`python framework/generate.py && git diff --exit-code generated/` — this is also enforced in CI on every pull request).
3. Confirm the target warehouse's `LANDING`/`TARGET`/`AUDIT` schemas exist and are reachable (`framework.common.ensure_schema` creates them automatically on first run if not).

## Cutover steps

Run `migration_wave_1` (via the Airflow UI, `airflow dags trigger migration_wave_1`, or `scripts/run_pipeline.sh dev` as the documented fallback if Airflow is unavailable):

1. `profile_source` — profiles the live source; informational, does not block.
2. `load_clients`, `load_cases` — full refresh, deduplicated, canonical-ID-remapped.
3. `load_payments_B1`, `load_payments_B2`, `load_payments_B3` — incremental, in batch order. Each batch's dispositions (accepted/rejected/duplicate/stale) are recorded before the next batch runs.
4. `reconcile_gate` — the four checks in `docs/reconciliation_contract.md`. **If this fails, the DAG stops here.**
5. `target_released` — only reachable if `reconcile_gate` passed. This is the sign-off point: once this task is green, the target schema is considered authoritative and may be read by downstream consumers.

## Sign-off criteria

Before `target_released` is treated as a real go-live (not just a successful demo run):

- [ ] `reports/reconciliation_<target>.md` shows **PASS** on all four checks.
- [ ] `docs/planted_defects.md` (or the real source's known-defect inventory, for an actual cutover) has been reviewed against `audit.row_dispositions` — every expected defect category is accounted for, nothing unexpected showed up in `rejected`.
- [ ] The data owner and the business lead (named per engagement — for this portfolio project, no real stakeholders exist to name) have reviewed `docs/source_to_target.md` and signed off on the mapping rules, particularly the client duplicate-matching rule and the region lookup, since those are judgement calls, not pure data-quality rules.

## Rollback plan

Nothing is released until `reconcile_gate` passes, so the common case needs no rollback — a failed run simply never reaches `target_released`, and `TARGET` was never touched (proven in `tests/test_failure_rollback.py`: every run happens inside one transaction, and `audit.run_log` records the failure explicitly rather than leaving no trace).

If a *fault is discovered after* `target_released` already ran (e.g. the mapping rule itself was wrong, not just a run-time failure):

1. Do not rerun the same batch yet — first fix the root cause in `mappings/`/`templates/` and regenerate (`python framework/generate.py`).
2. Reprocessing a batch is always safe to retry: `python -m framework.run --batch <id>` deletes and reinserts that batch's `LANDING` and `AUDIT` rows before reprocessing, and the transform recomputes `TARGET` from the corrected logic (see the idempotency test, `tests/test_reconciliation.py::test_replay_is_idempotent`).
3. Rerun `reconcile_gate` before trusting the corrected `TARGET` again.
4. If the fault requires undoing an already-released cutover entirely (not just one batch), restore `TARGET` from the warehouse's own point-in-time recovery mechanism (Snowflake Time Travel, for the real target) rather than trying to hand-reverse individual rows — the audit trail in `audit.run_log` and `audit.row_dispositions` tells you exactly which run introduced the problem and when.

## What stops a bad migration reaching production

The reconciliation gate (`reconcile_gate` in the DAG) — nothing downstream of it runs unless row counts reconcile, signed amounts reconcile to the cent, every target row traces back to an accepted landing row, and there are no orphan foreign keys. This is enforced structurally (task dependency in the DAG), not just by convention.
