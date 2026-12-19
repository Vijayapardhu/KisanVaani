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
