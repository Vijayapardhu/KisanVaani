r"""Measure claim packet (PDF) generation time.

NFR: a claim packet must generate in under 1 minute.

Run: .venv\Scripts\python backend/measure_packet.py
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
import time


def main() -> None:
    from secrets import token_hex
    from tempfile import TemporaryDirectory

    os.environ.update(
        DATABASE_PATH=":memory:",
        WEB_ORIGIN="http://localhost:5173",
        JWT_SECRET=token_hex(32),
        REFRESH_TOKEN_SECRET=token_hex(32),
    )
    for role in ("FARMER", "OFFICER", "ADMIN"):
        os.environ[role + "_PASSWORD"] = token_hex(16)

    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.claims import record
    from app.db import Claim, Role, User, engine
    from app.groq import Fields, Transcript
    from app.packet import packet
    from app.seed import seed

    LOSS = date(2025, 6, 2)

    seed(local_demo=True)
    with Session(engine) as db:
        user = db.scalars(
            select(User).where(User.username == "farmer", User.role == Role.farmer)
        ).one()
        claim = record(
            db,
            user,
            Transcript(text="Performance measurement claim", language="en"),
            Fields(
                crop="rice",
                village="Demo",
                area_acres=2,
                loss_date=LOSS,
                survey_no="P1",
                damage_type="flood",
            ),
            "127.0.0.1",
        )
        claim_id = claim.id
        db.commit()

    with TemporaryDirectory() as folder, Session(engine) as db:
        out = Path(folder) / "packet_measure.pdf"
        claim = db.get(Claim, claim_id)
        start = time.perf_counter()
        packet(
            claim,
            "Demo Farmer",
            out,
            phone="+1234567890",
            photos_received=False,
        )
        elapsed = time.perf_counter() - start
        size = out.stat().st_size
        print(f"DEMO packet without photos, {size:,} bytes in {elapsed:.3f}s")
        if elapsed >= 60 or not size:
            raise SystemExit("Packet benchmark failed")


if __name__ == "__main__":
    main()
