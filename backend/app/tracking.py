import csv
import io
import re
from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
)
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from .limits import limiter
from .auth import DB, require
from .db import (
    Audit,
    Claim,
    ClaimEvent,
    PhotoTarget,
    Role,
    Status,
    StatusNotice,
    Transition,
    User,
    VaaNotification,
    VaaReview,
    VaaState,
    VaaVillage,
    Verification,
)
from .evidence import ClaimID, Farmer, Reader, Result, authorized
from .groq import IST
from .status_alerts import deliver

router = APIRouter()
Officer = Annotated[User, Depends(require(Role.officer))]
Month = Annotated[str, Query(pattern=r"^20[0-9]{2}-(0[1-9]|1[0-2])$")]
NEXT = {
    Status.submitted: [Status.under_review, Status.vaa_review, Status.returned],
    Status.under_review: [Status.verified, Status.mao_review, Status.returned],
    Status.returned: [Status.submitted],
    Status.vaa_review: [Status.mao_review],
    Status.mao_review: [Status.verified, Status.returned_to_vaa, Status.rejected],
    Status.returned_to_vaa: [Status.vaa_review, Status.mao_review],
    Status.verified: [Status.approved, Status.rejected, Status.insurer_assessment],
    Status.insurer_assessment: [Status.approved, Status.rejected, Status.settled],
    Status.approved: [Status.settled],
    Status.rejected: [Status.appeal_review, Status.settled],
    Status.appeal_review: [Status.verified, Status.rejected],
    Status.settled: [],
    Status.withdrawn: [],
}


from .notify import deadline_at as deadline


def masked(text: str) -> str:
    return re.sub(r"\+?(?:\d[ .()\-]*){9,}\d", "[masked]", text)


class Row(BaseModel):
    id: str
    status: Status
    crop: str
    damage_type: str
    village: str
    loss_date: date
    deadline: datetime
    overdue: bool
    outcome: str | None


class Event(BaseModel):
    status: Status
    timestamp: datetime


class Detail(Row):
    sla:dict
    requests:list[str]
    area_acres: float
    survey_no: str
    transcript: str | None
    history: list[Event]
    actions: list[Status]
    verification: Result | None


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Status


def row(claim: Claim, result: Result | None) -> Row:
    due = deadline(claim)
    return Row(
        id=claim.id,
        status=claim.status,
        crop=masked(claim.crop),
        village=masked(claim.village),
        damage_type=claim.damage_type,
        loss_date=claim.loss_date,
        deadline=due,
        overdue=claim.status != Status.withdrawn
        and result is None
        and datetime.now(IST) >= due,
        outcome=result.outcome if result else None,
    )


@router.get("/officer/claims")
@limiter.limit("30/minute")
def queue(request: Request, db: DB, user: Officer) -> list[Row]:
    query = (
        select(Claim, Verification.result_json)
        .outerjoin(Verification)
        .where(Claim.deleted_at.is_(None), Claim.merged_into.is_(None))
        .order_by(Claim.created_at.desc(), Claim.id.desc())
    )
    return [
        row(c, Result.model_validate_json(data) if data else None)
        for c, data in db.execute(query)
    ]


def _detail(claim_id: ClaimID, db: DB, user: Reader) -> Detail:
    claim = authorized(db, claim_id, user)
    saved = db.get(Verification, claim.id)
    result = Result.model_validate_json(saved.result_json) if saved else None
    events = db.scalars(
        select(Transition)
        .where(Transition.claim_id == claim.id)
        .order_by(Transition.id)
    )
    allowed = NEXT[claim.status] if user.role == Role.officer else []
    if claim.status == Status.under_review and not result:
        allowed = []
    from .sla import clock
    from .db import Notification
    return Detail(
        sla=clock(db,claim),
        requests=list(db.scalars(select(Notification.message).where(Notification.claim_id==claim.id,Notification.user_id==user.id,Notification.kind=="info_requested"))),
        **row(claim, result).model_dump(),
        verification=result,
        actions=allowed,
        area_acres=claim.area_acres,
        survey_no=masked(claim.survey_no),
        transcript=masked(claim.transcript) if claim.transcript else None,
        history=[
            Event(status=e.status, timestamp=e.timestamp.replace(tzinfo=UTC))
            for e in events
        ],
    )


@router.get("/claims/{claim_id}")
@limiter.limit("30/minute")
def detail(claim_id: ClaimID, request: Request, db: DB, user: Reader) -> Detail:
    return _detail(claim_id, db, user)


def audit(
    db: Session, user: User, request: Request, action: str, target: str,
    *, claim_id: str | None = None,
) -> None:
    if not request.client:
        raise HTTPException(400, "Client address required")
    db.add(
        Audit(
            user_id=user.id,
            role=user.role,
            action=action,
            target=target,
            claim_id=claim_id,
            ip=request.client.host,
        )
    )


def resubmitted(db, claim: Claim) -> None:
    """Hand a returned claim back to the VAA's new queue."""
    review = db.get(VaaReview, claim.id)
    if review is not None:
        review.state = VaaState.new
        review.reason = None
        review.missing_json = None
    vaas = db.scalars(
        select(VaaVillage.user_id).where(
            VaaVillage.village_key == claim.village_key,
            VaaVillage.active.is_(True),
        )
    )
    for vaa_id in vaas:
        db.add(
            VaaNotification(
                user_id=vaa_id,
                claim_id=claim.id,
                kind="resubmitted",
                body=claim.id,
            )
        )


@router.post("/claims/{claim_id}/status")
@limiter.limit("10/minute")
def change(
    claim_id: ClaimID,
    data: Change,
    request: Request,
    db: DB,
    user: Annotated[User, Depends(require(Role.officer, Role.farmer))],
    tasks: BackgroundTasks,
) -> Detail:
    claim = authorized(db, claim_id, user)
    resubmit = user.role == Role.farmer
    if resubmit and not (
        claim.status == Status.returned and data.status == Status.submitted
    ):
        raise HTTPException(403, "Access denied")
    if data.status not in NEXT[claim.status]:
        raise HTTPException(409, "invalidTransition")
    if data.status == Status.verified and not db.get(Verification, claim.id):
        raise HTTPException(409, "needsEvidence")
    result = transition(db, claim, user, data.status, tasks, request, resubmit)
    return result


def transition(
    db, claim, user, status, tasks, request, resubmit: bool = False, reason: str | None = None
) -> Detail:
    claim_id = claim.id
    changed = db.execute(
        update(Claim)
        .where(Claim.id == claim.id, Claim.status == claim.status)
        .values(status=status)
    )
    if changed.rowcount != 1:
        raise HTTPException(409, "invalidTransition")
    claim.status = status
    if status == Status.withdrawn:
        db.execute(delete(PhotoTarget).where(PhotoTarget.claim_id == claim.id))
        db.execute(
            update(Claim)
            .where(Claim.id == claim.id)
            .values(deleted_at=datetime.now(UTC).replace(tzinfo=None), deleted_by=user.id)
        )
        claim.deleted_at = datetime.now(UTC).replace(tzinfo=None)
        claim.deleted_by = user.id
    event = Transition(
        claim_id=claim.id,
        actor_id=user.id,
        status=status,
        timestamp=datetime.now(UTC).replace(tzinfo=None),
    )
    db.add(event)
    db.flush()
    if reason:
        db.add(
            ClaimEvent(
                claim_id=claim.id,
                user_id=user.id,
                from_status=claim.status.value,
                to_status=status.value,
                reason=reason,
            )
        )
    db.add(StatusNotice(event_id=event.id, delivery="pending"))
    tasks.add_task(deliver, event.id)
    if resubmit:
        resubmitted(db, claim)
    audit(
        db,
        user,
        request,
        "resubmit_claim"
        if resubmit
        else "withdraw_claim"
        if status == Status.withdrawn
        else "appeal_claim"
        if status == Status.appeal_review
        else "status_change",
        claim.id,
        claim_id=claim.id,
    )
    db.commit()
    return _detail(claim_id, db, user)


class Withdrawal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: bool = Field(strict=True)


@router.post("/claims/{claim_id}/withdraw")
@limiter.limit("5/minute")
def withdraw(
    claim_id: ClaimID,
    data: Withdrawal,
    db: DB,
    user: Farmer,
    request: Request,
    tasks: BackgroundTasks,
) -> Detail:
    claim = authorized(db, claim_id, user)
    if not data.confirm or claim.status not in (Status.submitted, Status.under_review):
        raise HTTPException(409, "invalidTransition")
    return transition(db, claim, user, Status.withdrawn, tasks, request)


class RestoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: bool = Field(strict=True)


@router.post("/claims/{claim_id}/restore")
@limiter.limit("5/minute")
def restore_claim(
    claim_id: ClaimID,
    data: RestoreRequest,
    db: DB,
    user: Farmer,
    request: Request,
    tasks: BackgroundTasks,
) -> Detail:
    claim = authorized(db, claim_id, user)
    if not data.confirm or claim.status != Status.withdrawn or claim.deleted_at is None:
        raise HTTPException(409, "invalidTransition")
    from datetime import timedelta

    if datetime.now(UTC) - claim.deleted_at.replace(tzinfo=UTC) > timedelta(days=30):
        raise HTTPException(409, "restoreWindowExpired")
    changed = db.execute(
        update(Claim)
        .where(Claim.id == claim.id)
        .values(deleted_at=None, deleted_by=None, status=Status.submitted)
    )
    if changed.rowcount != 1:
        raise HTTPException(409, "invalidTransition")
    claim.deleted_at = None
    claim.deleted_by = None
    claim.status = Status.submitted
    event = Transition(
        claim_id=claim.id,
        actor_id=user.id,
        status=Status.submitted,
        timestamp=datetime.now(UTC).replace(tzinfo=None),
    )
    db.add(event)
    db.flush()
    db.add(StatusNotice(event_id=event.id, delivery="pending"))
    tasks.add_task(deliver, event.id)
    audit(db, user, request, "restore_claim", claim.id)
    db.commit()
    return _detail(claim_id, db, user)


class AppealRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=3, max_length=500)


class AppealDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: str = Field(pattern=r"^(verify|reject)$")
    note: str | None = Field(default=None, max_length=500)


@router.post("/claims/{claim_id}/appeal")
@limiter.limit("5/minute")
def appeal_claim(
    claim_id: ClaimID,
    data: AppealRequest,
    db: DB,
    user: Farmer,
    request: Request,
    tasks: BackgroundTasks,
) -> Detail:
    claim = authorized(db, claim_id, user)
    if claim.status != Status.rejected:
        raise HTTPException(409, "invalidTransition")
    return transition(db, claim, user, Status.appeal_review, tasks, request, reason=data.reason)


@router.post("/claims/{claim_id}/appeal/decide")
@limiter.limit("5/minute")
def decide_appeal(
    claim_id: ClaimID,
    data: AppealDecision,
    db: DB,
    user: Annotated[User, Depends(require(Role.mao, Role.admin))],
    request: Request,
    tasks: BackgroundTasks,
) -> Detail:
    claim = authorized(db, claim_id, user)
    if claim.status != Status.appeal_review:
        raise HTTPException(409, "invalidTransition")
    target_status = Status.verified if data.decision == "verify" else Status.rejected
    return transition(db, claim, user, target_status, tasks, request, reason=data.note)


class Monthly(BaseModel):
    month: str
    total: int
    crop: dict[str, int]
    damage_type: dict[str, int]
    status: dict[str, int]


def report(db: Session, month: str) -> Monthly:
    start = datetime.strptime(month, "%Y-%m").replace(tzinfo=IST)
    end = (start + timedelta(days=32)).replace(day=1)
    rows = db.execute(
        select(Claim.crop, Claim.damage_type, Claim.status).where(
            Claim.created_at >= start.astimezone(UTC).replace(tzinfo=None),
            Claim.created_at < end.astimezone(UTC).replace(tzinfo=None),
        )
    ).all()
    return Monthly(
        month=month,
        total=len(rows),
        crop=Counter(masked(r.crop).strip().casefold() for r in rows),
        damage_type=Counter(r.damage_type for r in rows),
        status=Counter(r.status.value for r in rows),
    )


@router.get("/reports/monthly")
@limiter.limit("10/minute")
def monthly(month: Month, request: Request, db: DB, user: Officer) -> Monthly:
    return report(db, month)


@router.get("/reports/monthly.csv")
@limiter.limit("5/minute")
def export(month: Month, request: Request, db: DB, user: Officer) -> Response:
    summary = report(db, month)
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["month", "dimension", "value", "count"])
    for name, items in summary.model_dump(exclude={"month", "total"}).items():
        for label, count in sorted(items.items()):
            safe = (
                "'" + label
                if label.lstrip().startswith(("=", "+", "-", "@"))
                else label
            )
            writer.writerow([month, name, safe, count])
    audit(db, user, request, "export", month)
    db.commit()
    return Response(
        output.getvalue().encode("utf-8-sig"),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="claims-{month}.csv"'},
    )
