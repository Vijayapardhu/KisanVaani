from typing import Annotated, Literal
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select, update
from .auth import DB, require
from .db import (
    User,
    Claim,
    Role,
    Status,
    Assessment,
    InsurerAssignment,
    Transition,
    Original,
    Evidence,
    ClaimEvent,
)
from .mao import audit, log_event
from .notify import notify

router = APIRouter()
Assessor = Annotated[User, Depends(require(Role.insurer_assessor))]


class Assignment(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    org_id: str = Field(min_length=1, max_length=100)
    district_lgd: str = Field(min_length=1, max_length=80)


@router.post("/admin/insurer-assignments")
def assign(
    body: Assignment, db: DB, user: Annotated[User, Depends(require(Role.admin))]
):
    old = db.get(InsurerAssignment, body.district_lgd)
    if (
        old
        and old.org_id != body.org_id
        and db.scalar(
            select(Claim.id).where(
                Claim.district_lgd == body.district_lgd,
                Claim.status == Status.insurer_assessment,
            )
        )
    ):
        raise HTTPException(409, "conflict")
    db.merge(InsurerAssignment(**body.model_dump()))
    db.commit()
    return body


def route(db, c, user):
    assignment = db.get(InsurerAssignment, c.district_lgd) if c.district_lgd else None
    if not assignment:
        return
    c.status = Status.insurer_assessment
    log_event(db, c, user, c.status, from_status=Status.verified)
    db.add(Transition(claim_id=c.id, actor_id=user.id, status=c.status))
    for u in db.scalars(
        select(User).where(
            User.active,
            User.role == Role.insurer_assessor,
            User.org_id == assignment.org_id,
        )
    ):
        notify(db, u.id, c.id, c.status.value, c.id)


def query(u):
    verified = (
        select(ClaimEvent.id)
        .join(User)
        .where(
            ClaimEvent.claim_id == Claim.id,
            ClaimEvent.to_status == "verified",
            User.role == Role.mao,
        )
        .exists()
    )
    return (
        select(Claim)
        .join(InsurerAssignment, Claim.district_lgd == InsurerAssignment.district_lgd)
        .where(
            InsurerAssignment.org_id == u.org_id,
            Claim.status == Status.insurer_assessment,
            verified,
        )
    )


def allowed(db, u, cid):
    c = db.scalar(query(u).where(Claim.id == cid))
    if not c:
        raise HTTPException(403, "Access denied")
    return c


def row(c):
    return dict(
        id=c.id,
        village=c.village,
        crop=c.crop,
        damage_type=c.damage_type,
        loss_date=c.loss_date,
        phone="masked",
        area_acres=c.area_acres,
    )


@router.get("/insurer/claims")
def queue(db: DB, user: Assessor):
    return [row(c) for c in db.scalars(query(user))]


@router.get("/insurer/claims/{cid}")
def detail(cid: str, request: Request, db: DB, user: Assessor):
    c = allowed(db, user, cid)
    audit(db, user, request, "insurer_view", cid)
    db.commit()
    return dict(
        **row(c),
        photos=[
            dict(id=p.id, label=p.label, confidence=p.confidence, taken_at=p.taken_at)
            for p in db.scalars(select(Evidence).where(Evidence.claim_id == cid))
        ],
        history=[
            dict(status=t.status, at=t.timestamp)
            for t in db.scalars(
                select(Transition)
                .where(Transition.claim_id == cid)
                .order_by(Transition.id)
            )
        ],
    )


@router.get("/insurer/claims/{cid}/photos/{pid}")
def photo(cid: str, pid: int, db: DB, user: Assessor):
    allowed(db, user, cid)
    original = db.scalar(
        select(Original)
        .join(Evidence)
        .where(Evidence.claim_id == cid, Evidence.id == pid)
    )
    if not original:
        raise HTTPException(404, "unknownPhoto")
    from PIL import Image
    from io import BytesIO

    buf = BytesIO()
    Image.open(BytesIO(original.jpeg)).convert("RGB").save(buf, "JPEG")
    return Response(
        buf.getvalue(),
        media_type="image/jpeg",
        headers={"Cache-Control": "private,no-store"},
    )


class Decision(BaseModel):
    loss_percent: float = Field(ge=0, le=100, allow_inf_nan=False)
    decision: Literal["approve", "reject"]
    notes: str = Field(max_length=1000)


@router.post("/insurer/claims/{cid}/assess")
def assess(cid: str, data: Decision, request: Request, db: DB, user: Assessor):
    c = allowed(db, user, cid)
    if data.decision == "reject" and not data.notes.strip():
        raise HTTPException(422, "reasonRequired")
    status = Status.approved if data.decision == "approve" else Status.rejected
    if not db.execute(
        update(Claim)
        .where(Claim.id == cid, Claim.status == Status.insurer_assessment)
        .values(status=status)
    ).rowcount:
        raise HTTPException(409, "conflict")
    db.add(
        Assessment(
            claim_id=cid, assessor_id=user.id, org_id=user.org_id, **data.model_dump()
        )
    )
    log_event(
        db, c, user, status, reason=data.notes, from_status=Status.insurer_assessment
    )
    db.add(Transition(claim_id=cid, actor_id=user.id, status=status))
    audit(db, user, request, "assess", cid)
    db.commit()
    return dict(status=status)
