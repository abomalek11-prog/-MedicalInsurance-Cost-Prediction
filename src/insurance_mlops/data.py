"""Stage 1 — validate raw data and create a reproducible train/test split."""

from __future__ import annotations

import json
import sys

import pandas as pd
from sklearn.model_selection import train_test_split

from .config import REPORTS_DIR, load_params, resolve
from .schema import normalise, validate


def run() -> None:
    params = load_params()["data"]
    raw = pd.read_csv(resolve(params["raw_path"]))

    report = validate(raw)
    if not report.ok:
        print("Data validation failed:", *report.errors, sep="\n  - ")
        sys.exit(1)

    df = normalise(raw)
    n_duplicates = int(df.duplicated().sum())
    df = df.drop_duplicates().reset_index(drop=True)

    train, test = train_test_split(
        df,
        test_size=params["test_size"],
        random_state=params["random_state"],
        stratify=df["smoker"],  # smokers drive cost; keep their share equal in both splits
    )

    out_dir = resolve(params["processed_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    train.to_csv(out_dir / "train.csv", index=False)
    test.to_csv(out_dir / "test.csv", index=False)

    REPORTS_DIR.mkdir(exist_ok=True)
    summary = {
        "raw_rows": report.n_rows,
        "duplicates_removed": n_duplicates,
        "train_rows": len(train),
        "test_rows": len(test),
        "validation_errors": report.errors,
    }
    (REPORTS_DIR / "data_validation.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    run()
