"""End-to-end integration test for the main user flow.

Flow: farmer creates a claim, uploads three geo-tagged photos, VAA forwards
the claim to MAO review, MAO verifies it, and the claim packet (PDF) is
generated. External services (weather lookup, damage model) are mocked.

Run: .venv\Scripts\python -m pytest backend/test_e2e_flow.py -q
"""
from __future__ import annotations

from datetime import UTC, date, datetime
from io import BytesIO
from pathlib import Path
from random import Random

import piexif
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session

from app.db import User


def _token(user) -> dict[str, str]:
    from app.auth import issue

    return {"Authorization": "Bearer " + issue(user).access_token}


def _make_client(db: Session, users: dict[str, User]) -> TestClient:
    from app.main import app

    return TestClient(app), {name: _token(u) for name, u in users.items()}


def _photo_bytes(index: int) -> bytes:
    """Valid JPEG with EXIF GPS and DateTimeOriginal matching the loss date."""
    rng = Random(index)
    image = Image.new("RGB", (480, 320), "skyblue")
    tags = {
        "GPS": {
            1: b"N",
            2: ((16, 1), (30, 1), (index, 1)),
            3: b"E",
            4: ((80, 1), (36, 1), (0, 1)),
        },
        "Exif": {piexif.ExifIFD.DateTimeOriginal: b"2025:06:02 12:15:00"},
    }
    buf = BytesIO()
    image.save(buf, format="JPEG", exif=piexif.dump(tags))
    return buf.getvalue()


@pytest.fixture
def e2e(monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, dict[str, dict[str, str]], str]:
    from app import evidence

    # Mock weather: heavy rain on loss date + previous week (consistent with flood).
    class _Weather:
        total_rain_mm = 90.0

    def fake_lookup(loss, lat, lon):
        return _Weather()

    monkeypatch.setattr(evidence, "lookup", fake_lookup)

    # Mock damage model: all photos classified as flood with high confidence.
    def fake_predict(images):
        return [("flood", 0.95)] * len(images)

    monkeypatch.setattr(evidence, "predict", fake_predict)

    from app.claims import record
    from app.db import Claim, Role, Status, User, engine
    from app.seed import seed

    seed()
    with Session(engine) as db:
        users = {
            "farmer": User(username="e2efarmer", role=Role.farmer, password_hash=b"x"),
            "vaa": User(
                username="e2evaa",
                role=Role.vaa,
                password_hash=b"x",
                scope_codes='["M1"]',
            ),
            "mao": User(
                username="e2emao",
                role=Role.mao,
                password_hash=b"x",
                scope_codes='["M1"]',
            ),
            "admin": User(username="e2eadmin", role=Role.admin, password_hash=b"x"),
        }
        db.add_all(users.values())
        db.flush()
        base = dict(
            farmer_id=users["farmer"].id,
            crop="rice",
            damage_type="flood",
            survey_no="A1",
            village="Demo",
            area_acres=2.0,
            loss_date=date(2025, 6, 2),
            mandal_lgd="M1",
            assigned_vaa_id=users["vaa"].id,
            created_at=datetime.now(UTC).replace(tzinfo=None),
        )
        claim = Claim(id="KV-2026-900001", status=Status.submitted, **base)
        db.add(claim)
        db.commit()
        claim_id = claim.id

    client, tokens = _make_client(Session(engine), users)

    # 1. Farmer uploads three geo-tagged photos.
    files = [
        ("photos", (f"p{i}.jpg", _photo_bytes(i), "image/jpeg")) for i in range(3)
    ]
    res = client.post(
        f"/claims/{claim_id}/evidence",
        files=files,
        headers=tokens["farmer"],
    )
    assert res.status_code == 201, res.text
    result = res.json()
    assert result["outcome"] == "pass", result
    assert result["photos"][0]["label"] == "flood"

    # 2. VAA forwards the claim to MAO review.
    res = client.post(
        f"/claims/{claim_id}/forward",
        json={
            "survey_confirmed": True, "evidence_confirmed": True,
            "note": "Field inspection complete, forwarding to MAO.",
            "mandal_lgd": "M1",
            "village_lgd": "Demo",
            "district_lgd": "Demo",
        },
        headers=tokens["vaa"],
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "mao_review"

    # 3. MAO verifies the claim.
    res = client.post(
        f"/claims/{claim_id}/verify",
        json={"note": "Photos and weather corroborate the loss."},
        headers=tokens["mao"],
    )
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "verified"

    # 4. Confirm claim status persisted as verified.
    with Session(engine) as db:
        stored = db.get(Claim, claim_id)
        assert stored.status == Status.verified
        from app.db import Verification

        assert db.get(Verification, claim_id) is not None

    return client, tokens, claim_id


def test_packet_generated_during_flow(e2e) -> None:
    """Packet (PDF) is generated for a verified claim in the E2E flow."""
    client, tokens, claim_id = e2e
    from app.db import Claim, engine
    from app.packet import packet

    out = Path(__file__).with_name("e2e_packet.pdf")
    with Session(engine) as db:
        claim = db.get(Claim, claim_id)
        packet(
            claim,
            "E2E Farmer",
            out,
            phone="+1234567890",
            photos_received=True,
        )
    assert out.exists() and out.stat().st_size > 0
    out.unlink(missing_ok=True)
