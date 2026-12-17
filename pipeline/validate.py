import json
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.baseline import baseline_predict
from app.candidate import candidate_predict
from pipeline.evaluate import CASES_PATH, DB_PATH, load_cases, run_model

ACCURACY_THRESHOLD = float(os.getenv("ACCURACY_THRESHOLD", "0.7"))


def validate(model_name, predict_fn, use_question, cases, conn):
    res = run_model(predict_fn, cases, conn, use_question=use_question)
    acc = res["accuracy"]
    passed = acc >= ACCURACY_THRESHOLD
    status = "PASS" if passed else "FAIL"
    print(f"[{status}] {model_name}: accuracy={acc:.3f} (threshold={ACCURACY_THRESHOLD})")
    return {
        "model": model_name,
        "accuracy": acc,
        "threshold": ACCURACY_THRESHOLD,
        "passed": passed,
        "status": status,
    }


def main():
    conn = sqlite3.connect(DB_PATH)
    try:
        cases = load_cases(CASES_PATH)
        results = [
            validate("baseline", baseline_predict, False, cases, conn),
            validate("candidate", candidate_predict, True, cases, conn),
        ]
    finally:
        conn.close()
    print(json.dumps(results, indent=2))
    # gate проверяет только кандидата (выбранную версию)
    candidate_passed = results[1]["passed"]
    sys.exit(0 if candidate_passed else 1)


if __name__ == "__main__":
    main()
