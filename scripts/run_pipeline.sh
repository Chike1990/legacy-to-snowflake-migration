#!/usr/bin/env bash
# Runs the full migration pipeline end to end, in order, stopping
# immediately (via `set -e`) if any step fails — the same gate behaviour
# an Airflow DAG with a reconciliation task would give, without the
# orchestration UI. See docs/BUILD_AND_LEARN.md for why this exists
# alongside the real Airflow DAG, not instead of it.
set -euo pipefail
cd "$(dirname "$0")/.."
source .venv/bin/activate

TARGET="${1:-dev}"

python -m framework.run --source postgres --target "$TARGET" --table clients
python -m framework.run --source postgres --target "$TARGET" --table cases
python -m framework.run --source postgres --target "$TARGET" --batch B1
python -m framework.run --source postgres --target "$TARGET" --batch B2
python -m framework.run --source postgres --target "$TARGET" --batch B3
python -m framework.reconcile --target "$TARGET"

echo "Pipeline complete and reconciled against target=$TARGET"
