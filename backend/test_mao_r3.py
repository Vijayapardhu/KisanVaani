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


def test_tasks_follow_assignment_and_protect_media(case):
    import base64
    import io
    from PIL import Image
    from app.db import Claim, engine

    client,tok,_=case
    def post(path,role,body):
        return client.post(path,headers=tok[role],json=body)

    cid="KV-2026-000200"
    path=f"/mao/claims/{cid}/tasks"
    team=client.get("/mao/vaas",headers=tok["mao"]).json()
    first,second=team
    assert first["open"]==1 and second["open"]==0
    body={"kind":"visit","due":str(date.today()+timedelta(days=1)),
          "expected_owner":first["id"],"reason":"Check crop"}
    assert post(path,"vaa1",body).status_code==403
    assert post(path.replace("200","202"),"mao",body).status_code==404
    assigned=post(path,"mao",body)
    assert assigned.status_code==200,assigned.text
    assert post(path,"mao",body).status_code==409
    assert client.get("/mao/map?work=visit",headers=tok["mao"]).json()["stats"]["total"]==1
    task_url=f"/field-tasks/{assigned.json()['id']}"
    assert len(client.get("/field-tasks",headers=tok["vaa1"]).json())==1
    move={"vaa_id":second["id"],"reason":"Balance field visits","expected_owner":first["id"]}
    assert post(f"/claims/{cid}/reassign","mao",move).status_code==200
    assert post(f"/claims/{cid}/reassign","mao",move).status_code==409
    assert not client.get("/field-tasks",headers=tok["vaa1"]).json()
    assert not client.get("/field-tasks",headers=tok["vaa3"]).json()
    observation={"observations":"Field observed in person"}
    assert post(task_url+"/complete","vaa1",observation).status_code==404
    assert post(task_url+"/complete","vaa2",{**observation,"evidence":[999]}).status_code==422
    image=io.BytesIO()
    Image.new("RGB",(32,32)).save(image,"JPEG")
    observation["photo"]=base64.b64encode(image.getvalue()).decode()
    assert post(task_url+"/complete","vaa2",observation).status_code==200
    assert post(task_url+"/complete","vaa2",observation).status_code==409
    assert client.get(task_url+"/photo",headers=tok["vaa1"]).status_code==404
    assert client.get(task_url+"/photo",headers=tok["mao"]).content.startswith(bytes([255,216]))
    assert post(task_url+"/review","mao",{"note":"Checked observation"}).status_code==200
    assert post(task_url+"/review","mao",{"note":"Duplicate"}).status_code==409
    assert client.get("/mao/register?work=visit",headers=tok["mao"]).json()["stats"]["total"]==0
    with Session(engine) as db:
        c=db.get(Claim,cid)
        assert c.status.value=="mao_review" and c.forwarded_by_id==first["id"]


def test_farmer_alerts_reports_and_audit(case):
    from app.db import Audit,Claim,Status,Transition,engine
    client,tok,_=case
    def get(path,role="mao"):
        return client.get(path,headers=tok[role])
    farmers=get("/mao/farmers").json()
    assert len(farmers)==1 and farmers[0]["total"]==2
    assert get("/mao/farmers","vaa1").status_code==403
    history=get("/mao/farmers/"+str(farmers[0]["id"]))
    assert len(history.json())==2 and "000202" not in history.text and "phone" not in history.text
    with Session(engine) as db:
        claim=db.get(Claim,"KV-2026-000200")
        for state,hours in [(Status.mao_review,120),(Status.returned_to_vaa,96),
                            (Status.mao_review,94),(Status.returned_to_vaa,90),(Status.mao_review,85)]:
            db.add(Transition(claim_id=claim.id,actor_id=claim.assigned_vaa_id,status=state,
                timestamp=datetime.now(UTC)-timedelta(hours=hours)))
        db.commit()
    alerts=get("/operations/alerts").json()
    assert {r["kind"] for r in alerts}=={"repeat","waiting"}
    assert len(get("/operations/alerts","admin").json())==1
    for _ in range(2):
        assert client.post("/operations/alerts/ack",headers=tok["mao"],json={"note":alerts[0]["key"]}).status_code==200
    assert sum(a["read"] for a in get("/operations/alerts").json())==1
    data=get("/mao/reports/summary?crop=Rice").json()
    assert data["median_hours"]==24 and data["p90_hours"]==24 and data["repeat_returns"]==1
    assert data["total"]==get("/mao/register?crop=Rice").json()["stats"]["total"]==1
    assert "Cotton" not in get("/mao/reports/summary.csv?crop=Rice").text
    assert get("/mao/reports/summary.pdf?crop=Rice").content.startswith(b"%PDF")
    with Session(engine) as db:
        assert db.query(Audit).filter(Audit.action.in_(["report_csv","report_pdf"])).count()==2
        assert db.get(Claim,"KV-2026-000200").status==Status.mao_review
