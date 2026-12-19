from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


@pytest.fixture
def panel() -> dict[str, object]:
    from app.auth import issue
    from app.db import (
        Claim,
        Evidence,
        Role,
        Status,
        Transition,
        User,
        VaaVillage,
        Verification,
        engine,
        village_key,
    )
    from app.evidence import Prediction, Result
    from app.main import app
    from app.weather import Weather

    with Session(engine) as db:
        people: dict[str, User] = {}
        for name, role in (
            ("farmer", Role.farmer),
            ("otherfarmer", Role.farmer),
            ("officer", Role.officer),
            ("vaa", Role.vaa),
            ("vaa2", Role.vaa),
            ("mao", Role.mao),
            ("admin", Role.admin),
        ):
            user = User(username=name, password_hash=b"x", role=role, scope_codes='["M1"]')
            db.add(user)
            people[name] = user
        db.flush()
        db.add_all(
            [
                VaaVillage(
                    user_id=people["vaa"].id,
                    village="Rampur",
                    village_key=village_key("Rampur"),
                ),
                VaaVillage(
                    user_id=people["vaa"].id,
                    village="Shivpur",
                    village_key=village_key("Shivpur"),
                ),
                VaaVillage(
                    user_id=people["vaa2"].id,
                    village="Rampur",
                    village_key=village_key("Rampur"),
                ),
            ]
        )
        specs = [
            ("KV-2026-100001", "farmer", "Rice", "flood", date(2020, 5, 1), 2.5, "Rampur", "42/1"),
            ("KV-2026-100002", "otherfarmer", "Cotton", "drought", date(2020, 5, 10), 1.5, " rampur ", "7"),
            ("KV-2026-100003", "farmer", "Rice", "flood", date(2020, 5, 5), 3.0, "Shivpur", "99"),
            ("KV-2026-100004", "farmer", "Rice", "flood", date(2020, 5, 1), 1.0, "Nowhere", "1"),
            ("KV-2026-100005", "farmer", "Wheat", "hail", date(2020, 5, 7), 4.0, "Shivpur", "15"),
        ]
        claims: dict[str, Claim] = {}
        for cid, owner, crop, damage, loss, area, village, survey in specs:
            claim = Claim(
                id=cid,
                farmer_id=people[owner].id,
                crop=crop,
                damage_type=damage,
                loss_date=loss,
                area_acres=area,
                village=village,
                mandal_lgd="M1",
                survey_no=survey,
                transcript="call 9876543210" if cid.endswith("0001") else None,
                status=Status.submitted,
            )
            db.add(claim)
            db.flush()
            db.add(
                Transition(
                    claim_id=cid, actor_id=people[owner].id, status=Status.submitted
                )
            )
            claims[cid] = claim
        first = claims["KV-2026-100001"]
        photos = [
            Evidence(
                claim_id=first.id,
                path="sqlite:test/0",
                latitude=16.5,
                longitude=81.1,
                taken_at=datetime(2020, 5, 1, 9, 30),
                phash="aaaa",
                label="flood",
                confidence=0.91,
                source="live",
                accuracy_m=8.0,
            ),
            Evidence(
                claim_id=first.id,
                path="sqlite:test/1",
                latitude=16.51,
                longitude=81.12,
                taken_at=datetime(2020, 5, 1, 9, 35),
                phash="bbbb",
                label="flood",
                confidence=0.72,
                source="exif",
                accuracy_m=25.0,
            ),
        ]
        db.add_all(photos)
        db.flush()
        weather = Weather(days=7, rain_mm=2, max_c=32, max_kmh=12)
        result = Result(
            claim_id=first.id,
            outcome="flag",
            reasons=["reusedPhoto", "gpsMismatch", "damageMismatch", "gpsMismatch"],
            photos=[
                Prediction(id=p.id, label=p.label, confidence=p.confidence, source=p.source, accuracy_m=p.accuracy_m)
                for p in photos
            ],
            weather=weather,
        )
        db.add(
            Verification(
                claim_id=first.id,
                fingerprint="test",
                result_json=result.model_dump_json(),
            )
        )
        db.commit()
        headers = {
            name: {"Authorization": "Bearer " + issue(user).access_token}
            for name, user in people.items()
        }
        ids = {name: user.id for name, user in people.items()}
        client = TestClient(app)
        assert (
            client.post(
                "/farmer/profile",
                headers=headers["farmer"],
                json={"name": "Ravi Kumar", "phone": "9876543210"},
            ).status_code
            == 200
        )
        return {
            "client": client,
            "headers": headers,
            "ids": ids,
            "claims": claims,
        }


def detail_of(panel: dict[str, object], claim_id: str, who: str = "vaa") -> dict:
    client: TestClient = panel["client"]  # type: ignore[assignment]
    headers = panel["headers"]["vaa" if who == "vaa" else who]  # type: ignore[index]
    return client.get(f"/vaa/claims/{claim_id}", headers=headers).json()


def action(
    panel: dict[str, object],
    claim_id: str,
    verb: str,
    body: dict,
    who: str = "vaa",
):
    client: TestClient = panel["client"]  # type: ignore[assignment]
    return client.post(
        f"/vaa/claims/{claim_id}/{verb}",
        headers=panel["headers"][who],  # type: ignore[index]
        json=body,
    )


def test_role_access_and_village_assignment(panel: dict[str, object]) -> None:
    client: TestClient = panel["client"]  # type: ignore[assignment]
    headers = panel["headers"]  # type: ignore[assignment]
    ids = panel["ids"]  # type: ignore[assignment]

    for who in ("farmer", "officer", "mao", "admin"):
        assert client.get("/vaa/me", headers=headers[who]).status_code == 403
    me = client.get("/vaa/me", headers=headers["vaa"]).json()
    assert me["username"] == "vaa"
    assert [v["village"] for v in me["villages"]] == ["Rampur", "Shivpur"]
    assert me["counters"]["new"] == 4

    assert client.get("/admin/vaa", headers=headers["vaa"]).status_code == 403
    listing = client.get("/admin/vaa", headers=headers["admin"]).json()
    assert {row["username"] for row in listing} == {"vaa", "vaa2"}
    vaa2 = next(row for row in listing if row["username"] == "vaa2")
    assert [v["village"] for v in vaa2["villages"]] == ["Rampur"]

    assigned = client.post(
        f"/admin/vaa/{ids['vaa2']}/villages",
        headers=headers["admin"],
        json={"village": "  Nowhere  ", "district": " North "},
    )
    assert assigned.status_code == 200
    assert assigned.json() == {
        "village": "Nowhere",
        "village_key": "nowhere",
        "district": "North",
        "state": None,
    }
    again = client.post(
        f"/admin/vaa/{ids['vaa2']}/villages",
        headers=headers["admin"],
        json={"village": "NOWHERE"},
    )
    assert again.status_code == 200 and again.json()["village"] == "NOWHERE"
    vaa2_villages = client.get("/vaa/me", headers=headers["vaa2"]).json()["villages"]
    assert len(vaa2_villages) == 2

    assert (
        client.post(
            f"/admin/vaa/{ids['farmer']}/villages",
            headers=headers["admin"],
            json={"village": "Rampur"},
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/admin/vaa/99999/villages",
            headers=headers["admin"],
            json={"village": "Rampur"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/admin/vaa/{ids['vaa2']}/villages",
            headers=headers["admin"],
            json={"village": "   "},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/admin/vaa/{ids['vaa2']}/villages",
            headers=headers["admin"],
            json={"village": "X", "extra": 1},
        ).status_code
        == 422
    )
    assert (
        client.delete(
            f"/admin/vaa/{ids['vaa2']}/villages/missing",
            headers=headers["admin"],
        ).status_code
        == 404
    )
    removed = client.delete(
        f"/admin/vaa/{ids['vaa2']}/villages/nowhere", headers=headers["admin"]
    )
    assert removed.status_code == 200 and removed.json() == {"removed": True}
    assert (
        client.post(
            f"/admin/vaa/{ids['vaa2']}/villages",
            headers=headers["admin"],
            json={"village": "Rampur"},
        ).status_code
        == 200
    )


def test_queue_scope_sorting_filters_and_counters(panel: dict[str, object]) -> None:
    client: TestClient = panel["client"]  # type: ignore[assignment]
    headers = panel["headers"]  # type: ignore[assignment]
    vaa = headers["vaa"]

    page = client.get("/vaa/claims", headers=vaa).json()
    assert [row["id"] for row in page["items"]] == [
        "KV-2026-100001",
        "KV-2026-100003",
        "KV-2026-100005",
        "KV-2026-100002",
    ]
    assert page["total"] == 4
    assert page["counters"] == {"new": 4, "pending": 0, "returned": 0, "forwarded": 0}
    assert all(row["overdue"] for row in page["items"])
    assert all(row["vaa_state"] == "new" for row in page["items"])
    first = page["items"][0]
    assert first["farmer_name"] == "Ravi Kumar"
    assert first["photo_count"] == 2
    assert first["flags"] == [
        "duplicatePhoto",
        "locationMismatch",
        "imageModel",
    ]
    assert first["deadline"].startswith("2020-05-04T00:00:00+05:30")
    second = page["items"][1]
    assert second["farmer_name"] == "Ravi Kumar"
    third = page["items"][2]
    assert third["farmer_name"] == "Ravi Kumar" and third["flags"] == [
        "noEvidence"
    ]
    fourth = page["items"][3]
    assert fourth["farmer_name"] is None
    assert fourth["village"].strip().lower() == "rampur"

    # Other VAA only sees Rampur.
    other = client.get("/vaa/claims", headers=headers["vaa2"]).json()
    assert [row["id"] for row in other["items"]] == [
        "KV-2026-100001",
        "KV-2026-100002",
    ]
    assert client.get("/vaa/claims/KV-2026-100003", headers=headers["vaa2"]).status_code == 403
    assert client.get("/vaa/claims/KV-2026-100004", headers=vaa).status_code == 403

    def ids(query: str) -> list[str]:
        response = client.get("/vaa/claims?" + query, headers=vaa)
        assert response.status_code == 200, response.text
        return [row["id"] for row in response.json()["items"]]

    assert ids("state=new") == [
        "KV-2026-100001",
        "KV-2026-100003",
        "KV-2026-100005",
        "KV-2026-100002",
    ]
    pending = client.get("/vaa/claims?state=pending", headers=vaa).json()
    assert pending["items"] == [] and pending["counters"]["new"] == 4
    assert ids("village=rampur") == ["KV-2026-100001", "KV-2026-100002"]
    assert ids("village=Nowhere") == []
    assert ids("crop=rice") == ["KV-2026-100001", "KV-2026-100003"]
    assert ids("crop=ric") == []
    assert ids("date=2020-05-05") == ["KV-2026-100003"]
    assert ids("q=42/1") == ["KV-2026-100001"]
    assert ids("q=shivpur") == ["KV-2026-100003", "KV-2026-100005"]
    assert ids("q=Ravi") == [
        "KV-2026-100001",
        "KV-2026-100003",
        "KV-2026-100005",
    ]
    assert ids("q=100002") == ["KV-2026-100002"]

    limited = client.get("/vaa/claims?limit=1&offset=1", headers=vaa).json()
    assert [row["id"] for row in limited["items"]] == ["KV-2026-100003"]
    assert limited["total"] == 4
    assert client.get("/vaa/claims?state=bogus", headers=vaa).status_code == 422
    assert client.get("/vaa/claims?limit=0", headers=vaa).status_code == 422
    assert client.get("/vaa/claims", headers=headers["mao"]).status_code == 403


def test_claim_detail(panel: dict[str, object]) -> None:
    client: TestClient = panel["client"]  # type: ignore[assignment]
    headers = panel["headers"]  # type: ignore[assignment]
    data = detail_of(panel, "KV-2026-100001")
    assert data["id"] == "KV-2026-100001"
    assert data["status"] == "submitted" and data["vaa_state"] == "new"
    assert data["overdue"] is True
    assert data["crop"] == "Rice" and data["damage_type"] == "flood"
    assert data["village"] == "Rampur" and data["survey_no"] == "42/1"
    assert data["area_acres"] == 2.5
    assert data["farmer"] == {
        "name": "Ravi Kumar",
        "phone": "[masked]",
        "village": "Rampur",
        "survey_no": "***21",
        "crop": "Rice",
    }
    assert len(data["photos"]) == 2
    photo = data["photos"][0]
    assert photo["label"] == "flood" and photo["confidence"] == 0.91
    assert photo["source"] == "live" and photo["accuracy_m"] == 8.0
    assert photo["latitude"] == 16.5 and photo["longitude"] == 81.1
    assert photo["taken_at"].startswith("2020-05-01T09:30:00")
    assert data["flags"] == [
        {"code": "duplicatePhoto", "detail": "reusedPhoto"},
        {"code": "locationMismatch", "detail": "gpsMismatch"},
        {"code": "imageModel", "detail": "damageMismatch"},
    ]
    assert data["parcel_check"]["result"] == "no_map"
    assert data["parcel_check"]["survey_no"] == "42/1"
    assert data["transcript"] == "call [masked]"
    assert data["history"] == [
        {
            "at": data["history"][0]["at"],
            "actor": "farmer",
            "action": "submitted",
            "reason": None,
        }
    ]
    assert data["actions"] == ["confirm", "return", "request", "flag", "boundary"]
    assert data["weather"]["days"] == 7 and data["weather"]["rain_mm"] == 2
    assert data["boundary"] is None

    bare = detail_of(panel, "KV-2026-100002")
    assert bare["farmer"]["name"] is None and bare["farmer"]["phone"] is None
    assert bare["photos"] == [] and bare["weather"] is None
    assert bare["flags"] == [{"code": "noEvidence", "detail": "awaiting photos"}]

    assert client.get("/vaa/claims/KV-2026-1000", headers=headers["vaa"]).status_code == 422
    assert client.get("/vaa/claims/KV-2099-999999", headers=headers["vaa"]).status_code == 404


def test_confirm_forward_and_idempotency(panel: dict[str, object]) -> None:
    client: TestClient = panel["client"]  # type: ignore[assignment]
    headers = panel["headers"]  # type: ignore[assignment]
    claim = "KV-2026-100001"

    early = action(panel, claim, "forward", {"client_id": "forward-0001"})
    assert early.status_code == 409 and early.json()["detail"] == "confirmFirst"
    assert action(panel, claim, "confirm", {"client_id": "short"}).status_code == 422
    assert (
        action(
            panel, claim, "confirm", {"client_id": "confirm-0001", "extra": True}
        ).status_code
        == 422
    )
    assert (
        action(
            panel,
            claim,
            "confirm",
            {"client_id": "confirm 0001!"},
        ).status_code
        == 422
    )

    body = {"client_id": "confirm-0001", "survey_no": "42/2", "note": " checked "}
    confirmed = action(panel, claim, "confirm", body)
    assert confirmed.status_code == 200, confirmed.text
    data = confirmed.json()
    assert data["vaa_state"] == "pending" and data["status"] == "submitted"
    assert data["survey_no"] == "42/2"
    assert data["actions"] == [
        "confirm",
        "forward",
        "return",
        "request",
        "flag",
        "boundary",
    ]
    assert [event["action"] for event in data["history"]] == ["submitted", "confirm"]
    assert data["history"][-1]["actor"] == "vaa"
    assert data["history"][-1]["reason"] is None

    replay = action(panel, claim, "confirm", body)
    assert replay.status_code == 200 and replay.json()["history"] == data["history"]
    assert (
        action(
            panel, "KV-2026-100002", "confirm", {"client_id": "confirm-0001"}
        ).status_code
        == 409
    )

    forward_body = {"client_id": "forward-0001", "note": "Reach field","evidence_confirmed":True,"survey_confirmed":True}
    forwarded = action(panel, claim, "forward", forward_body)
    assert forwarded.status_code == 200, forwarded.text
    data = forwarded.json()
    assert data["vaa_state"] == "forwarded" and data["status"] == "mao_review"
    assert data["actions"] == []
    assert [event["action"] for event in data["history"]] == [
        "submitted",
        "confirm",
        "mao_review",
        "forward",
    ]
    assert action(panel, claim, "forward", forward_body).status_code == 200
    assert (
        action(panel, claim, "forward", {"client_id": "forward-0002"}).status_code
        == 409
    )
    assert (
        action(panel, claim, "confirm", {"client_id": "confirm-0002"}).status_code
        == 409
    )

    me = client.get("/vaa/me", headers=headers["vaa"]).json()
    assert me["counters"] == {"new": 3, "pending": 0, "returned": 0, "forwarded": 1}
    assert client.get("/vaa/claims?state=forwarded", headers=headers["vaa"]).json()[
        "total"
    ] == 1

    with Session(__import__("app.db", fromlist=["engine"]).engine) as db:
        from app.db import Audit, VaaAction

        assert db.query(VaaAction).filter_by(claim_id=claim).count() == 2
        assert db.query(Audit).filter_by(action="vaa_confirm").count() == 1
        assert db.query(Audit).filter_by(action="vaa_forward").count() == 1

    notes = client.get("/vaa/notifications", headers=headers["mao"]).json()
    assert any(n["kind"] == "forwarded" and n["claim_id"] == claim for n in notes)
    queue = client.get("/mao/claims", headers=headers["mao"]).json()
    assert [item["id"] for item in queue] == [claim]
    assert client.get(f"/vaa/claims/{claim}", headers=headers["vaa2"]).status_code == 403
    returned = client.post(f"/claims/{claim}/return", headers=headers["mao"],
                           json={"reason": "Check survey number"})
    assert returned.status_code == 200
    detail = client.get(f"/vaa/claims/{claim}", headers=headers["vaa"]).json()
    assert detail["vaa_state"] == "pending"
    assert detail["history"][-1]["reason"] == "Check survey number"
    assert action(panel, claim, "forward", {"client_id": "forward-0003"}).status_code == 422
    again = action(panel, claim, "forward", {"client_id": "forward-0003", "note":"Survey checked","evidence_confirmed":True,"survey_confirmed":True})
    assert again.json()["status"] == "mao_review"


def test_return_rephoto_site_visit_flag_and_resubmit(
    panel: dict[str, object],
) -> None:
    client: TestClient = panel["client"]  # type: ignore[assignment]
    headers = panel["headers"]  # type: ignore[assignment]
    supplier = "KV-2026-100005"

    for bad in (
        {"client_id": "return-0001", "reason": "x", "missing": []},
        {"client_id": "return-0001", "reason": "  ", "missing": ["photos"]},
        {"client_id": "return-0001", "reason": "x", "missing": [" "]},
    ):
        assert action(panel, supplier, "return", bad).status_code == 422
    assert (
        action(
            panel,
            supplier,
            "request",
            {"client_id": "req-0001", "kind": "visit", "reason": "check"},
        ).status_code
        == 422
    )

    ret_body = {
        "client_id": "return-0001",
        "reason": "Blurry photos",
        "missing": ["photos", " survey no ", "photos"],
    }
    returned = action(panel, supplier, "return", ret_body)
    assert returned.status_code == 200, returned.text
    data = returned.json()
    assert data["vaa_state"] == "returned" and data["status"] == "returned"
    assert data["actions"] == ["flag", "boundary"]
    assert [e["action"] for e in data["history"]] == [
        "submitted",
        "return",
        "returned",
    ]
    assert data["history"][1]["reason"] == "Blurry photos"
    assert action(panel, supplier, "return", ret_body).status_code == 200
    assert action(panel, supplier, "return", {**ret_body, "client_id": "return-0002"}).status_code == 409
    assert action(panel, supplier, "confirm", {"client_id": "confirm-0009"}).status_code == 409
    assert action(panel, supplier, "forward", {"client_id": "forward-0009"}).status_code == 409

    counter = client.get("/vaa/me", headers=headers["vaa"]).json()["counters"]
    assert counter == {"new": 3, "pending": 0, "returned": 1, "forwarded": 0}

    rephoto = action(
        panel,
        "KV-2026-100002",
        "request",
        {"client_id": "req-0002", "kind": "rephoto", "reason": "Send live photos"},
    )
    assert rephoto.status_code == 200
    assert rephoto.json()["status"] == "returned"
    assert rephoto.json()["history"][-1]["action"] == "rephoto"
    assert rephoto.json()["history"][-1]["reason"] == "Send live photos"

    # Farmer resubmits a returned claim; it goes back into the VAA new queue.
    resubmit = client.post(
        f"/claims/{supplier}/status",
        headers=headers["farmer"],
        json={"status": "submitted"},
    )
    assert resubmit.status_code == 200, resubmit.text
    assert resubmit.json()["status"] == "submitted"
    back = detail_of(panel, supplier)
    assert back["vaa_state"] == "new"
    assert back["actions"] == ["confirm", "return", "request", "flag", "boundary"]
    assert [e["action"] for e in back["history"]] == [
        "submitted",
        "return",
        "returned",
        "submitted",
    ]

    visit = action(
        panel,
        supplier,
        "request",
        {"client_id": "req-0003", "kind": "site_visit", "reason": "Measure plot"},
    )
    assert visit.status_code == 200
    data = visit.json()
    assert data["status"] == "submitted" and data["vaa_state"] == "pending"
    assert data["history"][-1]["action"] == "site_visit"

    flagged = action(
        panel,
        supplier,
        "flag",
        {"client_id": "flag-0001", "reason": "Possible misuse"},
    )
    assert flagged.status_code == 200
    data = flagged.json()
    assert data["status"] == "submitted" and data["vaa_state"] == "pending"
    assert data["flags"]
    assert data["actions"] == [
        "confirm",
        "forward",
        "return",
        "request",
        "flag",
        "boundary",
    ]
    assert data["history"][-1]["action"] == "flag"
    assert data["history"][-1]["reason"] == "Possible misuse"
    assert action(panel, supplier, "flag", {"client_id": "flag-0002"}).status_code == 422

    # A flagged/returned claim history includes both status and VAA actions.
    client.post(
        f"/claims/{supplier}/status",
        headers=headers["officer"],
        json={"status": "under_review"},
    )
    flagged_claim = detail_of(panel, supplier)
    assert flagged_claim["vaa_state"] == "pending"

    notes = client.get("/vaa/notifications", headers=headers["vaa"]).json()
    kinds = {note["kind"] for note in notes}
    assert "resubmitted" in kinds and "new" in kinds
    mao_notes = client.get("/vaa/notifications", headers=headers["mao"]).json()
    mao_kinds = {note["kind"] for note in mao_notes}
    assert {"site_visit", "flagged"} <= mao_kinds
    read = client.post("/vaa/notifications/read", headers=headers["mao"])
    assert read.status_code == 200 and read.json()["read"] >= 2
    again = client.post("/vaa/notifications/read", headers=headers["mao"])
    assert again.json()["read"] == 0


def square_points(lat: float, lon: float, half_m: float) -> list[dict]:
    import math

    dlat = half_m / 111_320.0
    dlon = half_m / (111_320.0 * math.cos(math.radians(lat)))
    return [
        {"lat": lat + dlat, "lon": lon - dlon},
        {"lat": lat + dlat, "lon": lon + dlon},
        {"lat": lat - dlat, "lon": lon + dlon},
        {"lat": lat - dlat, "lon": lon - dlon},
    ]


def test_parcel_admin_upload_and_check_results(panel: dict[str, object]) -> None:
    from app.parcels import area_acres, small_polygon

    client: TestClient = panel["client"]  # type: ignore[assignment]
    headers = panel["headers"]  # type: ignore[assignment]
    claim = "KV-2026-100001"

    # Admin-only uploads.
    geojson = small_polygon(16.505, 81.11, 1500)
    for who in ("farmer", "vaa", "officer", "mao"):
        assert (
            client.post(
                "/admin/parcels",
                headers=headers[who],
                json={"village": "Rampur", "survey_no": "42/1", "geojson": geojson},
            ).status_code
            == 403
        )
    assert (
        client.post(
            "/admin/parcels",
            headers=headers["admin"],
            json={"village": "Rampur", "survey_no": "42/1", "geojson": geojson},
        ).status_code
        == 200
    )
    uploaded = client.post(
        "/admin/parcels",
        headers=headers["admin"],
        json={"village": "  rampur ", "survey_no": " 42/1 ", "geojson": geojson},
    ).json()
    assert uploaded["village_key"] == "rampur"
    assert uploaded["survey_key"] == "42/1"
    assert abs(uploaded["area_acres"] - area_acres(geojson)) < 0.01
    assert uploaded["geojson"] == geojson

    data = detail_of(panel, claim)
    check = data["parcel_check"]
    assert check["result"] == "inside"
    assert check["parcel_id"] == uploaded["id"]
    assert check["survey_no"] == "42/1"
    assert check["area_acres"] and check["area_acres"] > 2000
    assert check["distance_m"] and check["distance_m"] > 15
    assert check["geometry"] == geojson
    assert all(flag["code"] != "parcelMismatch" for flag in data["flags"])
    queue_row = client.get("/vaa/claims?q=100001", headers=headers["vaa"]).json()[
        "items"
    ][0]
    assert "parcelMismatch" not in queue_row["flags"]

    # Boundary passes within the accuracy tolerance -> ambiguous.
    near = small_polygon(16.50015, 81.1, 20)
    client.post(
        "/admin/parcels",
        headers=headers["admin"],
        json={"village": "Rampur", "survey_no": "42/1", "geojson": near},
    )
    data = detail_of(panel, claim)
    assert data["parcel_check"]["result"] == "ambiguous"
    assert data["parcel_check"]["distance_m"] is not None
    assert data["parcel_check"]["distance_m"] <= 15
    assert any(
        flag == {"code": "parcelMismatch", "detail": "ambiguous"}
        for flag in data["flags"]
    )

    # Clearly away from the polygon -> outside.
    far = small_polygon(16.4, 81.0, 100)
    client.post(
        "/admin/parcels",
        headers=headers["admin"],
        json={"village": "Rampur", "survey_no": "42/1", "geojson": far},
    )
    data = detail_of(panel, claim)
    assert data["parcel_check"]["result"] == "outside"
    assert data["parcel_check"]["distance_m"] > 100
    assert any(
        flag == {"code": "parcelMismatch", "detail": "outside"}
        for flag in data["flags"]
    )

    # No parcel for that survey number -> no_map, no mismatch flag.
    unrelated = detail_of(panel, "KV-2026-100003")
    assert unrelated["parcel_check"]["result"] == "no_map"
    assert unrelated["parcel_check"]["geometry"] is None
    assert unrelated["parcel_check"]["parcel_id"] is None

    # Invalid GeoJSON is rejected.
    for bad in (
        {"type": "Point", "coordinates": [81.1, 16.5]},
        {"type": "Polygon", "coordinates": []},
        {
            "type": "Polygon",
            "coordinates": [[[0, 0], [1, 1], [2, 2], [0, 0]]],
        },
        {"type": "Polygon", "coordinates": [[[0, 0], [200, 0], [0, 0]]]},
    ):
        assert (
            client.post(
                "/admin/parcels",
                headers=headers["admin"],
                json={"village": "Rampur", "survey_no": "X", "geojson": bad},
            ).status_code
            == 422
        )
    assert (
        client.post(
            "/admin/parcels",
            headers=headers["admin"],
            json={"village": " ", "survey_no": "X", "geojson": geojson},
        ).status_code
        == 422
    )

    # Village boundary upload is admin-only and shows up in detail.
    assert (
        client.post(
            "/admin/villages/rampur/boundary",
            headers=headers["vaa"],
            json={"geojson": geojson},
        ).status_code
        == 403
    )
    village_geo = small_polygon(16.5, 81.1, 2000)
    uploaded_village = client.post(
        "/admin/villages/rampur/boundary",
        headers=headers["admin"],
        json={"geojson": village_geo},
    )
    assert uploaded_village.status_code == 200, uploaded_village.text
    assert uploaded_village.json()["village_key"] == "rampur"
    assert uploaded_village.json()["village"] == "Rampur"
    assert detail_of(panel, claim)["village_boundary"] == village_geo
    assert (
        client.post(
            "/admin/villages/rampur/boundary",
            headers=headers["admin"],
            json={"geojson": {"type": "Point", "coordinates": [0, 0]}},
        ).status_code
        == 422
    )


def test_boundary_capture_history_area_and_parcel_update(
    panel: dict[str, object],
) -> None:
    from app.db import BoundaryCapture
    from sqlalchemy.orm import Session
    from app.db import engine

    client: TestClient = panel["client"]  # type: ignore[assignment]
    headers = panel["headers"]  # type: ignore[assignment]
    claim = "KV-2026-100003"  # declared 3.0 acres, no photos, Shivpur survey 99

    bad_cases = [
        {"client_id": "boundary-0001", "survey_no": "99", "points": square_points(16.5, 81.1, 50)[:2]},
        {
            "client_id": "boundary-0001",
            "survey_no": "99",
            "points": [
                {"lat": 16.5, "lon": 81.1},
                {"lat": 16.51, "lon": 81.11},
                {"lat": 16.52, "lon": 81.12},
            ],
        },
        {
            "client_id": "boundary-0001",
            "survey_no": " ",
            "points": square_points(16.5, 81.1, 50),
        },
        {
            "client_id": "boundary-0001",
            "survey_no": "99",
            "points": [{"lat": 95, "lon": 81.1}, {"lat": 16.5, "lon": 81.2}, {"lat": 16.4, "lon": 81.3}],
        },
    ]
    for bad in bad_cases:
        assert action(panel, claim, "boundary", bad).status_code == 422
    out_of_scope = action(
        panel,
        "KV-2026-100004",
        "boundary",
        {"client_id": "boundary-0001", "survey_no": "1", "points": square_points(16.5, 81.1, 50)},
    )
    assert out_of_scope.status_code == 403
    assert (
        action(
            panel,
            claim,
            "boundary",
            {"client_id": "boundary-0001", "survey_no": "99", "points": square_points(16.6, 81.2, 55)},
            who="farmer",
        ).status_code
        == 403
    )

    body = {
        "client_id": "boundary-0001",
        "survey_no": " 99 ",
        "points": square_points(16.6, 81.2, 55.0),
    }
    first = action(panel, claim, "boundary", body)
    assert first.status_code == 200, first.text
    captured = first.json()
    assert captured["survey_no"] == "99"
    assert abs(captured["area_acres"] - 2.99) < 0.1
    assert captured["declared_acres"] == 3.0
    assert captured["tolerance_acres"] == 0.3
    assert captured["within_tolerance"] is True
    assert abs(captured["difference_acres"]) <= 0.3
    assert captured["captured_at"]
    assert captured["geojson"]["type"] == "Polygon"
    ring = captured["geojson"]["coordinates"][0]
    assert ring[0] == ring[-1] and len(ring) == 5

    replay = action(panel, claim, "boundary", body)
    assert replay.status_code == 200
    assert replay.json() == captured

    bigger = action(
        panel,
        claim,
        "boundary",
        {
            "client_id": "boundary-0002",
            "survey_no": "99",
            "points": square_points(16.6, 81.2, 220.0),
        },
    )
    assert bigger.status_code == 200, bigger.text
    second = bigger.json()
    assert second["area_acres"] > 40
    assert second["within_tolerance"] is False
    assert second["difference_acres"] > 0

    with Session(engine) as db:
        assert db.query(BoundaryCapture).filter_by(claim_id=claim).count() == 2
        from app.db import Audit, Parcel, VaaAction

        assert db.query(VaaAction).filter_by(claim_id=claim, action="boundary").count() == 2
        assert db.query(Audit).filter_by(action="vaa_boundary", target=claim).count() == 2
        parcel = db.query(Parcel).filter_by(village_key="shivpur", survey_key="99").one()
        assert round(parcel.area_acres, 3) == second["area_acres"]

    data = detail_of(panel, claim)
    assert data["boundary"]["geojson"] == second["geojson"]
    assert data["boundary"]["area_acres"] == second["area_acres"]
    assert data["parcel_check"]["result"] == "ambiguous"  # parcel exists, no photos
    assert data["parcel_check"]["geometry"] == second["geojson"]

    # Forwarded claims are closed to new field actions.
    confirm = action(
        panel,
        "KV-2026-100002",
        "confirm",
        {"client_id": "confirm-0001"},
    )
    assert confirm.status_code == 200
    import json
    from app.db import Verification
    from app.db import engine as test_engine
    with Session(test_engine) as db:
        db.add(Verification(claim_id="KV-2026-100002",fingerprint="saved",result_json=json.dumps(dict(claim_id="KV-2026-100002",outcome="pass",photos=[],reasons=[],weather=dict(days=7,rain_mm=0,max_c=30,max_kmh=5)))))
        db.commit()
    forward = action(
        panel,
        "KV-2026-100002",
        "forward",
        {"client_id": "forward-0001","survey_confirmed":True,"evidence_confirmed":True},
    )
    assert forward.status_code == 200
    blocked = action(
        panel,
        "KV-2026-100002",
        "boundary",
        {
            "client_id": "boundary-0003",
            "survey_no": "7",
            "points": square_points(16.6, 81.2, 55.0),
        },
    )
    assert blocked.status_code == 409


def test_photo_endpoint_scope_and_headers(panel: dict[str, object]) -> None:
    from app.db import Original, engine
    from sqlalchemy.orm import Session

    client: TestClient = panel["client"]  # type: ignore[assignment]
    headers = panel["headers"]  # type: ignore[assignment]
    detail = detail_of(panel, "KV-2026-100001")
    photo_id = detail["photos"][0]["id"]
    with Session(engine) as db:
        db.add(Original(evidence_id=photo_id, jpeg=b"fake-jpeg-bytes"))
        db.commit()
    response = client.get(
        f"/vaa/claims/KV-2026-100001/photos/{photo_id}", headers=headers["vaa"]
    )
    assert response.status_code == 200
    assert response.content == b"fake-jpeg-bytes"
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["cache-control"] == "private, no-store"

    removed = client.delete(
        f"/admin/vaa/{panel['ids']['vaa2']}/villages/rampur",  # type: ignore[index]
        headers=headers["admin"],
    )
    assert removed.status_code == 200
    other = client.get(
        f"/vaa/claims/KV-2026-100001/photos/{photo_id}", headers=headers["vaa2"]
    )
    assert other.status_code == 403
    restored = client.post(
        f"/admin/vaa/{panel['ids']['vaa2']}/villages",  # type: ignore[index]
        headers=headers["admin"],
        json={"village": "Rampur"},
    )
    assert restored.status_code == 200
    missing = client.get(
        "/vaa/claims/KV-2026-100001/photos/999999", headers=headers["vaa"]
    )
    assert missing.status_code == 404
    for who in ("farmer", "mao", "admin", "officer"):
        assert (
            client.get(
                f"/vaa/claims/KV-2026-100001/photos/{photo_id}",
                headers=headers[who],
            ).status_code
            == 403
        )
    assert (
        client.get(
            f"/vaa/claims/KV-2026-100003/photos/{photo_id}", headers=headers["vaa"]
        ).status_code
        == 404
    )


def test_rephoto_clears_old_batch_and_upload_resets_queue(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import UTC, datetime, timedelta
    from unittest.mock import Mock

    from app import evidence
    from app.auth import issue
    from app.db import (
        Claim,
        Evidence,
        Role,
        Status,
        Transition,
        User,
        VaaReview,
        VaaState,
        VaaVillage,
        Verification,
        engine,
        village_key,
    )
    from app.main import app
    from app.weather import Weather
    from demo import fixture
    from sqlalchemy.orm import Session

    with Session(engine) as db:
        farmer = User(username="farmer", password_hash=b"x", role=Role.farmer)
        vaa = User(username="vaa", password_hash=b"x", role=Role.vaa, scope_codes='["M1"]')
        db.add_all([farmer, vaa])
        db.flush()
        db.add(
            VaaVillage(
                user_id=vaa.id,
                village="Rampur",
                village_key=village_key("Rampur"),
                active=True,
            )
        )
        claim = Claim(
            id="KV-2026-200001",
            farmer_id=farmer.id,
            crop="Rice",
            damage_type="flood",
            loss_date=datetime.now(UTC).date() - timedelta(days=1),
            area_acres=2.0,
            village="Rampur",
            village_key="rampur",
            survey_no="42/1",
            status=Status.submitted,
        )
        db.add(claim)
        db.flush()
        db.add(
            Transition(
                claim_id=claim.id,
                actor_id=farmer.id,
                status=Status.submitted,
                timestamp=datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=5),
            )
        )
        db.commit()
        farmer_headers = {
            "Authorization": "Bearer " + issue(farmer).access_token
        }
        vaa_headers = {"Authorization": "Bearer " + issue(vaa).access_token}

    monkeypatch.setattr(
        evidence,
        "lookup",
        Mock(return_value=Weather(days=7, rain_mm=80, max_c=32, max_kmh=22)),
    )
    monkeypatch.setattr(
        evidence, "predict", Mock(return_value=[("flood", 0.95)] * 3)
    )
    client = TestClient(app)
    path = "/claims/KV-2026-200001/evidence"
    first_files = [
        ("photos", (f"p{i}.jpg", fixture(i), "image/jpeg")) for i in range(3)
    ]
    uploaded = client.post(path, files=first_files, headers=farmer_headers)
    assert uploaded.status_code == 201, uploaded.text

    detail = client.get("/vaa/claims/KV-2026-200001", headers=vaa_headers).json()
    assert len(detail["photos"]) == 3
    assert detail["vaa_state"] == "new"

    requested = client.post(
        "/vaa/claims/KV-2026-200001/request",
        headers=vaa_headers,
        json={
            "client_id": "rephoto-0001",
            "kind": "rephoto",
            "reason": "Send sharp daylight photos",
        },
    )
    assert requested.status_code == 200, requested.text
    after_request = requested.json()
    assert after_request["status"] == "returned"
    assert after_request["vaa_state"] == "returned"
    assert after_request["photos"] == []
    assert after_request["actions"] == ["flag", "boundary"]
    assert after_request["history"][-1]["action"] == "rephoto"
    with Session(engine) as db:
        assert db.query(Evidence).count() == 0
        assert db.query(Verification).count() == 0

    # Farmer uploads a fresh batch after the re-photo request.
    second_files = [
        ("photos", (f"q{i}.jpg", fixture(i + 3), "image/jpeg")) for i in range(3)
    ]
    second = client.post(path, files=second_files, headers=farmer_headers)
    assert second.status_code == 201, second.text
    detail = client.get("/vaa/claims/KV-2026-200001", headers=vaa_headers).json()
    assert detail["status"] == "under_review"
    assert detail["vaa_state"] == "new"
    assert len(detail["photos"]) == 3
    assert detail["actions"][0] == "confirm"
    with Session(engine) as db:
        review = db.get(VaaReview, "KV-2026-200001")
        assert review is not None and review.state == VaaState.new
        assert db.query(Verification).count() == 1
        assert db.query(Evidence).count() == 3



def test_ambiguous_village_and_empty_mandal_are_isolated(panel):
    from app.db import Claim, User, engine
    from app.scope import village_routes

    client, headers = panel["client"], panel["headers"]
    with Session(engine) as db:
        assert village_routes(db, {"rampur"})["rampur"][0] == "M1"
        db.get(User, panel["ids"]["vaa2"]).scope_codes = '["M2"]'
        db.get(User, panel["ids"]["mao"]).scope_codes = None
        db.get(Claim, "KV-2026-100001").mandal_lgd = None
        db.commit()
        assert village_routes(db, {"rampur"}) == {}
    for who in ("vaa", "vaa2"):
        assert client.get("/vaa/claims/KV-2026-100001", headers=headers[who]).status_code == 403
    assert client.get("/claims", headers=headers["mao"]).json() == []
    assert client.get("/mao/workload", headers=headers["mao"]).json()["totals"] == {}



def test_admin_mandal_overview(panel):
    client, headers = panel["client"], panel["headers"]
    assert client.get("/admin/mandals", headers=headers["mao"]).status_code == 403
    overview = client.get("/admin/mandals", headers=headers["admin"]).json()
    group, = overview["mandals"]
    assert group["code"] == "M1" and group["maos"] == ["mao"]
    assert len(group["vaas"]) == 2 and group["total"] == 5
    assert group["vaas"][0]["villages"] == ["Rampur", "Shivpur"]
