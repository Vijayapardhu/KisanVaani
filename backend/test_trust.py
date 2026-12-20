from test_mao import case, _token
from sqlalchemy.orm import Session
from datetime import datetime, UTC, timedelta

cid = "KV-2026-000001"


def test_legacy(case):
    c, t = case
    for url in ("/officer/claims", "/officer/summary", "/claims/KV-2026-000004"):
        assert c.get(url, headers=t["vaa"]).status_code == 403
    assert c.get("/claims/" + cid, headers=t["vaa"]).status_code == 200
    assert (
        c.post(
            "/claims/" + cid + "/status", headers=t["vaa"], json={"status": "verified"}
        ).status_code
        == 403
    )


def test_deadline(case):
    from app.db import Claim, engine
    from app.notify import deadline_at

    c, t = case
    with Session(engine) as db:
        due = deadline_at(db.get(Claim, cid))
        for url, key, role in [
            ("/claims/", "deadline", "farmer"),
            ("/mao/claims/", "deadline_at", "mao"),
        ]:
            assert (
                datetime.fromisoformat(c.get(url + cid, headers=t[role]).json()[key])
                == due
            )


def test_manual(case):
    from app.db import engine, ClaimFlag

    c, t = case
    with Session(engine) as db:
        db.add(
            ClaimFlag(claim_id="KV-2026-000002", flag_type="vaa_concern", value="check")
        )
        db.commit()
    assert (
        len(c.get("/mao/claims/KV-2026-000002", headers=t["mao"]).json()["flags"]) >= 2
    )


def test_unsigned(case, monkeypatch):
    from test_meta import configure, payload

    configure(monkeypatch)
    assert case[0].post("/webhook/meta", json=payload([])).status_code == 403


def test_empty(case):
    from app.db import User, engine

    c, t = case
    with Session(engine) as db:
        db.query(User).update({User.scope_codes: None})
        db.commit()
    assert c.get("/mao/claims", headers=t["mao"]).json() == []
    assert c.get("/mao/counters", headers=t["mao"]).json()["mao_review"] == 0
    assert c.get("/mao/claims/" + cid, headers=t["mao"]).status_code == 403


def test_geo(case):
    from app.geography import assign_geography, load
    from app.db import engine, Claim, Village

    c, t = case
    with Session(engine) as db:
        load(db)
        a = db.get(Claim, cid)
        a.village = " River Bend! "
        assert assign_geography(db, a)
        assert a.village_lgd == "DEMO-V-001"
        a.village = "unknown"
        assert not assign_geography(db, a)
        db.query(Village).update({Village.name: "unknown"})
        assert not assign_geography(db, a)
        db.commit()
    for role, code in [("admin", 200), ("vaa", 403)]:
        assert c.get("/admin/unmapped-claims", headers=t[role]).status_code == code
        assert (
            c.post(
                "/admin/claims/" + cid + "/geography",
                headers=t[role],
                json={"village_lgd": "DEMO-V-001"},
            ).status_code
            == code
        )


def test_actions(case):
    from app.db import engine, Claim, Status, Notification
    from app.notify import scan_deadlines

    c, t = case
    with Session(engine) as db:
        a = db.get(Claim, cid)
        a.status = Status.submitted
        a.deadline_at = datetime.now(UTC).replace(tzinfo=None)
        db.commit()
        scan_deadlines(db)
        scan_deadlines(db)
        assert (
            db.query(Notification)
            .filter_by(claim_id=cid, kind="deadline_approaching")
            .count()
            == 1
        )
    for path in ["counters", "activity"]:
        for role, code in [("vaa", 200), ("mao", 403)]:
            assert c.get("/vaa/" + path, headers=t[role]).status_code == code
    for action, data in [
        ("start", {}),
        ("request-info", {"message": "More"}),
        ("flag", {"reason": "Check crop"}),
    ]:
        for role, code in [("mao", 403), ("vaa", 200)]:
            assert (
                c.post(
                    "/vaa/claims/" + cid + "/" + action, headers=t[role], json=data
                ).status_code
                == code
            )
    assert (
        c.post("/claims/" + cid + "/forward", headers=t["vaa"], json={}).status_code
        == 422
    )
    assert (
        c.post(
            "/claims/" + cid + "/forward",
            headers=t["vaa"],
            json=dict(evidence_confirmed=True, survey_confirmed=True),
        ).status_code
        == 409
    )


def test_sla(case):
    from app.sla import scan_sla
    from app.db import engine, Escalation, Claim, Status

    with Session(engine) as db:
        db.get(Claim, cid).status = Status.submitted
        for i in range(2):
            scan_sla(db, datetime.now(UTC) + timedelta(hours=26))
        assert db.query(Escalation).count() == 4
        assert db.query(Escalation).filter_by(level=1).count() == 1


def test_chain(case):
    from app.db import ClaimEvent, engine

    c, t = case
    for key in (cid, "KV-2026-000003"):
        c.post("/claims/" + key + "/return", headers=t["mao"], json={"reason": "check"})

    def check(role="admin", key=cid):
        return c.get("/admin/claims/" + key + "/verify-chain", headers=t[role])

    assert check("mao").status_code == 403
    assert check().json()["events"] == 1
    with Session(engine) as db:
        db.query(ClaimEvent).filter_by(claim_id=cid).update({"reason": "changed"})
        db.commit()
    assert check().json()["first_bad_event_id"] == 1
    assert check(key="KV-2026-000003").json()["ok"]


def test_command(case):
    from app.command import clusters

    c, t = case
    rows = [
        dict(
            id=str(i),
            lat=16,
            lon=81 + i * 0.001,
            farmer=i % 3,
            damage="flood",
            village="v",
            at="2026",
            agrees=True,
        )
        for i in range(5)
    ]
    assert len(clusters(rows)) == 1
    for change in [dict(lon=85), dict(damage="hail")]:
        assert not clusters(rows[:-1] + [dict(rows[-1], **change)])
    assert not clusters([dict(r, farmer=1) for r in rows])
    for path in ["summary", "map", "clusters", "sla"]:
        for role, code in [("admin", 200), ("mao", 403)]:
            assert c.get("/command/" + path, headers=t[role]).status_code == code


def test_insurers(case):
    from app.db import engine, User, Claim, Role

    c, t = case
    with Session(engine) as db:
        db.query(Claim).update({"district_lgd": "D"})
        for org in ["alpha", "beta"]:
            u = User(
                role=Role.insurer_assessor, username=org, password_hash=b"x", org_id=org
            )
            db.add(u)
            db.flush()
            t[org] = _token(u)
        db.commit()
    for role, code in [("alpha", 403), ("admin", 200)]:
        assert (
            c.post(
                "/admin/insurer-assignments",
                headers=t[role],
                json=dict(org_id="alpha", district_lgd="D"),
            ).status_code
            == code
        )
    url = "/insurer/claims/" + cid
    assert c.get(url, headers=t["alpha"]).status_code == 403
    assert (
        c.post(
            "/claims/" + cid + "/verify", json={"note": "checked"}, headers=t["mao"]
        ).status_code
        == 200
    )
    assert c.get("/insurer/claims", headers=t["beta"]).json() == []
    for role, code in [("beta", 403), ("alpha", 200)]:
        assert c.get(url, headers=t[role]).status_code == code
        assert (
            c.post(
                url + "/assess",
                headers=t[role],
                json=dict(loss_percent=30, notes="checked", decision="approve"),
            ).status_code
            == code
        )


def test_demo(case, monkeypatch):
    from seed_demo import seed
    import pytest
    from app.db import engine, Base, Claim
    from app.command import detect
    from app.db import User, Role

    with pytest.raises(RuntimeError):
        seed()
    monkeypatch.setenv("DEMO_MODE", "1")
    with pytest.raises(RuntimeError):
        seed()
    Base.metadata.drop_all(engine)
    for role in Role:
        monkeypatch.setenv(role.name.upper() + "_PASSWORD", "test-only-generated")
    seed()
    seed()
    with Session(engine) as db:
        assert db.query(Claim).count() == 60
        dao = db.query(User).filter_by(role=Role.dao).one()
        assert detect(db, dao)[0]["count"] == 8
        token = _token(dao)
        c, t = case
        data = {"cluster_id": detect(db, dao)[0]["id"]}
        assert (
            c.post(
                "/command/alerts",
                headers=_token(db.query(User).filter_by(role=Role.farmer).first()),
                json=data,
            ).status_code
            == 403
        )
        assert c.post("/command/alerts", headers=token, json=data).status_code == 200
        assert c.post("/command/alerts", headers=token, json=data).status_code == 409
        for name, visible in [("mao1", True), ("mao2", False)]:
            headers = _token(db.query(User).filter_by(username=name).one())
            assert (
                any(
                    n["kind"] == "calamity"
                    for n in c.get("/notifications", headers=headers).json()
                )
                == visible
            )
        insurer = _token(db.query(User).filter_by(role=Role.insurer_assessor).one())
        detail = c.get("/insurer/claims/KV-2026-000009", headers=insurer).json()
        assert detail["phone"] == "masked"
        url = "/insurer/claims/KV-2026-000009/photos/" + str(detail["photos"][0]["id"])
        assert c.get(url, headers=insurer).status_code == 200
        assert c.get(url, headers=token).status_code == 403
        assert (
            c.post(
                "/insurer/claims/KV-2026-000009/assess",
                headers=insurer,
                json={"loss_percent": 25, "decision": "reject", "notes": " "},
            ).status_code
            == 422
        )
        dao.scope_codes = '["elsewhere"]'
        db.commit()
        for path in ["map", "clusters", "sla"]:
            assert c.get("/command/" + path, headers=token).json() == []
        assert c.get("/command/summary", headers=token).json()["by_status"] == {}


def test_village_alerts(case):
    from app.db import engine, User, Claim, Notification, Role, Status, Audit
    from app.notify import notify_vaas

    c, t = case
    with Session(engine) as db:
        a = db.get(Claim, cid)
        a.status = Status.submitted
        db.add(
            User(
                username="outside",
                password_hash=b"x",
                role=Role.vaa,
                scope_codes='["M2"]',
            )
        )
        db.commit()
        assert len(notify_vaas(db, a, "new_claim", cid)) == 1
        db.commit()
        assert c.get("/vaa/claims/KV-2026-000004", headers=t["vaa"]).status_code == 403
        assert db.query(Audit).filter_by(action="scope_denied").count()
        assert (
            c.post(
                "/claims/KV-2026-000004/forward", headers=t["vaa"], json={}
            ).status_code
            == 403
        )
        assert c.get("/vaa/counters", headers=t["vaa"]).json()["by_status"] == {
            "submitted": 1
        }
        db.query(User).filter_by(role=Role.vaa).update({"scope_codes": "[]"})
        db.commit()
        assert not c.get("/vaa/claims", headers=t["vaa"]).json()["items"]


def test_geo_bounds(case):
    from app.geography import validate_boundary, load, lookup, apply
    from app.parcels import small_polygon
    from app.db import engine, Claim
    from fastapi import HTTPException
    import pytest

    with Session(engine) as db:
        load(db)
        v = lookup(db, "DEMO-V-001")
        a = db.get(Claim, cid)
        apply(a, v)
        validate_boundary(db, a, small_polygon(v.latitude, v.longitude, 25))
        for delta, size in [(1, 25), (0, 400)]:
            with pytest.raises(HTTPException):
                validate_boundary(
                    db, a, small_polygon(v.latitude + delta, v.longitude, size)
                )


def test_satellite():
    from app.satellite import evaluate
    from datetime import date

    day = date(2026, 6, 11)
    scenes = [
        ("older", date(2026, 6, 2)),
        ("cloud", date(2026, 6, 10)),
        ("later", date(2026, 6, 15)),
    ]
    for drop, status in [(0.18, "consistent"), (0.10, "not_consistent")]:
        r = evaluate(
            day,
            lambda: scenes,
            lambda x: {"older": 0.7, "cloud": None, "later": 0.7 - drop}[x],
        )
        assert r["result"] == status and r["before"] == "2026-06-02"
    assert evaluate(day, lambda: [], lambda x: None)["result"] == "no_clear_scene"
    assert evaluate(day, lambda: 1 / 0, lambda x: None)["result"] == "unavailable"


def test_satellite_storage(case, monkeypatch):
    from app import satellite
    from app.db import engine, Evidence, ClaimFlag, SatelliteCheck

    with Session(engine) as db:
        db.add(
            Evidence(
                claim_id=cid,
                path="demo",
                latitude=16,
                longitude=81,
                taken_at=datetime.now(),
                phash="abc",
                label="flood",
                confidence=0.7,
            )
        )
        db.commit()
        for status in ["not_consistent", "unavailable"]:
            monkeypatch.setattr(
                satellite, "fetch", lambda *args: dict(result=status, scenes="[]")
            )
            satellite.check(cid)
            assert db.get(SatelliteCheck, cid).result == status
            assert db.query(ClaimFlag).filter_by(
                flag_type="satellite_no_drop"
            ).count() == int(status == "not_consistent")


def test_demo_flow(monkeypatch):
    from app.db import engine, Role, User, Escalation
    from app.main import app
    from fastapi.testclient import TestClient
    from seed_demo import seed

    monkeypatch.setenv("DEMO_MODE", "1")
    for role in Role:
        monkeypatch.setenv(role.name.upper() + "_PASSWORD", "generated-test-only")
    seed()
    c = TestClient(app)
    with Session(engine) as db:
        assert db.query(Escalation).count() == 3
        assert db.query(User).filter_by(role=Role.dao).one().scope_type == "district"
        t = {u.username: _token(u) for u in db.query(User) if u.active}
        path = "/vaa/claims/" + cid
        assert c.post(path + "/start", headers=t["vaa1"]).status_code == 200
        assert c.post(path + "/start", headers=t["vaa1"]).status_code == 409
        assert (
            c.post(
                path + "/request-info", headers=t["vaa2"], json={"message": "check"}
            ).status_code
            == 403
        )
        assert (
            c.post(
                path + "/request-info", headers=t["vaa1"], json={"message": "check"}
            ).status_code
            == 200
        )
        assert c.get("/claims/" + cid, headers=t["farmer1"]).json()["requests"] == [
            "check"
        ]
        assert (
            c.get(path, headers=t["vaa1"]).json()["timeline"][-1]["note"]
            == "info_requested"
        )
        assert (
            c.post(
                path + "/forward",
                headers=t["vaa1"],
                json={
                    "client_id": "demo-0001",
                    "survey_confirmed": True,
                    "evidence_confirmed": True,
                },
            ).status_code
            == 200
        )
        assert (
            c.post(
                "/claims/" + cid + "/verify",
                headers=t["mao1"],
                json={"note": "reviewed"},
            ).json()["status"]
            == "insurer_assessment"
        )
        assert (
            c.post(
                "/insurer/claims/" + cid + "/assess",
                headers=t["insurer_assessor"],
                json={"loss_percent": 40, "decision": "approve", "notes": "demo"},
            ).status_code
            == 200
        )
        assert c.get(
            "/admin/claims/" + cid + "/verify-chain", headers=t["admin"]
        ).json()["ok"]
        detail = c.get("/admin/claims/" + cid, headers=t["admin"]).json()
        assert detail["chain"]["ok"] and detail["chain"]["events"] > 0
        assert detail["evidence"][0]["label"] == "flood"
        assert detail["flags"][0]["flag_type"] == "weather"
