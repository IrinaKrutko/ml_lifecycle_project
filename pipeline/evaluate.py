import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.baseline import baseline_predict
from app.candidate import candidate_predict, get_model_version

CASES_PATH = ROOT / "eval" / "eval_cases.jsonl"
RUBRIC_PATH = ROOT / "eval" / "rubric.md"
DB_PATH = Path(os.getenv("DB_PATH", str(ROOT / "shop.db")))
ARTIFACTS = ROOT / "artifacts"
MODEL_PATH = Path(os.getenv("MODEL_PATH", str(ARTIFACTS / "model" / "model.joblib")))
META_PATH = MODEL_PATH.parent / "model_meta.json"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=10
        )
        if out.returncode == 0:
            return out.stdout.strip()
    except Exception:
        pass
    return os.getenv("GIT_COMMIT", "unknown")


def load_cases(cases_path: Path = CASES_PATH):
    with open(cases_path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def run_model(predict_fn, cases, conn, use_question: bool):
    total = correct = 0
    failures = []
    predictions = []
    started = time.perf_counter()
    for case in cases:
        inp = case["input"]
        if use_question:
            pred = predict_fn(conn, inp["email"], inp["order_id"], question=inp.get("question"))
        else:
            pred = predict_fn(conn, inp["email"], inp["order_id"])
        ok = pred["result"] == case["expected"]
        total += 1
        correct += int(ok)
        predictions.append({
            "id": case["id"],
            "category": case["category"],
            "expected": case["expected"],
            "got": pred["result"],
            "intent": pred.get("intent"),
            "confidence": pred.get("confidence"),
            "ok": ok,
        })
        if not ok:
            failures.append({"id": case["id"], "expected": case["expected"], "got": pred["result"]})
    elapsed_ms = (time.perf_counter() - started) * 1000
    acc = correct / total if total else 0.0
    return {
        "accuracy": acc,
        "correct": correct,
        "total": total,
        "failures": failures,
        "predictions": predictions,
        "eval_latency_ms": round(elapsed_ms, 2),
        "avg_latency_ms": round(elapsed_ms / total, 3) if total else 0.0,
    }


def evaluate(cases_path: Path = CASES_PATH, db_path: Path = DB_PATH, write_artifacts: bool = True):
    conn = sqlite3.connect(db_path)
    try:
        cases = load_cases(cases_path)
        baseline = run_model(baseline_predict, cases, conn, use_question=False)
        candidate = run_model(candidate_predict, cases, conn, use_question=True)
    finally:
        conn.close()

    meta = {}
    if META_PATH.exists():
        meta = json.loads(META_PATH.read_text(encoding="utf-8"))

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "accuracy": candidate["accuracy"],
        "correct": candidate["correct"],
        "total": candidate["total"],
        "failures": candidate["failures"],
        "eval_file": str(Path(cases_path).resolve().relative_to(ROOT)),
        "eval_sha": sha256_file(cases_path),
        "git_commit": git_commit(),
        "model_version": get_model_version(),
        "model_sha": meta.get("model_sha"),
        "train_data_sha": meta.get("train_data_sha"),
        "sklearn_version": meta.get("sklearn_version"),
        "baseline": {
            "accuracy": baseline["accuracy"],
            "correct": baseline["correct"],
            "total": baseline["total"],
            "failures": baseline["failures"],
        },
        "candidate": {
            "accuracy": candidate["accuracy"],
            "correct": candidate["correct"],
            "total": candidate["total"],
            "predictions": candidate["predictions"],
            "avg_latency_ms": candidate["avg_latency_ms"],
        },
    }

    if write_artifacts:
        ARTIFACTS.mkdir(exist_ok=True)
        (ARTIFACTS / "eval_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        trace = {
            "request_id": str(uuid.uuid4()),
            "ts": datetime.now(timezone.utc).isoformat(),
            "case_id": cases[0]["id"],
            "input": {
                "email_hash": "sha256:" + hashlib.sha256(
                    cases[0]["input"]["email"].encode("utf-8")).hexdigest()[:12],
                "order_id": cases[0]["input"]["order_id"],
                "question_len": len(cases[0]["input"].get("question", "")),
            },
            "prediction": candidate["predictions"][0],
            "model_version": get_model_version(),
            "model_sha": meta.get("model_sha"),
            "app_version": os.getenv("APP_VERSION", "0.9.0"),
            "eval_sha": report["eval_sha"],
            "avg_latency_ms": candidate["avg_latency_ms"],
        }
        (ARTIFACTS / "request_trace.json").write_text(
            json.dumps(trace, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    print("=== baseline ===")
    for f in baseline["failures"]:
        print(f"FAIL {f['id']}: expected={f['expected']} got={f['got']}")
    print(f"baseline accuracy={baseline['accuracy']:.3f} ({baseline['correct']}/{baseline['total']})")
    print("=== candidate ===")
    for f in candidate["failures"]:
        print(f"FAIL {f['id']}: expected={f['expected']} got={f['got']}")
    print(f"candidate accuracy={candidate['accuracy']:.3f} "
          f"({candidate['correct']}/{candidate['total']}) "
          f"model={get_model_version()} avg_latency_ms={candidate['avg_latency_ms']}")
    return report


if __name__ == "__main__":
    evaluate()
