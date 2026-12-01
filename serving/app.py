"""Production inference API.

- Backward compatible with the existing Next.js frontend (POST /predict, same payload/response).
- /health and /ready for Kubernetes probes, /model-info for traceability back to the MLflow run.
- /metrics exposes Prometheus metrics (traffic, latency, errors, prediction and input distributions).
- Every prediction is appended to a JSONL log that the drift monitor compares against training data.
"""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Literal

import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel, Field, field_validator

from insurance_mlops.schema import CATEGORIES, FEATURES

MODEL_PATH = Path(os.getenv("MODEL_PATH", "models/model.joblib"))
MODEL_META_PATH = Path(os.getenv("MODEL_META_PATH", "models/model_meta.json"))
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",")]

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(message)s")
log = logging.getLogger("insurance-api")

# ---------------------------------------------------------------- metrics
REQUESTS = Counter("api_requests_total", "HTTP requests", ["endpoint", "status"])
LATENCY = Histogram("api_request_latency_seconds", "Request latency", ["endpoint"],
                    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5))
PREDICTIONS = Histogram("model_prediction_value", "Predicted annual cost (USD)",
                        buckets=(2000, 5000, 10000, 15000, 20000, 30000, 40000, 50000, 65000))
INPUT_BMI = Histogram("model_input_bmi", "BMI seen in requests", buckets=(18.5, 25, 30, 35, 40, 50))
INPUT_AGE = Histogram("model_input_age", "Age seen in requests", buckets=(25, 35, 45, 55, 65, 80))
SMOKERS = Counter("model_input_smoker_total", "Requests by smoker status", ["smoker"])
MODEL_INFO = Gauge("model_info", "Loaded model metadata", ["model_type", "version", "run_id"])


# ---------------------------------------------------------------- schema
class InsuranceInput(BaseModel):
    age: int = Field(..., ge=18, le=100, examples=[33])
    sex: Literal["male", "female"]
    bmi: float = Field(..., ge=10, le=70, examples=[27.5])
    children: int = Field(..., ge=0, le=10)
    smoker: Literal["yes", "no"]
    region: Literal["northeast", "northwest", "southeast", "southwest"]

    @field_validator("sex", "smoker", "region", mode="before")
    @classmethod
    def lower(cls, v: str) -> str:
        return v.strip().lower() if isinstance(v, str) else v


class PredictionResponse(BaseModel):
    prediction_cost: float
    input_summary: dict
    model_version: str | None
    request_id: str


# ---------------------------------------------------------------- app state
class ModelStore:
    def __init__(self) -> None:
        self.model = None
        self.meta: dict = {}

    def load(self) -> None:
        self.model = joblib.load(MODEL_PATH)
        self.meta = json.loads(MODEL_META_PATH.read_text()) if MODEL_META_PATH.exists() else {}
        MODEL_INFO.labels(self.meta.get("model_type", "unknown"), str(self.meta.get("registry_version")),
                          self.meta.get("mlflow_run_id", "unknown")).set(1)
        log.info(json.dumps({"event": "model_loaded", "path": str(MODEL_PATH), **{
            k: self.meta.get(k) for k in ("model_type", "registry_version", "mlflow_run_id")}}))


store = ModelStore()
_log_lock = Lock()

@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        store.load()
    except FileNotFoundError:
        log.error(json.dumps({"event": "model_missing", "path": str(MODEL_PATH)}))
    yield


app = FastAPI(title="Medical Insurance Cost Prediction API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def observe(request: Request, call_next):
    start = time.perf_counter()
    endpoint = request.url.path
    try:
        response = await call_next(request)
    except Exception:
        REQUESTS.labels(endpoint, "500").inc()
        raise
    if endpoint != "/metrics":
        LATENCY.labels(endpoint).observe(time.perf_counter() - start)
        REQUESTS.labels(endpoint, str(response.status_code)).inc()
    return response


def _log_prediction(record: dict) -> None:
    target = os.getenv("PREDICTION_LOG_PATH", "logs/predictions.jsonl")
    if not target:
        return
    path = Path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _log_lock, open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


# ---------------------------------------------------------------- routes
@app.get("/")
def root() -> dict:
    return {"message": "Medical Insurance Cost Prediction API is running", "docs": "/docs"}


@app.get("/health")
def health() -> dict:
    """Liveness: the process is up."""
    return {"status": "ok"}


@app.get("/ready")
def ready() -> dict:
    """Readiness: only receive traffic once the model is loaded."""
    if store.model is None:
        raise HTTPException(503, "model not loaded")
    return {"status": "ready"}


@app.get("/model-info")
def model_info() -> dict:
    if store.model is None:
        raise HTTPException(503, "model not loaded")
    return {**store.meta, "features": FEATURES, "categories": CATEGORIES}


@app.post("/predict", response_model=PredictionResponse)
def predict(data: InsuranceInput) -> PredictionResponse:
    if store.model is None:
        raise HTTPException(503, "model not loaded")

    features = data.model_dump()
    prediction = max(float(store.model.predict(pd.DataFrame([features])[FEATURES])[0]), 0.0)
    request_id = str(uuid.uuid4())

    PREDICTIONS.observe(prediction)
    INPUT_BMI.observe(data.bmi)
    INPUT_AGE.observe(data.age)
    SMOKERS.labels(data.smoker).inc()
    _log_prediction({"ts": datetime.now(timezone.utc).isoformat(), "request_id": request_id,
                     **features, "prediction": prediction,
                     "model_version": store.meta.get("registry_version")})

    return PredictionResponse(
        prediction_cost=round(prediction, 2),
        input_summary={
            "age": data.age,
            "bmi": data.bmi,
            "smoker_status": "Yes" if data.smoker == "yes" else "No",
            "risk_factor": "High" if data.smoker == "yes" or data.bmi > 30 else "Normal",
        },
        model_version=str(store.meta.get("registry_version")),
        request_id=request_id,
    )


@app.get("/metrics")
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
