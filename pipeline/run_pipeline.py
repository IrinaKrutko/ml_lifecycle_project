import json
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline.evaluate import git_commit
from pipeline.train import MODEL_PATH, META_PATH, train_model
from pipeline.validate import ACCURACY_THRESHOLD

DB_PATH = Path(os.getenv("DB_PATH", str(ROOT / "shop.db")))
SHOP_SQL = ROOT / "data" / "shop.sql"
ARTIFACTS = ROOT / "artifacts"
PUBLISH_DIR = ARTIFACTS / "published"


def step_prepare():
    """Создаёт shop.db из data/shop.sql (идемпотентно)."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(SHOP_SQL.read_text(encoding="utf-8"))
    conn.close()
    print(f"[prepare] shop.db создан из {SHOP_SQL.name}")
    return DB_PATH


def step_train():
    """Обучает классификатор интентов и сохраняет модель + метаданные."""
    return train_model()


def step_evaluate():
    """Прогоняет baseline и кандидата на eval-наборе, пишет отчёт и trace."""
    from pipeline.evaluate import evaluate
    return evaluate(write_artifacts=True)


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
    version = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dst = PUBLISH_DIR / version
    suffix = 1
    while dst.exists():
        dst = PUBLISH_DIR / f"{version}-{suffix}"
        suffix += 1
    dst.mkdir(parents=True)
    shutil.copy(ROOT / "app" / "candidate.py", dst / "candidate.py")
    if MODEL_PATH.exists():
        shutil.copy(MODEL_PATH, dst / "model.joblib")
    if META_PATH.exists():
        shutil.copy(META_PATH, dst / "model_meta.json")
    shutil.copy(ARTIFACTS / "eval_report.json", dst / "eval_report.json")
    if (ARTIFACTS / "request_trace.json").exists():
        shutil.copy(ARTIFACTS / "request_trace.json", dst / "request_trace.json")
    manifest = {
        "version": version,
        "published_at": datetime.now(timezone.utc).isoformat(),
        "accuracy": report["accuracy"],
        "eval_sha": report["eval_sha"],
        "model_version": report.get("model_version"),
        "model_sha": report.get("model_sha"),
        "git_commit": git_commit(),
    }
    (dst / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"[publish] опубликовано: {dst.relative_to(ROOT)}")
    return dst


def main():
    step_prepare()
    step_train()
    report = step_evaluate()
    passed = step_validate(report)
    step_publish(report, passed)
    # код возврата для CI/Airflow: 0 если прошло, 1 если нет
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--step",
        choices=["prepare", "train", "evaluate", "validate", "publish", "all"],
        default="all",
    )
    args = ap.parse_args()
    if args.step == "all":
        main()
    elif args.step == "prepare":
        step_prepare()
    elif args.step == "train":
        step_train()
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
        if not passed:
            sys.exit(1)
