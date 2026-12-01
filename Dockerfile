# ---------- build stage: install deps into an isolated venv ----------
FROM python:3.13-slim AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY requirements/serving.txt /tmp/serving.txt
RUN pip install -r /tmp/serving.txt
COPY pyproject.toml /src/
COPY src /src/src
RUN pip install --no-deps /src

# ---------- runtime stage: small image, non-root user ----------
FROM python:3.13-slim
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    MODEL_PATH=/app/models/model.joblib \
    MODEL_META_PATH=/app/models/model_meta.json \
    PREDICTION_LOG_PATH=/app/logs/predictions.jsonl \
    PORT=8000
RUN useradd --create-home --uid 10001 appuser
WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY serving ./serving
# The model is produced by `dvc repro` (locally or in CI) before the image is built.
COPY models/model.joblib models/model_meta.json ./models/
RUN mkdir -p logs && chown -R appuser /app
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://localhost:{os.environ[\"PORT\"]}/health')"
# One worker per container: Prometheus counters stay correct, Kubernetes scales replicas instead.
CMD ["sh", "-c", "uvicorn serving.app:app --host 0.0.0.0 --port ${PORT}"]
