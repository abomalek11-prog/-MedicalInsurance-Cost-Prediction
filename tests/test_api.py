from pathlib import Path

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif(not Path("models/model.joblib").exists(), reason="model not trained yet")

PAYLOAD = {"age": 33, "sex": "male", "bmi": 22.7, "children": 0, "smoker": "no", "region": "northwest"}


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    import os

    os.environ["PREDICTION_LOG_PATH"] = str(tmp_path_factory.mktemp("logs") / "pred.jsonl")
    from serving.app import app

    with TestClient(app) as c:
        yield c


def test_health_and_ready(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").status_code == 200


def test_predict_contract_matches_frontend(client):
    r = client.post("/predict", json=PAYLOAD)
    assert r.status_code == 200
    body = r.json()
    assert body["prediction_cost"] > 0
    assert set(body["input_summary"]) == {"age", "bmi", "smoker_status", "risk_factor"}
    assert body["request_id"]


def test_case_insensitive_categories(client):
    r = client.post("/predict", json={**PAYLOAD, "sex": "Male", "region": "NorthWest"})
    assert r.status_code == 200


@pytest.mark.parametrize("field,value", [("age", 5), ("bmi", 200), ("region", "mars"), ("smoker", "maybe")])
def test_invalid_input_rejected(client, field, value):
    assert client.post("/predict", json={**PAYLOAD, field: value}).status_code == 422


def test_prediction_is_logged_for_drift_monitoring(client):
    import os

    client.post("/predict", json=PAYLOAD)
    log = Path(os.environ["PREDICTION_LOG_PATH"])
    assert log.exists() and log.read_text().strip()


def test_metrics_exposed(client):
    client.post("/predict", json=PAYLOAD)
    text = client.get("/metrics").text
    assert "api_requests_total" in text
    assert "model_prediction_value" in text
