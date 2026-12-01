"""Data contract shared by training-time validation and the serving API.

Keeping the schema in one place means the model never sees a category or range
in production that the training pipeline did not validate.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

TARGET = "charges"
NUMERIC_FEATURES = ["age", "bmi", "children"]
CATEGORICAL_FEATURES = ["sex", "smoker", "region"]
FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES

CATEGORIES: dict[str, list[str]] = {
    "sex": ["female", "male"],
    "smoker": ["no", "yes"],
    "region": ["northeast", "northwest", "southeast", "southwest"],
}

RANGES: dict[str, tuple[float, float]] = {
    "age": (18, 100),
    "bmi": (10.0, 70.0),
    "children": (0, 10),
    TARGET: (0.0, 1_000_000.0),
}


@dataclass
class ValidationReport:
    n_rows: int
    errors: list[str]

    @property
    def ok(self) -> bool:
        return not self.errors


def validate(df: pd.DataFrame, require_target: bool = True) -> ValidationReport:
    """Check columns, missing values, categories and numeric ranges."""
    errors: list[str] = []
    expected = FEATURES + ([TARGET] if require_target else [])

    missing_cols = [c for c in expected if c not in df.columns]
    if missing_cols:
        return ValidationReport(len(df), [f"missing columns: {missing_cols}"])

    nulls = df[expected].isna().sum()
    for col, n in nulls[nulls > 0].items():
        errors.append(f"{col}: {n} missing values")

    for col, allowed in CATEGORIES.items():
        bad = set(df[col].dropna().astype(str).str.lower()) - set(allowed)
        if bad:
            errors.append(f"{col}: unexpected categories {sorted(bad)}")

    for col, (lo, hi) in RANGES.items():
        if col not in df.columns:
            continue
        values = pd.to_numeric(df[col], errors="coerce")
        n_bad = int(((values < lo) | (values > hi) | values.isna()).sum())
        if n_bad:
            errors.append(f"{col}: {n_bad} values outside [{lo}, {hi}] or non-numeric")

    return ValidationReport(len(df), errors)


def normalise(df: pd.DataFrame) -> pd.DataFrame:
    """Lower-case categorical values so 'Male' and 'male' are treated the same."""
    out = df.copy()
    for col in CATEGORICAL_FEATURES:
        out[col] = out[col].astype(str).str.strip().str.lower()
    return out
