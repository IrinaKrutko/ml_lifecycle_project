import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.baseline import baseline_predict

CASES_PATH = "eval/eval_cases.jsonl"
DB_PATH = "shop.db"


def evaluate(cases_path=CASES_PATH, db_path=DB_PATH):
    conn = sqlite3.connect(db_path)
    total = correct = 0
    failures = []
    with open(cases_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            case = json.loads(line)
            pred = baseline_predict(conn, case["input"]["email"], case["input"]["order_id"])
            ok = pred["result"] == case["expected"]
            total += 1
            correct += int(ok)
            if not ok:
                failures.append((case["id"], case["expected"], pred["result"]))
    acc = correct / total if total else 0.0
    for cid, exp, got in failures:
        print(f"FAIL {cid}: expected={exp} got={got}")
    print(f"accuracy={acc:.3f} ({correct}/{total})")
    return acc


if __name__ == "__main__":
    evaluate()