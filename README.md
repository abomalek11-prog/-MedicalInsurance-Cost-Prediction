# InsuraVision AI — End-to-End MLOps for Medical Insurance Cost Prediction

[![ML CI/CD](https://github.com/abomalek11-prog/-MedicalInsurance-Cost-Prediction/actions/workflows/ci-cd.yml/badge.svg)](https://github.com/abomalek11-prog/-MedicalInsurance-Cost-Prediction/actions/workflows/ci-cd.yml)

A production-style machine learning system that predicts annual medical insurance cost.
It started as a notebook + a hand-encoded FastAPI endpoint, and now covers the full model lifecycle:
**data validation → versioned pipeline → experiment tracking → model registry → quality gate →
containerised serving → Kubernetes (Terraform) → CI/CD → monitoring → drift detection →
automated retraining (Airflow).**

## Results

| Model | Test R² | Test MAE (USD) | Test RMSE (USD) |
|---|---|---|---|
| Original notebook (label-encoded Linear Regression) | 0.820 | 3,618 | 5,090 |
| **Pipeline champion (Ridge + engineered features)** | **0.921** | **2,003** | **3,369** |

Same train/test split for both rows. MAE is **45% lower**. 5-fold cross-validated R² on the training set
is 0.846 for the champion; four candidates (Linear, Ridge, Random Forest, Gradient Boosting) are compared on
CV RMSE and the best one is registered automatically. The key gain comes from a smoker × BMI interaction
feature, since smoking combined with obesity drives most of the cost.

## Monitoring in action

Grafana dashboard while the traffic shifts from the training distribution to an older, heavier,
more-smoking population — average BMI, age and predicted cost climb and the smoker share
reaches 35.6% (≈20% in training). Evidently flags this drift and the Airflow DAG retrains.

![Grafana dashboard showing data drift](docs/images/grafana_drift.jpg)

## Architecture

```mermaid
flowchart LR
    A[data/raw/insurance.csv] -->|validate_split| B[Schema checks<br/>+ stratified split]
    B -->|train| C[4 candidate models<br/>5-fold CV]
    C --> D{Quality gate<br/>R² ≥ 0.80, MAE ≤ 3500}
    D -->|pass| E[(MLflow tracking<br/>+ Model Registry<br/>alias: champion)]
    D -->|pass| F[models/model.joblib]
    F --> G[Docker image<br/>FastAPI]
    G --> H[Kubernetes<br/>Deployment + HPA]
    H -->|/metrics| I[Prometheus → Grafana<br/>+ alert rules]
    H -->|prediction log| J[Evidently<br/>drift check]
    J --> K[Airflow DAG<br/>retrain_on_drift]
    K -->|ingest new data + dvc repro| A
```

| Concern | Implementation |
|---|---|
| Pipeline & data versioning | **DVC** (`dvc.yaml`, `dvc.lock`, `params.yaml`) — only changed stages re-run |
| Data validation | Shared schema (`src/insurance_mlops/schema.py`) used by training **and** the API |
| Experiment tracking | **MLflow** — parent run per selection, nested run per candidate, params/metrics/artifacts |
| Model registry | MLflow Model Registry, champion promoted via alias, signature + input example logged |
| Training/serving skew | All preprocessing lives inside one sklearn `Pipeline` (the old API hard-coded encodings) |
| Serving | **FastAPI** with typed validation, `/health`, `/ready`, `/model-info`, backward-compatible `/predict` |
| Containerisation | Multi-stage **Docker** image, slim runtime deps, non-root user, healthcheck |
| Container orchestration | **Kubernetes**: rolling updates with zero downtime, probes, resource limits, HPA |
| Infrastructure as code | **Terraform** (`infra/terraform`, kubernetes provider) — applied to a kind cluster in CI, smoke-tested, and checked for idempotency; plus kustomize manifests, `docker-compose.yml`, `render.yaml` |
| Workflow orchestration | **Airflow** DAG `retrain_on_drift`: daily drift check → branch → ingest new labelled data → `dvc repro` (quality gate + registry) → report. CI runs it on drifted and normal data |
| CI/CD | **GitHub Actions**: lint → `dvc repro` → tests → build → deploy to **kind** (kustomize and Terraform) → e2e smoke + drift test → Airflow DAG test → push to GHCR → Render deploy hook |
| Monitoring | **Prometheus** metrics (traffic, latency, errors, prediction & input distributions), **Grafana** dashboard, alert rules |
| Drift detection | **Evidently** compares logged production inputs with training data; exits with code 2 on drift |

## Quick start

```bash
make install        # pip install -r requirements/dev.txt -e .
make train          # dvc repro: validate → train → register champion
make test           # 22 tests: schema, features, model behaviour, API contract
make serve          # http://localhost:8000/docs
make mlflow-ui      # http://localhost:5000 (experiments + registry)
```

Full local stack (API + MLflow + Prometheus + Grafana):

```bash
make train && make up
make traffic        # normal traffic → dashboard at http://localhost:3000
make drift-demo     # shifted traffic → Evidently flags age, bmi, smoker
```

Kubernetes (local kind cluster):

```bash
make k8s-up
kubectl -n insurance-mlops port-forward svc/insurance-api 8000:80
```

Terraform (any cluster, e.g. kind):

```bash
cd infra/terraform && cp terraform.tfvars.example terraform.tfvars
terraform init && terraform apply
```

Airflow retraining DAG:

```bash
pip install -r requirements/airflow.txt
export AIRFLOW__CORE__DAGS_FOLDER=$PWD/dags
airflow standalone                                   # UI at http://localhost:8080
airflow dags test retrain_on_drift -c '{"force": true}'
```

Drop newly labelled CSV batches into `data/incoming/`; the DAG validates and appends them before retraining.

## API

```bash
curl -X POST localhost:8000/predict -H 'content-type: application/json' \
  -d '{"age":45,"sex":"female","bmi":34,"children":2,"smoker":"yes","region":"southeast"}'
```

```json
{"prediction_cost": 43177.52,
 "input_summary": {"age": 45, "bmi": 34.0, "smoker_status": "Yes", "risk_factor": "High"},
 "model_version": "1", "request_id": "…"}
```

Invalid input (unknown region, age 5, BMI 200…) is rejected with HTTP 422 before it reaches the model.

## Repository layout

```
src/insurance_mlops/   schema.py · data.py · features.py · train.py · drift.py · retrain.py
dags/                  Airflow retraining DAG
infra/terraform/       Terraform for the Kubernetes deployment
serving/app.py         FastAPI inference service
tests/                 unit, model-behaviour and API tests
k8s/                   namespace, configmap, deployment, service, HPA (kustomize)
monitoring/            Prometheus config + alerts, Grafana datasource + dashboard
.github/workflows/     CI/CD pipeline
notebooks/             original EDA + baseline
frontend/              Next.js calculator (Vercel)
params.yaml · dvc.yaml · Dockerfile · docker-compose.yml · render.yaml · Makefile
```

## Cloud deployment (free tier)

1. Push to `main` → CI publishes `ghcr.io/abomalek11-prog/insurance-api:latest`.
2. Make the GHCR package public (GitHub → Packages → insurance-api → Settings).
3. On Render: **New → Blueprint** → select this repo (uses `render.yaml`).
4. Copy the service's deploy hook URL into the repo secret `RENDER_DEPLOY_HOOK_URL` so every
   green build on `main` redeploys automatically.
5. Set `NEXT_PUBLIC_API_URL` in the Vercel frontend to the Render URL.

## Frontend

```bash
cd frontend && npm install
echo "NEXT_PUBLIC_API_URL=http://localhost:8000" > .env.local
npm run dev
```
