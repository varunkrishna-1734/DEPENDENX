# Sample e-commerce repository

Four small FastAPI microservices used to demonstrate DependenX.

| Service | Port | Talks to |
| --- | --- | --- |
| order-service | 8002 | calls `POST /payments` on payment-service and `GET /users/{id}` on user-service |
| payment-service | 8001 | publishes the `payment.completed` event |
| notification-service | 8004 | subscribes to `payment.completed`, calls `GET /orders/{id}`, reads the `users` table directly |
| user-service | 8003 | owns the `users` table |

The `scenarios/` folder holds prepared Git diffs (regenerate with `python scripts/generate_scenarios.py`).
