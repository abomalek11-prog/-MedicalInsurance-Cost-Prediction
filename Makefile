.PHONY: install train test lint serve mlflow-ui up down traffic drift-demo k8s-up k8s-down tf-apply airflow-test

install:            ## install training + serving + dev dependencies
	pip install -r requirements/dev.txt -e .

train:              ## validate data, train & compare models, register champion in MLflow
	dvc repro

test:
	pytest -v

lint:
	ruff check src serving tests scripts

serve:              ## run the API locally (http://localhost:8000/docs)
	uvicorn serving.app:app --reload --port 8000

mlflow-ui:          ## browse experiments and the model registry
	mlflow ui --backend-store-uri sqlite:///mlflow.db --port 5000

up:                 ## API + MLflow + Prometheus + Grafana
	docker compose up --build -d

down:
	docker compose down

traffic:            ## send normal traffic to the API
	python scripts/simulate_traffic.py --n 300

drift-demo:         ## send shifted traffic, then run the Evidently drift check
	python scripts/simulate_traffic.py --n 300 --drift
	python -m insurance_mlops.drift --current logs/predictions.jsonl

k8s-up:             ## deploy to a local kind cluster
	docker build -t insurance-api:local .
	kind create cluster --name mlops || true
	kind load docker-image insurance-api:local --name mlops
	kubectl apply -k k8s
	kubectl -n insurance-mlops rollout status deploy/insurance-api
	@echo "Run: kubectl -n insurance-mlops port-forward svc/insurance-api 8000:80"

k8s-down:
	kind delete cluster --name mlops

tf-apply:           ## deploy to the current kube context with Terraform
	cd infra/terraform && terraform init && terraform apply

airflow-test:       ## run the retraining DAG once (forced)
	AIRFLOW__CORE__DAGS_FOLDER=$(PWD)/dags airflow dags test retrain_on_drift -c '{"force": true}'
