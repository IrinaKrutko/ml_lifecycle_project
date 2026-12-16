import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.baseline import baseline_predict
from app.candidate import candidate_predict

CASES_PATH = "eval/eval_cases.jsonl"
DB_PATH = "shop.db"

INTENT_BY_CATEGORY = {
    "find_order": "status",
    "certificate": "certificate",
}


def run_model(predict_fn, cases, conn, use_intent=False):
    total = correct = 0
    failures = []
    for case in cases:
        email = case["input"]["email"]
        order_id = case["input"]["order_id"]
        intent = INTENT_BY_CATEGORY.get(case["category"]) if use_intent else None
        if use_intent:
            pred = predict_fn(conn, email, order_id, intent=intent)
        else:
            pred = predict_fn(conn, email, order_id)
        ok = pred["result"] == case["expected"]
        total += 1
        correct += int(ok)
        if not ok:
            failures.append((case["id"], case["expected"], pred["result"]))
    acc = correct / total if total else 0.0
    return acc, correct, total, failures


def evaluate(cases_path=CASES_PATH, db_path=DB_PATH):
    conn = sqlite3.connect(db_path)
    with open(cases_path, encoding="utf-8") as f:
        cases = [json.loads(l) for l in f if l.strip()]

    b_acc, b_ok, b_total, b_fail = run_model(baseline_predict, cases, conn, use_intent=False)
    c_acc, c_ok, c_total, c_fail = run_model(candidate_predict, cases, conn, use_intent=True)

    print("=== baseline ===")
    for cid, exp, got in b_fail:
        print(f"FAIL {cid}: expected={exp} got={got}")
    print(f"baseline accuracy={b_acc:.3f} ({b_ok}/{b_total})")

    print("=== candidate ===")
    for cid, exp, got in c_fail:
        print(f"FAIL {cid}: expected={exp} got={got}")
    print(f"candidate accuracy={c_acc:.3f} ({c_ok}/{c_total})")

    return {"baseline": b_acc, "candidate": c_acc}


if __name__ == "__main__":
    evaluate()
