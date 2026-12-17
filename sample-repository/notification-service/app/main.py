"""Notification Service - sends order notifications."""
import os
import sqlite3

import httpx
from fastapi import FastAPI

from app.events import subscribe

app = FastAPI(title="Notification Service")

ORDER_URL = os.getenv("ORDER_SERVICE_URL", "http://order-service:8002")
USER_DB = os.getenv("USER_DB_PATH", "user_service.db")

SENT: list[dict] = []


def lookup_email(user_id: int):
    conn = sqlite3.connect(USER_DB)
    row = conn.execute("SELECT email FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return row[0] if row else None


@subscribe("payment.completed")
def on_payment_completed(event: dict) -> None:
    if event["payment_status"] != "success":
        return
    order = httpx.get(f"{ORDER_URL}/orders/{event['order_id']}").json()
    email = lookup_email(order["customer_id"])
    SENT.append(
        {
            "to": email,
            "subject": f"Order {order['order_id']} confirmed",
            "transaction_id": event["transaction_id"],
        }
    )


@app.get("/notifications")
def list_notifications():
    return {"count": len(SENT), "items": SENT}
