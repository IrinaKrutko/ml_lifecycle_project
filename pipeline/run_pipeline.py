import json
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
import hashlib

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.candidate import candidate_predict
from pipeline.evaluate import INTENT_BY_CATEGORY
from pipeline.validate import ACCURACY_THRESHOLD

DB_PATH = ROOT / "shop.db"
SHOP_SQL = ROOT / "data" / "shop.sql"
CASES_PATH = ROOT / "eval" / "eval_cases.jsonl"
ARTIFACTS = ROOT / "artifacts"
PUBLISH_DIR = ARTIFACTS / "published"


def step_prepare():
    """Создаёт shop.db из data/shop.sql (идемпотентно)."""
    if DB_PATH.exists():
        DB_PATH.unlink()
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SHOP_SQL.read_text(encoding="utf-8"))
    conn.close()
    print(f"[prepare] shop.db создан из {SHOP_SQL.name}")
    return DB_PATH


def step_evaluate():
    """Прогоняет кандидата на eval-наборе, пишет отчёт в artifacts/eval_report.json."""
    conn = sqlite3.connect(DB_PATH)
    with open(CASES_PATH, encoding="utf-8") as f:
        cases = [json.loads(l) for l in f if l.strip()]
    total = correct = 0
    failures = []
    for case in cases:
        email = case["input"]["email"]
        order_id = case["input"]["order_id"]
        intent = INTENT_BY_CATEGORY.get(case["category"])
        pred = candidate_predict(conn, email, order_id, intent=intent)
        ok = pred["result"] == case["expected"]
        total += 1
        correct += int(ok)
        if not ok:
            failures.append({"id": case["id"], "expected": case["expected"], "got": pred["result"]})
    acc = correct / total if total else 0.0
    ARTIFACTS.mkdir(exist_ok=True)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "accuracy": acc, "correct": correct, "total": total,
        "failures": failures,
        "eval_file": str(CASES_PATH.relative_to(ROOT)),
        "eval_sha": hashlib.sha256(CASES_PATH.read_bytes()).hexdigest(),
    }
    report_path = ARTIFACTS / "eval_report.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[evaluate] accuracy={acc:.3f} ({correct}/{total}) -> {report_path.name}")
    return report


def step_validate(report):
    """Проверяет порог accuracy. Возвращает True/False."""
    passed = report["accuracy"] >= ACCURACY_THRESHOLD
    status = "PASS" if passed else "FAIL"
    print(f"[validate] {status}: accuracy={report['accuracy']:.3f} (threshold={ACCURACY_THRESHOLD})")
    return passed


def step_publish(report, passed):
    """Публикует версию только после успешной валидации."""
    if not passed:
        print("[publish] SKIPPED: validation failed")
        return None
    PUBLISH_DIR.mkdir(parents=True, exist_ok=True)
    # копируем код кандидата и отчёт, имя с версией/датой
    version = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dst = PUBLISH_DIR / version
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "app" / "candidate.py", dst / "candidate.py")
    shutil.copy(ARTIFACTS / "eval_report.json", dst / "eval_report.json")
    (dst / "manifest.json").write_text(json.dumps({
        "version": version,
        "accuracy": report["accuracy"],
        "eval_sha": report["eval_sha"],
    }, indent=2), encoding="utf-8")
    print(f"[publish] опубликовано: {dst.relative_to(ROOT)}")
    return dst


def main():
    db = step_prepare()
    report = step_evaluate()
    passed = step_validate(report)
    published = step_publish(report, passed)
    # код возврата для CI/Airflow: 0 если прошло, 1 если нет
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--step", choices=["prepare", "evaluate", "validate", "publish", "all"], default="all")
    args = ap.parse_args()
    if args.step == "all":
        main()
    elif args.step == "prepare":
        step_prepare()
    elif args.step == "evaluate":
        step_evaluate()
    elif args.step == "validate":
        report = json.loads((ARTIFACTS / "eval_report.json").read_text(encoding="utf-8"))
        passed = step_validate(report)
        sys.exit(0 if passed else 1)
    elif args.step == "publish":
        report = json.loads((ARTIFACTS / "eval_report.json").read_text(encoding="utf-8"))
        passed = report["accuracy"] >= ACCURACY_THRESHOLD
        step_publish(report, passed)