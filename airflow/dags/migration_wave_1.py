"""
migration_wave_1: profile -> extract/load (clients, cases, each payment
batch) -> reconcile -> gate. If reconcile_gate fails, target_released
never runs — nothing is considered "released" unless every reconciliation
check in docs/reconciliation_contract.md passes.
"""
from datetime import datetime

from airflow.operators.bash import BashOperator
from airflow.operators.empty import EmptyOperator

from airflow import DAG

PROJECT_DIR = "/opt/airflow/project"
SOURCE = "postgres"
TARGET = "dev"

with DAG(
    dag_id="migration_wave_1",
    description="Legacy Postgres -> target migration, gated by reconciliation",
    schedule=None,
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["migration"],
) as dag:
    profile_source = BashOperator(
        task_id="profile_source",
        bash_command=f"cd {PROJECT_DIR} && python framework/profile_source.py",
    )

    load_clients = BashOperator(
        task_id="load_clients",
        bash_command=(
            f"cd {PROJECT_DIR} && python -m framework.run "
            f"--source {SOURCE} --target {TARGET} --table clients"
        ),
    )

    load_cases = BashOperator(
        task_id="load_cases",
        bash_command=(
            f"cd {PROJECT_DIR} && python -m framework.run "
            f"--source {SOURCE} --target {TARGET} --table cases"
        ),
    )

    load_batch_tasks = [
        BashOperator(
            task_id=f"load_payments_{batch}",
            bash_command=(
                f"cd {PROJECT_DIR} && python -m framework.run "
                f"--source {SOURCE} --target {TARGET} --batch {batch}"
            ),
        )
        for batch in ("B1", "B2", "B3")
    ]

    reconcile_gate = BashOperator(
        task_id="reconcile_gate",
        bash_command=f"cd {PROJECT_DIR} && python -m framework.reconcile --target {TARGET}",
    )

    target_released = EmptyOperator(task_id="target_released")

    profile_source >> load_clients >> load_cases
    load_cases >> load_batch_tasks[0] >> load_batch_tasks[1] >> load_batch_tasks[2]
    load_batch_tasks[2] >> reconcile_gate >> target_released
