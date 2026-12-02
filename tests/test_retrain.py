import pandas as pd

from insurance_mlops.retrain import ingest_incoming, should_retrain

ROW = {"age": 40, "sex": "male", "bmi": 32.0, "children": 1, "smoker": "yes", "region": "southeast", "charges": 30000}


def test_retrain_only_on_drift_or_force():
    assert should_retrain({"dataset_drift": True})
    assert not should_retrain({"dataset_drift": False})
    assert not should_retrain({"status": "no_data"})
    assert should_retrain({"dataset_drift": False}, force=True)


def test_ingest_appends_valid_batches_and_rejects_bad_ones(tmp_path):
    raw = tmp_path / "raw.csv"
    pd.DataFrame([ROW]).to_csv(raw, index=False)
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    pd.DataFrame([ROW, {**ROW, "age": 50, "sex": "Female"}]).to_csv(incoming / "good.csv", index=False)
    pd.DataFrame([{**ROW, "region": "mars"}]).to_csv(incoming / "bad.csv", index=False)

    result = ingest_incoming(incoming, raw)

    assert result["rows_added"] == 2
    assert "bad.csv" in result["rejected"]
    merged = pd.read_csv(raw)
    assert len(merged) == 3
    assert set(merged["sex"]) == {"male", "female"}  # normalised
    assert (incoming / "processed" / "good.csv").exists()
    assert (incoming / "bad.csv").exists()  # rejected batch stays for inspection


def test_ingest_with_no_new_data(tmp_path):
    assert ingest_incoming(tmp_path / "missing")["rows_added"] == 0
