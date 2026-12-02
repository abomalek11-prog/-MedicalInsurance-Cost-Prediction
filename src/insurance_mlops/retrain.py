"""Retraining logic used by the Airflow DAG (dags/retrain_on_drift.py).

Kept as plain functions so it can be unit-tested without an Airflow install:
    check drift -> decide -> ingest new labelled data -> `dvc repro` (validation, training,
    quality gate, MLflow registry) -> report.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from . import drift
from .config import REPORTS_DIR, ROOT, load_params, resolve
from .schema import FEATURES, TARGET, normalise, validate

INCOMING_DIR = ROOT / "data" / "incoming"


def check_drift(current_path: str | Path) -> dict:
    path = Path(current_path)
    if not path.exists():
        return {"status": "no_data", "dataset_drift": False, "current_path": str(path)}
    summary = drift.run(path, REPORTS_DIR / "reference.csv")
    summary.pop("features", None)
    return summary


def should_retrain(summary: dict, force: bool = False) -> bool:
    return force or bool(summary.get("dataset_drift"))


def ingest_incoming(incoming_dir: Path = INCOMING_DIR, raw_path: Path | None = None) -> dict:
    """Append newly labelled batches (data/incoming/*.csv) to the raw dataset after validation."""
    files = sorted(incoming_dir.glob("*.csv")) if incoming_dir.exists() else []
    if not files:
        return {"files": 0, "rows_added": 0}

    raw_path = raw_path or resolve(load_params()["data"]["raw_path"])
    raw = pd.read_csv(raw_path)
    accepted, rejected = [], []
    for f in files:
        batch = pd.read_csv(f)
        report = validate(batch)
        (accepted if report.ok else rejected).append((f, batch, report.errors))

    if accepted:
        new = normalise(pd.concat([b for _, b, _ in accepted], ignore_index=True))[FEATURES + [TARGET]]
        pd.concat([raw, new], ignore_index=True).to_csv(raw_path, index=False)

    done = incoming_dir / "processed"
    done.mkdir(exist_ok=True)
    for f, _, _ in accepted:
        shutil.move(str(f), done / f.name)

    return {
        "files": len(files),
        "rows_added": int(sum(len(b) for _, b, _ in accepted)),
        "rejected": {f.name: errs for f, _, errs in rejected},
    }


def run_pipeline() -> dict:
    """Run the DVC pipeline; it fails (non-zero exit) if validation or the quality gate fails."""
    proc = subprocess.run(["dvc", "repro"], cwd=ROOT, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"dvc repro failed:\n{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}")
    return json.loads((REPORTS_DIR / "metrics.json").read_text())


def write_run_report(drift_summary: dict, retrained: bool, ingest: dict | None, metrics: dict | None) -> Path:
    REPORTS_DIR.mkdir(exist_ok=True)
    report = {
        "finished_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "drift": drift_summary,
        "retrained": retrained,
        "ingest": ingest,
        "test_metrics": (metrics or {}).get("test"),
        "selected_model": (metrics or {}).get("selected_model"),
    }
    path = REPORTS_DIR / "retrain_report.json"
    path.write_text(json.dumps(report, indent=2))
    return path
