from test_mao import case, _token
from sqlalchemy.orm import Session
from datetime import datetime, UTC, timedelta

cid="KV-2026-000001"

def test_legacy(case):
 c,t=case
 for url in ("/officer/claims","/officer/summary","/claims/KV-2026-000004"):
    assert c.get(url,headers=t["vaa"]).status_code==403
 assert c.get("/claims/"+cid,headers=t["vaa"]).status_code==200
 assert c.post("/claims/"+cid+"/status",headers=t["vaa"],json={"status":"verified"}).status_code==403

def test_deadline(case):
 from app.db import Claim,engine
 from app.notify import deadline_at
 c,t=case
 with Session(engine) as db:
    due=deadline_at(db.get(Claim,cid))
    for url,key,role in [("/claims/","deadline","farmer"),("/mao/claims/","deadline_at","mao")]:
        assert datetime.fromisoformat(c.get(url+cid,headers=t[role]).json()[key])==due

def test_manual(case):
 from app.db import engine,ClaimFlag
 c,t=case
 with Session(engine) as db:
    db.add(ClaimFlag(claim_id="KV-2026-000002",flag_type="vaa_concern",value="check"))
    db.commit()
 assert len(c.get("/mao/claims/KV-2026-000002",headers=t["mao"]).json()["flags"])>=2

def test_unsigned(case,monkeypatch):
 from test_meta import configure,payload
 configure(monkeypatch)
 assert case[0].post("/webhook/meta",json=payload([])).status_code==403

def test_empty(case):
 from app.db import User,engine
 c,t=case
 with Session(engine) as db:
    db.query(User).update({User.scope_codes:None})
    db.commit()
 assert c.get("/mao/claims",headers=t["mao"]).json()==[]
 assert c.get("/mao/counters",headers=t["mao"]).json()["mao_review"]==0
 assert c.get("/mao/claims/"+cid,headers=t["mao"]).status_code==403


def test_geo(case):
 from app.geography import assign_geography,load
 from app.db import engine,Claim,Village
 c,t=case
 with Session(engine) as db:
    load(db)
    a=db.get(Claim,cid)
    a.village=" River Bend! "
    assert assign_geography(db,a)
    assert a.village_lgd=="DEMO-V-001"
    a.village="unknown"
    assert not assign_geography(db,a)
    db.query(Village).update({Village.name:"unknown"})
    assert not assign_geography(db,a)
    db.commit()
 for role,code in [("admin",200),("vaa",403)]:
    assert c.get("/admin/unmapped-claims",headers=t[role]).status_code==code
    assert c.post("/admin/claims/"+cid+"/geography",headers=t[role],json={"village_lgd":"DEMO-V-001"}).status_code==code

def test_actions(case):
 from app.db import engine,Claim,Status,Notification
 from app.notify import scan_deadlines
 c,t=case
 with Session(engine) as db:
    a=db.get(Claim,cid)
    a.status=Status.submitted
    a.deadline_at=datetime.now(UTC).replace(tzinfo=None)
    db.commit()
    scan_deadlines(db)
    scan_deadlines(db)
    assert db.query(Notification).filter_by(claim_id=cid,kind="deadline_approaching").count()==1
 for path in ["counters","activity"]:
    for role,code in [("vaa",200),("mao",403)]:
        assert c.get("/vaa/"+path,headers=t[role]).status_code==code
 for action,data in [("start",{}),("request-info",{"message":"More"}),("flag",{"reason":"Check crop"})]:
    for role,code in [("mao",403),("vaa",200)]:
        assert c.post("/vaa/claims/"+cid+"/"+action,headers=t[role],json=data).status_code==code
 assert c.post("/claims/"+cid+"/forward",headers=t["vaa"],json={}).status_code==422
 assert c.post("/claims/"+cid+"/forward",headers=t["vaa"],json=dict(evidence_confirmed=True,survey_confirmed=True)).status_code==409

def test_sla(case):
 from app.sla import scan_sla
 from app.db import engine,Escalation,Claim,Status
 with Session(engine) as db:
    db.get(Claim,cid).status=Status.submitted
    for i in range(2):scan_sla(db,datetime.now(UTC)+timedelta(hours=26))
    assert db.query(Escalation).count()==4
    assert db.query(Escalation).filter_by(level=1).count()==1

def test_chain(case):
 from app.db import ClaimEvent,engine
 c,t=case
 for key in (cid,"KV-2026-000003"):
    c.post("/claims/"+key+"/return",headers=t["mao"],json={"reason":"check"})
 def check(role="admin",key=cid):return c.get("/admin/claims/"+key+"/verify-chain",headers=t[role])
 assert check("mao").status_code==403
 assert check().json()["events"]==1
 with Session(engine) as db:
    db.query(ClaimEvent).filter_by(claim_id=cid).update({"reason":"changed"})
    db.commit()
 assert check().json()["first_bad_event_id"]==1
 assert check(key="KV-2026-000003").json()["ok"]

def test_command(case):
 from app.command import clusters
 c,t=case
 rows=[dict(id=str(i),lat=16,lon=81+i*.001,farmer=i%3,damage="flood",village="v",at="2026",agrees=True) for i in range(5)]
 assert len(clusters(rows))==1
 for change in [dict(lon=85),dict(damage="hail")]:
    assert not clusters(rows[:-1]+[dict(rows[-1],**change)])
 assert not clusters([dict(r,farmer=1) for r in rows])
 for path in ["summary","map","clusters","sla"]:
    for role,code in [("admin",200),("mao",403)]:
        assert c.get("/command/"+path,headers=t[role]).status_code==code

def test_insurers(case):
 from app.db import engine,User,Claim,Role
 c,t=case
 with Session(engine) as db:
    db.query(Claim).update({"district_lgd":"D"})
    for org in ["alpha","beta"]:
        u=User(role=Role.insurer_assessor,username=org,password_hash=b"x",org_id=org)
        db.add(u)
        db.flush()
        t[org]=_token(u)
    db.commit()
 for role,code in [("alpha",403),("admin",200)]:
    assert c.post("/admin/insurer-assignments",headers=t[role],json=dict(org_id="alpha",district_lgd="D")).status_code==code
 url="/insurer/claims/"+cid
 assert c.get(url,headers=t["alpha"]).status_code==403
 assert c.post("/claims/"+cid+"/verify",json={"note":"checked"},headers=t["mao"]).status_code==200
 assert c.get("/insurer/claims",headers=t["beta"]).json()==[]
 for role,code in [("beta",403),("alpha",200)]:
    assert c.get(url,headers=t[role]).status_code==code
    assert c.post(url+"/assess",headers=t[role],json=dict(loss_percent=30,notes="checked",decision="approve")).status_code==code


def test_demo(case,monkeypatch):
 from seed_demo import seed
 import pytest
 from app.db import engine,Base,Claim
 from app.command import detect
 from app.db import User,Role
 with pytest.raises(RuntimeError):seed()
 monkeypatch.setenv("DEMO_MODE","1")
 with pytest.raises(RuntimeError):seed()
 Base.metadata.drop_all(engine)
 for role in Role:monkeypatch.setenv(role.name.upper()+"_PASSWORD","test-only-generated")
 seed()
 seed()
 with Session(engine) as db:
    assert db.query(Claim).count()==60
    dao=db.query(User).filter_by(role=Role.dao).one()
    assert detect(db,dao)[0]["count"]==8
    token=_token(dao)
    c,t=case
    data={"cluster_id":detect(db,dao)[0]["id"]}
    assert c.post("/command/alerts",headers=_token(db.query(User).filter_by(role=Role.farmer).first()),json=data).status_code==403
    assert c.post("/command/alerts",headers=token,json=data).status_code==200
    assert c.post("/command/alerts",headers=token,json=data).status_code==409
    dao.scope_codes='["elsewhere"]'
    db.commit()
    for path in ["map","clusters","sla"]:assert c.get("/command/"+path,headers=token).json()==[]
    assert c.get("/command/summary",headers=token).json()["by_status"]=={}
