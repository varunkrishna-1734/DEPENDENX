"""Order Service - places customer orders."""
import os
import uuid

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="Order Service")

PAYMENT_URL = os.getenv("PAYMENT_SERVICE_URL", "http://payment-service:8001")
USER_URL = os.getenv("USER_SERVICE_URL", "http://user-service:8003")

ORDERS: dict[str, dict] = {}


class OrderIn(BaseModel):
    user_id: int
    items: list[str]
    total: float


@app.post("/orders")
def place_order(order: OrderIn):
    user = httpx.get(f"{USER_URL}/users/{order.user_id}").json()
    order_id = f"ord-{uuid.uuid4().hex[:8]}"
    payment = httpx.post(
        f"{PAYMENT_URL}/payments",
        json={"order_id": order_id, "amount": order.total},
    ).json()
    if payment.get("payment_status") != "success":
        raise HTTPException(status_code=402, detail="payment failed")
    ORDERS[order_id] = {
        "order_id": order_id,
        "customer_id": order.user_id,
        "customer_email": user["email"],
        "transaction_id": payment["transaction_id"],
        "total": order.total,
    }
    return {
        "order_id": order_id,
        "status": "confirmed",
        "transaction_id": payment["transaction_id"],
    }


@app.get("/orders/{order_id}")
def get_order(order_id: str):
    order = ORDERS.get(order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="order not found")
    return {
        "order_id": order["order_id"],
        "customer_id": order["customer_id"],
        "customer_email": order["customer_email"],
        "total": order["total"],
    }
