"""Run an isolated fictional MAO demo or its Chrome smoke test. Never opens local.db."""

import argparse
import json
import os
import secrets
import socket
import subprocess
import tempfile
import threading
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import uvicorn


def populate(size):
    from app.db import (
        Claim,
        ClaimEvent,
        FieldPin,
        MandalBoundary,
        Role,
        Status,
        Transition,
        User,
        VaaReview,
        VaaState,
        VaaVillage,
        engine,
    )
    from app.parcels import small_polygon
    from app.seed import seed
    from sqlalchemy.orm import Session

    seed()
    with Session(engine) as db:
        vaa = db.query(User).filter_by(role=Role.vaa).one()
        vaa.name = "A. Rao"
        other = User(
            username="vaa2",
            name="B. Devi",
            role=Role.vaa,
            scope_codes='["M1"]',
            password_hash=vaa.password_hash,
        )
        db.add(other)
        farmers = [
            User(role=Role.farmer, username=f"demo{i}", password_hash=b"!")
            for i in range(96)
        ]
        db.add_all(farmers)
        db.flush()
        from app.farmer_info import Profile, save

        for index, farmer in enumerate(farmers[:75]):
            save(
                db,
                farmer.id,
                Profile(
                    name="Demo Farmer " + chr(65 + index // 26) + chr(65 + index % 26),
                    phone="+12025550100",
                ),
            )
        now = datetime.now(UTC).replace(tzinfo=None)
        villages = [
            ("Rampur", 17.38, 78.48),
            ("Shivpur", 17.45, 78.56),
            ("Lakshmipur", 17.32, 78.59),
            ("Kothur", 17.34, 78.41),
        ]
        for name, lat, lon in villages:
            db.add(
                VaaVillage(
                    user_id=(vaa if name in ("Rampur", "Shivpur") else other).id,
                    village=name,
                    village_key=name.lower(),
                )
            )
            db.add(
                MandalBoundary(
                    mandal_lgd="M1",
                    village=name,
                    village_key=name.lower(),
                    geojson=json.dumps(small_polygon(lat, lon, 2500)),
                    updated_by=db.query(User).filter_by(role=Role.admin).one().id,
                )
            )
        mao = db.query(User).filter_by(role=Role.mao).one()
        pins, events = [], []
        for i in range(size):
            n = i % 120
            j = 0 if n < 50 else 1 if n < 86 else 2 if n < 110 else 3
            name, lat, lon = villages[j]
            owner = vaa if j < 2 else other
            cid = f"KV-{now.year}-{i + 1:06d}"
            status = (
                Status.mao_review
                if n in (*range(0, 48, 4), *range(50, 86, 6), 86, 92, 98, 104, 110, 115)
                else (
                    Status.returned_to_vaa
                    if n in (1, 11, 21, 31, 51, 61, 91, 101, 111)
                    else Status.submitted
                )
            )
            db.add(
                Claim(
                    id=cid,
                    farmer_id=farmers[i % 96].id,
                    crop=["Rice", "Cotton", "Maize"][i % 3],
                    damage_type=["Flood", "Hail"][i % 2],
                    loss_date=date.today() - timedelta(days=(i * i + i // 7) % 12),
                    village=name,
                    survey_no=str(i + 1),
                    area_acres=2,
                    status=status,
                    mandal_lgd="M1",
                    forwarded_by_id=owner.id if status != Status.submitted else None,
                    assigned_vaa_id=None if n in (2, 3, 6, 7, 9) else owner.id,
                )
            )
            if status == Status.returned_to_vaa:
                events.append(
                    VaaReview(claim_id=cid, vaa_id=owner.id, state=VaaState.forwarded)
                )
                for cycle in range(2 if n == 1 else 1):
                    stamp = now - timedelta(hours=54 - cycle * 26)
                    decision = stamp + timedelta(hours=4 + n % 18)
                    events.extend(
                        [
                            Transition(
                                claim_id=cid,
                                actor_id=owner.id,
                                status=Status.mao_review,
                                timestamp=stamp,
                            ),
                            Transition(
                                claim_id=cid,
                                actor_id=mao.id,
                                status=Status.returned_to_vaa,
                                timestamp=decision,
                            ),
                            ClaimEvent(
                                claim_id=cid,
                                user_id=mao.id,
                                from_status=Status.mao_review.value,
                                to_status=Status.returned_to_vaa.value,
                                reason="Confirm the survey number.",
                                created_at=decision,
                            ),
                        ]
                    )
            if status == Status.mao_review:
                events.append(
                    Transition(
                        claim_id=cid,
                        actor_id=owner.id,
                        status=status,
                        timestamp=now - timedelta(hours=80 if n == 92 else i % 72),
                    )
                )
            if n not in (47, 48, 49, 83, 84, 85, 109, 119):
                pins.append(
                    FieldPin(
                        claim_id=cid,
                        latitude=lat
                        + (
                            0.1
                            if n in (46, 82, 108, 118)
                            else ((i * 7) % 19 - 9) * 0.001
                        ),
                        longitude=lon + ((i * 3) % 17 - 8) * 0.001,
                        captured=now,
                    )
                )
        db.flush()
        db.add_all(pins + events)
        db.commit()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--size", type=int, default=120, choices=[120, 10000])
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        os.environ.update(
            DATABASE_PATH=str(Path(folder) / "preview.db"),
            JWT_SECRET=secrets.token_hex(32),
            WEB_ORIGIN=url,
            SCHEME_REFRESH="0",
            MAO_SCOPE_CODES='["M1"]',
            VAA_SCOPE_CODES='["M1"]',
        )
        for role in ("FARMER", "ADMIN", "OFFICER", "VAA", "MAO"):
            os.environ[role + "_PASSWORD"] = secrets.token_hex(12)
        from app.db import engine
        from app.main import app

        populate(args.size)
        server = uvicorn.Server(
            uvicorn.Config(app, lifespan="off", log_level="warning")
        )
        try:
            if not args.test:
                print(
                    "Fictional preview",
                    url + "/portal/",
                    "mao",
                    os.environ["MAO_PASSWORD"],
                    "vaa / vaa2",
                    os.environ["VAA_PASSWORD"],
                    "admin",
                    os.environ["ADMIN_PASSWORD"],
                    flush=True,
                )
                server.run(sockets=[sock])
                return
            thread = threading.Thread(
                target=server.run, kwargs={"sockets": [sock]}, daemon=True
            )
            thread.start()
            while thread.is_alive() and not server.started:
                time.sleep(0.1)
            try:
                subprocess.run(
                    ["node", "mao-smoke.mjs", url, str(args.size)],
                    check=True,
                    cwd=Path(__file__).resolve().parents[1] / "web",
                )
            finally:
                server.should_exit = True
                thread.join(timeout=10)
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
