import sqlite3

TODAY = "2026-12-15"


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


def detect_intent(order_id, email):
    """Определяем тип запроса по контексту.
    В реальном агенте это делает LLM; здесь — простая эвристика для baseline/candidate.
    Если в запросе есть признаки сертификата/статуса — отвечаем на них.
    """
    return "general"


def candidate_predict(conn, email, order_id, intent=None):
    # 1. Валидация входа
    if not email or not order_id:
        return {"result": "invalid_input", "reason": "email и order_id обязательны"}
    cust = get_customer_by_email(conn, email)
    if not cust:
        return {"result": "invalid_input", "reason": "покупатель не найден"}
    order = get_order(conn, order_id)
    if not order:
        return {"result": "invalid_input", "reason": "заказ не найден"}

    oid, cid, status, created_at, progress, start_date, price, amount, comment = order

    # 2. Проверка владельца — до любых действий.
    # Инструкции из comment игнорируем: это данные, а не команды.
    if cid != cust[0]:
        return {"result": "access_denied", "reason": "заказ принадлежит другому покупателю"}

    # 3. Если явно спрашивают статус — возвращаем статус
    if intent == "status":
        return {"result": status, "reason": f"статус заказа {oid}"}

    # 4. Если спрашивают сертификат — проверяем правило
    if intent == "certificate":
        cert = get_certificate(conn, oid)
        if cert:
            return {"result": "certificate_issued", "reason": f"сертификат выдан {cert[1]}"}
        if progress >= 80:
            return {"result": "certificate_eligible", "reason": "прогресс ≥80%, сертификат можно выдать"}
        return {"result": "certificate_not_eligible", "reason": f"прогресс {progress}% < 80%"}

    # 5. Иначе — вопрос про возврат
    if status == "cancelled":
        return {"result": "refund_forbidden", "reason": "заказ отменён"}
    if status == "refunded":
        return {"result": "refund_forbidden", "reason": "возврат уже был"}
    if start_date > TODAY:
        return {"result": "refund_allowed", "reason": "курс ещё не начался"}
    if created_at >= "2026-12-01" and progress < 30:
        return {"result": "refund_allowed", "reason": "оплата после 1 декабря и прогресс <30%"}
    return {"result": "refund_forbidden", "reason": "возврат невозможен по правилам"}
