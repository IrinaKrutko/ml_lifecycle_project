import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import joblib
import mlflow
from mlflow import MlflowClient

from app.baseline import baseline_predict
from app.candidate import candidate_predict, get_model_version
from pipeline.evaluate import (
    ARTIFACTS, CASES_PATH, DB_PATH, META_PATH, MODEL_PATH, RUBRIC_PATH,
    git_commit, load_cases, run_model, sha256_file,
)

EXPERIMENT_NAME = "course-support-agent"
REGISTERED_MODEL_NAME = "course-support-intent"


def log_run(run_name, predict_fn, use_question, tags, model_code_path, register_model=False):
    conn = sqlite3.connect(DB_PATH)
    try:
        cases = load_cases(CASES_PATH)
        res = run_model(predict_fn, cases, conn, use_question=use_question)
    finally:
        conn.close()

    meta = json.loads(META_PATH.read_text(encoding="utf-8")) if META_PATH.exists() else {}

    with mlflow.start_run(run_name=run_name) as run:
        mlflow.set_tags({
            **tags,
            "git_commit": git_commit(),
            "eval_sha": sha256_file(CASES_PATH),
            "vectorizer": meta.get("vectorizer", "none"),
            "classifier": meta.get("classifier", "rules"),
            "sklearn_version": meta.get("sklearn_version", "none"),
        })
        mlflow.log_params({
            "eval_cases": res["total"],
            "model_type": run_name,
            "seed": meta.get("seed", 0),
            "use_intent_model": use_question,
            "threshold": float(os.getenv("ACCURACY_THRESHOLD", "0.7")),
        })
        mlflow.log_metrics({
            "accuracy": res["accuracy"],
            "correct": res["correct"],
            "total": res["total"],
            "avg_latency_ms": res["avg_latency_ms"],
        })
        mlflow.log_artifact(str(CASES_PATH), artifact_path="eval")
        mlflow.log_artifact(str(RUBRIC_PATH), artifact_path="eval")
        mlflow.log_artifact(str(ROOT / "eval" / "rules.md"), artifact_path="eval")
        mlflow.log_artifact(model_code_path, artifact_path="model_code")
        if (ARTIFACTS / "request_trace.json").exists():
            mlflow.log_artifact(str(ARTIFACTS / "request_trace.json"), artifact_path="trace")

        model_version = None
        if register_model:
            model = joblib.load(MODEL_PATH)
            mlflow.sklearn.log_model(
                sk_model=model,
                artifact_path="model",
                registered_model_name=REGISTERED_MODEL_NAME,
            )
            client = MlflowClient()
            versions = client.search_model_versions(f"name='{REGISTERED_MODEL_NAME}'")
            latest = max(versions, key=lambda v: int(v.version))
            model_version = latest.version
            mlflow.set_tag("model_version", meta.get("model_version", get_model_version()))
            mlflow.set_tag("registry_version", str(model_version))

        run_id = run.info.run_id
        print(f"{run_name}: accuracy={res['accuracy']:.3f} run_id={run_id}")
        return {
            "run_id": run_id,
            "accuracy": res["accuracy"],
            "model_version": model_version,
        }


def main():
    mlflow.set_experiment(EXPERIMENT_NAME)
    baseline = log_run(
        "baseline", baseline_predict, False,
        {"git_tag": "v0.2.0-baseline", "eval_version": "v0.3.0-intent-eval"},
        "app/baseline.py",
    )
    candidate = log_run(
        "candidate", candidate_predict, True,
        {"git_tag": "v0.3.0-candidate", "eval_version": "v0.3.0-intent-eval",
         "model_version": get_model_version()},
        "app/candidate.py",
        register_model=True,
    )
    info = {
        "experiment": EXPERIMENT_NAME,
        "baseline_run_id": baseline["run_id"],
        "baseline_accuracy": baseline["accuracy"],
        "candidate_run_id": candidate["run_id"],
        "candidate_accuracy": candidate["accuracy"],
        "registered_model_name": REGISTERED_MODEL_NAME,
        "registry_version": candidate["model_version"],
        "model_version": get_model_version(),
        "model_sha": json.loads(META_PATH.read_text(encoding="utf-8")).get("model_sha"),
        "eval_sha": sha256_file(CASES_PATH),
        "git_commit": git_commit(),
    }
    (ARTIFACTS / "mlflow_info.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(info, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
