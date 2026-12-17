import hashlib
import json
import logging
import os
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.candidate import candidate_predict, get_model_version

APP_VERSION = os.getenv("APP_VERSION", "0.9.0")
DB_PATH = Path(os.getenv("DB_PATH", str(Path(__file__).resolve().parent.parent / "shop.db")))
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

logging.basicConfig(level=LOG_LEVEL, format="%(message)s")
logger = logging.getLogger("course_support")


def mask_email(email: str) -> str:
    """В логи не попадает сырой email — только короткий хеш."""
    return "sha256:" + hashlib.sha256(email.strip().lower().encode("utf-8")).hexdigest()[:12]


def log_event(event: dict):
    logger.info(json.dumps(event, ensure_ascii=False))


app = FastAPI(title="Course Support Service", version=APP_VERSION)


class AskRequest(BaseModel):
    email: str = Field(..., min_length=1, description="Email покупателя")
    order_id: str = Field(..., min_length=1, description="Номер заказа, например A-102")
    question: str = Field(..., min_length=1, description="Текст вопроса покупателя")


class AskResponse(BaseModel):
    request_id: str
    result: str
    reason: str
    intent: str | None = None
    confidence: float | None = None
    model_version: str
    latency_ms: float


@app.get("/health")
def health():
    return {"status": "ok", "version": APP_VERSION}


@app.get("/version")
def version():
    return {"app_version": APP_VERSION, "model_version": get_model_version()}


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest):
    request_id = str(uuid.uuid4())
    started = time.perf_counter()
    # пустой запрос не вызывает модель
    if not req.email.strip() or not req.order_id.strip() or not req.question.strip():
        raise HTTPException(status_code=422, detail="email, order_id и question обязательны")
    if not DB_PATH.exists():
        log_event({"request_id": request_id, "status": 503, "error": "db_missing",
                   "model_version": get_model_version()})
        raise HTTPException(status_code=503, detail="База данных не подготовлена")
    try:
        conn = sqlite3.connect(DB_PATH)
        try:
            pred = candidate_predict(conn, req.email.strip(), req.order_id.strip(),
                                     question=req.question.strip())
        finally:
            conn.close()
    except FileNotFoundError as exc:
        log_event({"request_id": request_id, "status": 503, "error": "model_missing"})
        raise HTTPException(status_code=503, detail=str(exc))
    except sqlite3.Error:
        logger.exception("db_error request_id=%s", request_id)
        log_event({"request_id": request_id, "status": 503, "error": "db_error"})
        raise HTTPException(status_code=503, detail="Ошибка базы данных")

    latency_ms = (time.perf_counter() - started) * 1000
    model_version = get_model_version()
    log_event({
        "ts": datetime.now(timezone.utc).isoformat(),
        "request_id": request_id,
        "email_hash": mask_email(req.email),
        "order_id": req.order_id.strip(),
        "question_len": len(req.question.strip()),
        "result": pred["result"],
        "intent": pred.get("intent"),
        "confidence": pred.get("confidence"),
        "latency_ms": round(latency_ms, 2),
        "model_version": model_version,
        "app_version": APP_VERSION,
        "status": 200,
    })
    return AskResponse(
        request_id=request_id,
        result=pred["result"],
        reason=pred["reason"],
        intent=pred.get("intent"),
        confidence=pred.get("confidence"),
        model_version=model_version,
        latency_ms=round(latency_ms, 2),
    )
