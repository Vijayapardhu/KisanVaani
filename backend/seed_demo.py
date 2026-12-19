"""Create a fresh, isolated DEMO dataset. Refuse mixed or unmarked data."""

import os, json, io
from datetime import datetime, UTC, timedelta
import bcrypt
from PIL import Image, ImageDraw
from sqlalchemy import select, inspect
from sqlalchemy.orm import Session
from app.db import (
    engine,
    Base,
    User,
    Role,
    Village,
    VaaVillage,
    Claim,
    Status,
    Transition,
    Verification,
    Evidence,
    Original,
    DemoRecord,
    InsurerAssignment,
    ClaimFlag,
)
from app.geography import load, apply
from app.mao import log_event
from app.sla import scan_sla


def seed():
    if os.getenv("DEMO_MODE") != "1":
        raise RuntimeError("DEMO_MODE=1 required")
    if inspect(engine).has_table("claims"):
        with Session(engine) as db:
            ids = set(db.scalars(select(Claim.id)))
            if ids:
                if not inspect(engine).has_table("demo_records") or ids != set(
                    db.scalars(select(DemoRecord.claim_id))
                ):
                    raise RuntimeError("Refusing non-demo claims")
                return
            if db.scalar(select(User.id)):
                raise RuntimeError("Use a fresh demo database")
    Base.metadata.create_all(engine)
    now = datetime.now(UTC).replace(tzinfo=None)
    with Session(engine) as db:
        load(db)
        villages = db.scalars(
            select(Village).where(Village.source == "demo").order_by(Village.id)
        ).all()

        def account(role, n="", codes=None, org=None):
            password = os.environ[role.name.upper() + "_PASSWORD"].encode()
            if not 12 <= len(password) <= 72:
                raise ValueError("Use 12–72 bytes")
            name = role.value + str(n)
            u = User(
                username=name,
                name=name.upper(),
                role=role,
                scope_type="district" if role==Role.dao else None,
                scope_codes=json.dumps(codes or []),
                password_hash=bcrypt.hashpw(password, bcrypt.gensalt()),
                org_id=org,
            )
            db.add(u)
            db.flush()
            return u

        account(Role.admin)
        account(Role.dao, codes=["DEMO-D-1"])
        account(Role.insurer_assessor, org="DEMO Mutual")
        db.add(InsurerAssignment(district_lgd="DEMO-D-1", org_id="DEMO Mutual"))
        officers = [
            account(Role.mao, 1, ["DEMO-M-1"]),
            account(Role.mao, 2, ["DEMO-M-2", "DEMO-M-3"]),
        ]
        vaas = [account(Role.vaa, i, [f"DEMO-M-{i}"]) for i in range(1, 4)]
        for i, v in enumerate(villages):
            u = vaas[i // 4]
            u.mandal_lgd = v.mandal_lgd
            db.add(
                VaaVillage(user_id=u.id, village=v.name, village_key=v.name.casefold())
            )
        farmers = [account(Role.farmer, i) for i in range(1, 21)]
        S = Status
        first = [
            S.submitted,
            S.vaa_review,
            S.under_review,
            S.mao_review,
            S.mao_review,
            S.returned_to_vaa,
            S.submitted,
            S.vaa_review,
            S.insurer_assessment,
            S.returned,
        ]
        rest = [S.verified, S.approved, S.rejected, S.withdrawn, S.settled]
        for i in range(60):
            k = i % 2 if i < 8 else i % 12
            v = villages[k]
            vaa = vaas[k // 4]
            mao = officers[int(k >= 4)]
            farmer = farmers[i % 20]
            status = first[i] if i < 10 else rest[i % 5]
            hours = (
                [3, 6, 8, 12, 35, 15, 29, 31, 41, 46][i]
                if i < 10
                else 75 + (i - 10) * 5
            )
            created = now - timedelta(hours=hours)
            seq = [S.submitted]
            if status in [S.under_review, S.returned, S.withdrawn]:
                seq.append(status)
            elif status != S.submitted:
                seq.append(S.vaa_review)
                if status != S.vaa_review:
                    seq.append(S.mao_review)
                    if status in [S.returned_to_vaa, S.rejected]:
                        seq.append(status)
                    elif status != S.mao_review:
                        seq.append(S.verified)
                        if status != S.verified:
                            seq.append(S.insurer_assessment)
                            if status != S.insurer_assessment:
                                seq.append(S.approved)
                            if status == S.settled:
                                seq.append(status)
            c = Claim(
                id=f"KV-2026-{i + 1:06}",
                farmer_id=farmer.id,
                created_at=created,
                reported_at=created,
                assigned_vaa_id=vaa.id,
                forwarded_by_id=vaa.id if S.mao_review in seq else None,
                status=status,
                village=v.name,
                crop="Rice" if i < 8 else "Cotton",
                survey_no=f"DEMO-{i + 1}",
                loss_date=created.date(),
                area_acres=2,
                damage_type="flood" if i < 8 else "pest",
                transcript="DEMO · వరద వల్ల వరి పంట నష్టపోయాను" if i < 8 else "DEMO",
            )
            apply(c, v)
            db.add(c)
            db.flush()
            db.add(DemoRecord(claim_id=c.id))
            for j, stage in enumerate(seq):
                actor = (
                    farmer if j == 0 or stage == S.withdrawn else vaa if j <= 2 else mao
                )
                stamp = created + timedelta(hours=j * (1 + i % 3))
                db.add(
                    Transition(
                        claim_id=c.id, status=stage, actor_id=actor.id, timestamp=stamp
                    )
                )
                log_event(
                    db,
                    c,
                    actor,
                    stage,
                    reason="DEMO · Check survey number"
                    if stage == S.returned_to_vaa
                    else None,
                    from_status=seq[j - 1] if j else "",
                    created_at=stamp,
                )
            image = Image.new("RGB", (640, 400), "#165746")
            draw = ImageDraw.Draw(image)
            draw.text((45, 130), "DEMO", font_size=68)
            draw.text((48, 225), c.id + " / " + v.name, font_size=24)
            buf = io.BytesIO()
            image.save(buf, format="JPEG")
            p = Evidence(
                claim_id=c.id,
                path="sqlite:demo",
                latitude=v.latitude + (0.09 if i == 8 else i * 0.00001),
                longitude=v.longitude,
                taken_at=created,
                phash=f"{i:016x}",
                label=c.damage_type,
                confidence=0.75,
                accuracy_m=10,
            )
            db.add(p)
            db.flush()
            db.add(Original(evidence_id=p.id, jpeg=buf.getvalue()))
            reasons = (
                ["reusedPhoto"] if i in (3, 12) else ["gpsMismatch"] if i == 8 else []
            )
            for reason in reasons:
                db.add(ClaimFlag(claim_id=c.id, flag_type="verification", value=reason))
            db.add(
                Verification(
                    claim_id=c.id,
                    fingerprint=c.id,
                    result_json=json.dumps(
                        dict(
                            claim_id=c.id,
                            outcome="flag" if reasons else "pass",
                            reasons=reasons,
                            photos=[
                                dict(id=p.id, label=p.label, confidence=p.confidence)
                            ],
                            weather=dict(days=7, rain_mm=120, max_c=28, max_kmh=30),
                        )
                    ),
                )
            )
        scan_sla(db, now)


if __name__ == "__main__":
    seed()
