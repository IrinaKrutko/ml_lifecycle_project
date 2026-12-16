import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import mlflow
from app.baseline import baseline_predict
from app.candidate import candidate_predict
from pipeline.evaluate import INTENT_BY_CATEGORY

CASES_PATH = "eval/eval_cases.jsonl"
DB_PATH = "shop.db"
EXPERIMENT_NAME = "course-support-agent"


def log_run(run_name, predict_fn, use_intent, tags, model_code_path):
    conn = sqlite3.connect(DB_PATH)
    with open(CASES_PATH, encoding="utf-8") as f:
        cases = [json.loads(l) for l in f if l.strip()]
    total = correct = 0
    for case in cases:
        email = case["input"]["email"]
        order_id = case["input"]["order_id"]
        intent = INTENT_BY_CATEGORY.get(case["category"]) if use_intent else None
        pred = predict_fn(conn, email, order_id, intent=intent) if use_intent else predict_fn(conn, email, order_id)
        total += 1
        correct += int(pred["result"] == case["expected"])
    acc = correct / total if total else 0.0

    with mlflow.start_run(run_name=run_name) as run:
        mlflow.set_tags(tags)
        mlflow.log_param("eval_cases", total)
        mlflow.log_param("model_type", run_name)
        mlflow.log_param("use_intent_routing", use_intent)
        mlflow.log_metric("accuracy", acc)
        mlflow.log_metric("correct", correct)
        mlflow.log_metric("total", total)
        mlflow.log_artifact(CASES_PATH, artifact_path="eval")
        mlflow.log_artifact("eval/rubric.md", artifact_path="eval")
        mlflow.log_artifact(model_code_path, artifact_path="model_code")
        print(f"{run_name}: accuracy={acc:.3f} run_id={run.info.run_id}")
        return run.info.run_id, acc


def main():
    mlflow.set_experiment(EXPERIMENT_NAME)
    b_id, b_acc = log_run(
        "baseline", baseline_predict, False,
        {"git_tag": "v0.2.0-baseline", "eval_version": "v0.2.1-eval-fix"},
        "app/baseline.py",
    )
    c_id, c_acc = log_run(
        "candidate", candidate_predict, True,
        {"git_tag": "v0.3.0-candidate", "eval_version": "v0.2.1-eval-fix"},
        "app/candidate.py",
    )
    print(json.dumps({
        "baseline_run_id": b_id, "baseline_accuracy": b_acc,
        "candidate_run_id": c_id, "candidate_accuracy": c_acc,
    }, indent=2))


if __name__ == "__main__":
    main()
