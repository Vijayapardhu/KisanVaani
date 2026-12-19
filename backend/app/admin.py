"""Admin-only read endpoints with global (all-mandal) visibility.

These endpoints bypass the village/mandal scoping that applies to VAA and MAO
accounts. An admin sees every claim across all mandals. Evidence access is
read-only and phone numbers are masked by default.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, text

from .auth import DB, require
from .db import (
    AlertReceipt,
    Audit,
    Claim,
    ClaimEvent,
    ClaimFlag,
    Evidence,
    FieldPin,
    FieldTask,
    MandalBoundary,
    Notification,
    Role,
    Status,
    Transition,
    User,
    VaaReview,
    VaaState,
    VillageArea,
    VaaVillage,
)
from .mandal import IST, OPEN, resolve_point
from .mao import audit as mao_audit
from .notify import deadline_at, scope_codes
from .parcels import locate, polygons

router = APIRouter()
Admin = Annotated[User, Depends(require(Role.admin))]

PAGE_SIZE = 50


def mask_phone(value: str | None) -> str | None:
    if not value:
        return None
    digits = "".join(ch for ch in value if ch.isdigit())
    if len(digits) <= 4:
        return value
    return "****" + digits[-4:]


class ClaimRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    village: str
    village_key: str
    mandal_lgd: str | None
    crop: str
    damage_type: str
    loss_date: str
    status: str
    assigned_vaa_id: int | None
    owner: str | None
    hours: int | None
    delayed: bool
    point: list[float] | None
    source: str


class ClaimsPage(BaseModel):
    items: list[ClaimRow]
    stats: dict[str, int]
    pages: int
    total: int
    mandals: list[str]
    options: dict


@router.get("/admin/overview")
def admin_overview(db: DB, user: Admin, response: Response) -> dict:
    """Global KPIs for the admin overview dashboard."""
    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(UTC)
    cutoff = now - timedelta(hours=48)

    total_claims = db.scalar(select(func.count(Claim.id))) or 0
    pending_mao = (
        db.scalar(select(func.count(Claim.id)).where(Claim.status == Status.mao_review))
        or 0
    )
    waiting_48h = db.execute(
        select(func.count(Claim.id))
        .join(Transition, Transition.claim_id == Claim.id)
        .where(
            Claim.status == Status.mao_review,
            Transition.status == Status.mao_review,
            Transition.timestamp <= cutoff,
        )
        .group_by(Claim.id)
    ).rowcount
    coverage_gaps = db.execute(
        select(Claim.village_key, Claim.village)
        .where(Claim.mandal_lgd.is_not(None))
        .group_by(Claim.village_key, Claim.village)
        .having(func.count(Claim.id) > 0)
    ).all()
    assigned_villages = {
        row.village_key
        for row in db.execute(
            select(VaaVillage.village_key).where(VaaVillage.active.is_(True))
        )
    }
    gaps = [
        (k, v)
        for k, v in coverage_gaps
        if k not in assigned_villages
    ]

    mandal_count = (
        db.scalar(
            select(func.count(func.distinct(Claim.mandal_lgd))).where(
                Claim.mandal_lgd.is_not(None)
            )
        )
        or 0
    )
    mao_count = (
        db.scalar(select(func.count(User.id)).where(User.role == Role.mao))
        or 0
    )
    vaa_count = (
        db.scalar(select(func.count(User.id)).where(User.role == Role.vaa))
        or 0
    )
    village_count = (
        db.scalar(select(func.count(func.distinct(Claim.village_key))))
        or 0
    )
    escalation_count = db.execute(
        select(func.count()).select_from(
            select(Claim.id)
            .join(Transition, Transition.claim_id == Claim.id)
            .where(
                Claim.status == Status.mao_review,
                Transition.status == Status.mao_review,
                Transition.timestamp <= now - timedelta(hours=72),
            )
            .group_by(Claim.id)
        ).subquery()
    ).scalar() or 0

    return {
        "mandals": mandal_count,
        "maos": mao_count,
        "vaas": vaa_count,
        "villages": village_count,
        "coverage_gaps": len(gaps),
        "claim_volume": total_claims,
        "pending_mao_review": pending_mao,
        "waiting_48h": waiting_48h,
        "escalations": escalation_count,
        "generated": now,
    }


@router.get("/admin/claims")
def admin_claims(
    db: DB,
    user: Admin,
    response: Response,
    from_date: str | None = Query(None),
    to_date: str | None = Query(None),
    mandal: str = Query(""),
    village: str = Query(""),
    crop: str = Query(""),
    damage: str = Query(""),
    owner: int | None = Query(None),
    farmer: int | None = Query(None),
    status: str | None = Query(None),
    location: str | None = Query(None),
    q: str = Query("", max_length=100),
    page: int = Query(1, ge=1),
    order: str = Query("latest"),
    waiting: bool = Query(False),
    work: str | None = Query(None),
) -> ClaimsPage:
    """All claims across every mandal — admin global register."""
    response.headers["Cache-Control"] = "no-store"
    now = datetime.now(UTC)

    stmt = select(Claim)
    if from_date:
        stmt = stmt.where(Claim.loss_date >= from_date)
    if to_date:
        stmt = stmt.where(Claim.loss_date <= to_date)
    if mandal:
        stmt = stmt.where(Claim.mandal_lgd == mandal)
    if village:
        stmt = stmt.where(Claim.village_key == village)
    if crop:
        stmt = stmt.where(Claim.crop == crop)
    if damage:
        stmt = stmt.where(Claim.damage_type == damage)
    if owner == 0:
        stmt = stmt.where(Claim.assigned_vaa_id.is_(None), Claim.status.in_(OPEN))
    elif owner:
        stmt = stmt.where(Claim.assigned_vaa_id == owner)
    if farmer is not None:
        stmt = stmt.where(Claim.farmer_id == farmer)
    if status:
        try:
            stmt = stmt.where(Claim.status == Status(status))
        except ValueError:
            raise HTTPException(422, "invalidStatus")
    if q.strip():
        term = q.strip().lower()
        stmt = stmt.where(
            func.lower(Claim.id).contains(term, autoescape=True)
            | func.lower(Claim.survey_no).contains(term, autoescape=True)
        )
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

    ids = stmt.with_only_columns(Claim.id)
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

    # Location / point resolution for every claim (admin sees all).
    samples: dict[str, list] = {}
    for pin in db.scalars(select(FieldPin).where(FieldPin.claim_id.in_(ids))):
        samples.setdefault(pin.claim_id, []).append(
            (pin.latitude, pin.longitude, pin.accuracy_m, "pin")
        )
    photos = select(
        Evidence.claim_id, Evidence.latitude, Evidence.longitude, Evidence.accuracy_m
    )
    for cid, lat, lon, acc in db.execute(
        photos.where(Evidence.claim_id.in_(ids)).order_by(Evidence.id)
    ):
        samples.setdefault(cid, []).append((lat, lon, acc, "photo"))

    codes = {c.mandal_lgd for c in rows if c.mandal_lgd}
    shapes = {}
    for area in db.scalars(
        select(MandalBoundary).where(MandalBoundary.mandal_lgd.in_(codes))
    ):
        try:
            geo = __import__("json").loads(area.geojson)
            key = (area.mandal_lgd, area.village_key)
            shapes[key] = polygons(geo)
        except (TypeError, ValueError):
            continue

    started = dict(
        db.execute(
            select(Transition.claim_id, func.max(Transition.timestamp))
            .where(Transition.claim_id.in_(ids), Transition.status == Status.mao_review)
            .group_by(Transition.claim_id)
        ).all()
    )

    owners = {
        u.id: u.name or u.username
        for u in db.scalars(
            select(User).where(
                User.id.in_({r.assigned_vaa_id for r in rows if r.assigned_vaa_id}),
                User.role == Role.vaa,
            )
        )
    }

    items: list[ClaimRow] = []
    stats = {
        "total": 0,
        "farmers": 0,
        "submitted": 0,
        "under_review": 0,
        "vaa_review": 0,
        "mao_review": 0,
        "returned_to_vaa": 0,
        "verified": 0,
        "approved": 0,
        "rejected": 0,
        "settled": 0,
        "withdrawn": 0,
        "mapped": 0,
        "missing": 0,
        "invalid": 0,
        "conflict": 0,
        "unresolved": 0,
        "waiting": 0,
    }
    farmers: set[int] = set()
    trend: dict = {}

    for c in rows:
        key = (c.mandal_lgd, c.village_key)
        claim_samples = samples.get(c.id, [])
        valid = [
            (lat, lon, acc, source)
            for lat, lon, acc, source in claim_samples
            if -85 <= lat <= 85 and -180 <= lon <= 180 and (lat or lon)
        ]
        point = None
        source = "missing"
        if valid:
            lat, lon, accuracy, source = min(
                valid, key=lambda p: (p[3] != "pin", p[2] if p[2] is not None else float("inf"))
            )
            for y, x, acc, _ in valid:
                distance = __import__("math").hypot(
                    y - lat, (x - lon) * __import__("math").cos(__import__("math").radians(lat))
                ) * 111320
                if distance > max(500, (accuracy or 0) + (acc or 0)):
                    point = None
                    source = "conflict"
                    break
                shape = shapes.get(key)
                if shape:
                    inside, gap = locate(y, x, shape)
                    if not inside and gap > max(15, acc or 0):
                        point = None
                        source = "conflict"
                        break
            if point is not None:
                point = [round(lat, 3), round(lon, 3)]

        entered = started.get(c.id) if c.status == Status.mao_review else None
        hours = None
        delayed = False
        if entered:
            hours = max(0, int((now - entered.replace(tzinfo=UTC)).total_seconds() / 3600))
            delayed = hours >= 48
        if waiting and not delayed:
            continue

        farmers.add(c.farmer_id)
        stats["total"] += 1
        stats[c.status.value] += 1
        stats["mapped" if point else source] += 1
        stats["waiting"] += int(delayed)
        trend[c.loss_date] = trend.get(c.loss_date, 0) + 1

        items.append(
            ClaimRow(
                id=c.id,
                village=c.village,
                village_key=c.village_key,
                mandal_lgd=c.mandal_lgd,
                crop=c.crop,
                damage_type=c.damage_type,
                loss_date=str(c.loss_date),
                status=c.status.value,
                assigned_vaa_id=c.assigned_vaa_id,
                owner=owners.get(c.assigned_vaa_id),
                hours=hours,
                delayed=delayed,
                point=point,
                source=source,
            )
        )

    stats["farmers"] = len(farmers)
    stats["unresolved"] = len(items) - stats["mapped"]

    if order == "oldest":
        items.reverse()
    if order == "waiting":
        items.sort(key=lambda r: r.hours if r.hours is not None else -1, reverse=True)

    start = (page - 1) * PAGE_SIZE
    page_items = items[start : start + PAGE_SIZE]

    options = db.execute(
        select(
            Claim.village_key,
            Claim.village,
            Claim.crop,
            Claim.damage_type,
            Claim.assigned_vaa_id,
        ).distinct()
    ).all()
    villages = sorted({(r.village_key, r.village.strip()) for r in options})
    crops = sorted({r.crop for r in options})
    damage_types = sorted({r.damage_type for r in options})

    return ClaimsPage(
        items=page_items,
        stats=stats,
        pages=max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE),
        total=len(items),
        mandals=sorted(codes),
        options={
            "villages": dict(villages),
            "crops": crops,
            "damage": damage_types,
            "owners": owners,
            "statuses": [s.value for s in Status],
        },
    )


@router.get("/admin/claims/{cid}")
def admin_claim_detail(cid: str, db: DB, user: Admin) -> dict:
    """Read-only claim detail for admin inspection."""
    claim = db.get(Claim, cid)
    if claim is None:
        raise HTTPException(404, "unknownClaim")

    farmer = db.get(User, claim.farmer_id)
    transitions = db.execute(
        select(Transition, User.username)
        .join(User, User.id == Transition.actor_id, isouter=True)
        .where(Transition.claim_id == cid)
        .order_by(Transition.timestamp)
    ).all()
    events = db.execute(
        select(ClaimEvent, User.username)
        .join(User, User.id == ClaimEvent.user_id, isouter=True)
        .where(ClaimEvent.claim_id == cid)
        .order_by(ClaimEvent.created_at)
    ).all()
    actions = db.execute(
        select(Audit, User.username)
        .join(User, User.id == Audit.user_id, isouter=True)
        .where(Audit.claim_id == cid)
        .order_by(Audit.timestamp)
    ).all()
    flags = db.execute(
        select(ClaimFlag).where(ClaimFlag.claim_id == cid)
    ).all()
    evidence = db.execute(
        select(Evidence).where(Evidence.claim_id == cid).order_by(Evidence.id)
    ).all()

    return {
        "id": claim.id,
        "farmer_id": claim.farmer_id,
        "farmer": farmer.name or farmer.username if farmer else None,
        "phone": mask_phone(farmer.phone) if farmer else None,
        "village": claim.village,
        "village_key": claim.village_key,
        "mandal_lgd": claim.mandal_lgd,
        "district_lgd": claim.district_lgd,
        "survey_no": claim.survey_no,
        "crop": claim.crop,
        "damage_type": claim.damage_type,
        "area_acres": claim.area_acres,
        "loss_date": str(claim.loss_date),
        "deadline_at": (
            claim.deadline_at.isoformat() if claim.deadline_at else None
        ),
        "status": claim.status.value,
        "assigned_vaa_id": claim.assigned_vaa_id,
        "forwarded_by_id": claim.forwarded_by_id,
        "transcript": claim.transcript,
        "created_at": claim.created_at.isoformat() if claim.created_at else None,
        "timeline": [
            {
                "at": (t.timestamp.isoformat() if t.timestamp else None),
                "actor": username,
                "status": t.status.value,
            }
            for t, username in transitions
        ],
        "events": [
            {
                "at": (e.created_at.isoformat() if e.created_at else None),
                "actor": username,
                "from_status": e.from_status,
                "to_status": e.to_status,
                "reason": e.reason,
                "note": e.note,
            }
            for e, username in events
        ],
        "actions": [
            {
                "at": (a.timestamp.isoformat() if a.timestamp else None),
                "actor": username,
                "action": a.action,
                "target": a.target,
            }
            for a, username in actions
        ],
        "flags": [{"flag_type": f.flag_type, "value": f.value} for f in flags],
        "evidence": [
            {
                "id": e.id,
                "latitude": e.latitude,
                "longitude": e.longitude,
                "taken_at": e.taken_at.isoformat() if e.taken_at else None,
                "label": e.label,
                "confidence": e.confidence,
                "source": e.source,
                "accuracy_m": e.accuracy_m,
            }
            for e in evidence
        ],
    }


@router.get("/admin/map")
def admin_map(
    db: DB,
    user: Admin,
    mandal: str = Query(""),
    village: str = Query(""),
) -> dict:
    """Claim map clusters for admin — mandal totals and per-claim points."""
    stmt = select(Claim)
    if mandal:
        stmt = stmt.where(Claim.mandal_lgd == mandal)
    if village:
        stmt = stmt.where(Claim.village_key == village)
    rows = db.execute(stmt).all()

    samples: dict[str, list] = {}
    ids = [r.id for r in rows]
    for pin in db.scalars(select(FieldPin).where(FieldPin.claim_id.in_(ids))):
        samples.setdefault(pin.claim_id, []).append(
            (pin.latitude, pin.longitude, pin.accuracy_m, "pin")
        )
    photos = select(
        Evidence.claim_id, Evidence.latitude, Evidence.longitude, Evidence.accuracy_m
    )
    for cid, lat, lon, acc in db.execute(
        photos.where(Evidence.claim_id.in_(ids)).order_by(Evidence.id)
    ):
        samples.setdefault(cid, []).append((lat, lon, acc, "photo"))

    codes = {r.mandal_lgd for r in rows if r.mandal_lgd}
    shapes = {}
    for area in db.scalars(
        select(MandalBoundary).where(MandalBoundary.mandal_lgd.in_(codes))
    ):
        try:
            geo = __import__("json").loads(area.geojson)
            key = (area.mandal_lgd, area.village_key)
            shapes[key] = polygons(geo)
        except (TypeError, ValueError):
            continue

    clusters: dict[str, dict] = {}
    points = []
    for c in rows:
        key = (c.mandal_lgd, c.village_key)
        claim_samples = samples.get(c.id, [])
        valid = [
            (lat, lon, acc, source)
            for lat, lon, acc, source in claim_samples
            if -85 <= lat <= 85 and -180 <= lon <= 180 and (lat or lon)
        ]
        point = None
        if valid:
            lat, lon, accuracy, source = min(
                valid,
                key=lambda p: (p[3] != "pin", p[2] if p[2] is not None else float("inf")),
            )
            for y, x, acc, _ in valid:
                distance = __import__("math").hypot(
                    y - lat, (x - lon) * __import__("math").cos(__import__("math").radians(lat))
                ) * 111320
                if distance > max(500, (accuracy or 0) + (acc or 0)):
                    point = None
                    break
                shape = shapes.get(key)
                if shape:
                    inside, gap = locate(y, x, shape)
                    if not inside and gap > max(15, acc or 0):
                        point = None
                        break
            if point is not None:
                point = [round(lat, 3), round(lon, 3)]

        if point:
            points.append(
                {
                    "id": c.id,
                    "lat": point[0],
                    "lon": point[1],
                    "status": c.status.value,
                    "village": c.village,
                }
            )

        mandal_code = c.mandal_lgd or "unrouted"
        cluster = clusters.setdefault(
            mandal_code,
            {"mandal": mandal_code, "total": 0, "by_status": {}},
        )
        cluster["total"] += 1
        cluster["by_status"][c.status.value] = (
            cluster["by_status"].get(c.status.value, 0) + 1
        )

    return {
        "clusters": list(clusters.values()),
        "points": points,
        "total": len(rows),
    }

