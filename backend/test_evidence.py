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
    photo_resp = client.get(photo)
    assert photo_resp.status_code == 200
    assert photo_resp.content.startswith(b"\xff\xd8\xff")
    media = client.get(base + "/media").json()
    assert len(media["photos"]) == len(media["locations"]) == 3
    media_photo = client.get(base + "/" + media["photos"][0])
    assert media_photo.status_code == 200
    assert media_photo.content.startswith(b"\xff\xd8\xff")
    assert client.get(base + "/media", headers=headers[1]).status_code == 404
    monkeypatch.setattr(evidence, "predict", Mock(return_value=[("flood", 0.95)] * 3))
    second = client.post("/claims/KV-2025-000002/evidence", files=files).json()
    assert second["outcome"] == "flag"
    assert set(second["reasons"]) == {"duplicateClaim", "reusedPhoto"}
    with Session(engine) as db:
        assert db.query(Original).count() == 6


def test_live_upload(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import timedelta
    from time import time

    from app import evidence
    from app.auth import issue
    from app.db import Claim, Evidence, Role, Status, User, engine
    from app.main import app
    from app.weather import Weather

    loss = date.today() - timedelta(days=1)
    with Session(engine) as db:
        farmer = User(username="live", password_hash=b"x", role=Role.farmer)
        db.add(farmer)
        db.flush()
        headers = {"Authorization": "Bearer " + issue(farmer).access_token}
        for i, crop in enumerate(("rice", "wheat"), start=1):
            db.add(
                Claim(
                    id=f"KV-2025-{i:06}",
                    farmer_id=farmer.id,
                    crop=crop,
                    status=Status.submitted,
                    village="Demo",
                    survey_no="A",
                    area_acres=1,
                    loss_date=loss,
                    damage_type="flood",
                )
            )
        db.commit()
    monkeypatch.setattr(
        evidence,
        "lookup",
        Mock(return_value=Weather(days=7, rain_mm=80, max_c=32, max_kmh=22)),
    )
    monkeypatch.setattr(evidence, "predict", Mock(return_value=[("flood", 0.94)] * 3))
    client = TestClient(app)
    client.headers.update(headers)
    files = [
        ("photos", ("a.jpg", fixture(i, gps=False), "image/jpeg")) for i in range(3)
    ]
    url = "/claims/KV-2025-000001/evidence/live"
    data = {
        "latitude": "16.5",
        "longitude": "80.6",
        "accuracy": "25.0",
        "captured_at": str(int(time() * 1000)),
    }
    assert client.post(url, data=data, files=files[:2]).json()["detail"] == "photoCount"
    stale = {**data, "captured_at": str(int(time() * 1000) - 121_000)}
    assert client.post(url, data=stale, files=files).json()["detail"] == "locationStale"
    future = {**data, "captured_at": str(int(time() * 1000) + 15_000)}
    assert (
        client.post(url, data=future, files=files).json()["detail"] == "locationStale"
    )
    for bad in ({"accuracy": "501"}, {"accuracy": "0"}, {"latitude": "91"}):
        assert (
            client.post(url, data={**data, **bad}, files=files).json()["detail"]
            == "locationWeak"
        )
    with Session(engine) as db:
        assert db.query(Evidence).count() == 0
    result = client.post(url, data=data, files=files)
    assert result.status_code == 201, result.text
    report = result.json()
    assert report["outcome"] == "pass", report
    assert report["reasons"] == []
    assert all(
        item["source"] == "live" and item["accuracy_m"] == 25.0
        for item in report["photos"]
    )
    assert client.post(url, data=data, files=files).status_code == 409
    weak = client.post(
        "/claims/KV-2025-000002/evidence/live",
        data={**data, "accuracy": "150"},
        files=files,
    )
    assert weak.status_code == 201, weak.text
    assert weak.json()["outcome"] == "flag"
    assert "weakLocation" in weak.json()["reasons"]
    with Session(engine) as db:
        assert db.query(Evidence).filter(Evidence.source == "live").count() == 6


def test_migrate_adds_live_columns() -> None:
    from sqlalchemy import create_engine, inspect, text

    from app import db as database

    old = create_engine("sqlite://")
    with old.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE evidence (id INTEGER PRIMARY KEY, claim_id TEXT, "
                "path TEXT, latitude FLOAT, longitude FLOAT, taken_at DATETIME, "
                "phash TEXT, label TEXT, confidence FLOAT)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE chat_photos (claim_id TEXT, digest TEXT, jpeg BLOB, "
                "received DATETIME, PRIMARY KEY (claim_id, digest))"
            )
        )
    original = database.engine
    database.engine = old
    try:
        database.migrate()
        columns = {
            table: {c["name"] for c in inspect(old).get_columns(table)}
            for table in ("evidence", "chat_photos")
        }
    finally:
        database.engine = original
        old.dispose()
    assert {"source", "accuracy_m"} <= columns["evidence"]
    assert {
        "source",
        "latitude",
        "longitude",
        "taken_at",
        "accuracy_m",
    } <= columns["chat_photos"]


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
