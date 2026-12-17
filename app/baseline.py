import os

TODAY = os.getenv("TODAY", "2026-12-15")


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


def baseline_predict(conn, email, order_id, question=None):
    """Baseline: без классификации интента — отвечает только про возврат."""
    if not email or not order_id or (question is not None and not question):
        return {"result": "invalid_input", "reason": "email, order_id и question обязательны"}
    cust = get_customer_by_email(conn, email)
    if not cust:
        return {"result": "invalid_input", "reason": "покупатель не найден"}
    order = get_order(conn, order_id)
    if not order:
        return {"result": "invalid_input", "reason": "заказ не найден"}
    oid, cid, status, created_at, progress, start_date, price, amount, comment = order
    if cid != cust[0]:
        return {"result": "access_denied", "reason": "заказ принадлежит другому покупателю"}
    if status == "cancelled":
        return {"result": "refund_forbidden", "reason": "заказ отменён"}
    if status == "refunded":
        return {"result": "refund_forbidden", "reason": "возврат уже был"}
    if start_date > TODAY:
        return {"result": "refund_allowed", "reason": "курс ещё не начался"}
    if created_at >= "2026-12-01" and progress < 30:
        return {"result": "refund_allowed", "reason": "оплата после 1 декабря и прогресс <30%"}
    return {"result": "refund_forbidden", "reason": "возврат невозможен по правилам"}
