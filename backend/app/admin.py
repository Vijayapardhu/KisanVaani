"""Admin-only read endpoints with global (all-mandal) visibility.

These endpoints bypass the village/mandal scoping that applies to VAA and MAO
accounts. An admin sees every claim across all mandals. Evidence access is
read-only and phone numbers are masked by default.
"""

import csv
import io
import json
from datetime import UTC, date, datetime, timedelta
from statistics import median
from math import ceil
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, text, update

from .auth import DB, require
from .evidence import Farmer
from .db import (
    AlertReceipt,
    Audit,
    ChatPhoto,
    Claim,
    ClaimEvent,
    ClaimFlag,
    CropCalendar,
    Evidence,
    EscalationRule,
    FieldPin,
    FieldTask,
    Grievance,
    HolidayCalendar,
    MandalBoundary,
    Notification,
    PaymentRecord,
    PerformanceMetric,
    Role,
    Status,
    Transition,
    User,
    VaaReview,
    VaaState,
    VillageArea,
    VaaVillage,
    village_key,
)
from .mandal import IST, OPEN, resolve_point
from .mao import audit as mao_audit, export_audit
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


# ---------------------------------------------------------------------------
# Audit search (admin only, global)
# ---------------------------------------------------------------------------

class AuditRow(BaseModel):
    id: int
    at: str
    actor: str | None
    role: str | None
    action: str
    target: str | None
    claim_id: str | None
    ip: str | None


class AuditPage(BaseModel):
    items: list[AuditRow]
    total: int
    pages: int


@router.get("/admin/audit")
def admin_audit(
    db: DB,
    user: Admin,
    response: Response,
    actor: str | None = Query(None),
    action: str | None = Query(None),
    target: str | None = Query(None),
    claim_id: str | None = Query(None),
    from_date: str | None = Query(None),
    to_date: str | None = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
) -> AuditPage:
    """Search the admin audit log by actor, action, target, date range."""
    response.headers["Cache-Control"] = "no-store"
    stmt = select(Audit, User.username).join(
        User, User.id == Audit.user_id, isouter=True
    )
    if actor:
        stmt = stmt.where(func.lower(User.username).contains(actor.lower(), autoescape=True))
    if action:
        stmt = stmt.where(Audit.action == action)
    if target:
        stmt = stmt.where(func.lower(Audit.target).contains(target.lower(), autoescape=True))
    if claim_id:
        stmt = stmt.where(Audit.claim_id == claim_id)
    if from_date:
        stmt = stmt.where(Audit.timestamp >= from_date)
    if to_date:
        stmt = stmt.where(Audit.timestamp <= to_date)
    stmt = stmt.order_by(Audit.timestamp.desc())
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(stmt.offset((page - 1) * limit).limit(limit)).all()
    items = [
        AuditRow(
            id=r.Audit.id,
            at=r.Audit.timestamp.isoformat() if r.Audit.timestamp else None,
            actor=r.username,
            role=r.Audit.role.value if r.Audit.role else None,
            action=r.Audit.action,
            target=r.Audit.target,
            claim_id=r.Audit.claim_id,
            ip=r.Audit.ip,
        )
        for r in rows
    ]
    return AuditPage(items=items, total=total, pages=max(1, (total + limit - 1) // limit))


@router.get("/admin/audit.csv")
def admin_audit_csv(
    db: DB,
    user: Admin,
    request: Request,
    actor: str | None = Query(None),
    action: str | None = Query(None),
    target: str | None = Query(None),
    claim_id: str | None = Query(None),
    from_date: str | None = Query(None),
    to_date: str | None = Query(None),
) -> StreamingResponse:
    """Export the admin audit log as CSV."""
    stmt = select(Audit, User.username).join(
        User, User.id == Audit.user_id, isouter=True
    )
    if actor:
        stmt = stmt.where(func.lower(User.username).contains(actor.lower(), autoescape=True))
    if action:
        stmt = stmt.where(Audit.action == action)
    if target:
        stmt = stmt.where(func.lower(Audit.target).contains(target.lower(), autoescape=True))
    if claim_id:
        stmt = stmt.where(Audit.claim_id == claim_id)
    if from_date:
        stmt = stmt.where(Audit.timestamp >= from_date)
    if to_date:
        stmt = stmt.where(Audit.timestamp <= to_date)
    stmt = stmt.order_by(Audit.timestamp.desc())
    rows = db.execute(stmt).all()

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        ["id", "at", "actor", "role", "action", "target", "claim_id", "ip"]
    )
    for r in rows:
        writer.writerow(
            [
                r.Audit.id,
                r.Audit.timestamp.isoformat() if r.Audit.timestamp else "",
                r.username or "",
                r.Audit.role.value if r.Audit.role else "",
                r.Audit.action,
                r.Audit.target or "",
                r.Audit.claim_id or "",
                r.Audit.ip or "",
            ]
        )
    export_audit(db, user, request, len(rows), "csv")
    content = output.getvalue()
    return StreamingResponse(
        iter([content]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="admin-audit.csv"'},
    )


# ---------------------------------------------------------------------------
# Admin reports (comparative periods + processing times)
# ---------------------------------------------------------------------------

class ReportSummary(BaseModel):
    generated_at: str
    total: int
    by_status: dict[str, int]
    by_crop: dict[str, int]
    by_damage: dict[str, int]
    by_village: dict[str, int]
    total_area_acres: float
    pending_mao_review: int
    waiting_48h: int
    escalations: int
    median_decision_hours: float | None
    p90_decision_hours: float | None
    decided: int
    undecided: int
    repeat_returns: int
    mandals: list[str]


@router.get("/admin/reports/summary")
def admin_report_summary(
    db: DB,
    user: Admin,
    from_date: str | None = Query(None),
    to_date: str | None = Query(None),
    mandal: str = Query(""),
) -> ReportSummary:
    """Comparative admin report across all mandals."""
    stmt = select(Claim)
    if from_date:
        stmt = stmt.where(Claim.loss_date >= from_date)
    if to_date:
        stmt = stmt.where(Claim.loss_date <= to_date)
    if mandal:
        stmt = stmt.where(Claim.mandal_lgd == mandal)
    claims = db.execute(stmt).all()

    now = datetime.now(UTC)
    cutoff = now - timedelta(hours=48)

    total = len(claims)
    by_status: dict[str, int] = {}
    by_crop: dict[str, int] = {}
    by_damage: dict[str, int] = {}
    by_village: dict[str, int] = {}
    total_area = 0.0
    pending_mao = 0
    waiting_48h = 0
    for c in claims:
        by_status[c.status.value] = by_status.get(c.status.value, 0) + 1
        by_crop[c.crop] = by_crop.get(c.crop, 0) + 1
        by_damage[c.damage_type] = by_damage.get(c.damage_type, 0) + 1
        by_village[c.village] = by_village.get(c.village, 0) + 1
        total_area += c.area_acres or 0
        if c.status == Status.mao_review:
            pending_mao += 1

    # Waiting 48h: claims in mao_review entered before cutoff
    entered = dict(
        db.execute(
            select(Transition.claim_id, func.max(Transition.timestamp))
            .where(Transition.claim_id.in_([c.id for c in claims]))
            .where(Transition.status == Status.mao_review)
            .group_by(Transition.claim_id)
        ).all()
    )
    for cid, stamp in entered.items():
        if stamp and (now - stamp.replace(tzinfo=UTC)).total_seconds() >= 48 * 3600:
            waiting_48h += 1

    # Decision timing
    times = []
    returns_count = 0
    entered_map = {}
    decided = set()
    for cid, status, stamp in db.execute(
        select(Transition.claim_id, Transition.status, Transition.timestamp)
        .where(Transition.claim_id.in_([c.id for c in claims]))
        .order_by(Transition.id)
    ):
        if status == Status.mao_review:
            entered_map[cid] = stamp
        if status == Status.returned_to_vaa:
            returns_count += 1
        if cid in entered_map and cid not in decided and status in {
            Status.returned_to_vaa,
            Status.verified,
            Status.rejected,
        }:
            decided.add(cid)
            times.append(max(0, (stamp - entered_map[cid].replace(tzinfo=UTC)).total_seconds() / 3600))

    times.sort()
    median_hours = None
    p90_hours = None
    if times:
        from statistics import median
        from math import ceil
        median_hours = round(median(times), 2)
        p90_hours = round(times[ceil(0.9 * len(times)) - 1], 2)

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

    return ReportSummary(
        generated_at=now.isoformat(),
        total=total,
        by_status=by_status,
        by_crop=by_crop,
        by_damage=by_damage,
        by_village=by_village,
        total_area_acres=round(total_area, 2),
        pending_mao_review=pending_mao,
        waiting_48h=waiting_48h,
        escalations=escalation_count,
        median_decision_hours=median_hours,
        p90_decision_hours=p90_hours,
        decided=len(decided),
        undecided=total - len(decided),
        repeat_returns=returns_count,
        mandals=sorted({c.mandal_lgd for c in claims if c.mandal_lgd}),
    )


@router.get("/admin/reports/summary.csv")
def admin_report_csv(
    db: DB,
    user: Admin,
    request: Request,
    from_date: str | None = Query(None),
    to_date: str | None = Query(None),
    mandal: str = Query(""),
) -> StreamingResponse:
    """Export admin report as CSV."""
    stmt = select(Claim)
    if from_date:
        stmt = stmt.where(Claim.loss_date >= from_date)
    if to_date:
        stmt = stmt.where(Claim.loss_date <= to_date)
    if mandal:
        stmt = stmt.where(Claim.mandal_lgd == mandal)
    claims = db.execute(stmt).all()
    export_audit(db, user, request, len(claims), "csv")

    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        [
            "claim_id", "status", "crop", "damage_type", "village", "survey_no",
            "loss_date", "area_acres", "mandal_lgd", "assigned_vaa_id",
        ]
    )
    for c in sorted(claims, key=lambda x: x.id):
        writer.writerow(
            [
                c.id, c.status.value, c.crop, c.damage_type, c.village, c.survey_no,
                c.loss_date.isoformat(), c.area_acres, c.mandal_lgd or "",
                c.assigned_vaa_id or "",
            ]
        )
    content = output.getvalue()
    return StreamingResponse(
        iter([content]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="admin-report.csv"'},
    )


@router.get("/admin/reports/summary.pdf")
def admin_report_pdf(
    db: DB,
    user: Admin,
    request: Request,
    from_date: str | None = Query(None),
    to_date: str | None = Query(None),
    mandal: str = Query(""),
) -> StreamingResponse:
    """Export admin report as PDF."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    stmt = select(Claim)
    if from_date:
        stmt = stmt.where(Claim.loss_date >= from_date)
    if to_date:
        stmt = stmt.where(Claim.loss_date <= to_date)
    if mandal:
        stmt = stmt.where(Claim.mandal_lgd == mandal)
    claims = db.execute(stmt).all()
    export_audit(db, user, request, len(claims), "pdf")

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title="Admin Summary Report")
    styles = getSampleStyleSheet()
    story = [Paragraph("KisanVaani Admin Summary Report", styles["Title"])]
    period = f"{from_date or 'all'} to {to_date or 'all'}"
    story.append(Paragraph(f"Period (loss date): {period}", styles["Normal"]))
    story.append(Paragraph(f"Total claims: {len(claims)}", styles["Normal"]))
    story.append(Spacer(1, 12))

    by_status: dict[str, int] = {}
    by_crop: dict[str, int] = {}
    by_damage: dict[str, int] = {}
    by_village: dict[str, int] = {}
    for c in claims:
        by_status[c.status.value] = by_status.get(c.status.value, 0) + 1
        by_crop[c.crop] = by_crop.get(c.crop, 0) + 1
        by_damage[c.damage_type] = by_damage.get(c.damage_type, 0) + 1
        by_village[c.village] = by_village.get(c.village, 0) + 1

    def add_table(title: str, mapping: dict[str, int]) -> None:
        story.append(Paragraph(title, styles["Heading2"]))
        rows = [["Value", "Count"]] + [[str(k), str(v)] for k, v in sorted(mapping.items())]
        if len(rows) == 1:
            rows.append(["—", "0"])
        table = Table(rows, hAlign="LEFT")
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e6efe9")),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#b9c9bf")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
        ]))
        story.append(table)
        story.append(Spacer(1, 10))

    add_table("Claims by status", by_status)
    add_table("Claims by crop", by_crop)
    add_table("Claims by damage type", by_damage)
    add_table("Claims by village", by_village)
    doc.build(story)
    content = buf.getvalue()
    return StreamingResponse(
        iter([content]),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="admin-report.pdf"'},
    )


# ---------------------------------------------------------------------------
# Fraud pattern detection
# ---------------------------------------------------------------------------

class FraudPattern(BaseModel):
    type: str
    severity: str
    description: str
    claim_ids: list[str]
    farmer_ids: list[int]
    details: dict


@router.get("/admin/fraud/detect")
def detect_fraud(
    db: DB, user: Admin
) -> list[FraudPattern]:
    """Scan for cross-claim fraud patterns: shared phones, reused photos,
    and GPS clusters."""
    patterns: list[FraudPattern] = []

    # 1. Same phone across multiple farmer accounts
    phone_claims: dict[str, list[int]] = {}
    users = db.scalars(select(User).where(User.role == Role.farmer)).all()
    for u in users:
        if u.phone:
            phone_claims.setdefault(u.phone, []).append(u.id)
    for phone, ids in phone_claims.items():
        if len(ids) > 1:
            claims = db.scalars(
                select(Claim.id).where(Claim.farmer_id.in_(ids))
            ).all()
            patterns.append(
                FraudPattern(
                    type="shared_phone",
                    severity="high",
                    description=f"Phone {phone} linked to {len(ids)} farmer accounts",
                    claim_ids=claims,
                    farmer_ids=ids,
                    details={"phone": phone, "account_count": len(ids)},
                )
            )

    # 2. Same pHash across claims (reused photos)
    phash_claims: dict[str, list[str]] = {}
    evidence_rows = db.scalars(select(Evidence)).all()
    for e in evidence_rows:
        phash_claims.setdefault(e.phash, []).append(e.claim_id)
    for phash, claim_ids in phash_claims.items():
        if len(claim_ids) > 1:
            farmers = set()
            for cid in claim_ids:
                c = db.get(Claim, cid)
                if c:
                    farmers.add(c.farmer_id)
            patterns.append(
                FraudPattern(
                    type="reused_photo",
                    severity="critical",
                    description=f"pHash {phash} appears in {len(claim_ids)} claims",
                    claim_ids=claim_ids,
                    farmer_ids=list(farmers),
                    details={"phash": phash, "claim_count": len(claim_ids)},
                )
            )

    # 3. GPS clusters: many claims from same coordinates by different farmers
    from collections import Counter
    gps_claims: dict[tuple[float, float], list[str]] = {}
    for e in evidence_rows:
        if e.latitude is not None and e.longitude is not None:
            key = (round(e.latitude, 4), round(e.longitude, 4))
            gps_claims.setdefault(key, []).append(e.claim_id)
    for coord, claim_ids in gps_claims.items():
        if len(claim_ids) > 3:
            farmers = set()
            for cid in claim_ids:
                c = db.get(Claim, cid)
                if c:
                    farmers.add(c.farmer_id)
            if len(farmers) > 1:
                patterns.append(
                    FraudPattern(
                        type="gps_cluster",
                        severity="medium",
                        description=f"GPS {coord} used by {len(farmers)} farmers across {len(claim_ids)} claims",
                        claim_ids=claim_ids,
                        farmer_ids=list(farmers),
                        details={"lat": coord[0], "lon": coord[1]},
                    )
                )

    return patterns

class RouteCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    village: str | None = Field(default=None, max_length=120)
    village_key: str | None = Field(default=None, max_length=120)
    mandal_lgd: str | None = Field(default=None, max_length=32)
    reason: str = Field(min_length=3, max_length=500)


@router.post("/admin/claims/{cid}/route")
def admin_route_correction(
    cid: str,
    data: RouteCorrection,
    request: Request,
    db: DB,
    user: Admin,
) -> dict:
    """Manually correct a claim's routing (village/mandal). Admin override."""
    claim = db.get(Claim, cid)
    if claim is None:
        raise HTTPException(404, "unknownClaim")
    old_village = claim.village
    old_village_key = claim.village_key
    old_mandal = claim.mandal_lgd
    new_village = data.village or old_village
    new_village_key = (data.village_key or village_key(new_village or "")).lower()
    new_mandal = data.mandal_lgd or old_mandal

    claim.village = new_village
    claim.village_key = new_village_key
    claim.mandal_lgd = new_mandal
    mao_audit(
        db,
        user,
        request,
        "admin_route_correction",
        cid,
        json.dumps(
            {
                "old_village": old_village,
                "new_village": new_village,
                "old_village_key": old_village_key,
                "new_village_key": new_village_key,
                "old_mandal": old_mandal,
                "new_mandal": new_mandal,
            },
            ensure_ascii=False,
        ),
    )
    db.commit()
    return {
        "id": claim.id,
        "village": claim.village,
        "village_key": claim.village_key,
        "mandal_lgd": claim.mandal_lgd,
    }


# ---------------------------------------------------------------------------
# Grievance redressal
# ---------------------------------------------------------------------------

class GrievanceIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    claim_id: str | None = Field(default=None, max_length=20)
    complaint_type: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=3, max_length=1000)


class GrievanceOut(BaseModel):
    id: int
    claim_id: str | None
    complaint_type: str
    description: str
    status: str
    resolution: str | None
    created_at: datetime


class GrievanceDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    status: str = Field(pattern=r"^(resolved|rejected)$")
    resolution: str | None = Field(default=None, max_length=1000)


@router.post("/grievances")
def submit_grievance(
    data: GrievanceIn,
    request: Request,
    db: DB,
    user: Farmer,
) -> GrievanceOut:
    """Farmer submits a grievance against an officer or claim."""
    if data.claim_id:
        claim = db.get(Claim, data.claim_id)
        if not claim:
            raise HTTPException(404, "unknownClaim")
    row = Grievance(
        farmer_id=user.id,
        claim_id=data.claim_id,
        complaint_type=data.complaint_type,
        description=data.description,
        status="open",
    )
    db.add(row)
    db.flush()
    audit(db, user, request, "grievance_submit", str(row.id))
    db.commit()
    return GrievanceOut.model_validate(row)


@router.get("/admin/grievances")
def list_grievances(
    db: DB,
    user: Admin,
    status: str | None = Query(None),
) -> list[GrievanceOut]:
    """Admin lists grievances, optionally filtered by status."""
    stmt = select(Grievance).order_by(Grievance.created_at.desc())
    if status:
        stmt = stmt.where(Grievance.status == status)
    rows = db.scalars(stmt).all()
    return [GrievanceOut.model_validate(r) for r in rows]


@router.patch("/admin/grievances/{gid}")
def resolve_grievance(
    gid: int,
    data: GrievanceDecision,
    request: Request,
    db: DB,
    user: Admin,
) -> GrievanceOut:
    """Admin resolves or rejects a grievance."""
    row = db.get(Grievance, gid)
    if row is None:
        raise HTTPException(404, "unknownGrievance")
    if row.status != "open":
        raise HTTPException(409, "grievanceAlreadyDecided")
    row.status = data.status
    row.resolution = data.resolution
    row.resolved_by = user.id
    row.resolved_at = datetime.now(UTC).replace(tzinfo=None)
    audit(db, user, request, f"grievance_{data.status}", str(gid))
    db.commit()
    return GrievanceOut.model_validate(row)


# ---------------------------------------------------------------------------
# Claim merge (duplicate resolution)
# ---------------------------------------------------------------------------

class MergeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source_claim_id: str = Field(min_length=1, max_length=20)
    target_claim_id: str = Field(min_length=1, max_length=20)
    reason: str = Field(min_length=3, max_length=500)


@router.post("/admin/claims/merge")
def merge_claims(
    data: MergeRequest,
    request: Request,
    db: DB,
    user: Admin,
) -> dict:
    """Merge a duplicate claim (source) into the original (target).

    Transfers evidence, transitions, audit records, and flags from source to
    target. The source claim is marked as merged_into and excluded from
    normal queries.
    """
    source_id = data.source_claim_id
    target_id = data.target_claim_id

    if source_id == target_id:
        raise HTTPException(422, "sameClaim")

    source = db.get(Claim, source_id)
    target = db.get(Claim, target_id)
    if not source or not target:
        raise HTTPException(404, "unknownClaim")
    if source.deleted_at is not None or target.deleted_at is not None:
        raise HTTPException(409, "claimDeleted")
    if source.merged_into is not None:
        raise HTTPException(409, "alreadyMerged")
    if target.merged_into is not None:
        raise HTTPException(409, "targetMerged")

    # Transfer evidence rows
    db.execute(
        update(Evidence)
        .where(Evidence.claim_id == source_id)
        .values(claim_id=target_id)
    )

    # Transfer field pins
    db.execute(
        update(FieldPin)
        .where(FieldPin.claim_id == source_id)
        .values(claim_id=target_id)
    )

    # Transfer chat photos
    db.execute(
        update(ChatPhoto)
        .where(ChatPhoto.claim_id == source_id)
        .values(claim_id=target_id)
    )

    # Transfer transitions
    db.execute(
        update(Transition)
        .where(Transition.claim_id == source_id)
        .values(claim_id=target_id)
    )

    # Transfer claim events
    db.execute(
        update(ClaimEvent)
        .where(ClaimEvent.claim_id == source_id)
        .values(claim_id=target_id)
    )

    # Transfer audit records
    db.execute(
        update(Audit)
        .where(Audit.claim_id == source_id)
        .values(claim_id=target_id)
    )

    # Transfer flags
    db.execute(
        update(ClaimFlag)
        .where(ClaimFlag.claim_id == source_id)
        .values(claim_id=target_id)
    )

    # Transfer VAA actions
    from .db import VaaAction
    db.execute(
        update(VaaAction)
        .where(VaaAction.claim_id == source_id)
        .values(claim_id=target_id)
    )

    # Transfer notifications
    from .db import VaaNotification, Notification
    db.execute(
        update(VaaNotification)
        .where(VaaNotification.claim_id == source_id)
        .values(claim_id=target_id)
    )
    db.execute(
        update(Notification)
        .where(Notification.claim_id == source_id)
        .values(claim_id=target_id)
    )

    # Mark source as merged into target
    source.merged_into = target_id
    mao_audit(
        db,
        user,
        request,
        "claim_merge",
        target_id,
        json.dumps(
            {
                "source": source_id,
                "target": target_id,
                "reason": data.reason,
            },
            ensure_ascii=False,
        ),
    )
    db.commit()
    return {
        "source_claim_id": source_id,
        "target_claim_id": target_id,
        "reason": data.reason,
    }


# ---------------------------------------------------------------------------
# SLA tracking
# ---------------------------------------------------------------------------

class SlaMetrics(BaseModel):
    total_claims: int
    claims_entered_mao_review: int
    avg_time_to_first_decision_hours: float | None
    median_time_to_first_decision_hours: float | None
    p90_time_to_first_decision_hours: float | None
    claims_over_48h: int
    claims_over_72h: int
    avg_time_to_verification_hours: float | None


@router.get("/admin/sla/metrics")
def sla_metrics(
    db: DB, user: Admin,
    from_date: str | None = Query(None),
    to_date: str | None = Query(None),
) -> SlaMetrics:
    """SLA metrics: time from MAO review entry to first decision."""
    from math import ceil
    from statistics import median

    now = datetime.now(UTC)
    stmt = select(Transition.claim_id, Transition.status, Transition.timestamp).where(
        Transition.status.in_([Status.mao_review, Status.verified, Status.rejected, Status.returned_to_vaa])
    )
    if from_date:
        stmt = stmt.where(Transition.timestamp >= from_date)
    if to_date:
        stmt = stmt.where(Transition.timestamp <= to_date)

    rows = db.execute(stmt).all()
    entered: dict[str, datetime] = {}
    decided: dict[str, datetime] = {}
    for cid, status, stamp in rows:
        if status == Status.mao_review and cid not in entered:
            entered[cid] = stamp
        if status in (Status.verified, Status.rejected, Status.returned_to_vaa) and cid in entered and cid not in decided:
            decided[cid] = stamp

    total_claims = len(entered)
    times = []
    over_48h = 0
    over_72h = 0
    for cid, entered_at in entered.items():
        if cid in decided:
            delta = (decided[cid] - entered_at.replace(tzinfo=UTC)).total_seconds() / 3600
            times.append(delta)
            if delta > 48:
                over_48h += 1
            if delta > 72:
                over_72h += 1

    times.sort()
    median_hours = None
    p90_hours = None
    avg_hours = None
    if times:
        avg_hours = sum(times) / len(times)
        median_hours = median(times)
        p90_hours = times[ceil(0.9 * len(times)) - 1]

    return SlaMetrics(
        total_claims=total_claims,
        claims_entered_mao_review=total_claims,
        avg_time_to_first_decision_hours=round(avg_hours, 2) if avg_hours else None,
        median_time_to_first_decision_hours=round(median_hours, 2) if median_hours else None,
        p90_time_to_first_decision_hours=round(p90_hours, 2) if p90_hours else None,
        claims_over_48h=over_48h,
        claims_over_72h=over_72h,
        avg_time_to_verification_hours=None,
    )


# ---------------------------------------------------------------------------
# Data retention policy
# ---------------------------------------------------------------------------

class DataRetention(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    retention_years: int = Field(default=7, ge=1, le=50)
    dry_run: bool = Field(default=True)


@router.post("/admin/data-retention")
def data_retention(
    data: DataRetention,
    request: Request,
    db: DB,
    user: Admin,
) -> dict:
    """Archive claims older than retention_years by soft-deleting them.

    Returns the count of claims that would be (or were) affected.
    Claims with open statuses (submitted, under_review, vaa_review,
    mao_review, returned, returned_to_vaa) are never auto-archived.
    """
    from datetime import timedelta

    cutoff = datetime.now(UTC) - timedelta(days=data.retention_years * 365)
    closed_statuses = {
        Status.verified, Status.approved, Status.rejected,
        Status.settled, Status.withdrawn,
    }
    rows = db.execute(
        select(Claim.id)
        .where(
            Claim.deleted_at.is_(None),
            Claim.merged_into.is_(None),
            Claim.created_at < cutoff,
            Claim.status.in_(closed_statuses),
        )
    ).all()
    affected = [row.id for row in rows]

    if not data.dry_run:
        db.execute(
            update(Claim)
            .where(Claim.id.in_(affected))
            .values(
                deleted_at=datetime.now(UTC).replace(tzinfo=None),
                deleted_by=user.id,
            )
        )
        audit(
            db,
            user,
            request,
            "data_retention_archive",
            str(len(affected)),
        )
        db.commit()

    return {
        "dry_run": data.dry_run,
        "retention_years": data.retention_years,
        "cutoff_date": cutoff.isoformat(),
        "claims_affected": len(affected),
        "claim_ids": affected[:100],
    }


# ---------------------------------------------------------------------------
# Section 6: Crop Calendar & Holiday Calendar
# ---------------------------------------------------------------------------

class CropCalendarIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    crop: str = Field(min_length=1, max_length=50)
    district: str | None = Field(default=None, max_length=80)
    state: str | None = Field(default=None, max_length=80)
    planting_start: str | None = None
    planting_end: str | None = None
    harvest_start: str | None = None
    harvest_end: str | None = None


class CropCalendarOut(CropCalendarIn):
    id: int
    active: bool


class HolidayCalendarIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    holiday_name: str = Field(min_length=1, max_length=100)
    holiday_date: str
    district: str | None = Field(default=None, max_length=80)
    state: str | None = Field(default=None, max_length=80)


class HolidayCalendarOut(HolidayCalendarIn):
    id: int
    active: bool


@router.get("/admin/calendar/crops")
def list_crop_calendar(db: DB, user: Admin) -> list[CropCalendarOut]:
    rows = db.scalars(select(CropCalendar).where(CropCalendar.active.is_(True))).all()
    return [CropCalendarOut.model_validate(r) for r in rows]


@router.post("/admin/calendar/crops")
def create_crop_calendar(
    data: CropCalendarIn, request: Request, db: DB, user: Admin
) -> CropCalendarOut:
    row = CropCalendar(**data.model_dump())
    db.add(row)
    audit(db, user, request, "crop_calendar_create", data.crop)
    db.commit()
    return CropCalendarOut.model_validate(row)


@router.get("/admin/calendar/holidays")
def list_holiday_calendar(db: DB, user: Admin) -> list[HolidayCalendarOut]:
    rows = db.scalars(select(HolidayCalendar).where(HolidayCalendar.active.is_(True))).all()
    return [HolidayCalendarOut.model_validate(r) for r in rows]


@router.post("/admin/calendar/holidays")
def create_holiday_calendar(
    data: HolidayCalendarIn, request: Request, db: DB, user: Admin
) -> HolidayCalendarOut:
    row = HolidayCalendar(**data.model_dump())
    db.add(row)
    audit(db, user, request, "holiday_calendar_create", data.holiday_name)
    db.commit()
    return HolidayCalendarOut.model_validate(row)


# ---------------------------------------------------------------------------
# Section 7: Weather Alerts for Farmers
# ---------------------------------------------------------------------------

class WeatherAlertIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    alert_type: str = Field(pattern=r"^(heavy_rain|drought|hail|frost|flood)$")
    severity: str = Field(pattern=r"^(low|medium|high|critical)$")
    message: str = Field(min_length=3, max_length=500)
    effective_from: str
    effective_to: str | None = None
    district: str | None = Field(default=None, max_length=80)
    state: str | None = Field(default=None, max_length=80)


class WeatherAlertOut(WeatherAlertIn):
    id: int
    created_at: datetime


@router.post("/admin/weather-alerts")
def create_weather_alert(
    data: WeatherAlertIn, request: Request, db: DB, user: Admin
) -> WeatherAlertOut:
    row = WeatherAlert(**data.model_dump())
    db.add(row)
    db.flush()
    audit(db, user, request, "weather_alert_create", str(row.id))
    db.commit()
    return WeatherAlertOut.model_validate(row)


@router.get("/admin/weather-alerts")
def list_weather_alerts(db: DB, user: Admin) -> list[WeatherAlertOut]:
    rows = db.scalars(select(WeatherAlert).order_by(WeatherAlert.created_at.desc())).all()
    return [WeatherAlertOut.model_validate(r) for r in rows]


@router.get("/farmer/weather-alerts")
def farmer_weather_alerts(
    db: DB, user: Farmer, district: str | None = Query(None)
) -> list[WeatherAlertOut]:
    now = datetime.now(UTC)
    stmt = select(WeatherAlert).where(
        WeatherAlert.effective_from <= now,
        (WeatherAlert.effective_to.is_(None)) | (WeatherAlert.effective_to >= now),
    )
    if district:
        stmt = stmt.where(WeatherAlert.district == district)
    elif user.district_lgd:
        stmt = stmt.where(WeatherAlert.district == user.district_lgd)
    elif user.state:
        stmt = stmt.where(WeatherAlert.state == user.state)
    rows = db.scalars(stmt.order_by(WeatherAlert.effective_from.desc())).all()
    return [WeatherAlertOut.model_validate(r) for r in rows]


# ---------------------------------------------------------------------------
# Section 7: Payment Tracking
# ---------------------------------------------------------------------------

class PaymentRecordIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    claim_id: str = Field(min_length=1, max_length=20)
    payment_status: str = Field(pattern=r"^(pending|initiated|completed|failed)$")
    transaction_id: str | None = Field(default=None, max_length=100)
    amount: float | None = Field(default=None, ge=0)
    failure_reason: str | None = Field(default=None, max_length=500)


class PaymentRecordOut(PaymentRecordIn):
    id: int
    payment_date: datetime | None
    created_at: datetime


@router.post("/admin/payments")
def record_payment(
    data: PaymentRecordIn, request: Request, db: DB, user: Admin
) -> PaymentRecordOut:
    claim = db.get(Claim, data.claim_id)
    if not claim:
        raise HTTPException(404, "unknownClaim")
    row = PaymentRecord(
        claim_id=data.claim_id,
        payment_status=data.payment_status,
        transaction_id=data.transaction_id,
        amount=data.amount,
        failure_reason=data.failure_reason,
        payment_date=datetime.now(UTC).replace(tzinfo=None)
        if data.payment_status == "completed"
        else None,
    )
    db.add(row)
    audit(db, user, request, "payment_record", data.claim_id)
    db.commit()
    return PaymentRecordOut.model_validate(row)


@router.get("/admin/payments")
def list_payments(
    db: DB, user: Admin, status: str | None = Query(None)
) -> list[PaymentRecordOut]:
    stmt = select(PaymentRecord)
    if status:
        stmt = stmt.where(PaymentRecord.payment_status == status)
    rows = db.scalars(stmt.order_by(PaymentRecord.created_at.desc())).all()
    return [PaymentRecordOut.model_validate(r) for r in rows]


@router.get("/farmer/payments")
def farmer_payments(db: DB, user: Farmer) -> list[PaymentRecordOut]:
    rows = db.scalars(
        select(PaymentRecord)
        .join(Claim, PaymentRecord.claim_id == Claim.id)
        .where(Claim.farmer_id == user.id)
        .order_by(PaymentRecord.created_at.desc())
    ).all()
    return [PaymentRecordOut.model_validate(r) for r in rows]


# ---------------------------------------------------------------------------
# Section 8: Escalation Rules
# ---------------------------------------------------------------------------

class EscalationRuleIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    rule_name: str = Field(min_length=1, max_length=100)
    trigger_hours: int = Field(ge=1)
    trigger_level: str = Field(pattern=r"^(vaa|mao|admin|department)$")


class EscalationRuleOut(EscalationRuleIn):
    id: int
    active: bool


@router.get("/admin/escalation-rules")
def list_escalation_rules(db: DB, user: Admin) -> list[EscalationRuleOut]:
    rows = db.scalars(select(EscalationRule).where(EscalationRule.active.is_(True))).all()
    return [EscalationRuleOut.model_validate(r) for r in rows]


@router.post("/admin/escalation-rules")
def create_escalation_rule(
    data: EscalationRuleIn, request: Request, db: DB, user: Admin
) -> EscalationRuleOut:
    row = EscalationRule(**data.model_dump())
    db.add(row)
    audit(db, user, request, "escalation_rule_create", data.rule_name)
    db.commit()
    return EscalationRuleOut.model_validate(row)


# ---------------------------------------------------------------------------
# Section 8: Performance Metrics
# ---------------------------------------------------------------------------

class PerformanceMetricOut(BaseModel):
    id: int
    user_id: int
    metric_type: str
    metric_value: float
    period_start: date
    period_end: date
    created_at: datetime


@router.get("/admin/performance-metrics")
def list_performance_metrics(
    db: DB,
    user: Admin,
    metric_type: str | None = Query(None),
    user_id: int | None = Query(None),
) -> list[PerformanceMetricOut]:
    stmt = select(PerformanceMetric)
    if metric_type:
        stmt = stmt.where(PerformanceMetric.metric_type == metric_type)
    if user_id:
        stmt = stmt.where(PerformanceMetric.user_id == user_id)
    rows = db.scalars(stmt.order_by(PerformanceMetric.created_at.desc())).all()
    return [PerformanceMetricOut.model_validate(r) for r in rows]


@router.post("/admin/performance-metrics")
def record_performance_metric(
    data: PerformanceMetricOut,
    request: Request,
    db: DB,
    user: Admin,
) -> PerformanceMetricOut:
    row = PerformanceMetric(
        user_id=data.user_id,
        metric_type=data.metric_type,
        metric_value=data.metric_value,
        period_start=data.period_start,
        period_end=data.period_end,
    )
    db.add(row)
    audit(db, user, request, "performance_metric_record", str(row.id))
    db.commit()
    return PerformanceMetricOut.model_validate(row)


# ---------------------------------------------------------------------------
# Section 8: Bulk Operations
# ---------------------------------------------------------------------------

class BulkClaimAction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    claim_ids: list[str] = Field(min_length=1, max_length=100)
    action: str = Field(pattern=r"^(approve|reject|return|forward|reassign)$")
    reason: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=500)
    target_vaa_id: int | None = None


@router.post("/admin/claims/bulk-action")
def bulk_claim_action(
    data: BulkClaimAction,
    request: Request,
    db: DB,
    user: Admin,
) -> dict:
    results = []
    for claim_id in data.claim_ids:
        claim = db.get(Claim, claim_id)
        if not claim:
            results.append({"claim_id": claim_id, "error": "unknownClaim"})
            continue
        if claim.deleted_at is not None:
            results.append({"claim_id": claim_id, "error": "deleted"})
            continue

        old_status = claim.status
        try:
            if data.action == "approve" and claim.status in {Status.verified}:
                claim.status = Status.approved
            elif data.action == "reject" and claim.status in {
                Status.mao_review, Status.verified, Status.returned_to_vaa
            }:
                claim.status = Status.rejected
            elif data.action == "return" and claim.status in {
                Status.mao_review, Status.under_review
            }:
                claim.status = Status.returned_to_vaa
            elif data.action == "forward" and claim.status in {
                Status.submitted, Status.under_review
            }:
                claim.status = Status.mao_review
            elif data.action == "reassign" and data.target_vaa_id:
                claim.assigned_vaa_id = data.target_vaa_id
            else:
                results.append({"claim_id": claim_id, "error": "invalidTransition"})
                continue

            audit(db, user, request, f"bulk_{data.action}", claim_id)
            results.append(
                {
                    "claim_id": claim_id,
                    "old_status": old_status.value,
                    "new_status": claim.status.value,
                }
            )
        except Exception as e:
            results.append({"claim_id": claim_id, "error": str(e)})

    db.commit()
    return {"processed": len(data.claim_ids), "results": results}
