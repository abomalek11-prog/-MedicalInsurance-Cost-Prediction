"""Stage 2 — compare candidate models, track everything in MLflow, register the best.

Run: python -m insurance_mlops.train   (or `dvc repro`)
"""

from __future__ import annotations

import json
import os
import platform
import sys
from datetime import UTC, datetime
from typing import Any

import joblib
import mlflow
import numpy as np
import pandas as pd
import sklearn
from mlflow.models import infer_signature
from mlflow.tracking import MlflowClient
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression, Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import KFold, cross_validate
from sklearn.pipeline import Pipeline

from . import __version__
from .config import MODEL_META_PATH, MODEL_PATH, MODELS_DIR, REPORTS_DIR, load_params, resolve
from .features import build_preprocessor
from .schema import FEATURES, TARGET

ESTIMATORS = {
    "linear_regression": LinearRegression,
    "ridge": Ridge,
    "random_forest": RandomForestRegressor,
    "gradient_boosting": GradientBoostingRegressor,
}


def make_pipeline(name: str, hyperparams: dict[str, Any], seed: int) -> Pipeline:
    cls = ESTIMATORS[name]
    kwargs = dict(hyperparams or {})
    if "random_state" in cls().get_params():
        kwargs.setdefault("random_state", seed)
    return Pipeline([("preprocess", build_preprocessor()), ("model", cls(**kwargs))])


def regression_metrics(y_true, y_pred) -> dict[str, float]:
    return {
        "r2": float(r2_score(y_true, y_pred)),
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "rmse": float(np.sqrt(mean_squared_error(y_true, y_pred))),
    }


def notebook_baseline(train: pd.DataFrame, test: pd.DataFrame) -> dict[str, float]:
    """Reproduce the original notebook approach (label-encoded LinearRegression)."""
    enc = {"sex": {"male": 0, "female": 1}, "smoker": {"yes": 0, "no": 1},
           "region": {"southeast": 0, "southwest": 1, "northeast": 2, "northwest": 3}}
    encode = lambda df: df[FEATURES].replace(enc).astype(float)  # noqa: E731
    model = LinearRegression().fit(encode(train), train[TARGET])
    return regression_metrics(test[TARGET], model.predict(encode(test)))


def run() -> None:
    params = load_params()
    seed = params["data"]["random_state"]
    tcfg, mcfg = params["train"], params["mlflow"]

    processed = resolve(params["data"]["processed_dir"])
    train = pd.read_csv(processed / "train.csv")
    test = pd.read_csv(processed / "test.csv")
    X_train, y_train = train[FEATURES], train[TARGET]
    X_test, y_test = test[FEATURES], test[TARGET]

    mlflow.set_tracking_uri(os.getenv("MLFLOW_TRACKING_URI", f"sqlite:///{resolve('mlflow.db')}"))
    mlflow.set_experiment(mcfg["experiment_name"])

    cv = KFold(n_splits=tcfg["cv_folds"], shuffle=True, random_state=seed)
    scoring = {"rmse": "neg_root_mean_squared_error", "mae": "neg_mean_absolute_error", "r2": "r2"}
    leaderboard: dict[str, dict[str, float]] = {}

    with mlflow.start_run(run_name=f"model-selection-{datetime.now():%Y%m%d-%H%M%S}") as parent:
        mlflow.set_tags({"pipeline_version": __version__, "stage": "model_selection"})
        mlflow.log_params({"cv_folds": tcfg["cv_folds"], "train_rows": len(train), "test_rows": len(test)})

        baseline = notebook_baseline(train, test)
        mlflow.log_metrics({f"baseline_test_{k}": v for k, v in baseline.items()})

        for name, hp in tcfg["candidates"].items():
            with mlflow.start_run(run_name=name, nested=True):
                pipe = make_pipeline(name, hp, seed)
                scores = cross_validate(pipe, X_train, y_train, cv=cv, scoring=scoring)
                result = {
                    "cv_rmse": float(-scores["test_rmse"].mean()),
                    "cv_rmse_std": float(scores["test_rmse"].std()),
                    "cv_mae": float(-scores["test_mae"].mean()),
                    "cv_r2": float(scores["test_r2"].mean()),
                }
                mlflow.log_param("model_type", name)
                mlflow.log_params({f"hp_{k}": v for k, v in (hp or {}).items()})
                mlflow.log_metrics(result)
                leaderboard[name] = result
                print(f"{name:<20} CV RMSE {result['cv_rmse']:>9.1f} ± {result['cv_rmse_std']:.1f}"
                      f"  R² {result['cv_r2']:.3f}")

        best_name = min(leaderboard, key=lambda n: leaderboard[n]["cv_rmse"])
        best = make_pipeline(best_name, tcfg["candidates"][best_name], seed).fit(X_train, y_train)
        test_metrics = regression_metrics(y_test, best.predict(X_test))
        mlflow.log_param("selected_model", best_name)
        mlflow.log_metrics({f"test_{k}": v for k, v in test_metrics.items()})

        gate = tcfg["quality_gate"]
        passed = test_metrics["r2"] >= gate["min_test_r2"] and test_metrics["mae"] <= gate["max_test_mae"]
        mlflow.set_tag("quality_gate", "passed" if passed else "failed")

        signature = infer_signature(X_train, best.predict(X_train))
        info = mlflow.sklearn.log_model(
            best, name="model", signature=signature, input_example=X_train.head(3),
            skops_trusted_types=["insurance_mlops.features.add_domain_features"],
            registered_model_name=mcfg["registered_model_name"] if passed else None,
        )
        version = None
        if passed and info.registered_model_version is not None:
            version = str(info.registered_model_version)
            MlflowClient().set_registered_model_alias(mcfg["registered_model_name"], mcfg["champion_alias"], version)

        meta = {
            "model_name": mcfg["registered_model_name"],
            "model_type": best_name,
            "registry_version": version,
            "mlflow_run_id": parent.info.run_id,
            "trained_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "pipeline_version": __version__,
            "sklearn_version": sklearn.__version__,
            "python_version": platform.python_version(),
            "test_metrics": test_metrics,
        }
        MODELS_DIR.mkdir(exist_ok=True)
        joblib.dump(best, MODEL_PATH)
        MODEL_META_PATH.write_text(json.dumps(meta, indent=2))

        REPORTS_DIR.mkdir(exist_ok=True)
        # Reference sample for drift monitoring = the data the model was trained on.
        train[FEATURES].to_csv(REPORTS_DIR / "reference.csv", index=False)
        metrics = {"selected_model": best_name, "test": test_metrics,
                   "notebook_baseline_test": baseline, "leaderboard_cv": leaderboard,
                   "quality_gate_passed": passed}
        (REPORTS_DIR / "metrics.json").write_text(json.dumps(metrics, indent=2))
        mlflow.log_artifact(str(REPORTS_DIR / "metrics.json"))

    print(f"\nSelected: {best_name} | test R² {test_metrics['r2']:.3f} | MAE {test_metrics['mae']:.0f} "
          f"| RMSE {test_metrics['rmse']:.0f}")
    print(f"Notebook baseline:      test R² {baseline['r2']:.3f} | MAE {baseline['mae']:.0f} "
          f"| RMSE {baseline['rmse']:.0f}")
    if not passed:
        print(f"Quality gate FAILED (needs R² ≥ {gate['min_test_r2']}, MAE ≤ {gate['max_test_mae']})")
        sys.exit(1)
    print(f"Quality gate passed → registered as version {version} with alias '{mcfg['champion_alias']}'")


if __name__ == "__main__":
    run()
