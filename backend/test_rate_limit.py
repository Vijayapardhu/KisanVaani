"""R4: Rate limiting and audit log security tests."""

import os

from fastapi.testclient import TestClient


def test_rate_limit_429_handler() -> None:
    """Rate limit exceeded returns 429 with detail."""
    from app.limits import limiter

    limiter.enabled = True
    try:
        from app.main import app

        client = TestClient(app)
        # Login has 15/minute limit. Make 16 rapid failed attempts.
        last = None
        for _ in range(16):
            last = client.post(
                "/login", json={"username": "farmer", "password": "wrong"}
            )
        assert last.status_code == 429
        assert "error" in last.json()
    finally:
        limiter.enabled = False


def test_audit_log_admin_only() -> None:
    """Audit log is viewable by admin, returns 403 for other roles."""
    from app.seed import seed
    from app.main import app
    from app.db import engine
    from sqlalchemy.orm import Session

    seed()
    client = TestClient(app)

    # Admin can access audit log
    login = client.post(
        "/login",
        json={"username": "admin", "password": os.environ["ADMIN_PASSWORD"]},
    )
    assert login.status_code == 200
    admin_headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    resp = client.get("/admin/audit", headers=admin_headers)
    assert resp.status_code == 200

    # Farmer cannot access audit log
    login = client.post(
        "/login",
        json={"username": "farmer", "password": os.environ["FARMER_PASSWORD"]},
    )
    assert login.status_code == 200
    farmer_headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    resp = client.get("/admin/audit", headers=farmer_headers)
    assert resp.status_code == 403

    engine.dispose()


def test_audit_log_contains_user_time_action() -> None:
    """Audit entries include user, timestamp, and action fields."""
    from app.seed import seed
    from app.main import app
    from app.db import engine

    seed()
    client = TestClient(app)

    login = client.post(
        "/login",
        json={"username": "admin", "password": os.environ["ADMIN_PASSWORD"]},
    )
    assert login.status_code == 200
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}

    # Trigger a critical action (login creates audit entry)
    client.post(
        "/login",
        json={"username": "admin", "password": os.environ["ADMIN_PASSWORD"]},
    )

    resp = client.get("/admin/audit?action=login", headers=headers)
    assert resp.status_code == 200
    entries = resp.json()
    assert len(entries) >= 1
    entry = entries[0]
    assert "user_id" in entry
    assert "role" in entry
    assert "action" in entry
    assert "timestamp" in entry
    assert "ip" in entry
    assert entry["action"] == "login"

    engine.dispose()
