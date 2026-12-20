"""Import the Kakinada LGD roster and scope the existing MAO. Run after app.seed."""
import json
import sqlite3
import sys
from pathlib import Path

# https://github.com/vanga/india-local-government-directory/tree/main/data
roster = json.loads(Path(sys.argv[2]).read_text(encoding="utf8"))
codes = [m["code"] for m in roster]
villages = [(v["code"], v["name"], m["code"], v["code"])
            for m in roster for v in m["villages"]]
if len(set(codes)) != 21 or len({v[0] for v in villages}) != 436:
    raise ValueError("Unexpected Kakinada LGD roster")
scope = json.dumps(codes, separators=(",", ":"))
with sqlite3.connect(sys.argv[1], timeout=15) as db:
    db.execute("pragma foreign_keys=on")
    db.execute("begin immediate")
    uid, = db.execute("select id from users where role='mao' and username='mao' and active=1").fetchone()
    for m in roster:
        code = m["code"]
        db.execute("""insert into mandal_registry(mandal_code,mandal_name,district,state,active)
                      values (?,?,'Kakinada','Andhra Pradesh',1) on conflict(mandal_code) do nothing""",
                   (code,m["name"]))
        if db.execute("select district,active from mandal_registry where mandal_code=?", (code,)).fetchone() != ("Kakinada",1):
            raise ValueError(code)
        lead = db.execute("""select user_id from officer_appointments where mandal_code=?
                             and active=1 and role_type='lead' and (end_date is null or end_date>=date('now'))""",(code,)).fetchall()
        if not lead:
            db.execute("""insert into officer_appointments(user_id,mandal_code,role_type,start_date,active,reason)
                          values (?,?,'lead',date('now','+330 minutes'),1,'Kakinada district assignment')""",(uid,code))
        elif lead != [(uid,)]:
            raise ValueError("Lead already assigned for "+code)
    db.executemany("""insert into village_registry(village_key,village_name,mandal_code,official_code,active)
                      values(?,?,?,?,1) on conflict(village_key) do nothing""", villages)
    for row in villages:
        if db.execute("""select village_key,village_name,mandal_code,official_code from village_registry
                         where village_key=? and active=1""",(row[0],)).fetchone() != row:
            raise ValueError(row)
    db.execute("update users set scope_type='district',scope_codes=? where id=?", (scope,uid))
print(len(codes),len(villages),uid)
