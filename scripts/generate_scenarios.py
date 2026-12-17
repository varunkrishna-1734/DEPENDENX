#!/usr/bin/env python3
"""Regenerate sample-repository/scenarios/*.diff.

Each scenario edits a copy of the sample repository, then the real diff is computed with
`app.utils.diffing.compute_diff` (GitPython -> `git diff --no-index`). Run from the repo root:

    python scripts/generate_scenarios.py
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.utils.archive import copy_tree_filtered  # noqa: E402
from app.utils.diffing import compute_diff  # noqa: E402

SAMPLE = ROOT / "sample-repository"
OUT = SAMPLE / "scenarios"


def sub(path: Path, old: str, new: str, count: int = 1) -> None:
    text = path.read_text()
    assert text.count(old) == count, f"{path.name}: expected {count} x {old!r}, found {text.count(old)}"
    path.write_text(text.replace(old, new))


def scenario_1(r: Path) -> None:
    """Rename payment_status -> status in the Payment Service response, event payload and OpenAPI spec."""
    main = r / "payment-service/app/main.py"
    sub(main, '        "transaction_id": transaction_id,\n        "payment_status": "success",\n        "amount": req.amount,',
        '        "transaction_id": transaction_id,\n        "status": "success",\n        "amount": req.amount,')
    sub(main, '            "transaction_id": transaction_id,\n            "payment_status": "success",\n        },',
        '            "transaction_id": transaction_id,\n            "status": "success",\n        },')
    sub(main, '"payment_status": payment["payment_status"],', '"status": payment["payment_status"],')
    spec = r / "payment-service/openapi.yaml"
    sub(spec, "        - payment_status\n", "        - status\n")
    sub(spec, "        payment_status:\n          type: string\n", "        status:\n          type: string\n")


def scenario_2(r: Path) -> None:
    """Add an optional response field - existing consumers should stay compatible."""
    sub(r / "payment-service/app/main.py",
        '        "transaction_id": transaction_id,\n        "payment_status": "success",\n        "amount": req.amount,\n    }',
        '        "transaction_id": transaction_id,\n        "payment_status": "success",\n        "amount": req.amount,\n        "transaction_description": f"Payment for order {req.order_id}",\n    }')
    spec = r / "payment-service/openapi.yaml"
    text = spec.read_text()
    marker = "    PaymentResponse:"
    head, tail = text.split(marker)
    tail = tail.replace("        amount:\n          type: number\n", "        amount:\n          type: number\n        transaction_description:\n          type: string\n")
    spec.write_text(head + marker + tail)


def scenario_3(r: Path) -> None:
    """Rename users.email -> users.email_address. The owner updates its own queries but forgets the Notification Service."""
    sub(r / "user-service/db/schema.sql", "    email TEXT NOT NULL,", "    email_address TEXT NOT NULL,")
    main = r / "user-service/app/main.py"
    sub(main, "INSERT INTO users (name, email) VALUES", "INSERT INTO users (name, email_address) VALUES")
    sub(main, "SELECT id, name, email FROM users", "SELECT id, name, email_address FROM users")


def scenario_4(r: Path) -> None:
    """Rename the `email` field in the User Service API -> reaches Notification only *indirectly* through Order."""
    main = r / "user-service/app/main.py"
    sub(main, '"email": user.email}', '"email_address": user.email}')
    sub(main, '"email": row[2]}', '"email_address": row[2]}')
    spec = r / "user-service/openapi.yaml"
    text = spec.read_text()
    marker = "    User:\n"
    head, tail = text.split(marker)
    tail = tail.replace("        - email\n", "        - email_address\n").replace("        email:\n", "        email_address:\n")
    spec.write_text(head + marker + tail)


SCENARIOS = [
    {
        "id": "scenario-1-breaking-api",
        "title": "Renamed payment field",
        "kind": "Scenario 1 · Breaking API change",
        "description": "Payment Service renames `payment_status` to `status` in its response and event. Who still reads the old field?",
        "expected_risk": "HIGH",
        "changed_service": "payment-service",
        "apply": scenario_1,
    },
    {
        "id": "scenario-2-non-breaking",
        "title": "Added optional field",
        "kind": "Scenario 2 · Non-breaking change",
        "description": "Payment Service adds an optional `transaction_description`. Existing consumers should remain compatible.",
        "expected_risk": "LOW",
        "changed_service": "payment-service",
        "apply": scenario_2,
    },
    {
        "id": "scenario-3-db-column",
        "title": "Renamed database column",
        "kind": "Scenario 3 · Database schema change",
        "description": "`users.email` becomes `users.email_address`. A service that reads the table directly is exposed.",
        "expected_risk": "HIGH",
        "changed_service": "user-service",
        "apply": scenario_3,
    },
    {
        "id": "scenario-4-indirect",
        "title": "Indirect propagation",
        "kind": "Scenario 4 · Indirect impact",
        "description": "User Service renames `email` in its API. Order breaks directly; Notification may break through Order.",
        "expected_risk": "HIGH",
        "changed_service": "user-service",
        "apply": scenario_4,
    },
]


def main() -> None:
    OUT.mkdir(exist_ok=True)
    meta = []
    for sc in SCENARIOS:
        with tempfile.TemporaryDirectory() as tmp:
            base, head = Path(tmp) / "base", Path(tmp) / "head"
            copy_tree_filtered(SAMPLE, base)
            shutil.copytree(base, head)
            sc["apply"](head)
            diff = compute_diff(base, head)
        assert diff.strip(), f"{sc['id']} produced an empty diff"
        (OUT / f"{sc['id']}.diff").write_text(diff)
        meta.append({k: v for k, v in sc.items() if k != "apply"})
        print(f"{sc['id']}: {diff.count(chr(10))} diff lines")
    (OUT / "scenarios.json").write_text(json.dumps(meta, indent=2) + "\n")


if __name__ == "__main__":
    main()
