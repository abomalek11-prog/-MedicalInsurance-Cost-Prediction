"""Data-drift monitoring with Evidently.

Compares production inputs (the API's prediction log) with the training
reference. Writes an HTML report + JSON summary and exits non-zero when the
share of drifted features exceeds the threshold, so a scheduled CI job or a
Kubernetes CronJob can alert / trigger retraining.

Run: python -m insurance_mlops.drift --current logs/predictions.jsonl
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from evidently import Report
from evidently.presets import DataDriftPreset

from .config import REPORTS_DIR, load_params
from .schema import FEATURES


def load_current(path: Path) -> pd.DataFrame:
    if path.suffix == ".jsonl":
        return pd.read_json(path, lines=True)[FEATURES]
    return pd.read_csv(path)[FEATURES]


def run(current_path: Path, reference_path: Path, min_rows: int = 50) -> dict:
    threshold = load_params()["monitoring"]["drift_share_threshold"]
    reference = pd.read_csv(reference_path)[FEATURES]
    current = load_current(current_path)
    if len(current) < min_rows:
        print(f"Only {len(current)} production rows (< {min_rows}); skipping drift check.")
        return {"status": "skipped", "rows": len(current)}

    snapshot = Report([DataDriftPreset(drift_share=threshold)]).run(
        current_data=current, reference_data=reference
    )
    REPORTS_DIR.mkdir(exist_ok=True)
    snapshot.save_html(str(REPORTS_DIR / "drift_report.html"))

    metrics = snapshot.dict()["metrics"]
    overall = next(m for m in metrics if m["metric_name"].startswith("DriftedColumnsCount"))
    per_column = {}
    for m in metrics:
        if m["metric_name"].startswith("ValueDrift"):
            col = m["config"]["column"]
            per_column[col] = {
                "score": round(float(m["value"]), 4),
                "method": m["config"]["method"],
                "threshold": m["config"]["threshold"],
                "drifted": _is_drifted(m),
            }

    share = float(overall["value"]["share"])
    summary = {
        "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "reference_rows": len(reference),
        "current_rows": len(current),
        "drifted_feature_share": round(share, 3),
        "threshold": threshold,
        "dataset_drift": share > threshold,
        "drifted_features": [c for c, v in per_column.items() if v["drifted"]],
        "features": per_column,
    }
    (REPORTS_DIR / "drift_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps({k: v for k, v in summary.items() if k != "features"}, indent=2))
    return summary


def _is_drifted(metric: dict) -> bool:
    # p-value based tests drift when value < threshold; distance based ones when value > threshold
    value, threshold = float(metric["value"]), float(metric["config"]["threshold"])
    method = metric["config"]["method"].lower()
    return value < threshold if "p_value" in method or "test" in method else value > threshold


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--current", type=Path, default=Path("logs/predictions.jsonl"))
    parser.add_argument("--reference", type=Path, default=REPORTS_DIR / "reference.csv")
    args = parser.parse_args()
    summary = run(args.current, args.reference)
    if summary.get("dataset_drift"):
        print("DATA DRIFT DETECTED — consider retraining (`dvc repro`).")
        sys.exit(2)


if __name__ == "__main__":
    main()
