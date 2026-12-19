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


def demo_villages():
    # Shared arcs run in opposite directions on the two sides of a border.
    west = [(-67,9),(-50,4),(-48,-12),(-31,-17),(-36,-31),(-22,-46),(-26,-59),(-13,-83)]
    north = [(-10,63),(6,57),(3,43),(23,35),(21,23),(38,19),(40,4)]
    east = [(40,4),(59,12),(74,1),(88,10),(101,6),(122,17),(132,8),(154,8)]
    south = [(40,4),(34,-13),(51,-22),(46,-38),(61,-49),(49,-63),(55,-93)]
    rings = {
        "Rampur": [west[0],(-80,26),(-63,37),(-65,51),(-41,47),(-34,70),
                   *north,*south[1:],(29,-98),(11,-77),*reversed(west)],
        "Kothur": [*west,(-39,-89),(-56,-80),(-78,-99),(-95,-86),(-93,-69),
                   (-123,-60),(-116,-43),(-125,-29),(-100,-13),(-92,13),west[0]],
        "Shivpur": [north[0],(4,84),(22,80),(39,107),(60,99),(85,119),
                    (100,97),(123,105),(129,81),(153,70),(145,49),(166,37),
                    *reversed(east),*north[-2::-1]],
        "Lakshmipur": [*east,(148,-17),(176,-29),(161,-51),(165,-73),
                       (142,-79),(127,-103),(100,-96),(81,-113),*reversed(south)],
    }
    def outline(ring):
        # Add small bends using the same canonical direction on both sides.
        from random import Random

        points = []
        for start, end in zip(ring, ring[1:]):
            a, b = sorted((start, end))
            rng = Random(str((a, b)))
            dx, dy = b[0] - a[0], b[1] - a[1]
            edge = [a]
            for step in range(1, 8):
                bend = rng.uniform(-0.09, 0.09)
                edge.append((a[0] + dx * step / 8 - dy * bend,
                             a[1] + dy * step / 8 + dx * bend))
            edge.append(b)
            points.extend(edge[:-1] if start == a else edge[:0:-1])
        points.append(points[0])
        return [[78.48 + x / 1000, 17.38 + y / 1000] for x, y in reversed(points)]

    return {name: {"type": "Polygon", "demo": True, "coordinates": [
        outline(ring)
    ]} for name, ring in rings.items()}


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
    from app.db import Parcel
    from app.parcels import area_acres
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
        boundaries = demo_villages()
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
                    geojson=json.dumps(boundaries[name]),
                    updated_by=db.query(User).filter_by(role=Role.admin).one().id,
                )
            )
        mao = db.query(User).filter_by(role=Role.mao).one()
        applicant = db.query(User).filter_by(username="farmer").one()
        pins, events = [], []
        for i in range(size):
            n = i % 120
            j = 0 if n < 50 else 1 if n < 86 else 2 if n < 110 else 3
            name, lat, lon = villages[j]
            if i < 120:
                x = lon + ((i * 3) % 17 - 8) * 0.001
                y = lat + ((i * 7) % 19 - 9) * 0.001
                corners = [(-46,-31),(6,-45),(44,-28),(37,9),(45,36),
                           (-10,46),(-39,29),(-46,-31)]
                site = {"type": "Polygon", "demo": True, "coordinates": [
                    [[x + dx / 100000, y + dy / 100000] for dx, dy in corners]
                ]}
                db.add(Parcel(village=name, village_key=name.lower(),
                              survey_no=str(i + 1), survey_key=str(i + 1),
                              geojson=json.dumps(site), area_acres=area_acres(site)))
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
            if i == 2:
                from app.claims import record
                from app.groq import Fields, Transcript

                db.flush()
                claim = record(
                    db, applicant,
                    Transcript(text="Flood on two acres of maize in Rampur, survey 3.", language="en"),
                    Fields(crop="Maize", damage_type="flood", area_acres=2,
                           village=name, survey_no="3", loss_date=date.today()),
                    "127.0.0.1",
                )
                assert isinstance(claim, Claim) and claim.id == cid
                assert claim.assigned_vaa_id == vaa.id and claim.mandal_lgd == "M1"
            else:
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
            REFRESH_TOKEN_SECRET=secrets.token_hex(32),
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
