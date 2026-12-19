"""Create synthetic MAO-panel demo claims in local.db (synthetic data only)."""
import os
from datetime import UTC, date, datetime, timedelta
from io import BytesIO
from pathlib import Path

from dotenv import load_dotenv

root = Path(__file__).resolve().parents[1]
load_dotenv(root / ".env")
os.environ["KV_LOCAL_SCHEME_ENV"] = str(root / ".env")
os.environ["DATABASE_PATH"] = str(root / "local.db")

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import (
    Base,
    Claim,
    ClaimEvent,
    Evidence,
    Original,
    Role,
    Status,
    Transition,
    User,
    Verification,
    engine,
)
from app.seed import seed


def jpeg() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (64, 48), (90, 140, 80)).save(buf, format="JPEG")
    return buf.getvalue()


def main() -> None:
    seed()
    now = datetime.now(UTC).replace(tzinfo=None)
    with Session(engine) as db:
        farmer = db.scalar(select(User).where(User.username == "farmer"))
        vaa = db.scalar(select(User).where(User.username == "vaa"))
        assert farmer and vaa
        base = dict(
            farmer_id=farmer.id,
            crop="Rice",
            damage_type="flood",
            survey_no="42",
            village="Rampur",
            area_acres=2.5,
            loss_date=date.today(),
            mandal_lgd="M1",
            village_lgd="V1",
            district_lgd="D1",
            forwarded_by_id=vaa.id,
            assigned_vaa_id=vaa.id,
            reported_at=now - timedelta(hours=1),
            created_at=now - timedelta(hours=1),
            transcript="Synthetic demo claim: flood damaged rice in Rampur survey 42.",
        )
        specs = [
            ("KV-2026-900001", Status.mao_review, {**base, "deadline_at": now + timedelta(hours=10)}, None, False),
            (
                "KV-2026-900002",
                Status.mao_review,
                {
                    **base,
                    "crop": "Cotton",
                    "damage_type": "pest",
                    "survey_no": "118",
                    "village": "Sitapur",
                    "area_acres": 1.2,
                    "deadline_at": now - timedelta(hours=2),
                    "reported_at": now - timedelta(days=2),
                    "created_at": now - timedelta(days=2),
                    "transcript": "Synthetic demo claim: pest damage to cotton in Sitapur survey 118.",
                },
                '{"reasons":["duplicateClaim","gpsMismatch"],"photos":[{"label":"pest","confidence":0.55}],"weather":{"total_rain_mm":0.0}}',
                True,
            ),
            (
                "KV-2026-900003",
                Status.mao_review,
                {
                    **base,
                    "crop": "Maize",
                    "damage_type": "hail_lodging",
                    "survey_no": "77",
                    "village": "Kothapally",
                    "area_acres": 3.0,
                    "deadline_at": now + timedelta(hours=30),
                    "transcript": "Synthetic demo claim: hail lodging in maize at Kothapally survey 77.",
                },
                None,
                True,
            ),
        ]
        for cid, status, fields, verification, with_photos in specs:
            if db.get(Claim, cid):
                continue
            claim = Claim(id=cid, status=status, **fields)
            db.add(claim)
            db.flush()
            db.add(ClaimEvent(claim_id=cid, user_id=vaa.id, from_status="vaa_review", to_status="mao_review", created_at=now - timedelta(hours=1)))
            db.add(Transition(claim_id=cid, actor_id=vaa.id, status=status))
            if verification:
                db.add(Verification(claim_id=cid, fingerprint="demo" + cid, result_json=verification))
            if with_photos:
                for i in range(2):
                    ev = Evidence(
                        claim_id=cid,
                        path=f"sqlite:{cid}/{i}",
                        latitude=17.385 + i * 0.01,
                        longitude=78.486 + i * 0.01,
                        taken_at=now - timedelta(hours=3),
                        phash=("0" if verification else "2") * 16,
                        label=f"pest" if verification else "hail_lodging",
                        confidence=0.55 if verification else 0.92,
                        source="exif",
                        accuracy_m=None,
                    )
                    db.add(ev)
                    db.flush()
                    db.add(Original(evidence_id=ev.id, jpeg=jpeg()))
        db.commit()
        print("Demo MAO claims ready in", root / "local.db")


if __name__ == "__main__":
    main()
