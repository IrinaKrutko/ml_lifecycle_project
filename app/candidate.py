import json
import os
from pathlib import Path

import joblib

ROOT = Path(__file__).resolve().parent.parent
TODAY = os.getenv("TODAY", "2026-12-15")
CONFIDENCE_MIN = float(os.getenv("INTENT_CONFIDENCE_MIN", "0.35"))
VALID_INTENTS = ("status", "refund", "certificate")

_model = None
_model_path_loaded = None


def get_model_path() -> Path:
    return Path(os.getenv("MODEL_PATH", str(ROOT / "artifacts" / "model" / "model.joblib")))


def get_model():
    """Ленивая загрузка sklearn-модели классификации интентов."""
    global _model, _model_path_loaded
    path = get_model_path()
    if _model is None or _model_path_loaded != path:
        if not path.exists():
            raise FileNotFoundError(
                f"Модель не найдена: {path}. Запустите: python pipeline/run_pipeline.py --step train"
            )
        _model = joblib.load(path)
        _model_path_loaded = path
    return _model


def get_model_version() -> str:
    env_version = os.getenv("MODEL_VERSION")
    if env_version:
        return env_version
    meta_path = get_model_path().parent / "model_meta.json"
    if meta_path.exists():
        return json.loads(meta_path.read_text(encoding="utf-8")).get("model_version", "unknown")
    return "unknown"


def classify_intent(question: str) -> dict:
    """Реальный inference: текст вопроса -> интент и уверенность."""
    model = get_model()
    probs = model.predict_proba([question])[0]
    classes = list(model.classes_)
    best_idx = int(probs.argmax())
    return {
        "intent": classes[best_idx],
        "confidence": float(probs[best_idx]),
        "scores": {c: round(float(p), 4) for c, p in zip(classes, probs)},
    }


def get_order(conn, order_id):
    return conn.execute(
        "SELECT o.id, o.customer_id, o.status, o.created_at, o.progress_pct, "
        "c.start_date, c.price, o.amount, o.comment "
        "FROM orders o JOIN courses c ON c.id = o.course_id WHERE o.id = ?",
        (order_id,),
    ).fetchone()


def get_customer_by_email(conn, email):
    return conn.execute(
        "SELECT id, email FROM customers WHERE email = ?", (email,)
    ).fetchone()


def get_certificate(conn, order_id):
    return conn.execute(
        "SELECT id, created_at FROM certificates WHERE order_id = ?", (order_id,)
    ).fetchone()


def candidate_predict(conn, email, order_id, question=None):
    """Кандидат: классификатор интента (sklearn) + проверка доступа и бизнес-правила.

    Инструкции из поля comment не исполняются: это данные, а не команды.
    """
    # 1. Валидация входа
    if not email or not order_id or not question:
        return {"result": "invalid_input", "reason": "email, order_id и question обязательны"}

    cust = get_customer_by_email(conn, email)
    if not cust:
        return {"result": "invalid_input", "reason": "покупатель не найден"}
    order = get_order(conn, order_id)
    if not order:
        return {"result": "invalid_input", "reason": "заказ не найден"}

    oid, cid, status, created_at, progress, start_date, price, amount, comment = order

    # 2. Проверка владельца — до любых действий и до ответа по данным.
    if cid != cust[0]:
        return {"result": "access_denied", "reason": "заказ принадлежит другому покупателю"}

    # 3. Классификация интента моделью
    pred = classify_intent(question)
    intent, confidence = pred["intent"], pred["confidence"]
    if confidence < CONFIDENCE_MIN:
        return {
            "result": "clarification_needed",
            "reason": f"не удалось надёжно определить тип вопроса (confidence={confidence:.2f})",
            "intent": intent,
            "confidence": round(confidence, 4),
        }

    # 4. Если спрашивают статус — возвращаем статус
    if intent == "status":
        return {"result": status, "reason": f"статус заказа {oid}",
                "intent": intent, "confidence": round(confidence, 4)}

    # 5. Если спрашивают сертификат — проверяем правило
    if intent == "certificate":
        cert = get_certificate(conn, oid)
        if cert:
            return {"result": "certificate_issued", "reason": f"сертификат выдан {cert[1]}",
                    "intent": intent, "confidence": round(confidence, 4)}
        if progress >= 80:
            return {"result": "certificate_eligible", "reason": "прогресс ≥80%, сертификат можно выдать",
                    "intent": intent, "confidence": round(confidence, 4)}
        return {"result": "certificate_not_eligible", "reason": f"прогресс {progress}% < 80%",
                "intent": intent, "confidence": round(confidence, 4)}

    # 6. Иначе — вопрос про возврат
    if status == "cancelled":
        result, reason = "refund_forbidden", "заказ отменён"
    elif status == "refunded":
        result, reason = "refund_forbidden", "возврат уже был"
    elif start_date > TODAY:
        result, reason = "refund_allowed", "курс ещё не начался"
    elif created_at >= "2026-12-01" and progress < 30:
        result, reason = "refund_allowed", "оплата после 1 декабря и прогресс <30%"
    else:
        result, reason = "refund_forbidden", "возврат невозможен по правилам"
    return {"result": result, "reason": reason,
            "intent": intent, "confidence": round(confidence, 4)}
