# Legacy-to-Snowflake Migration Framework

A config-driven framework that migrates a messy legacy case-management database (PostgreSQL) into Snowflake, proving the result with automated reconciliation — not just moving rows, but accounting for every single one of them.

**Status:** complete and verified — the full pipeline (profiling, YAML-driven source-to-target mapping, Jinja2-generated transforms, reconciliation, CI, Airflow orchestration) runs identically on local DuckDB and a real Snowflake account, with **zero discrepancies between them**. No real client or payment data is used anywhere (see [Privacy](#privacy)).

## The problem this solves

Legacy systems accumulate real mess: duplicate client records, dates stored as text in three different formats, free-text region names, payments that get corrected — sometimes more than once, sometimes out of order. A migration framework's job isn't just to move data, it's to prove, for every single row, exactly what happened to it and why.

Every row ends in exactly one of four outcomes:

| Disposition | Meaning |
|---|---|
| **accepted** | Passed every rule, applied to the target |
| **rejected** | Failed a hard data-quality rule — written down with the reason, never silently dropped |
| **duplicate** | An exact repeat of a row already accepted |
| **stale** | A genuinely older revision, arriving after a newer one is already current — recorded, never applied |

The full rules — the client duplicate-matching rule, the payment revision/staleness rule, the four reconciliation checks — are written down before any code exists, in [`docs/reconciliation_contract.md`](docs/reconciliation_contract.md).

## Architecture

```mermaid
flowchart LR
    GEN["Python + Faker\nplants real defects"] --> PG[("Legacy Postgres\n(planted defects)")]
    PG --> PROF["profile_source.py"]
    PROF --> MAP["mappings/*.yaml\n+ Jinja2 templates"]
    MAP --> GENSQL["generate.py\n→ generated/*.sql"]
    PG --> LAND[("LANDING")]
    GENSQL --> XFORM["Transform\n(dedup, revisions, dispositions)"]
    LAND --> XFORM
    XFORM --> TARGET[("TARGET")]
    XFORM --> AUDIT[("AUDIT\nrow_dispositions, run_log")]
    TARGET --> RECON["reconcile.py\n(4 checks)"]
    RECON -- PASS --> RELEASED["target_released"]
    RECON -- FAIL --> STOP["Stop. Nothing released."]
```

Orchestrated by an Airflow DAG (`migration_wave_1`) with the reconciliation check as a hard gate: if it fails, nothing downstream runs. The same pipeline runs against two interchangeable targets — local DuckDB (`fixture`/`dev`, zero setup) and real Snowflake (`snowflake`) — via one shared schema and one shared set of generated SQL.

## Business rules, enforced as tests

| Rule | Enforced by |
|---|---|
| Two client records with the same normalized name + date of birth are the same person | `templates/clients_transform.sql.j2` (deterministic match, lowest `client_id` wins) |
| A client with no ID can't be matched or merged | rejected outright |
| A case referencing a client that doesn't exist is an orphan | rejected, with reason |
| A payment needs a valid case, a positive amount, and a parseable date (3 known formats) | `mappings/payments.yaml`, enforced in the generated transform |
| A correction only applies if it's genuinely newer than what's current | revision-number comparison against `target.payments`, not arrival order |
| An exact duplicate row is recognized, never double-counted | row-identity check before acceptance |
| Nothing is released unless row counts, signed amounts, row hashes, and foreign keys all reconcile | `framework/reconcile.py`, gated in the Airflow DAG |

## Sample output

Reconciliation report for the full 691-row payment dataset, run against real Snowflake:

```
Overall: PASS
1. Row accounting: clients 318/318, cases 400/400, payments B1 600/600, B2 46/46, B3 45/45
2. Signed amount reconciliation: 18,934,768 cents = target total (exact match)
3. Row-level hash comparison: 0 mismatches
4. No orphan foreign keys: 0
```

Full report: [`reports/reconciliation_snowflake.md`](reports/reconciliation_snowflake.md). Planted-defect inventory (generated directly from the data generator's own ledger, not hand-maintained): [`docs/planted_defects.md`](docs/planted_defects.md).

## Design decisions

- **Per-batch processing against persistent state**, not one big set-based pass. This is what makes the stale-vs-accepted distinction genuinely correct: whether a correction is "stale" depends on *when* it arrives relative to what's already current, not just its content.
- **Jinja2 templates are data-driven where it matters, hand-written where that's the right scope.** The region lookup and table/column structure come directly from `mappings/*.yaml`; the reject and revision-comparison logic is written directly in SQL per table. A true generic mapping-to-SQL DSL wasn't justified for three tables.
- **Date parsing happens in Python, not generated SQL.** DuckDB and Snowflake have genuinely incompatible date-parsing function syntax; parsing once in Python and storing a nullable parsed-date column sidesteps that mismatch entirely rather than branching the generated SQL per warehouse.
- **A failure always writes an audit record.** An early version let a failed run roll back its own audit trail along with the data, leaving no record a failure had ever happened. Fixed so `audit.run_log` always gets a row — `SUCCESS` or `FAILED` — in a separate transaction from the data changes.
- **CI runs on GitHub Actions, not Azure DevOps** — a direct, deliberate instance of this project's own ground rule: if a tool blocks progress, switch to its documented fallback and name only what actually ran. Postgres runs as a real GitHub Actions service container, not a mock.
- **Batch substitution is a literal, not a bound parameter, in one specific place.** A genuine `duckdb_engine`/SQLAlchemy-version incompatibility (surfaced only when running under Airflow's own pinned dependencies) meant a single named parameter was getting double-bound. Since the value is constrained to one of three fixed strings by `argparse` before it ever reaches that code, safe literal substitution (with an `assert` as defense-in-depth) sidesteps the whole incompatibility.

## How to run it

Requires Python 3.11+, Docker (for the legacy Postgres source), and optionally a Snowflake account — the pipeline runs end to end locally with no Snowflake account at all.

```bash
git clone https://github.com/Chike1990/legacy-to-snowflake-migration.git
cd legacy-to-snowflake-migration
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 1. Start the legacy source and seed it with planted defects
cd docker && docker compose up -d legacy-postgres && cd ..
python seed/generate_legacy_data.py
python seed/load_into_postgres.py

# 2. Generate the transform SQL from the mappings
python framework/generate.py

# 3. Run the pipeline (fixture first — the hand-verified 11-row correctness check)
python -m framework.run --source fixture --target fixture --table clients
python -m framework.run --source fixture --target fixture --table cases
python -m framework.run --source fixture --target fixture --batch B1
python -m framework.run --source fixture --target fixture --batch B2
python -m framework.run --source fixture --target fixture --batch B3
python -m framework.reconcile --target fixture

# 4. Run it at full scale against the real Postgres source
./scripts/run_pipeline.sh dev
```

To run under Airflow instead: `docker compose up -d` (starts Postgres + Airflow together), then visit `http://localhost:8081`, or trigger from the CLI: `docker compose exec airflow airflow dags trigger migration_wave_1`.

To point at Snowflake: export `SNOWFLAKE_ACCOUNT`/`SNOWFLAKE_USER`/`SNOWFLAKE_PASSWORD` as environment variables and swap `--target dev` for `--target snowflake` anywhere above.

## Tech stack

| Layer | Tool |
|---|---|
| Legacy source | PostgreSQL 16 (Docker) |
| Data generation | Python 3.11, Faker, pandas |
| Mapping & code generation | YAML (PyYAML), Jinja2 |
| Extract/load/transform | SQLAlchemy, psycopg2, snowflake-connector-python |
| Target | Snowflake (and DuckDB for local development) |
| Orchestration | Apache Airflow (Docker) |
| Testing & CI | pytest, ruff, GitHub Actions |

## Repository layout

```
seed/             legacy data generator + Postgres loader
docker/           Postgres + Airflow, via docker-compose
mappings/         source-to-target mapping spec (YAML), one per table
templates/        Jinja2 SQL templates
generated/        the actual generated transform SQL (committed, reviewable)
framework/        profiling, the migration runner, reconciliation
airflow/dags/     migration_wave_1: the orchestrated, gated DAG
tests/            pytest suite: transforms, reconciliation, failure/rollback
reports/          reconciliation evidence
docs/             reconciliation contract, source-to-target mapping, runbook
fixtures/         11-row hand-calculated fixture, the correctness oracle
```

## Privacy

All data in this repository is synthetic, generated by `seed/generate_legacy_data.py` with a fixed random seed. No real client, case, or payment data is used or referenced anywhere in this project.
