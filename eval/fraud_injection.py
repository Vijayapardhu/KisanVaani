from common import isolated, save
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from collections import Counter
from sqlalchemy.orm import Session

isolated(":memory:")
from app.db import Base, engine, Claim, User, Status, Role, Evidence
from app.evidence import reasons_for
from app.weather import Weather

Base.metadata.create_all(engine)
with Session(engine) as db:
    db.add(User(id=1, username="demo", role=Role.farmer, password_hash=b"x"))
    db.flush()

    def claim(i):
        return Claim(
            id=str(i),
            farmer_id=1,
            status=Status.submitted,
            crop="rice",
            damage_type="flood",
            loss_date=date.today(),
            village="DEMO " + str(i),
            survey_no="1",
            area_acres=2,
        )

    db.add(claim(0))
    db.flush()
    db.add(
        Evidence(
            claim_id="0",
            path="demo",
            latitude=16,
            longitude=81,
            taken_at=datetime.now(),
            phash="0",
            label="flood",
            confidence=0.9,
        )
    )
    flagged = Counter()
    for i, kind in enumerate(
        ["duplicate", "far", "late", "repeat", "dry"] * 4 + ["good"] * 20, 1
    ):
        c = claim(i)
        if kind == "repeat":
            c.village = "DEMO 0"
        photo = SimpleNamespace(
            latitude=19 if kind == "far" else 16,
            longitude=81,
            phash="0" if kind == "duplicate" else "ffffffffffffffff",
            taken_at=datetime.now() + timedelta(days=5 if kind == "late" else 0),
            source="exif",
        )
        weather = Weather(
            days=7, rain_mm=0 if kind == "dry" else 100, max_c=30, max_kmh=10
        )
        reasons = reasons_for(
            db, c, [photo], [SimpleNamespace(label="flood", confidence=0.9)], weather
        )
        flagged[kind] += bool(reasons)
    save(
        "fraud",
        dict(
            dataset="DEMO synthetic metadata and predictions, village at 16 N 81 E",
            bad=20,
            good=20,
            detected=sum(flagged.values()) - flagged["good"],
            false_positives=flagged["good"],
            by_kind=flagged,
        ),
        flagged,
        "Cases flagged by evidence rules",
    )
