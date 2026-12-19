from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


def _token(user) -> dict[str, str]:
    from app.auth import issue

    return {"Authorization": "Bearer " + issue(user).access_token}


@pytest.fixture
def case() -> tuple[TestClient, dict[str, dict[str, str]], dict]:
    from app.db import Claim, Role, Status, User, engine
    from app.main import app

    now = datetime.now(UTC).replace(tzinfo=None)
    with Session(engine) as db:
        users = {
            "farmer": User(username="r3farmer", role=Role.farmer, password_hash=b"x"),
            "vaa1": User(username="r3vaa1", role=Role.vaa, password_hash=b"x", name="VAA One", scope_codes='["M1"]'),
            "vaa2": User(username="r3vaa2", role=Role.vaa, password_hash=b"x", name="VAA Two", scope_codes='["M1"]'),
            "vaa3": User(username="r3vaa3", role=Role.vaa, password_hash=b"x", name="VAA Other", scope_codes='["M2"]'),
            "mao": User(username="r3mao", role=Role.mao, password_hash=b"x", name="MAO One", scope_type="mandal", scope_codes='["M1"]'),
            "admin": User(username="r3admin", role=Role.admin, password_hash=b"x"),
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
            forwarded_by_id=users["vaa1"].id,
            assigned_vaa_id=users["vaa1"].id,
            reported_at=now - timedelta(hours=1),
            deadline_at=now + timedelta(hours=24),
            created_at=now - timedelta(hours=1),
        )
        claims = [
            Claim(id="KV-2026-000200", status=Status.mao_review, **base),
            Claim(id="KV-2026-000201", status=Status.verified, **{**base, "crop": "Cotton", "damage_type": "pest"}),
            Claim(id="KV-2026-000202", status=Status.mao_review, **{**base, "mandal_lgd": "M2", "village": "Other"}),
        ]
        db.add_all(claims)
        db.commit()
        return TestClient(app), {k: _token(v) for k, v in users.items()}, {"range": (date.today() - timedelta(days=30), date.today() + timedelta(days=1))}


def test_report_scoped_and_aggregated(case) -> None:
    client, tok, ctx = case
    frm, to = ctx["range"]
    res = client.get(f"/mao/reports/summary?from_date={frm}&to_date={to}", headers=tok["mao"])
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 2
    assert data["by_status"] == {"mao_review": 1, "verified": 1}
    assert data["by_crop"] == {"Rice": 1, "Cotton": 1}
    assert "Other" not in data["by_village"]


def test_report_csv_and_pdf_export(case) -> None:
    client, tok, ctx = case
    frm, to = ctx["range"]
    csv_res = client.get(f"/mao/reports/summary.csv?from_date={frm}&to_date={to}", headers=tok["mao"])
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "KV-2026-000200" in csv_res.text and "KV-2026-000202" not in csv_res.text
    pdf_res = client.get(f"/mao/reports/summary.pdf?from_date={frm}&to_date={to}", headers=tok["mao"])
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"].startswith("application/pdf")
    assert pdf_res.content.startswith(b"%PDF")


def test_vaas_list_scoped(case) -> None:
    client, tok, _ = case
    vaas = client.get("/mao/vaas", headers=tok["mao"]).json()
    ids = {v["username"] for v in vaas}
    assert ids == {"r3vaa1", "r3vaa2"}


def test_reassign_rules(case) -> None:
    from app.db import Claim, ClaimEvent, Notification, User, engine

    client, tok, _ = case
    with Session(engine) as db:
        vaa2 = db.query(User).filter(User.username == "r3vaa2").one()
        vaa3 = db.query(User).filter(User.username == "r3vaa3").one()
        farmer = db.query(User).filter(User.username == "r3farmer").one()
        vaa2_id, vaa3_id, farmer_id = vaa2.id, vaa3.id, farmer.id

    # reason required
    assert client.post("/claims/KV-2026-000200/reassign", json={"vaa_id": vaa2_id, "reason": " "}, headers=tok["mao"]).status_code == 422
    # target VAA outside mandal
    assert client.post("/claims/KV-2026-000200/reassign", json={"vaa_id": vaa3_id, "reason": "workload"}, headers=tok["mao"]).status_code == 403
    # target not a VAA
    assert client.post("/claims/KV-2026-000200/reassign", json={"vaa_id": farmer_id, "reason": "workload"}, headers=tok["mao"]).status_code == 422
    # out of scope claim
    assert client.post("/claims/KV-2026-000202/reassign", json={"vaa_id": vaa2_id, "reason": "workload"}, headers=tok["mao"]).status_code == 403
    # success
    res = client.post("/claims/KV-2026-000200/reassign", json={"vaa_id": vaa2_id, "reason": "Rebalancing workload"}, headers=tok["mao"])
    assert res.status_code == 200
    assert res.json()["assigned_vaa_id"] == vaa2_id
    with Session(engine) as db:
        claim = db.get(Claim, "KV-2026-000200")
        assert claim is not None and claim.assigned_vaa_id == vaa2_id
        assert db.query(ClaimEvent).filter(ClaimEvent.claim_id == claim.id, ClaimEvent.note.like("Reassigned%")).count() == 1
        assert db.query(Notification).filter(Notification.user_id == vaa2_id, Notification.kind == "claim_assigned").count() == 1
    vaa_notes = client.get("/notifications", headers=tok["vaa2"]).json()
    assert any(n["kind"] == "claim_assigned" for n in vaa_notes)
