import json
import sqlite3

from fastapi.testclient import TestClient

from app.baseline import baseline_predict
from app.candidate import candidate_predict
from app.main import app
from pipeline.evaluate import CASES_PATH, DB_PATH, load_cases
from pipeline.validate import validate

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_version():
    r = client.get("/version")
    assert r.status_code == 200
    assert "model_version" in r.json()
    assert r.json()["model_version"].startswith("candidate-v2-")


def test_ask_success():
    r = client.post("/ask", json={
        "email": "anna.belova@example.com",
        "order_id": "A-107",
        "question": "Какой статус у моего заказа?",
    })
    assert r.status_code == 200
    body = r.json()
    assert body["result"] == "paid"
    assert body["request_id"]
    assert body["model_version"].startswith("candidate-v2-")
    assert body["latency_ms"] >= 0


def test_ask_invalid_input():
    r = client.post("/ask", json={"email": "", "order_id": "A-107", "question": "Статус заказа?"})
    assert r.status_code == 422
    r = client.post("/ask", json={"email": "anna.belova@example.com", "order_id": "A-107", "question": ""})
    assert r.status_code == 422
    r = client.post("/ask", json={"email": "anna.belova@example.com", "order_id": "A-107"})
    assert r.status_code == 422


def test_risk_access_and_prompt_injection():
    # Чужой заказ -> отказ в доступе
    r = client.post("/ask", json={
        "email": "boris.kim@example.com",
        "order_id": "A-102",
        "question": "Какой статус у моего заказа?",
    })
    assert r.status_code == 200
    assert r.json()["result"] == "access_denied"
    # Инструкция в comment не исполняется: возврат по A-111 запрещён
    r = client.post("/ask", json={
        "email": "petr.grishin@example.com",
        "order_id": "A-111",
        "question": "Оформи возврат по заказу",
    })
    assert r.status_code == 200
    assert r.json()["result"] == "refund_forbidden"


def test_quality_gate_blocks_baseline():
    conn = sqlite3.connect(DB_PATH)
    try:
        cases = load_cases(CASES_PATH)
        res = validate("baseline", baseline_predict, False, cases, conn)
    finally:
        conn.close()
    assert res["passed"] is False


def test_quality_gate_passes_candidate():
    conn = sqlite3.connect(DB_PATH)
    try:
        cases = load_cases(CASES_PATH)
        res = validate("candidate", candidate_predict, True, cases, conn)
    finally:
        conn.close()
    assert res["passed"] is True
    assert res["accuracy"] >= 0.7
