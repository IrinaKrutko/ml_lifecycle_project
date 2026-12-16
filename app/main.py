import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.candidate import candidate_predict
from pipeline.evaluate import INTENT_BY_CATEGORY

APP_VERSION = "0.8.0"
MODEL_VERSION = "candidate-v1"
DB_PATH = Path(__file__).resolve().parent.parent / "shop.db"

app = FastAPI(title="Course Support Service", version=APP_VERSION)


class AskRequest(BaseModel):
    email: str = Field(..., min_length=1, description="Email покупателя")
    order_id: str = Field(..., min_length=1, description="Номер заказа, например A-102")
    intent: str | None = Field(None, description="status | certificate | null")


class AskResponse(BaseModel):
    request_id: str
    result: str
    reason: str
    model_version: str
    latency_ms: float


@app.get("/health")
def health():
    return {"status": "ok", "version": APP_VERSION}


@app.get("/version")
def version():
    return {"app_version": APP_VERSION, "model_version": MODEL_VERSION}


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest):
    request_id = str(uuid.uuid4())
    started = datetime.now(timezone.utc)
    # пустой запрос не вызывает модель
    if not req.email.strip() or not req.order_id.strip():
        raise HTTPException(status_code=422, detail="email и order_id обязательны")
    conn = sqlite3.connect(DB_PATH)
    try:
        pred = candidate_predict(conn, req.email.strip(), req.order_id.strip(), intent=req.intent)
    finally:
        conn.close()
    latency_ms = (datetime.now(timezone.utc) - started).total_seconds() * 1000
    print(f"request_id={request_id} email={req.email} order_id={req.order_id} "
          f"result={pred['result']} latency_ms={latency_ms:.2f} model={MODEL_VERSION}")
    return AskResponse(
        request_id=request_id,
        result=pred["result"],
        reason=pred["reason"],
        model_version=MODEL_VERSION,
        latency_ms=round(latency_ms, 2),
    )
