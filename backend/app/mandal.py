"""Read-only MAO register, location index and summary for a single filter set."""

import json
import math
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select

from .auth import DB, require
from .db import (
    Claim,
    ClaimFlag,
    Evidence,
    FieldPin,
    FieldTask,
    MandalBoundary,
    Role,
    Status,
    Transition,
    User,
    VaaReview,
    VaaState,
)
from .notify import scope_codes
from .parcels import locate, polygons

router = APIRouter(prefix="/mao")
Officer = Annotated[User, Depends(require(Role.mao))]
IST = timezone(timedelta(hours=5, minutes=30))
OPEN = {
    Status.submitted,
    Status.under_review,
    Status.vaa_review,
    Status.mao_review,
    Status.returned,
    Status.returned_to_vaa,
}
LOCATION = Literal["mapped", "missing", "invalid", "conflict", "unresolved"]
PAGE_SIZE = 25


def resolve_point(samples, shape):
    """Prefer a pin, then the most accurate photo. Never count a claim twice."""
    if not samples:
        return None, "missing"
    valid = [
        (lat, lon, acc, source)
        for lat, lon, acc, source in samples
        if -85 <= lat <= 85 and -180 <= lon <= 180 and (lat or lon)
    ]
    if not valid:
        return None, "invalid"
    lat, lon, accuracy, source = min(
        valid, key=lambda p: (p[3] != "pin", p[2] if p[2] is not None else math.inf)
    )
    for y, x, acc, _ in valid:
        distance = math.hypot(y - lat, (x - lon) * math.cos(math.radians(lat))) * 111320
        # Pilot triage threshold, never a finding of fraud.
        if distance > max(500, (accuracy or 0) + (acc or 0)):
            return None, "conflict"
        if shape:
            inside, gap = locate(y, x, shape)
            if not inside and gap > max(15, acc or 0):
                return None, "conflict"
    return [round(lat, 3), round(lon, 3)], source


def location_inputs(db, ids, codes):
    samples = defaultdict(list)
    for pin in db.scalars(select(FieldPin).where(FieldPin.claim_id.in_(ids))):
        samples[pin.claim_id].append(
            (pin.latitude, pin.longitude, pin.accuracy_m, "pin")
        )
    photos = select(
        Evidence.claim_id, Evidence.latitude, Evidence.longitude, Evidence.accuracy_m
    )
    for cid, lat, lon, acc in db.execute(
        photos.where(Evidence.claim_id.in_(ids)).order_by(Evidence.id)
    ):
        samples[cid].append((lat, lon, acc, "photo"))
    boundaries = {}
    shapes = {}
    for area in db.scalars(
        select(MandalBoundary).where(MandalBoundary.mandal_lgd.in_(codes))
    ):
        try:
            geo = json.loads(area.geojson)
            key = (area.mandal_lgd, area.village_key)
            shapes[key] = polygons(geo)
            boundaries[key] = geo
        except (TypeError, ValueError):
            continue
    return samples, shapes, boundaries


def data(
    db: DB,
    user: Officer,
    response: Response,
    from_date: date | None = None,
    to_date: date | None = None,
    mandal: str = "",
    village: str = "",
    crop: str = "",
    damage: str = "",
    owner: int | None = None,
    farmer: int | None = None,
    status: Status | None = None,
    location: LOCATION | None = None,
    q: str = Query("", max_length=100),
    page: int = Query(1, ge=1),
    order: Literal["latest", "oldest", "waiting"] = "latest",
    waiting: bool = False,
    work: Literal["visit", "correction", "flagged"] | None = None,
):
    response.headers["Cache-Control"] = "no-store"
    if from_date and to_date and from_date > to_date:
        raise HTTPException(422, "invalidDateRange")
    now = datetime.now(UTC)
    codes = scope_codes(user) - {"", "*"}
    # Explicit mandals only. Unknown jurisdictions never enter these aggregates.
    scope = Claim.mandal_lgd.in_(codes)
    stmt = select(Claim).where(scope, Claim.deleted_at.is_(None), Claim.merged_into.is_(None))
    if from_date:
        stmt = stmt.where(Claim.loss_date >= from_date)
    if to_date:
        stmt = stmt.where(Claim.loss_date <= to_date)
    if crop:
        stmt = stmt.where(Claim.crop == crop)
    if damage:
        stmt = stmt.where(Claim.damage_type == damage)
    if mandal:
        stmt = stmt.where(Claim.mandal_lgd == mandal)
    if village:
        stmt = stmt.where(Claim.village_key == village)
    if work == "flagged":
        stmt = stmt.where(
            Claim.id.in_(select(ClaimFlag.claim_id))
            | Claim.id.in_(
                select(VaaReview.claim_id).where(VaaReview.state == VaaState.flagged)
            )
        )
    elif work:
        stmt = stmt.where(
            Claim.id.in_(
                select(FieldTask.claim_id).where(
                    FieldTask.kind == work, FieldTask.state != "reviewed"
                )
            )
        )
    if farmer is not None:
        stmt = stmt.where(Claim.farmer_id == farmer)
    if owner == 0:
        stmt = stmt.where(Claim.assigned_vaa_id.is_(None), Claim.status.in_(OPEN))
    elif owner:
        stmt = stmt.where(Claim.assigned_vaa_id == owner)
    if status:
        stmt = stmt.where(Claim.status == status)
    if q.strip():
        term = q.strip().lower()
        stmt = stmt.where(
            func.lower(Claim.id).contains(term, autoescape=True)
            | func.lower(Claim.survey_no).contains(term, autoescape=True)
        )
    rows = db.execute(
        stmt.with_only_columns(
            Claim.id,
            Claim.loss_date,
            Claim.farmer_id,
            Claim.village,
            Claim.village_key,
            Claim.mandal_lgd,
            Claim.status,
            Claim.assigned_vaa_id,
            Claim.crop,
            Claim.damage_type,
        ).order_by(Claim.loss_date.desc(), Claim.id.desc())
    ).all()
    ids = stmt.with_only_columns(Claim.id)
    samples, shapes, boundaries = location_inputs(db, ids, codes)
    started = dict(
        db.execute(
            select(Transition.claim_id, func.max(Transition.timestamp))
            .where(Transition.claim_id.in_(ids), Transition.status == Status.mao_review)
            .group_by(Transition.claim_id)
        ).all()
    )
    options = db.execute(
        select(
            Claim.village_key,
            Claim.village,
            Claim.crop,
            Claim.damage_type,
            Claim.assigned_vaa_id,
        )
        .where(scope)
        .distinct()
    ).all()
    owners = {
        u.id: u.name or u.username
        for u in db.scalars(
            select(User).where(
                User.id.in_({r.assigned_vaa_id for r in options if r.assigned_vaa_id}),
                User.role == Role.vaa,
            )
        )
        if scope_codes(u) & codes
    }
    villages = {}
    items = []
    farmers = set()
    trend = Counter()
    stats = Counter(
        total=0,
        farmers=0,
        mao_review=0,
        returned_to_vaa=0,
        unassigned=0,
        mapped=0,
        missing=0,
        invalid=0,
        conflict=0,
        waiting=0,
    )
    for c in rows:
        key = (c.mandal_lgd, c.village_key)
        point, source = resolve_point(samples[c.id], shapes.get(key))
        if (
            location
            and location != ("mapped" if point else source)
            and not (location == "unresolved" and not point)
        ):
            continue
        entered = started.get(c.id) if c.status == Status.mao_review else None
        hours = (
            max(0, int((now - entered.replace(tzinfo=UTC)).total_seconds() / 3600))
            if entered
            else None
        )
        delayed = hours is not None and hours >= 48
        if waiting and not delayed:
            continue
        farmers.add(c.farmer_id)
        stats["total"] += 1
        stats[c.status.value] += 1
        stats["mapped" if point else source] += 1
        stats["waiting"] += int(delayed)
        stats["unassigned"] += int(c.assigned_vaa_id is None and c.status in OPEN)
        trend[c.loss_date] += 1
        group = villages.setdefault(
            key,
            {
                "key": c.village_key,
                "village": c.village.strip(),
                "mandal": c.mandal_lgd,
                "total": 0,
                "pending": 0,
                "returned": 0,
                "geometry": boundaries.get(key),
            },
        )
        group["total"] += 1
        group["pending"] += int(c.status == Status.mao_review)
        group["returned"] += int(c.status == Status.returned_to_vaa)
        items.append(
            {
                "id": c.id,
                "village": c.village,
                "crop": c.crop,
                "damage": c.damage_type,
                "loss": c.loss_date,
                "status": c.status,
                "owner": owners.get(c.assigned_vaa_id),
                "hours": hours,
                "point": point,
                "source": source,
            }
        )
    stats["farmers"] = len(farmers)
    stats["unresolved"] = len(items) - stats["mapped"]
    if order == "oldest":
        items.reverse()
    if order == "waiting":
        items.sort(
            key=lambda r: r["hours"] if r["hours"] is not None else -1, reverse=True
        )
    end = to_date or now.astimezone(IST).date()
    days = [end - timedelta(days=i) for i in reversed(range(7))]
    start = (page - 1) * PAGE_SIZE
    return {
        "_ids": [r["id"] for r in items],
        "stats": dict(stats),
        "generated": now,
        "mandals": sorted(codes),
        "options": {
            "villages": dict(
                sorted((r.village_key, r.village.strip()) for r in options)
            ),
            "crops": sorted({r.crop for r in options}),
            "damage": sorted({r.damage_type for r in options}),
            "owners": owners,
            "statuses": list(Status),
        },
        "villages": sorted(villages.values(), key=lambda r: -r["total"]),
        "trend": [{"day": d, "count": trend[d]} for d in days],
        "items": items[start : start + PAGE_SIZE],
        "pages": math.ceil(len(items) / PAGE_SIZE),
        "points": [r for r in items if r["point"]],
    }


Snapshot = Annotated[dict, Depends(data)]


@router.get("/overview")
def overview(snapshot: Snapshot):
    return {k: v for k, v in snapshot.items() if k not in {"items", "pages", "_ids"}}


@router.get("/map")
def claim_map(snapshot: Snapshot):
    return overview(snapshot)


@router.get("/register")
def register(snapshot: Snapshot):
    return {
        k: v
        for k, v in snapshot.items()
        if k not in {"points", "villages", "trend", "_ids"}
    }
