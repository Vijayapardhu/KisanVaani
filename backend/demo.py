"""Create a synthetic claim and three generated EXIF fixtures for local testing."""

import os
import random
from datetime import date
from io import BytesIO
from pathlib import Path

import piexif
from dotenv import load_dotenv
from PIL import Image, ImageDraw


def fixture(index: int, gps: bool = True, timestamp: bool = True) -> bytes:
    rng = random.Random(index)
    image = Image.new("RGB", (480, 320), "skyblue")
    draw = ImageDraw.Draw(image)
    for _ in range(40):
        x, y = rng.randrange(480), rng.randrange(320)
        draw.rectangle(
            (x, y, x + 60, y + 75),
            fill=(rng.randrange(160), rng.randrange(255), rng.randrange(110)),
        )
    tags = {}
    if gps:
        tags["GPS"] = {
            1: b"N",
            2: ((16, 1), (30, 1), (index, 1)),
            3: b"E",
            4: ((80, 1), (36, 1), (0, 1)),
        }
    if timestamp:
        tags["Exif"] = {piexif.ExifIFD.DateTimeOriginal: b"2025:06:02 12:15:00"}
    output = BytesIO()
    image.save(output, format="JPEG", exif=piexif.dump(tags))
    return output.getvalue()


def demo() -> None:
    root = Path(__file__).resolve().parents[1]
    load_dotenv(root / ".env")
    os.environ["DATABASE_PATH"] = str(root / "local.db")
    from app.claims import record
    from app.db import Conversation, Role, User, engine
    from app.groq import Fields, Transcript
    from app.seed import seed
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    seed()
    with Session(engine) as db:
        user = db.scalars(
            select(User).where(User.username == "farmer", User.role == Role.farmer)
        ).one()
        if db.get(Conversation, user.id):
            raise ValueError("Finish the pending WhatsApp draft first")
        claim = record(
            db,
            user,
            Transcript(text="Synthetic crop loss example", language="en"),
            Fields(
                crop="rice",
                village="Demo",
                area_acres=2,
                loss_date=date(2025, 6, 2),
                survey_no="A1",
                damage_type="flood",
            ),
            "127.0.0.1",
        )
        db.commit()
        print(f"http://localhost:8000/portal/?claim={claim.id}")
    dest = root / "demo-photos"
    dest.mkdir(exist_ok=True)
    for i in range(3):
        (dest / f"sample-{i}.jpg").write_bytes(fixture(i))


if __name__ == "__main__":
    demo()
