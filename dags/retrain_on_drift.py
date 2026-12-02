"""Airflow DAG: retrain the model when production data drifts.

    check_drift ──> decide ──┬──> ingest_new_data ──> retrain_and_register ──> report
                             └──> skip_retrain ───────────────────────────────> report

Runs daily. Trigger manually with {"force": true} to retrain regardless of drift, or
{"current_path": "..."} to point at another prediction log.
Retraining = `dvc repro` (data validation, model selection, quality gate, MLflow registry).
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta

from airflow.sdk import Param, dag, get_current_context, task

DEFAULT_LOG = os.getenv("PREDICTION_LOG_PATH", "logs/predictions.jsonl")


@dag(
    dag_id="retrain_on_drift",
    schedule="@daily",
    start_date=datetime(2026, 12, 1),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 1, "retry_delay": timedelta(minutes=5)},
    params={
        "current_path": Param(DEFAULT_LOG, type="string"),
        "force": Param(False, type="boolean"),
    },
    tags=["mlops", "retraining"],
)
def retrain_on_drift():
    @task
    def check_drift() -> dict:
        from insurance_mlops.retrain import check_drift as _check

        return _check(get_current_context()["params"]["current_path"])

    @task.branch
    def decide(summary: dict) -> str:
        from insurance_mlops.retrain import should_retrain

        force = get_current_context()["params"]["force"]
        return "ingest_new_data" if should_retrain(summary, force) else "skip_retrain"

    @task
    def ingest_new_data() -> dict:
        from insurance_mlops.retrain import ingest_incoming

        return ingest_incoming()

    @task
    def retrain_and_register(ingest: dict) -> dict:
        from insurance_mlops.retrain import run_pipeline

        return run_pipeline()

    @task
    def skip_retrain() -> None:
        print("No significant drift; keeping the current champion model.")

    @task(trigger_rule="none_failed_min_one_success")
    def report(summary: dict, metrics: dict | None = None) -> str:
        from insurance_mlops.retrain import write_run_report

        path = write_run_report(summary, retrained=metrics is not None, ingest=None, metrics=metrics)
        return str(path)

    summary = check_drift()
    branch = decide(summary)
    ingested = ingest_new_data()
    metrics = retrain_and_register(ingested)
    skipped = skip_retrain()
    branch >> [ingested, skipped]
    report(summary, metrics) << skipped


retrain_on_drift()
