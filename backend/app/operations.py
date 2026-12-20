"""Mandal case coordination. Field work has an independent lifecycle from claim decisions."""

import base64
import binascii
import io
import json
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from .auth import DB, require
from .db import (
    AlertReceipt,
    Claim,
    CoverageRequest,
    Evidence,
    FieldTask,
    Role,
    Status,
    Transition,
    User,
    VaaNotification,
    VaaVillage,
)
from .farmer_info import load
from .mandal import IST, OPEN, Officer, location_inputs, resolve_point
from .mao import audit
from .notify import notify, notify_maos, scope_codes
from .scope import VaaUser, vaa_scope, village_keys

router = APIRouter()
Staff = Annotated[User, Depends(require(Role.mao, Role.vaa))]
Admin = Annotated[User, Depends(require(Role.admin))]


def codes(user):
    return scope_codes(user) - {"", "*"}


def jurisdiction(db, user):
    if user.role == Role.vaa:
        return vaa_scope(db, user, village_keys(db, user.id))
    return Claim.mandal_lgd.in_(codes(user))


def claim_for(db, user, cid):
    claim = db.scalar(select(Claim).where(Claim.id == cid, jurisdiction(db, user)))
    if not claim:
        raise HTTPException(404, "unknownClaim")
    return claim


def now():
    return datetime.now(UTC).replace(tzinfo=None)


def today():
    return datetime.now(IST).date()


def request_visit(db, claim, user, reason):
    key = "visit/" + claim.id
    if db.scalar(select(FieldTask.id).where(FieldTask.active_key == key)):
        raise HTTPException(409, "taskExists")
    db.add(
        FieldTask(
            claim_id=claim.id,
            active_key=key,
            kind="visit",
            state="requested",
            requested_by=user.id,
            reason=reason,
        )
    )
    notify_maos(db, claim, "site_visit", claim.id)
    save_task(db)


def save_task(db):
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(409, "taskExists") from error


class Assignment(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal["visit", "correction"]
    due: date
    reason: str = Field(min_length=3, max_length=800)
    expected_owner: int


@router.post("/mao/claims/{cid}/tasks")
def schedule(cid: str, body: Assignment, db: DB, user: Officer, request: Request):
    claim = claim_for(db, user, cid)
    if claim.status not in OPEN or claim.assigned_vaa_id != body.expected_owner:
        raise HTTPException(409, "conflict")
    target = db.get(User, body.expected_owner)
    if (
        not target
        or target.role != Role.vaa
        or not target.active
        or codes(target) != {claim.mandal_lgd}
    ):
        raise HTTPException(409, "invalidVaa")
    if body.due < today():
        raise HTTPException(422, "invalidDue")
    # Acquire the claim write lock before assigning the task.
    if (
        db.execute(
            update(Claim)
            .where(
                Claim.id == cid,
                Claim.status == claim.status,
                Claim.assigned_vaa_id == body.expected_owner,
            )
            .values(assigned_vaa_id=body.expected_owner)
        ).rowcount
        != 1
    ):
        raise HTTPException(409, "conflict")
    key = body.kind + "/" + cid
    task = db.scalar(select(FieldTask).where(FieldTask.active_key == key))
    if task:
        if task.state != "requested":
            raise HTTPException(409, "taskExists")
        task.reason = task.reason + "\n" + body.reason
    else:
        task = FieldTask(
            kind=body.kind,
            claim_id=cid,
            active_key=key,
            reason=body.reason,
            requested_by=user.id,
        )
        db.add(task)
    task.assignee_id = target.id
    task.state = "assigned"
    task.due = body.due
    save_task(db)
    db.add(
        VaaNotification(
            user_id=target.id, claim_id=cid, kind="field_task", body=body.reason
        )
    )
    audit(db, user, request, "task_assigned", cid, str(task.id))
    db.commit()
    return {"id": task.id, "state": task.state}


def task_scope(db, user):
    stmt = (
        select(FieldTask, Claim)
        .join(Claim, Claim.id == FieldTask.claim_id)
        .where(jurisdiction(db, user))
    )
    if user.role == Role.vaa:
        stmt = stmt.where(
            (FieldTask.assignee_id == user.id)
            | ((FieldTask.state == "requested") & (FieldTask.requested_by == user.id))
        )
    return stmt


def task_for(db, user, task_id):
    row = db.execute(task_scope(db, user).where(FieldTask.id == task_id)).first()
    if not row:
        raise HTTPException(404, "unknownTask")
    return row


@router.get("/field-tasks")
def tasks(db: DB, user: Staff, response: Response, claim_id: str | None = None):
    response.headers["Cache-Control"] = "no-store"
    stmt = task_scope(db, user)
    if claim_id:
        stmt = stmt.where(Claim.id == claim_id)
    rows = db.execute(
        stmt.order_by(FieldTask.state == "reviewed", FieldTask.due, FieldTask.id.desc())
    ).all()
    staff = {
        u.id: u.name or u.username
        for u in db.scalars(
            select(User).where(User.id.in_({task.assignee_id for task, c in rows}))
        )
    }
    photos = set(
        db.scalars(
            select(FieldTask.id).where(
                FieldTask.id.in_([task.id for task, c in rows]),
                FieldTask.photo.is_not(None),
            )
        )
    )
    return [
        {
            "id": task.id,
            "claim": c.id,
            "village": c.village,
            "kind": task.kind,
            "state": task.state,
            "owner": staff.get(task.assignee_id),
            "reason": task.reason,
            "due": task.due,
            "overdue": bool(
                task.due and task.due < today() and task.state == "assigned"
            ),
            "observations": task.observations,
            "completed": task.completed_at,
            "reviewed": task.reviewed_at,
            "review_note": task.review_note,
            "photo": task.id in photos,
            "evidence": json.loads(task.evidence_ids or "[]"),
        }
        for task, c in rows
    ]


class Completion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    observations: str = Field(min_length=3, max_length=1500)
    evidence: list[int] = Field(default_factory=list, max_length=10)
    photo: str | None = Field(default=None, max_length=4200000)


def jpeg(encoded):
    if not encoded:
        return None
    try:
        image = Image.open(io.BytesIO(base64.b64decode(encoded, validate=True)))
        if (
            image.format not in ("JPEG", "PNG", "WEBP")
            or image.width * image.height > 16000000
        ):
            raise ValueError
        image = ImageOps.exif_transpose(image).convert("RGB")
        image.thumbnail((1600, 1600))
        out = io.BytesIO()
        image.save(out, "JPEG", quality=86)
        return out.getvalue()
    except (ValueError, OSError, binascii.Error, Image.DecompressionBombError) as e:
        raise HTTPException(422, "invalidPhoto") from e


@router.post("/field-tasks/{task_id}/complete")
def complete(task_id: int, body: Completion, db: DB, user: VaaUser, request: Request):
    task, claim = task_for(db, user, task_id)
    if body.evidence and set(
        db.scalars(
            select(Evidence.id).where(
                Evidence.claim_id == claim.id, Evidence.id.in_(body.evidence)
            )
        )
    ) != set(body.evidence):
        raise HTTPException(422, "invalidEvidence")
    if body.photo is None:
        raise HTTPException(422, "photoRequired")
    result = db.execute(
        update(FieldTask)
        .where(
            FieldTask.id == task_id,
            FieldTask.state == "assigned",
            FieldTask.assignee_id == user.id,
        )
        .values(
            state="visited",
            observations=body.observations,
            completed_at=now(),
            photo=jpeg(body.photo),
            evidence_ids=json.dumps(body.evidence),
        )
    )
    if result.rowcount != 1:
        raise HTTPException(409, "conflict")
    notify_maos(db, claim, "task_completed", claim.id)
    audit(db, user, request, "task_completed", claim.id, str(task.id))
    db.commit()
    return {"state": "visited"}


class CheckInOut(BaseModel):
    model_config = ConfigDict(extra="forbid")


@router.post("/field-tasks/{task_id}/check-in")
def check_in(task_id: int, db: DB, user: VaaUser, request: Request):
    task, claim = task_for(db, user, task_id)
    if task.state != "assigned":
        raise HTTPException(409, "invalidState")
    if task.assignee_id != user.id:
        raise HTTPException(409, "notAssigned")
    db.execute(
        update(FieldTask)
        .where(FieldTask.id == task_id)
        .values(check_in_at=datetime.now(UTC).replace(tzinfo=None))
    )
    audit(db, user, request, "task_check_in", claim.id, str(task.id))
    db.commit()
    return {"state": "checked_in"}


@router.post("/field-tasks/{task_id}/check-out")
def check_out(task_id: int, db: DB, user: VaaUser, request: Request):
    task, claim = task_for(db, user, task_id)
    if task.state != "assigned" or task.check_in_at is None:
        raise HTTPException(409, "invalidState")
    if task.assignee_id != user.id:
        raise HTTPException(409, "notAssigned")
    db.execute(
        update(FieldTask)
        .where(FieldTask.id == task_id)
        .values(check_out_at=datetime.now(UTC).replace(tzinfo=None))
    )
    audit(db, user, request, "task_check_out", claim.id, str(task.id))
    db.commit()
    return {"state": "checked_out"}


@router.get("/field-tasks/{task_id}/photo")
def task_photo(task_id: int, db: DB, user: Staff, request: Request):
    task, claim = task_for(db, user, task_id)
    if not task.photo:
        raise HTTPException(404, "missingPhoto")
    content = task.photo
    audit(db, user, request, "task_photo", claim.id, str(task_id))
    db.commit()
    return Response(
        content, media_type="image/jpeg", headers={"Cache-Control": "no-store"}
    )


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    note: str = Field(min_length=3, max_length=800)


@router.post("/field-tasks/{task_id}/review")
def review(task_id: int, body: Review, db: DB, user: Officer, request: Request):
    _task, claim = task_for(db, user, task_id)
    if (
        db.execute(
            update(FieldTask)
            .where(FieldTask.id == task_id, FieldTask.state == "visited")
            .values(
                state="reviewed",
                review_note=body.note,
                reviewed_at=now(),
                reviewed_by=user.id,
                active_key=None,
            )
        ).rowcount
        != 1
    ):
        raise HTTPException(409, "conflict")
    audit(db, user, request, "task_reviewed", claim.id, str(task_id))
    db.commit()
    return {"state": "reviewed"}


@router.get("/mao/farmers")
def farmers(db: DB, user: Officer, response: Response):
    response.headers["Cache-Control"] = "no-store"
    by_id = {}
    rows = db.execute(
        select(Claim.farmer_id, Claim.village, Claim.status, Claim.loss_date)
        .where(jurisdiction(db, user))
        .order_by(Claim.loss_date.desc())
    )
    for uid, village, status, loss in rows:
        if uid not in by_id:
            profile = load(db, uid)
            by_id[uid] = {
                "id": uid,
                "name": getattr(profile, "name", None),
                "villages": set(),
                "latest": loss,
                "total": 0,
                "open": 0,
            }
        item = by_id[uid]
        item["total"] += 1
        item["open"] += int(status in OPEN)
        item["villages"].add(village.strip())
    return list(by_id.values())


@router.get("/mao/farmers/{uid}")
def history(uid: int, db: DB, user: Officer, response: Response, request: Request):
    response.headers["Cache-Control"] = "no-store"
    rows = db.execute(
        select(Claim.id, Claim.village, Claim.crop, Claim.loss_date, Claim.status)
        .where(Claim.farmer_id == uid, jurisdiction(db, user))
        .order_by(Claim.loss_date.desc())
    ).all()
    if not rows:
        raise HTTPException(404, "unknownFarmer")
    audit(db, user, request, "farmer_history", rows[0].id, str(uid))
    db.commit()
    return [dict(r._mapping) for r in rows]


@router.get("/mao/coverage")
def coverage(db: DB, user: Officer):
    assigned = defaultdict(set)
    for v, u in db.execute(
        select(VaaVillage, User)
        .join(User, User.id == VaaVillage.user_id)
        .where(
            VaaVillage.active.is_(True), User.active.is_(True), User.role == Role.vaa
        )
    ):
        if len(codes(u)) == 1:
            for code in codes(u) & codes(user):
                assigned[code].add(v.village_key)
    villages = db.execute(
        select(Claim.mandal_lgd, Claim.village_key, Claim.village)
        .where(jurisdiction(db, user))
        .distinct()
    )
    return [{"mandal": m, "village": v} for m, k, v in villages if k not in assigned[m]]


@router.post("/mao/coverage")
def coverage_request(body: Review, db: DB, user: Officer, request: Request):
    if not codes(user):
        raise HTTPException(403, "Access denied")
    admins = db.scalars(
        select(User).where(User.active.is_(True), User.role == Role.admin)
    ).all()
    if not admins:
        raise HTTPException(409, "noAdmin")
    gaps = coverage(db, user)
    village_keys = sorted({row["village"] for row in gaps if row.get("village")})
    if not village_keys:
        village_keys = sorted(
            row for row in db.scalars(
                select(Claim.village).where(jurisdiction(db, user)).distinct()
            ).all()
            if row
        )
    if not village_keys:
        village_keys = sorted(
            row.village
            for row in db.scalars(
                select(VaaVillage)
                .join(User, User.id == VaaVillage.user_id)
                .where(
                    VaaVillage.active.is_(True),
                    User.active.is_(True),
                    User.role == Role.vaa,
                )
            ).all()
            if row.village
        )
    if not village_keys:
        raise HTTPException(409, "noCoverageScope")
    mandal_codes = sorted(codes(user) - {"", "*"})
    db.add(CoverageRequest(
        requester_id=user.id,
        target_user_id=None,
        village_keys=json.dumps(village_keys),
        mandal_code=mandal_codes[0] if len(mandal_codes) == 1 else None,
        proposed_vaa_id=None,
        start_date=date.today(),
        end_date=None,
        reason=body.note,
        state="pending",
    ))
    for admin in admins:
        notify(
            db,
            admin.id,
            None,
            "coverage_request",
            f"{user.username} · {', '.join(sorted(codes(user)))} · {body.note}",
        )
    from .db import Audit

    db.add(
        Audit(
            user_id=user.id,
            role=user.role,
            action="coverage_request",
            target=body.note,
            ip=request.client.host if request.client else "unknown",
        )
    )
    db.commit()
    return {"sent": True}


def current_alerts(db, user):
    """Compute one active alert per issue and episode, with no repeated sends."""
    admin = user.role == Role.admin
    scoped = Claim.mandal_lgd.is_not(None) if admin else jurisdiction(db, user)
    claims = db.execute(
        select(
            Claim.id,
            Claim.status,
            Claim.assigned_vaa_id,
            Claim.village,
            Claim.mandal_lgd,
            Claim.created_at,
            Claim.village_key,
        ).where(scoped, Claim.status.in_(OPEN))
    ).all()
    transitions = db.execute(
        select(
            Transition.claim_id,
            Transition.status,
            func.count(),
            func.max(Transition.timestamp),
            func.max(Transition.id),
        )
        .join(Claim, Claim.id == Transition.claim_id)
        .where(scoped, Claim.status.in_(OPEN))
        .group_by(Transition.claim_id, Transition.status)
    )
    history = {
        (cid, status): (count, stamp, seq)
        for cid, status, count, stamp, seq in transitions
    }
    seen = set(
        db.scalars(
            select(AlertReceipt.alert_key).where(AlertReceipt.user_id == user.id)
        )
    )
    result = []

    def add(c, kind, seq, stamp, critical):
        if admin and not critical:
            return
        key = f"{kind}/{c.id}/{seq}"
        result.append(
            {
                "key": key,
                "kind": kind,
                "id": c.id,
                "mandal": c.mandal_lgd,
                "village": c.village,
                "since": stamp,
                "escalated": critical,
                "read": key in seen,
            }
        )

    cutoff = now() - timedelta(hours=72)
    ids = select(Claim.id).where(scoped, Claim.status.in_(OPEN))
    samples, shapes, _ = location_inputs(db, ids, {c.mandal_lgd for c in claims})
    for c in claims:
        _, source = resolve_point(
            samples[c.id], shapes.get((c.mandal_lgd, c.village_key))
        )
        if source == "conflict":
            add(c, "gps", 0, c.created_at, c.created_at <= cutoff)
        if c.assigned_vaa_id is None:
            add(c, "unowned", 0, c.created_at, c.created_at <= cutoff)
        count, stamp, seq = history.get((c.id, Status.returned_to_vaa), (0, None, None))
        if count >= 2:
            add(c, "repeat", seq, stamp, count >= 3)
        _, stamp, seq = history.get((c.id, Status.mao_review), (0, None, None))
        if (
            c.status == Status.mao_review
            and stamp
            and stamp <= now() - timedelta(hours=48)
        ):
            add(c, "waiting", seq, stamp, stamp <= cutoff)
    for task, c in db.execute(
        select(FieldTask, Claim)
        .join(Claim, Claim.id == FieldTask.claim_id)
        .where(scoped, FieldTask.state != "reviewed")
    ):
        if task.state == "requested":
            add(c, "requested", task.id, task.created_at, task.created_at <= cutoff)
        if task.state == "visited":
            add(c, "visited", task.id, task.completed_at, task.completed_at <= cutoff)
        if task.state == "assigned" and task.due and task.due < today():
            add(
                c,
                "late",
                task.id,
                datetime.combine(task.due, datetime.min.time()),
                task.due < today() - timedelta(days=1),
            )
    return sorted(result, key=lambda a: (a["read"], not a["escalated"], a["since"]))


AlertUser = Annotated[User, Depends(require(Role.mao, Role.admin))]


@router.get("/operations/alerts")
def alerts(db: DB, user: AlertUser, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return current_alerts(db, user)


@router.post("/operations/alerts/ack")
def acknowledge(body: Review, db: DB, user: AlertUser, request: Request):
    alert = next((a for a in current_alerts(db, user) if a["key"] == body.note), None)
    if not alert:
        raise HTTPException(404, "unknownAlert")
    if not alert["read"]:
        from sqlalchemy.dialects.sqlite import insert

        db.execute(
            insert(AlertReceipt)
            .values(user_id=user.id, alert_key=body.note)
            .on_conflict_do_nothing()
        )
        audit(db, user, request, "alert_ack", alert["id"], body.note)
        db.commit()
    return {"read": True}
