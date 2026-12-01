"""Feature engineering + preprocessing packaged inside the model pipeline.

Everything that turns a raw request into model input lives in one sklearn
Pipeline, so training and serving can never drift apart (the original API
hard-coded label encodings by hand, which is a classic training/serving skew).
"""

from __future__ import annotations

import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

from .schema import CATEGORICAL_FEATURES, CATEGORIES, NUMERIC_FEATURES

ENGINEERED_FEATURES = ["is_smoker", "is_obese", "smoker_x_bmi", "smoker_x_obese"]


def add_domain_features(df: pd.DataFrame) -> pd.DataFrame:
    """Smoking combined with obesity is the dominant cost driver in this data."""
    out = df.copy()
    out["is_smoker"] = (out["smoker"] == "yes").astype(int)
    out["is_obese"] = (out["bmi"] >= 30).astype(int)
    out["smoker_x_bmi"] = out["is_smoker"] * out["bmi"]
    out["smoker_x_obese"] = out["is_smoker"] * out["is_obese"]
    return out


def build_preprocessor() -> Pipeline:
    encoder = OneHotEncoder(
        categories=[CATEGORIES[c] for c in CATEGORICAL_FEATURES],
        drop="if_binary",
        handle_unknown="ignore",
    )
    columns = ColumnTransformer(
        [
            ("num", StandardScaler(), NUMERIC_FEATURES + ["smoker_x_bmi"]),
            ("cat", encoder, CATEGORICAL_FEATURES),
            ("flags", "passthrough", ["is_obese", "smoker_x_obese"]),
        ]
    )
    return Pipeline(
        [
            ("domain_features", FunctionTransformer(add_domain_features)),
            ("columns", columns),
        ]
    )
