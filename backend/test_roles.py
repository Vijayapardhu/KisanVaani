import os
from datetime import date
from pathlib import Path
from secrets import token_urlsafe

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


def test_access(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("WEB_ORIGIN", "http://localhost:5173")
    monkeypatch.setenv("JWT_SECRET", token_urlsafe(32))
    roles = ["farmer", "officer", "admin"]
    for role in roles:
        monkeypatch.setenv(role.upper() + "_PASSWORD", token_urlsafe(24))

    from app.seed import seed
    from app.main import app
    from app.db import Claim, Role, Status, User, engine

    seed()
    seed()
    with Session(engine) as db:
        farmer = db.query(User).filter_by(role=Role.farmer).one()
        other = User(username="another", role=Role.farmer, password_hash=farmer.password_hash)
        db.add(other)
        db.flush()
        for i, owner in enumerate([farmer, other], 1):
            db.add(Claim(id=f"KV-2026-{i:06}", farmer_id=owner.id, crop="rice",
                         damage_type="flood", loss_date=date.today(), area_acres=2,
                         village="Demo", survey_no="X", status=Status.submitted))
        db.commit()

    client = TestClient(app)
    assert client.get("/claims").status_code == 401
    assert client.post("/login", json={"username":"farmer","password":"wrong"}).status_code == 401
    for role in roles:
        login = client.post("/login", json={"username":role,
                            "password":os.environ[role.upper() + "_PASSWORD"]})
        assert login.status_code == 200
        headers = {"Authorization": "Bearer " + login.json()["access_token"]}
        for route, allowed in [("/claims", roles[:2]), ("/admin/users", ["admin"]),
                               ("/officer/summary", ["officer"])]:
            response = client.get(route, headers=headers)
            assert response.status_code == (200 if role in allowed else 403)
            assert "password" not in response.text
            if route == "/claims" and role == "farmer":
                assert response.json() == [{"id":"KV-2026-000001","status":"submitted"}]
            if route == "/claims" and role == "officer":
                assert len(response.json()) == 2
    engine.dispose()
