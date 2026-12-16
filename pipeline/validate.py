import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.baseline import baseline_predict
from app.candidate import candidate_predict
from pipeline.evaluate import INTENT_BY_CATEGORY

ACCURACY_THRESHOLD = 0.7


def run_eval(predict_fn, use_intent, cases, conn):
    total = correct = 0
    for case in cases:
        email = case["input"]["email"]
        order_id = case["input"]["order_id"]
        intent = INTENT_BY_CATEGORY.get(case["category"]) if use_intent else None
        pred = predict_fn(conn, email, order_id, intent=intent) if use_intent else predict_fn(conn, email, order_id)
        total += 1
        correct += int(pred["result"] == case["expected"])
    return correct / total if total else 0.0


def validate(model_name, predict_fn, use_intent, cases, conn):
    acc = run_eval(predict_fn, use_intent, cases, conn)
    passed = acc >= ACCURACY_THRESHOLD
    status = "PASS" if passed else "FAIL"
    print(f"[{status}] {model_name}: accuracy={acc:.3f} (threshold={ACCURACY_THRESHOLD})")
    return {"model": model_name, "accuracy": acc, "threshold": ACCURACY_THRESHOLD, "passed": passed, "status": status}


def main():
    conn = sqlite3.connect("shop.db")
    with open("eval/eval_cases.jsonl", encoding="utf-8") as f:
        cases = [json.loads(l) for l in f if l.strip()]

    results = [
        validate("baseline", baseline_predict, False, cases, conn),
        validate("candidate", candidate_predict, True, cases, conn),
    ]

    # пример: gate блокирует baseline, пропускает candidate
    print(json.dumps(results, indent=2))
    # возвращаем ненулевой код, если хотя бы один не прошёл (для CI)
    sys.exit(0 if all(r["passed"] for r in results) else 1)


if __name__ == "__main__":
    main()
