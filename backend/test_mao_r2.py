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
        from app.db import ParcelCheck
        db.add(ParcelCheck(claim_id=claims["low"].id, result="inside", source="official"))
        db.add(
            Evidence(
                claim_id=claims["low"].id,
                path="sqlite:low/0",
                latitude=17.38,
                longitude=78.48,
                taken_at=datetime.combine(date.today(), datetime.min.time()),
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
    from app.db import engine,Verification
    with Session(engine) as db:
        db.add(Verification(claim_id="KV-2026-000104",fingerprint="saved",result_json="{}"))
        db.commit()
    res = client.post("/claims/KV-2026-000104/forward", json={"note": "forwarding","evidence_confirmed":True,"survey_confirmed":True}, headers=tok["vaa"])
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


def test_dashboard_scope_filters_and_point_counts(case):
    from app.db import Claim, FieldPin, Transition, User, engine
    client, tok, _ = case
    with Session(engine) as db:
        for offset, coords in enumerate([(17.38, 78.48), (0, 0), (17.385, 78.485)]):
            db.add(FieldPin(claim_id=f"KV-2026-00010{offset}", latitude=coords[0],
                            longitude=coords[1], captured=datetime.now(UTC)))
        db.get(Claim, "KV-2026-000104").assigned_vaa_id = None
        db.add(Transition(claim_id="KV-2026-000100", status="mao_review",
                          actor_id=db.query(User).filter_by(username="r2vaa").one().id,
                          timestamp=datetime.now(UTC) - timedelta(hours=50)))
        db.commit()
    for path in ("overview", "register", "map"):
        url = "/mao/" + path
        assert client.get(url, headers=tok["vaa"]).status_code == 403
        assert client.get(url, headers=tok["other"]).json()["stats"]["total"] == 1
        res = client.get(url, headers=tok["mao"])
        assert res.status_code == 200, res.text
        assert res.headers["cache-control"] == "no-store"
        assert "KV-2026-000103" not in res.text
        stats = res.json()["stats"]
        assert (stats["total"], stats["farmers"], stats["mao_review"]) == (6, 1, 5)
        assert stats["mapped"] == 2 and stats["unresolved"] == 4
        assert stats["invalid"] == 1 and stats["missing"] == 3
        assert stats["unassigned"] == 1 and stats["waiting"] == 1
    def register(params):
        return client.get("/mao/register", params=params, headers=tok["mao"]).json()["items"]
    assert len(register({"location": "unresolved"})) == 4
    assert len(register({"owner": 0})) == 1
    assert len(register({"q": "42", "crop": "Rice", "status": "mao_review"})) == 4
    assert register({"waiting": True})[0]["hours"] >= 50
    assert not register({"mandal": "M2"})
    assert not register({"q": "%"})
    assert client.get("/mao/map?from_date=2026-03-02&to_date=2026-03-01", headers=tok["mao"]).status_code == 422


def test_scoped_boundaries_and_conflicting_pin(case):
    from app.db import FieldPin, engine
    from app.parcels import small_polygon
    client, tok, _ = case
    def upload(code):
        result = client.post("/admin/villages/rampur/boundary", headers=tok["admin"],
                             json={"mandal_lgd": code, "geojson": small_polygon(17.38, 78.48)})
        assert result.status_code == 200, result.text
    def snapshot():
        return client.get("/mao/map", headers=tok["mao"]).json()
    upload("M2")
    assert not snapshot()["villages"][0]["geometry"]
    upload("M1")
    assert snapshot()["villages"][0]["geometry"]
    with Session(engine) as db:
        db.add(FieldPin(claim_id="KV-2026-000100", latitude=18, longitude=79, captured=datetime.now(UTC)))
        db.commit()
    assert snapshot()["stats"]["conflict"] == 1
    assert any(a["kind"]=="gps" for a in client.get("/operations/alerts",headers=tok["mao"]).json())
    assert not snapshot()["points"]


def test_dashboard_rechecks_assignment_and_active_status(case):
    from app.db import User, engine
    client, tok, _ = case
    with Session(engine) as db:
        officer = db.query(User).filter_by(username="r2mao").one()
        officer.scope_codes = None
        db.commit()
        for path in ("map", "overview", "register"):
            res = client.get("/mao/" + path, headers=tok["mao"])
            assert res.json()["stats"]["total"] == 0
            assert not res.json()["options"]["villages"]
        officer.active = False
        db.commit()
        assert client.get("/mao/overview", headers=tok["mao"]).status_code == 401
