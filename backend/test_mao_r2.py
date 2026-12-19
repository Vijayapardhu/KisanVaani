from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


def _token(user) -> dict[str, str]:
    from app.auth import issue

    return {"Authorization": "Bearer " + issue(user).access_token}


@pytest.fixture
def case() -> tuple[TestClient, dict[str, dict[str, str]], dict]:
    from app.db import Claim, Evidence, Role, Status, User, Verification, engine
    from app.main import app

    now = datetime.now(UTC).replace(tzinfo=None)
    with Session(engine) as db:
        users = {
            "farmer": User(username="r2farmer", role=Role.farmer, password_hash=b"x"),
            "vaa": User(username="r2vaa", role=Role.vaa, password_hash=b"x", name="VAA One", scope_codes='["M1"]'),
            "mao": User(username="r2mao", role=Role.mao, password_hash=b"x", name="MAO One", scope_type="mandal", scope_codes='["M1"]'),
            "other": User(username="r2other", role=Role.mao, password_hash=b"x", scope_type="mandal", scope_codes='["M2"]'),
            "admin": User(username="r2admin", role=Role.admin, password_hash=b"x"),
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
            reported_at=now - timedelta(hours=5),
            deadline_at=now + timedelta(hours=10),
            created_at=now - timedelta(hours=5),
        )
        claims = {
            "low": Claim(id="KV-2026-000100", status=Status.mao_review, **base),
            "flagged": Claim(id="KV-2026-000101", status=Status.mao_review, **base),
            "nomap": Claim(id="KV-2026-000102", status=Status.mao_review, **{**base, "survey_no": ""}),
            "outside": Claim(id="KV-2026-000103", status=Status.mao_review, **{**base, "mandal_lgd": "M2"}),
            "forwardme": Claim(id="KV-2026-000104", status=Status.under_review, **{**base, "deadline_at": now + timedelta(hours=6)}),
            "returnme": Claim(id="KV-2026-000105", status=Status.mao_review, **base),
            "rejectme": Claim(id="KV-2026-000106", status=Status.mao_review, **base),
        }
        db.add_all(claims.values())
        db.flush()
        # low-risk claim: one evidence row, same coords, capture on loss date -> no flags; parcel synthetic inside.
        db.add(
            Evidence(
                claim_id=claims["low"].id,
                path="sqlite:low/0",
                latitude=17.38,
                longitude=78.48,
                taken_at=now,
                phash="1" * 16,
                label="flood",
                confidence=0.9,
                source="exif",
                accuracy_m=None,
            )
        )
        db.add(
            Verification(
                claim_id=claims["flagged"].id,
                fingerprint="x",
                result_json='{"reasons":["duplicateClaim"],"photos":[],"weather":{}}',
            )
        )
        db.commit()
        return TestClient(app), {k: _token(v) for k, v in users.items()}, {"now": now}

    from app.db import engine


def test_workload_and_counters(case) -> None:
    client, tok, _ = case
    res = client.get("/mao/workload", headers=tok["mao"])
    assert res.status_code == 200
    data = res.json()
    assert data["totals"].get("mao_review") == 5
    row = data["by_vaa"][0]
    assert row["vaa_name"] == "VAA One"
    assert row["pending"] == 5
    assert any(item["id"] == "KV-2026-000100" for item in data["nearing_deadline"])


def test_forward_notifies_scoped_mao(case) -> None:
    client, tok, _ = case
    res = client.post("/claims/KV-2026-000104/forward", json={"note": "forwarding"}, headers=tok["vaa"])
    assert res.status_code == 200
    notes = client.get("/notifications", headers=tok["mao"]).json()
    assert any(n["kind"] == "claim_in_review" and n["claim_id"] == "KV-2026-000104" for n in notes)
    other = client.get("/notifications", headers=tok["other"]).json()
    assert not any(n["claim_id"] == "KV-2026-000104" for n in other)
    nid = next(n["id"] for n in notes if n["kind"] == "claim_in_review")
    assert client.post(f"/notifications/{nid}/read", headers=tok["mao"]).status_code == 200
    assert client.get("/notifications?unread_only=true", headers=tok["mao"]).status_code == 200


def test_return_and_reject_notify(case) -> None:
    client, tok, _ = case
    assert client.post("/claims/KV-2026-000105/return", json={"reason": "Blurry photos"}, headers=tok["mao"]).status_code == 200
    vaa_notes = client.get("/notifications", headers=tok["vaa"]).json()
    assert any(n["kind"] == "claim_returned" and n["claim_id"] == "KV-2026-000105" for n in vaa_notes)
    assert client.post("/claims/KV-2026-000106/reject", json={"reason": "Not eligible"}, headers=tok["mao"]).status_code == 200
    farmer_notes = client.get("/notifications", headers=tok["farmer"]).json()
    assert any(n["kind"] == "claim_rejected" and "Not eligible" in n["message"] for n in farmer_notes)


def test_deadline_scan_deduped(case) -> None:
    from app.db import engine
    from app.notify import scan_deadlines

    client, tok, _ = case
    with Session(engine) as db:
        assert scan_deadlines(db) >= 1
        assert scan_deadlines(db) == 0
    notes = client.get("/notifications", headers=tok["mao"]).json()
    assert any(n["kind"] == "deadline_approaching" for n in notes)


def test_bulk_verify_low_risk_only(case) -> None:
    client, tok, _ = case
    res = client.post(
        "/mao/claims/bulk-verify",
        json={"claim_ids": ["KV-2026-000100", "KV-2026-000101", "KV-2026-000102", "KV-2026-000103"]},
        headers=tok["mao"],
    )
    assert res.status_code == 200
    data = res.json()
    assert data["verified"] == ["KV-2026-000100"]
    by_id = {r["id"]: r for r in data["results"]}
    assert by_id["KV-2026-000100"]["ok"] is True
    assert by_id["KV-2026-000101"]["error"] == "notLowRisk"
    assert by_id["KV-2026-000102"]["error"] == "notLowRisk"
    assert by_id["KV-2026-000103"]["error"] == "Access denied"
    detail = client.get("/mao/claims/KV-2026-000100", headers=tok["mao"]).json()
    assert detail["status"] == "verified"
    assert any("Bulk verified" in (e["note"] or "") for e in detail["timeline"])


def test_queue_low_risk_filter(case) -> None:
    client, tok, _ = case
    rows = client.get("/mao/claims?low_risk=true", headers=tok["mao"]).json()
    assert [r["id"] for r in rows] == ["KV-2026-000100"]
