"""Payment Service - processes payments and announces the outcome."""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from app.events import publish

app = FastAPI(title="Payment Service")

PAYMENTS: dict[str, dict] = {}


class PaymentRequest(BaseModel):
    order_id: str
    amount: float
    currency: str = "USD"


@app.post("/payments")
def create_payment(req: PaymentRequest):
    transaction_id = f"txn-{len(PAYMENTS) + 1:05d}"
    PAYMENTS[transaction_id] = {
        "order_id": req.order_id,
        "amount": req.amount,
        "payment_status": "success",
    }
    publish(
        "payment.completed",
        {
            "order_id": req.order_id,
            "transaction_id": transaction_id,
            "payment_status": "success",
        },
    )
    return {
        "transaction_id": transaction_id,
        "payment_status": "success",
        "amount": req.amount,
    }


@app.get("/payments/{transaction_id}")
def get_payment(transaction_id: str):
    payment = PAYMENTS.get(transaction_id)
    if payment is None:
        raise HTTPException(status_code=404, detail="payment not found")
    return {
        "transaction_id": transaction_id,
        "payment_status": payment["payment_status"],
        "amount": payment["amount"],
    }
