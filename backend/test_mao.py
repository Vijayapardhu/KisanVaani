from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


def _token(user) -> dict[str, str]:
    from app.auth import issue

    return {"Authorization": "Bearer " + issue(user).access_token}


@pytest.fixture
def case() -> tuple[TestClient, dict[str, dict[str, str]]]:
    from app.db import Claim, Role, Status, User, Verification, engine
    from app.main import app

    with Session(engine) as db:
        users = {
            "farmer": User(username="maofarmer", role=Role.farmer, password_hash=b"x"),
            "vaa": User(username="maovaa", role=Role.vaa, password_hash=b"x", scope_codes='["M1"]'),
            "mao": User(username="maomao", role=Role.mao, password_hash=b"x", scope_type="mandal", scope_codes='["M1"]'),
            "other": User(username="maoother", role=Role.mao, password_hash=b"x", scope_type="mandal", scope_codes='["M2"]'),
            "admin": User(username="maoadmin", role=Role.admin, password_hash=b"x"),
        }
        db.add_all(users.values())
        db.flush()
        base = dict(
            farmer_id=users["farmer"].id,
            crop="Rice",
            damage_type="flood",
            survey_no="42",
            village="Rampur",
            area_acres=2.0,
            loss_date=date.today(),
            mandal_lgd="M1",
            forwarded_by_id=users["vaa"].id,
            assigned_vaa_id=users["vaa"].id,
            created_at=datetime.now(UTC).replace(tzinfo=None),
        )
        claims = {
            "plain": Claim(id="KV-2026-000001", status=Status.mao_review, **base),
            "flagged": Claim(id="KV-2026-000002", status=Status.mao_review, **base),
            "same": Claim(id="KV-2026-000003", status=Status.mao_review, **{**base, "forwarded_by_id": users["mao"].id}),
            "outside": Claim(id="KV-2026-000004", status=Status.mao_review, **{**base, "mandal_lgd": "M2"}),
            "verified": Claim(id="KV-2026-000005", status=Status.verified, **base),
        }
        db.add_all(claims.values())
        db.flush()
        db.add(
            Verification(
                claim_id=claims["flagged"].id,
                fingerprint="x",
                result_json='{"reasons":["duplicateClaim"],"photos":[],"weather":{"total_rain_mm":0.0}}',
            )
        )
        db.commit()
        return TestClient(app), {k: _token(v) for k, v in users.items()}


def test_queue_scoped_and_ordered(case) -> None:
    client, tok = case
    rows = client.get("/mao/claims", headers=tok["mao"])
    assert rows.status_code == 200
    ids = [r["id"] for r in rows.json()]
    assert "KV-2026-000004" not in ids
    assert "KV-2026-000001" in ids and "KV-2026-000002" in ids


def test_out_of_scope_detail_denied_and_logged(case) -> None:
    from app.db import Audit, engine

    client, tok = case
    res = client.get("/mao/claims/KV-2026-000004", headers=tok["mao"])
    assert res.status_code == 403
    with Session(engine) as db:
        assert db.query(Audit).filter(Audit.action == "scope_denied").count() >= 1


def test_return_and_reject_require_reason(case) -> None:
    client, tok = case
    for path in ("return", "reject"):
        res = client.post(f"/claims/KV-2026-000001/{path}", json={}, headers=tok["mao"])
        assert res.status_code == 422
    res = client.post("/claims/KV-2026-000001/return", json={"reason": "Blurry photo"}, headers=tok["mao"])
    assert res.status_code == 200 and res.json()["status"] == "returned_to_vaa"


def test_flagged_requires_note_and_finality(case) -> None:
    client, tok = case
    assert client.post("/claims/KV-2026-000002/verify", json={}, headers=tok["mao"]).status_code == 422
    res = client.post("/claims/KV-2026-000002/verify", json={"note": "Checked duplicate"}, headers=tok["mao"])
    assert res.status_code == 200 and res.json()["status"] == "verified"
    from app.db import ClaimEvent, engine

    with Session(engine) as db:
        event = db.query(ClaimEvent).filter(ClaimEvent.claim_id == "KV-2026-000002").order_by(ClaimEvent.id.desc()).first()
        assert event is not None and event.from_status == "mao_review" and event.to_status == "verified"
    # AT-2: decision on non mao_review refused
    assert client.post("/claims/KV-2026-000002/reject", json={"reason": "x"}, headers=tok["mao"]).status_code == 409


def test_same_user_forward_and_verify_refused(case) -> None:
    client, tok = case
    res = client.post("/claims/KV-2026-000003/verify", json={"note": "n"}, headers=tok["mao"])
    assert res.status_code == 409


def test_no_map_reviewable_with_note(case) -> None:
    client, tok = case
    data = client.get("/mao/claims/KV-2026-000001", headers=tok["mao"]).json()
    assert data["parcel"]["result"] == "no_map"
    res = client.post("/claims/KV-2026-000001/verify", json={}, headers=tok["mao"])
    assert res.status_code == 422  # no_map != inside needs note
    res = client.post("/claims/KV-2026-000001/verify", json={"note": "land records unavailable"}, headers=tok["mao"])
    assert res.status_code == 200


def test_admin_overview_returns_waiting_counts(case) -> None:
    client, tok = case
    response = client.get("/admin/overview", headers=tok["admin"])
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["waiting_48h"] == 0
    assert data["escalations"] == 0


def test_mao_coverage_request_is_visible_to_admin(case) -> None:
    client, tok = case
    create = client.post(
        "/mao/coverage",
        headers=tok["mao"],
        json={"note": "Please review village assignments"},
    )
    assert create.status_code == 200, create.text
    requests = client.get(
        "/admin/registry/coverage/requests",
        headers=tok["admin"],
    )
    assert requests.status_code == 200, requests.text
    rows = requests.json()
    assert any(
        row["reason"] == "Please review village assignments" and row["state"] == "pending"
        for row in rows
    )


def test_admin_audit_and_workload(case) -> None:
    client, tok = case
    client.get("/mao/claims/KV-2026-000001", headers=tok["mao"])
    audit = client.get("/admin/audit?claim_id=KV-2026-000001", headers=tok["admin"]).json()
    assert any(a["action"] == "view_claim" for a in audit)
    workload = client.get("/mao/workload", headers=tok["mao"])
    assert workload.status_code == 200
    assert "by_vaa" in workload.json() and "totals" in workload.json()
