from datetime import date, timedelta
from unittest.mock import Mock

import httpx
import pytest
from demo import fixture
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


def test_weather(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.weather import lookup, mismatch

    loss = date(2025, 6, 2)
    rows = {
        "time": [str(loss + timedelta(days=i)) for i in range(-3, 4)],
        "rain_sum": [0] * 7,
        "temperature_2m_max": [32] * 7,
        "wind_speed_10m_max": [23] * 7,
    }

    def response(*args: object, **kwargs: object) -> httpx.Response:
        return httpx.Response(
            200,
            json={"daily": rows},
            request=httpx.Request("GET", "https://example.org"),
        )

    monkeypatch.setattr(httpx, "get", response)
    assert mismatch(lookup(loss, 16, 80), "flood") == ["dryFlood"]
    rows["rain_sum"] = [12] * 7
    assert mismatch(lookup(loss, 16, 80), "drought") == ["wetDrought"]
    rows["rain_sum"] = [None] * 7
    assert mismatch(lookup(loss, 16, 80), "flood") == ["incompleteWeather"]


def test_upload(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import evidence
    from app.auth import issue
    from app.db import Claim, Evidence, Original, Role, Status, User, engine
    from app.main import app
    from app.weather import Weather

    with Session(engine) as db:
        users = [
            User(username=f"user{i}", password_hash=b"x", role=r)
            for i, r in enumerate([Role.farmer, Role.farmer, Role.officer, Role.admin])
        ]
        db.add_all(users)
        db.flush()
        headers = [
            {"Authorization": "Bearer " + issue(user).access_token} for user in users
        ]
        for i in range(1, 4):
            db.add(
                Claim(
                    id=f"KV-2025-{i:06}",
                    farmer_id=users[0].id,
                    crop="rice" if i == 1 else "cotton",
                    status=Status.submitted,
                    village="Demo",
                    survey_no="A",
                    area_acres=1,
                    loss_date=date(2025, 6, 2),
                    damage_type="flood",
                )
            )
        db.commit()
    client = TestClient(app)
    base = "/claims/KV-2025-000001"
    path = base + "/evidence"
    files = [("photos", ("a.jpg", fixture(i), "image/jpeg")) for i in range(3)]
    client.headers.update(headers[0])
    assert client.post(path, files=files[:2]).status_code == 422
    assert client.post(path, files=files[:1] * 3).json()["detail"] == "sameFile"
    for invalid in [fixture(0, gps=False), fixture(0, timestamp=False)]:
        assert (
            client.post(
                path, files=files[:2] + [("photos", ("b.jpg", invalid, "image/jpeg"))]
            ).json()["detail"]
            == "missingExif"
        )
    assert (
        client.post(
            path, files=files[:2] + [("photos", ("b.jpg", b"bad", "image/jpeg"))]
        ).status_code
        == 415
    )
    assert client.post(path, files=files, headers=headers[1]).status_code == 404
    assert client.post(path, files=files, headers=headers[2]).status_code == 403
    with Session(engine) as db:
        assert db.query(Evidence).count() == 0
    monkeypatch.setattr(
        evidence,
        "lookup",
        Mock(return_value=Weather(days=7, rain_mm=80, max_c=32, max_kmh=22)),
    )
    result = client.post(path, files=files)
    assert result.status_code == 201, result.text
    report = result.json()
    assert len(report["photos"]) == 3
    assert all(0 <= item["confidence"] <= 1 for item in report["photos"])
    assert client.post(path, files=files).status_code == 409
    assert client.get(base + "/verification", headers=headers[2]).json() == report
    assert client.get(base + "/verification", headers=headers[3]).status_code == 403
    photo = base + "/photos/" + str(report["photos"][0]["id"])
    assert client.get(photo, headers=headers[1]).status_code == 404
    assert client.get(photo).content == fixture(0)
    monkeypatch.setattr(evidence, "predict", Mock(return_value=[("flood", 0.95)] * 3))
    second = client.post("/claims/KV-2025-000002/evidence", files=files).json()
    assert second["outcome"] == "flag"
    assert set(second["reasons"]) == {"duplicateClaim", "reusedPhoto"}
    with Session(engine) as db:
        assert db.query(Original).count() == 6


def test_pass_and_similarity() -> None:
    from io import BytesIO

    from app.db import Claim, Evidence, engine
    from app.evidence import reasons_for
    from app.photos import near_duplicate, read_photo
    from app.weather import Weather
    from starlette.datastructures import Headers, UploadFile

    assert near_duplicate("0000000000000000", "000000000000001f")
    assert not near_duplicate("0000000000000000", "000000000000003f")
    photos = [
        read_photo(
            UploadFile(
                BytesIO(fixture(i)), headers=Headers({"content-type": "image/jpeg"})
            )
        )
        for i in range(3)
    ]
    claim = Claim(
        id="KV-2025-000099",
        farmer_id=1,
        loss_date=date(2025, 6, 2),
        crop="rice",
        village="Demo",
        damage_type="flood",
    )
    scores = [Evidence(label="flood", confidence=0.94) for _ in photos]
    weather = Weather(days=7, rain_mm=72, max_c=28, max_kmh=42)
    with Session(engine) as db:
        assert reasons_for(db, claim, photos, scores, weather) == []
        photos[1].phash = photos[0].phash
        assert reasons_for(db, claim, photos, scores, weather) == ["similarBatch"]
