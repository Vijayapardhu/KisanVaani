import csv
import io
import json
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .auth import DB, require
from .mandal import Snapshot, IST as LOCAL_ZONE
from .db import (
    Audit,
    Claim,
    ClaimEvent,
    ClaimFlag,
    Evidence,
    FieldPin,
    FieldTask,
    VaaNotification,
    VaaVillage,
    Notification,
    ParcelCheck,
    Role,
    Status,
    Transition,
    User,
    Verification,
)
from .notify import notify, notify_maos, scan_deadlines

router = APIRouter()
MAO = Annotated[User, Depends(require(Role.mao, Role.admin))]
MAOOnly = Annotated[User, Depends(require(Role.mao))]
VAA = Annotated[User, Depends(require(Role.vaa, Role.officer, Role.admin))]
AnyOfficer = Annotated[User, Depends(require(Role.vaa, Role.officer, Role.mao, Role.admin))]
CurrentUser = Annotated[User, Depends(require(Role.farmer, Role.officer, Role.vaa, Role.mao, Role.admin,Role.insurer_assessor,Role.dao))]

from .notify import deadline_at as deadline_for
from .satellite import detail as satellite_detail

DECISION_NOTE_MAX = 1000


def _scope_codes(user: User) -> set[str]:
    if not user.scope_codes:
        return set()
    try:
        data = json.loads(user.scope_codes)
    except Exception:
        return {s.strip() for s in user.scope_codes.split(",") if s.strip()}
    if isinstance(data, list):
        return {str(x) for x in data}
    return set()


def ensure_scope(db: Session, user: User, claim: Claim, request: Request | None = None) -> None:
    if user.role == Role.admin:
        return
    codes = _scope_codes(user)
    claim_code = claim.mandal_lgd or ""
    allowed = bool(codes) and (claim_code in codes or ("*" in codes))
    # demo fallback: if no LGD assigned yet, allow only when explicitly scoped with "*"
    if not allowed:
        if request and request.client:
            db.add(Audit(user_id=user.id, role=user.role, action="scope_denied", target=claim.id, claim_id=claim.id, ip=request.client.host))
            db.commit()
        raise HTTPException(403, "Access denied")


def audit(db: Session, user: User, request: Request, action: str, claim_id: str, target: str | None = None) -> None:
    ip = request.client.host if request.client else "unknown"
    db.add(Audit(user_id=user.id, role=user.role, action=action, target=target or claim_id, claim_id=claim_id, ip=ip))


def log_event(db: Session, claim: Claim, user: User, to_status: Status, reason: str | None = None, note: str | None = None, from_status: Status | str | None = None,created_at=None) -> ClaimEvent:
    previous = from_status.value if isinstance(from_status, Status) else from_status
    if previous is None and claim.status:
        previous = claim.status.value
    event = ClaimEvent(
        created_at=created_at or datetime.now(UTC).replace(tzinfo=None),
        prev_hash=db.scalar(select(ClaimEvent.hash).where(ClaimEvent.claim_id==claim.id).order_by(ClaimEvent.id.desc()).limit(1)) or "",
        claim_id=claim.id,
        user_id=user.id,
        from_status=previous,
        to_status=to_status.value,
        reason=reason,
        note=note,
    )
    event.hash=digest(event)
    db.add(event)
    db.flush()
    return event


def ensure_flags(db: Session, claim: Claim) -> list[ClaimFlag]:
    existing = db.scalars(select(ClaimFlag).where(ClaimFlag.claim_id == claim.id)).all()
    automatic = {"verification","weather","low_confidence","gps_spread","date_mismatch"}
    if any(f.flag_type in automatic for f in existing):
        return list(existing)
    flags: list[ClaimFlag] = []
    ver = db.get(Verification, claim.id)
    if ver:
        try:
            data = json.loads(ver.result_json)
        except Exception:
            data = {}
        for reason in data.get("reasons", []):
            flags.append(ClaimFlag(claim_id=claim.id, flag_type="verification", value=str(reason)))
        weather = data.get("weather") or {}
        if weather:
            flags.append(ClaimFlag(claim_id=claim.id, flag_type="weather", value=json.dumps(weather, ensure_ascii=False)))
        for p in data.get("photos", []):
            if p.get("confidence", 1) < 0.6:
                flags.append(ClaimFlag(claim_id=claim.id, flag_type="low_confidence", value=f"{p.get('label')}:{p.get('confidence')}"))
    # basic geo/duplicate signals from evidence
    photos = db.scalars(select(Evidence).where(Evidence.claim_id == claim.id)).all()
    if photos:
        lats = [p.latitude for p in photos]
        lons = [p.longitude for p in photos]
        if (max(lats) - min(lats) > 0.05) or (max(lons) - min(lons) > 0.05):
            flags.append(ClaimFlag(claim_id=claim.id, flag_type="gps_spread", value=f"lat:{max(lats)-min(lats):.5f},lon:{max(lons)-min(lons):.5f}"))
        if any((p.taken_at.date() - claim.loss_date).days < 0 or (p.taken_at.date() - claim.loss_date).days > 3 for p in photos):
            flags.append(ClaimFlag(claim_id=claim.id, flag_type="date_mismatch", value="capture outside 0-3 days"))
    for f in flags:
        db.add(f)
    if flags:
        db.flush()
    return list(existing) + flags


def ensure_parcel(db: Session, claim: Claim) -> ParcelCheck:
    row = db.scalar(select(ParcelCheck).where(ParcelCheck.claim_id == claim.id))
    if row and row.source == "official":
        return row
    # A claim identifier cannot establish parcel location. Ignore legacy demo results.
    from .vaa import parcel_check

    check = parcel_check(db, claim)
    return ParcelCheck(
        claim_id=claim.id, result=check.result,
        parcel_id=str(check.parcel_id) if check.parcel_id else None,
        source=check.source,
    )


def needs_review(parcel: ParcelCheck) -> bool:
    # Officer-drawn boundaries are advisory and cannot clear a bulk decision.
    return parcel.result != "inside" or parcel.source != "official"


class QueueRow(BaseModel):
    id: str
    status: str
    crop: str
    village: str
    mandal_lgd: str | None
    damage_type: str
    loss_date: str
    deadline_at: datetime | None
    overdue: bool
    assigned_vaa_id: int | None
    forwarded_by_id: int | None
    flag_count: int
    parcel_result: str | None
    parcel_source:str
    low_risk: bool = False


class DecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str | None = Field(default=None, max_length=DECISION_NOTE_MAX)
    note: str | None = Field(default=None, max_length=DECISION_NOTE_MAX)


class ForwardBody(BaseModel):
    evidence_confirmed: bool=False
    survey_confirmed: bool=False
    model_config = ConfigDict(extra="forbid")
    note: str | None = Field(default=None, max_length=DECISION_NOTE_MAX)
    mandal_lgd: str | None = None
    village_lgd: str | None = None
    district_lgd: str | None = None


def _claim_or_404(db: Session, claim_id: str) -> Claim:
    claim = db.scalar(select(Claim).where(Claim.id == claim_id, Claim.deleted_at.is_(None)))
    if not claim:
        raise HTTPException(404, "unknownClaim")
    return claim


def _is_overdue(claim: Claim) -> bool:
    due = deadline_for(claim)
    return bool(due and datetime.now(UTC) >= due and claim.status in {Status.mao_review, Status.under_review, Status.submitted, Status.returned_to_vaa, Status.vaa_review})


@router.get("/mao/claims")
def mao_queue(
    db: DB,
    user: MAOOnly,
    status: str | None = None,
    village: str | None = None,
    crop: str | None = None,
    q: str | None = None,
    overdue: bool | None = None,
    flag: str | None = None,
    parcel: str | None = None,
    low_risk: bool | None = None,
) -> list[QueueRow]:
    codes = _scope_codes(user)
    stmt = select(Claim).where(Claim.status == Status.mao_review)
    if user.role != Role.admin and "*" not in codes:
        stmt = stmt.where(Claim.mandal_lgd.in_(list(codes)))
    if village:
        stmt = stmt.where(Claim.village.ilike(f"%{village}%"))
    if crop:
        stmt = stmt.where(Claim.crop.ilike(f"%{crop}%"))
    if q:
        like = f"%{q}%"
        stmt = stmt.where((Claim.id.ilike(like)) | (Claim.survey_no.ilike(like)) | (Claim.village.ilike(like)) | (Claim.crop.ilike(like)))
    rows = db.scalars(stmt).all()
    out: list[QueueRow] = []
    for c in rows:
        flags = ensure_flags(db, c)
        parcel_row = ensure_parcel(db, c)
        if flag and not any(f.flag_type == flag or flag.lower() in f.value.lower() for f in flags):
            continue
        if parcel and parcel_row.result != parcel:
            continue
        is_low_risk = not flags and not needs_review(parcel_row)
        if low_risk is True and not is_low_risk:
            continue
        if low_risk is False and is_low_risk:
            continue
        od = _is_overdue(c)
        if overdue is True and not od:
            continue
        if overdue is False and od:
            continue
        out.append(QueueRow(
            id=c.id, status=c.status.value, crop=c.crop, village=c.village, mandal_lgd=c.mandal_lgd,
            damage_type=c.damage_type, loss_date=str(c.loss_date), deadline_at=deadline_for(c), overdue=od,
            assigned_vaa_id=c.assigned_vaa_id, forwarded_by_id=c.forwarded_by_id,
            flag_count=len(flags), parcel_result=parcel_row.result,parcel_source=parcel_row.source, low_risk=is_low_risk,
        ))
    db.commit()
    out.sort(key=lambda r: (r.deadline_at or datetime.max.replace(tzinfo=UTC), r.id))
    return out


@router.get("/mao/claims/{claim_id}")
def mao_claim(claim_id: str, request: Request, db: DB, user: MAO) -> dict:
    claim = _claim_or_404(db, claim_id)
    ensure_scope(db, user, claim, request)
    audit(db, user, request, "view_claim", claim.id)
    flags = ensure_flags(db, claim)
    parcel = ensure_parcel(db, claim)
    events = db.scalars(select(ClaimEvent).where(ClaimEvent.claim_id == claim.id).order_by(ClaimEvent.id)).all()
    transitions = db.scalars(select(Transition).where(Transition.claim_id == claim.id).order_by(Transition.id)).all()
    photos = db.scalars(select(Evidence).where(Evidence.claim_id == claim.id).order_by(Evidence.id)).all()
    ver = db.get(Verification, claim.id)
    verification = json.loads(ver.result_json) if ver else None
    pin = db.get(FieldPin, claim.id)
    farmer = db.get(User, claim.farmer_id)
    # timeline: prefer claim_events; fall back to transitions
    timeline = [
        {"id": e.id, "user_id": e.user_id, "from_status": e.from_status, "to_status": e.to_status, "reason": e.reason, "note": e.note, "created_at": e.created_at.isoformat() if e.created_at else None}
        for e in events
    ]
    if not timeline:
        timeline = [
            {"id": t.id, "user_id": t.actor_id, "from_status": None, "to_status": t.status.value, "reason": None, "note": None, "created_at": t.timestamp.isoformat() if t.timestamp else None}
            for t in transitions
        ]
    db.commit()
    return {
        "id": claim.id,
        "status": claim.status.value,
        "pin": {"latitude": pin.latitude, "longitude": pin.longitude} if pin else None,
        "farmer": {"id": claim.farmer_id, "username": farmer.username if farmer else None, "phone": ("masked" if user.role == Role.mao else (farmer.phone if farmer else None))},
        "crop": claim.crop,
        "damage_type": claim.damage_type,
        "loss_date": str(claim.loss_date),
        "area_acres": claim.area_acres,
        "village": claim.village,
        "village_lgd": claim.village_lgd,
        "mandal_lgd": claim.mandal_lgd,
        "district_lgd": claim.district_lgd,
        "survey_no": claim.survey_no,
        "transcript": claim.transcript,
        "reported_at": (claim.reported_at or claim.created_at).isoformat() if (claim.reported_at or claim.created_at) else None,
        "deadline_at": deadline_for(claim).isoformat() if deadline_for(claim) else None,
        "overdue": _is_overdue(claim),
        "assigned_vaa_id": claim.assigned_vaa_id,
        "forwarded_by_id": claim.forwarded_by_id,
        "photos": [
            {"id": p.id, "latitude": p.latitude, "longitude": p.longitude, "taken_at": p.taken_at.isoformat() if p.taken_at else None, "accuracy_m": p.accuracy_m, "source": p.source, "label": p.label, "confidence": p.confidence, "phash": p.phash}
            for p in photos
        ],
        "verification": verification,
        "flags": [{"type": f.flag_type, "value": f.value, "created_at": f.created_at.isoformat() if f.created_at else None} for f in flags],
        "parcel": {"result": parcel.result, "parcel_id": parcel.parcel_id, "accuracy_m": parcel.accuracy_m, "source": parcel.source},
        "timeline": timeline,
        "chain":check_chain(db,claim.id),
        "satellite":satellite_detail(db,claim.id),
        "can_decide": claim.status in {Status.mao_review, Status.appeal_review} and user.role in {Role.mao, Role.admin},
    }

def _require_mao_review(claim: Claim) -> None:
    if claim.status != Status.mao_review:
        raise HTTPException(409, "invalidTransition")


def _apply_decision(db: Session, claim: Claim, user: User, to_status: Status, request: Request, reason: str | None = None, note: str | None = None) -> dict:
    _require_mao_review(claim)
    # FR-D4: verifier must not be same user who forwarded it as VAA
    if to_status == Status.verified and claim.forwarded_by_id and claim.forwarded_by_id == user.id:
        raise HTTPException(409, "sameUserForwarded")
    # FR-D5: flagged or parcel != inside requires typed note before verification
    if to_status == Status.verified:
        flags = ensure_flags(db, claim)
        parcel = ensure_parcel(db, claim)
        if (flags or needs_review(parcel)) and not (note and note.strip()):
            raise HTTPException(422, "noteRequiredForFlagged")
    if to_status in {Status.returned_to_vaa, Status.rejected}:
        if not (reason and reason.strip()):
            raise HTTPException(422, "reasonRequired")

    from_status = claim.status
    if db.execute(update(Claim).where(Claim.id == claim.id, Claim.status == from_status,
            Claim.assigned_vaa_id == claim.assigned_vaa_id).values(status=to_status)).rowcount != 1:
        raise HTTPException(409, "conflict")
    log_event(db, claim, user, to_status, reason=reason, note=note, from_status=from_status)
    db.add(Transition(claim_id=claim.id, actor_id=user.id, status=to_status, timestamp=datetime.now(UTC).replace(tzinfo=None)))
    audit(db, user, request, f"decide_{to_status.value}", claim.id)
    if to_status==Status.verified:
        from .insurer import route
        route(db,claim,user)
    # PRD FR-N3: notify VAA on return and farmer on rejection.
    if to_status == Status.returned_to_vaa:
        vaa_id = claim.assigned_vaa_id or claim.forwarded_by_id
        if vaa_id:
            db.add(VaaNotification(user_id=vaa_id, claim_id=claim.id, kind="claim_returned", body=reason))
            notify(db, vaa_id, claim.id, "claim_returned", f"Claim {claim.id} was returned to VAA: {reason}")
    elif to_status == Status.rejected:
        notify(db, claim.farmer_id, claim.id, "claim_rejected", f"Claim {claim.id} was rejected: {reason}")
    db.commit()
    db.refresh(claim)
    return {"id": claim.id, "status": claim.status.value, "from_status": from_status.value}


@router.post("/claims/{claim_id}/verify")
def verify_claim(claim_id: str, body: DecisionBody, request: Request, db: DB, user: MAOOnly) -> dict:
    claim = _claim_or_404(db, claim_id)
    ensure_scope(db, user, claim, request)
    return _apply_decision(db, claim, user, Status.verified, request, reason=body.reason, note=body.note)


@router.post("/claims/{claim_id}/return")
def return_claim(claim_id: str, body: DecisionBody, request: Request, db: DB, user: MAOOnly) -> dict:
    claim = _claim_or_404(db, claim_id)
    ensure_scope(db, user, claim, request)
    return _apply_decision(db, claim, user, Status.returned_to_vaa, request, reason=body.reason, note=body.note)


@router.post("/claims/{claim_id}/reject")
def reject_claim(claim_id: str, body: DecisionBody, request: Request, db: DB, user: MAOOnly) -> dict:
    claim = _claim_or_404(db, claim_id)
    ensure_scope(db, user, claim, request)
    return _apply_decision(db, claim, user, Status.rejected, request, reason=body.reason, note=body.note)


@router.post("/claims/{claim_id}/forward")
def forward_to_mao(claim_id: str, body: ForwardBody, request: Request, db: DB, user: VAA) -> dict:
    """VAA forwards a claim to MAO review (creates the mao_review state)."""
    if user.role != Role.vaa:
        raise HTTPException(403,"Access denied")
    from .scope import vaa_claim
    claim=vaa_claim(db,claim_id,user)
    if claim.status not in {Status.submitted, Status.under_review, Status.vaa_review, Status.returned_to_vaa}:
        raise HTTPException(409, "invalidTransition")
    for field in ("mandal_lgd", "village_lgd", "district_lgd"):
        value = getattr(body, field)
        if value and value != getattr(claim, field):
            raise HTTPException(403, "Access denied")
    result = handoff(db, claim, user, request, body.note,body)
    db.commit()
    return result


def handoff(db: Session, claim: Claim, user: User, request: Request, note: str | None, confirmations) -> dict:
    if not confirmations.evidence_confirmed or not confirmations.survey_confirmed:
        raise HTTPException(422,"confirmationRequired")
    if not db.get(Verification,claim.id):
        raise HTTPException(409,"needsEvidence")
    if claim.status==Status.returned_to_vaa and not (note and note.strip()):
        raise HTTPException(422,"opResponse")
    claim.mandal_lgd=claim.mandal_lgd or user.mandal_lgd
    if not claim.mandal_lgd:
        raise HTTPException(422,"mandalRequired")
    note="Evidence and survey confirmed. "+(note or "")
    if not claim.reported_at:
        claim.reported_at = claim.created_at
    if not claim.deadline_at:
        claim.deadline_at = deadline_for(claim).astimezone(UTC).replace(tzinfo=None)
    from_status = claim.status
    if db.execute(update(Claim).where(Claim.id==claim.id,Claim.status==from_status,
            Claim.assigned_vaa_id==claim.assigned_vaa_id).values(status=Status.mao_review)).rowcount!=1:
        raise HTTPException(409,"conflict")
    claim.forwarded_by_id = user.id
    if user.role in {Role.vaa, Role.officer}:
        claim.assigned_vaa_id = user.id
    log_event(db, claim, user, Status.mao_review, reason=None, note=note, from_status=from_status)
    db.add(Transition(claim_id=claim.id, actor_id=user.id, status=Status.mao_review, timestamp=datetime.now(UTC).replace(tzinfo=None)))
    audit(db, user, request, "forward_to_mao", claim.id)
    # PRD FR-N1: notify MAO(s) in the claim's mandal that a claim entered mao_review.
    notify_maos(db, claim, "claim_in_review", f"New claim {claim.id} from {claim.village} is awaiting your review.")
    return {"id": claim.id, "status": claim.status.value, "from_status": from_status.value}


@router.post("/claims/{claim_id}/reopen")
def reopen_claim(claim_id: str, body: DecisionBody, request: Request, db: DB, user: Annotated[User, Depends(require(Role.admin))]) -> dict:
    claim = _claim_or_404(db, claim_id)
    if claim.status not in {Status.verified, Status.rejected, Status.returned_to_vaa}:
        raise HTTPException(409, "invalidTransition")
    if not (body.reason and body.reason.strip()):
        raise HTTPException(422, "reasonRequired")
    from_status = claim.status
    claim.status = Status.mao_review
    log_event(db, claim, user, Status.mao_review, reason=body.reason, note=body.note, from_status=from_status)
    db.add(Transition(claim_id=claim.id, actor_id=user.id, status=Status.mao_review, timestamp=datetime.now(UTC).replace(tzinfo=None)))
    audit(db, user, request, "admin_reopen", claim.id)
    db.commit()
    return {"id": claim.id, "status": claim.status.value, "from_status": from_status.value}


class BulkBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim_ids: list[str] = Field(min_length=1, max_length=100)


@router.post("/mao/claims/bulk-verify")
def bulk_verify(body: BulkBody, request: Request, db: DB, user: MAOOnly) -> dict:
    """Bulk verify low-risk claims only (no flags and parcel inside), per PRD P1."""
    results: list[dict] = []
    verified: list[str] = []
    for claim_id in body.claim_ids:
        claim = db.get(Claim, claim_id)
        if not claim:
            results.append({"id": claim_id, "ok": False, "error": "unknownClaim"})
            continue
        try:
            ensure_scope(db, user, claim, request)
            _require_mao_review(claim)
            if claim.forwarded_by_id and claim.forwarded_by_id == user.id:
                raise HTTPException(409, "sameUserForwarded")
            flags = ensure_flags(db, claim)
            parcel = ensure_parcel(db, claim)
            if flags or needs_review(parcel):
                raise HTTPException(422, "notLowRisk")
            from_status = claim.status
            if db.execute(update(Claim).where(Claim.id==claim.id,Claim.status==Status.mao_review,
                    Claim.assigned_vaa_id==claim.assigned_vaa_id).values(status=Status.verified)).rowcount!=1:
                raise HTTPException(409,"conflict")
            log_event(db, claim, user, Status.verified, note="Bulk verified (no flags, parcel inside)", from_status=from_status)
            db.add(Transition(claim_id=claim.id, actor_id=user.id, status=Status.verified))
            audit(db, user, request, "bulk_verify", claim.id)
            from .insurer import route
            route(db,claim,user)
            db.commit()
            verified.append(claim.id)
            results.append({"id": claim.id, "ok": True, "status": claim.status.value})
        except HTTPException as err:
            db.rollback()
            results.append({"id": claim_id, "ok": False, "error": str(err.detail)})
    return {"verified": verified, "results": results}


@router.get("/notifications")
def notifications(db: DB, user: CurrentUser, unread_only: bool = False, limit: int = Query(default=50, le=200)) -> list[dict]:
    stmt = select(Notification).where(Notification.user_id == user.id).order_by(Notification.id.desc()).limit(limit)
    if user.role in {Role.vaa,Role.mao}:
        from .operations import jurisdiction
        stmt=stmt.where(Notification.claim_id.in_(select(Claim.id).where(jurisdiction(db,user))))
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    rows = db.scalars(stmt).all()
    return [
        {
            "id": n.id,
            "claim_id": n.claim_id,
            "kind": n.kind,
            "message": n.message,
            "created_at": n.created_at.isoformat() if n.created_at else None,
            "read": n.read_at is not None,
        }
        for n in rows
    ]


@router.post("/notifications/{notification_id}/read")
def read_notification(notification_id: int, db: DB, user: CurrentUser) -> dict:
    row = db.get(Notification, notification_id)
    if not row or row.user_id != user.id:
        raise HTTPException(404, "unknownNotification")
    if row.read_at is None:
        row.read_at = datetime.now(UTC).replace(tzinfo=None)
        db.commit()
    return {"id": row.id, "read": True}


@router.post("/notifications/read-all")
def read_all_notifications(db: DB, user: CurrentUser) -> dict:
    rows = db.scalars(select(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))).all()
    now = datetime.now(UTC).replace(tzinfo=None)
    for row in rows:
        row.read_at = now
    db.commit()
    return {"read": len(rows)}


@router.post("/mao/scan-deadlines")
def scan_deadlines_now(db: DB, user: MAOOnly) -> dict:
    return {"created": scan_deadlines(db)}


@router.get("/mao/workload")
def mao_workload(db: DB, user: MAOOnly) -> dict:
    codes = _scope_codes(user)
    stmt = select(Claim)
    if user.role != Role.admin and "*" not in codes:
        stmt = stmt.where(Claim.mandal_lgd.in_(list(codes)))
    claims = db.scalars(stmt).all()
    by_vaa: dict[str, dict] = {}
    for c in claims:
        key = str(c.assigned_vaa_id or c.forwarded_by_id or "unassigned")
        v = by_vaa.setdefault(key, {"vaa_id": c.assigned_vaa_id or c.forwarded_by_id, "pending": 0, "returned": 0, "total_forwarded": 0, "avg_turnaround_hours": None, "_turnaround": []})
        if c.status == Status.mao_review:
            v["pending"] += 1
        if c.status == Status.returned_to_vaa:
            v["returned"] += 1
        if c.forwarded_by_id:
            v["total_forwarded"] += 1
    # compute turnaround from claim_events (forward -> decision)
    events = db.scalars(select(ClaimEvent).where(ClaimEvent.claim_id.in_([c.id for c in claims])).order_by(ClaimEvent.created_at)).all()
    forwarded_at: dict[str, datetime] = {}
    for e in events:
        if e.to_status == Status.mao_review and e.from_status != e.to_status and e.created_at:
            forwarded_at[e.claim_id] = e.created_at
        if e.to_status in {Status.verified, Status.rejected, Status.returned_to_vaa} and e.created_at:
            start = forwarded_at.pop(e.claim_id, None)
            if start:
                claim = db.get(Claim, e.claim_id)
                key = str((claim.assigned_vaa_id or claim.forwarded_by_id) if claim else "unassigned")
                if key in by_vaa:
                    by_vaa[key]["_turnaround"].append((e.created_at - start).total_seconds() / 3600)
    for v in by_vaa.values():
        vals = v.pop("_turnaround")
        v["avg_turnaround_hours"] = round(sum(vals) / len(vals), 2) if vals else None
        vaa_user = db.get(User, v["vaa_id"]) if v["vaa_id"] else None
        v["vaa_name"] = (vaa_user.name or vaa_user.username) if vaa_user else "Unassigned"
    nearing = []
    now = datetime.now(UTC)
    for c in claims:
        due = deadline_for(c)
        if not due or c.status not in {Status.mao_review, Status.returned_to_vaa, Status.vaa_review}:
            continue
        remaining = (due - now).total_seconds() / 3600
        if remaining <= 24:
            nearing.append({"id": c.id, "status": c.status.value, "deadline_at": due.isoformat(), "hours_remaining": round(remaining, 2), "overdue": remaining <= 0})
    nearing.sort(key=lambda x: x["hours_remaining"])
    totals = {}
    for c in claims:
        totals[c.status.value] = totals.get(c.status.value, 0) + 1
    from .db import Escalation
    escalated=list(db.scalars(select(Escalation.claim_id).where(Escalation.claim_id.in_([c.id for c in claims])).distinct()))
    return {"escalated":escalated,"by_vaa": list(by_vaa.values()), "nearing_deadline": nearing, "totals": totals}


@router.get("/admin/audit")
def admin_audit(
    db: DB,
    user: Annotated[User, Depends(require(Role.admin))],
    claim_id: str | None = None,
    user_id: int | None = None,
    action: str | None = None,
    limit: int = Query(default=200, le=1000),
) -> list[dict]:
    stmt = select(Audit).order_by(Audit.id.desc()).limit(limit)
    if claim_id:
        stmt = stmt.where((Audit.claim_id == claim_id) | (Audit.target == claim_id))
    if user_id:
        stmt = stmt.where(Audit.user_id == user_id)
    if action:
        stmt = stmt.where(Audit.action == action)
    rows = db.scalars(stmt).all()
    return [
        {"id": r.id, "user_id": r.user_id, "role": r.role.value, "action": r.action, "target": r.target, "claim_id": r.claim_id, "timestamp": r.timestamp.isoformat() if r.timestamp else None, "ip": r.ip}
        for r in rows
    ]


@router.get("/mao/counters")
def mao_counters(db: DB, user: MAOOnly) -> dict:
    codes = _scope_codes(user)
    stmt = select(Claim.status, func.count()).where(Claim.status == Status.mao_review)
    if user.role != Role.admin and "*" not in codes:
        stmt = stmt.where(Claim.mandal_lgd.in_(list(codes)))
    stmt = stmt.group_by(Claim.status)
    rows = db.execute(stmt).all()
    # also return total in scope by status
    stmt2 = select(Claim.status, func.count())
    if user.role != Role.admin and "*" not in codes:
        stmt2 = stmt2.where(Claim.mandal_lgd.in_(list(codes)))
    stmt2 = stmt2.group_by(Claim.status)
    all_rows = db.execute(stmt2).all()
    return {"mao_review": sum(c for s, c in rows), "by_status": {s.value: c for s, c in all_rows}}


# ---------- R3: Reports, export, re-assignment ----------

def report_claims(db,snapshot):
    return list(db.scalars(select(Claim).where(Claim.id.in_(snapshot["_ids"]))))


def export_audit(db,user,request,count,fmt):
    filters = {k:v for k,v in request.query_params.items() if k in {
        "from_date","to_date","owner","village","status","mandal","damage","crop","location","waiting","farmer","work"}}
    if "q" in request.query_params:
        filters["search_applied"] = True
    db.add(Audit(user_id=user.id, role=user.role, action="report_"+fmt,
        target=json.dumps({"rows":count,"filters":filters},ensure_ascii=False),
        ip=request.client.host if request.client else "unknown"))
    db.commit()


def indicators(db,claims):
    from collections import Counter
    from statistics import median
    from math import ceil
    times=[]
    entered={}
    decisions=set()
    returns=Counter()
    for cid,status,stamp in db.execute(select(Transition.claim_id,Transition.status,Transition.timestamp)
        .where(Transition.claim_id.in_([c.id for c in claims])).order_by(Transition.id)):
        if status==Status.mao_review:
            entered.setdefault(cid,stamp)
        if status==Status.returned_to_vaa:
            returns[cid]+=1
        if cid in entered and cid not in decisions and status in {Status.returned_to_vaa,Status.verified,Status.rejected}:
            decisions.add(cid)
            times.append(max(0,(stamp-entered[cid]).total_seconds()/3600))
    times.sort()
    return {"median_hours":round(median(times),2) if times else None,
            "p90_hours":round(times[ceil(.9*len(times))-1],2) if times else None,
            "decided":len(times),"undecided":len(entered)-len(decisions),
            "repeat_returns":sum(n>=2 for n in returns.values()),
            "by_vaa":dict(Counter(str(c.assigned_vaa_id or 0) for c in claims))}


def csv_cell(value):
    if isinstance(value,str) and value.lstrip().startswith(("=","+","-","@")):
        return "'"+value
    return value


def _summary(claims: list[Claim]) -> dict:
    from collections import Counter

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "total": len(claims),
        "by_status": dict(Counter(c.status.value for c in claims)),
        "by_crop": dict(Counter(c.crop for c in claims)),
        "by_damage_type": dict(Counter(c.damage_type for c in claims)),
        "by_village": dict(Counter(c.village for c in claims)),
        "total_area_acres": round(sum(c.area_acres or 0 for c in claims), 2),
    }


@router.get("/mao/reports/summary")
def mao_report(
    db: DB,
    user: MAOOnly,
    snapshot: Snapshot,
    request: Request,
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict:
    claims = report_claims(db,snapshot)
    end=to_date or datetime.now(LOCAL_ZONE).date()
    start=end-timedelta(days=6)
    previous=start-timedelta(days=7)
    return {**_summary(claims), **indicators(db,claims), "unresolved":snapshot["stats"]["unresolved"],
        "weeks":[sum(previous<=c.loss_date<start for c in claims),sum(start<=c.loss_date<=end for c in claims)],
        "week_end":end, "owners":snapshot["options"]["owners"]}


@router.get("/mao/reports/summary.csv")
def mao_report_csv(
    db: DB,
    user: MAOOnly,
    snapshot: Snapshot,
    request: Request,
    from_date: date | None = None,
    to_date: date | None = None,
) -> Response:
    claims = report_claims(db,snapshot)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow([
        "claim_id", "status", "crop", "damage_type", "village", "survey_no",
        "loss_date", "area_acres", "mandal_lgd", "deadline_at", "forwarded_by_id", "assigned_vaa_id",
    ])
    for c in sorted(claims, key=lambda x: x.id):
        writer.writerow([csv_cell(value) for value in (
            c.id, c.status.value, c.crop, c.damage_type, c.village, c.survey_no,
            c.loss_date.isoformat(), c.area_acres, c.mandal_lgd or "",
            deadline_for(c).isoformat() if deadline_for(c) else "",
            c.forwarded_by_id or "", c.assigned_vaa_id or "",
        )])
    export_audit(db,user,request,len(claims),"csv")
    return Response(
        content=output.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="mao-report.csv"'},
    )


@router.get("/mao/reports/summary.pdf")
def mao_report_pdf(
    db: DB,
    user: MAOOnly,
    snapshot: Snapshot,
    request: Request,
    from_date: date | None = None,
    to_date: date | None = None,
) -> Response:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    claims = report_claims(db,snapshot)
    summary_data = _summary(claims)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title="MAO Mandal Summary Report")
    styles = getSampleStyleSheet()
    story = [Paragraph("MAO Mandal Summary Report", styles["Title"])]
    period = f"{from_date or 'all'} to {to_date or 'all'}"
    story.append(Paragraph(f"Period (loss date): {period}", styles["Normal"]))
    story.append(Paragraph(f"Total claims: {summary_data['total']} | Total area: {summary_data['total_area_acres']} acres", styles["Normal"]))
    story.append(Spacer(1, 12))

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

    add_table("Claims by status", summary_data["by_status"])
    add_table("Claims by crop", summary_data["by_crop"])
    add_table("Claims by damage type", summary_data["by_damage_type"])
    add_table("Claims by village", summary_data["by_village"])
    metrics=indicators(db,claims)
    add_table("Review indicators",{"Missing or conflicting location":snapshot["stats"]["unresolved"],
        "Repeated returns":metrics["repeat_returns"], "Decisions timed":metrics["decided"],
        "Median hours":metrics["median_hours"] if metrics["median_hours"] is not None else "-",
        "90th percentile hours":metrics["p90_hours"] if metrics["p90_hours"] is not None else "-"})
    doc.build(story)
    export_audit(db,user,request,len(claims),"pdf")
    return Response(
        content=buf.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="mao-report.pdf"'},
    )


@router.get("/mao/vaas")
def mao_vaas(db: DB, user: MAOOnly) -> list[dict]:
    codes = _scope_codes(user)
    users = db.scalars(select(User).where(User.role == Role.vaa).order_by(User.username)).all()
    codes -= {"", "*"}
    from .mandal import OPEN
    counts = dict(db.execute(select(Claim.assigned_vaa_id, func.count()).where(
        Claim.mandal_lgd.in_(codes), Claim.status.in_(OPEN)).group_by(Claim.assigned_vaa_id)).all())
    coverage = {}
    for row in db.scalars(select(VaaVillage).where(VaaVillage.active.is_(True))):
        coverage.setdefault(row.user_id, []).append(row.village)
    visits = dict(db.execute(select(FieldTask.assignee_id, func.count()).join(Claim, Claim.id == FieldTask.claim_id).where(
        Claim.mandal_lgd.in_(codes), FieldTask.state=="assigned").group_by(FieldTask.assignee_id)).all())
    out = []
    for u in users:
        if getattr(u, "active", True) is False:
            continue
        ucodes = _scope_codes(u)
        if len(ucodes) != 1 or not (ucodes & codes):
            continue
        out.append({"id": u.id, "username": u.username, "name": u.name or u.username, "scope_codes": sorted(ucodes), "villages": sorted(coverage.get(u.id, [])), "open": counts.get(u.id,0), "tasks": visits.get(u.id,0)})
    return out


class ReassignBody(BaseModel):
    expected_owner: int | None = None
    model_config = ConfigDict(extra="forbid")
    vaa_id: int
    reason: str = Field(min_length=1, max_length=DECISION_NOTE_MAX)


@router.post("/claims/{claim_id}/reassign")
def reassign_claim(claim_id: str, body: ReassignBody, request: Request, db: DB, user: MAOOnly) -> dict:
    claim = _claim_or_404(db, claim_id)
    ensure_scope(db, user, claim, request)
    if claim.status in {Status.settled, Status.withdrawn, Status.rejected, Status.approved}:
        raise HTTPException(409, "invalidTransition")
    if not body.reason.strip():
        raise HTTPException(422, "reasonRequired")
    target = db.get(User, body.vaa_id)
    if not target or target.role != Role.vaa or getattr(target, "active", True) is False:
        raise HTTPException(422, "invalidVaa")
    t_codes = _scope_codes(target)
    if not claim.mandal_lgd or t_codes != {claim.mandal_lgd}:
        raise HTTPException(403, "vaaOutsideMandal")
    previous = claim.assigned_vaa_id
    if "expected_owner" in body.model_fields_set and previous != body.expected_owner:
        raise HTTPException(409, "conflict")
    if previous == target.id or db.execute(update(Claim).where(
        Claim.id == claim.id, Claim.assigned_vaa_id == previous, Claim.status == claim.status
    ).values(assigned_vaa_id=target.id)).rowcount != 1:
        raise HTTPException(409, "conflict")
    db.execute(update(FieldTask).where(FieldTask.claim_id == claim.id,
        FieldTask.state == "assigned").values(assignee_id=target.id))
    db.add(VaaNotification(user_id=target.id, claim_id=claim.id, kind="claim_assigned", body=claim.id))
    event = log_event(
        db, claim, user, claim.status, reason=body.reason,
        note=f"Reassigned from VAA {previous or 'unassigned'} to {target.username}",
        from_status=claim.status,
    )
    audit(db, user, request, "reassign_claim", claim.id)
    notify(db, target.id, claim.id, "claim_assigned", f"Claim {claim.id} was assigned to you by the MAO.")
    db.commit()
    return {"id": claim.id, "assigned_vaa_id": claim.assigned_vaa_id, "previous_vaa_id": previous, "event_id": event.id}

def digest(e):
    from hashlib import sha256
    return sha256("".join(str(x) if x is not None else "" for x in (e.prev_hash,e.claim_id,e.user_id,e.from_status,e.to_status,e.reason,e.note,e.created_at.isoformat())).encode()).hexdigest()

def check_chain(db,cid):
    prev=""
    legacy=n=0
    for e in db.scalars(select(ClaimEvent).where(ClaimEvent.claim_id==cid).order_by(ClaimEvent.id)):
        if e.hash is None and e.prev_hash is None and not prev:
            legacy+=1
            continue
        if prev!=e.prev_hash or digest(e)!=e.hash:return dict(ok=False,first_bad_event_id=e.id)
        prev=e.hash
        n+=1
    return dict(ok=True,events=n,legacy=legacy)

@router.get("/admin/claims/{cid}/verify-chain")
def verify_chain(cid:str,db:DB,user:Annotated[User,Depends(require(Role.admin))]):
    _claim_or_404(db,cid)
    return check_chain(db,cid)
