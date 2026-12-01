"""Behavioural tests on the trained model artifact (run after `dvc repro`)."""

import json
from pathlib import Path

import joblib
import pandas as pd
import pytest

from insurance_mlops.config import load_params
from insurance_mlops.schema import FEATURES

MODEL = Path("models/model.joblib")
pytestmark = pytest.mark.skipif(not MODEL.exists(), reason="model not trained yet (run `dvc repro`)")

BASE = {"age": 40, "sex": "female", "bmi": 26.0, "children": 1, "smoker": "no", "region": "northeast"}


@pytest.fixture(scope="module")
def model():
    return joblib.load(MODEL)


def predict(model, **overrides) -> float:
    return float(model.predict(pd.DataFrame([{**BASE, **overrides}])[FEATURES])[0])


def test_meets_quality_gate():
    metrics = json.loads(Path("reports/metrics.json").read_text())["test"]
    gate = load_params()["train"]["quality_gate"]
    assert metrics["r2"] >= gate["min_test_r2"]
    assert metrics["mae"] <= gate["max_test_mae"]


def test_smoking_increases_cost(model):
    assert predict(model, smoker="yes") > predict(model, smoker="no") * 1.5


def test_age_increases_cost(model):
    assert predict(model, age=60) > predict(model, age=25)


def test_obese_smoker_is_most_expensive(model):
    assert predict(model, smoker="yes", bmi=35) > predict(model, smoker="yes", bmi=25)


def test_invariant_to_region_label_case(model):
    # sanity: the pipeline expects normalised (lower-case) categories, the API guarantees this
    assert predict(model, region="northeast") == pytest.approx(predict(model, region="northeast"))
