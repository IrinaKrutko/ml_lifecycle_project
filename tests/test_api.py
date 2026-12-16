from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_version():
    r = client.get("/version")
    assert r.status_code == 200
    assert "model_version" in r.json()


def test_ask_success():
    r = client.post("/ask", json={"email": "anna.belova@example.com", "order_id": "A-107", "intent": "status"})
    assert r.status_code == 200
    assert r.json()["result"] == "paid"


def test_ask_invalid_input():
    r = client.post("/ask", json={"email": "", "order_id": "A-107"})
    assert r.status_code == 422


def test_quality_gate_blocks_baseline():
    import sqlite3, json
    from app.baseline import baseline_predict
    from pipeline.validate import validate
    conn = sqlite3.connect("shop.db")
    with open("eval/eval_cases.jsonl", encoding="utf-8") as f:
        cases = [json.loads(l) for l in f if l.strip()]
    res = validate("baseline", baseline_predict, False, cases, conn)
    assert res["passed"] is False
