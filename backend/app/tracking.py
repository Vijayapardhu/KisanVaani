import csv
import io
import re
from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .auth import DB, require
from .db import Audit, Claim, Role, Status, Transition, User, Verification
from .evidence import ClaimID, Reader, Result, authorized
from .groq import IST

router = APIRouter()
Officer = Annotated[User, Depends(require(Role.officer))]
Month = Annotated[str, Query(pattern=r"^20[0-9]{2}-(0[1-9]|1[0-2])$")]
NEXT = {
    Status.submitted: [Status.under_review],
    Status.under_review: [Status.verified],
    Status.verified: [Status.approved, Status.rejected],
    Status.approved: [Status.settled],
    Status.rejected: [Status.settled],
    Status.settled: [],
}


def deadline(loss: date) -> datetime:
    return datetime.combine(loss, time.min, IST) + timedelta(hours=72)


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
    due = deadline(claim.loss_date)
    return Row(
        id=claim.id,
        status=claim.status,
        crop=masked(claim.crop),
        village=masked(claim.village),
        damage_type=claim.damage_type,
        loss_date=claim.loss_date,
        deadline=due,
        overdue=result is None and datetime.now(IST) >= due,
        outcome=result.outcome if result else None,
    )


@router.get("/officer/claims")
def queue(db: DB, user: Officer) -> list[Row]:
    query = (
        select(Claim, Verification.result_json)
        .outerjoin(Verification)
        .order_by(Claim.created_at.desc(), Claim.id.desc())
    )
    return [
        row(c, Result.model_validate_json(data) if data else None)
        for c, data in db.execute(query)
    ]


@router.get("/claims/{claim_id}")
def detail(claim_id: ClaimID, db: DB, user: Reader) -> Detail:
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
    return Detail(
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


def audit(db: Session, user: User, request: Request, action: str, target: str) -> None:
    if not request.client:
        raise HTTPException(400, "Client address required")
    db.add(
        Audit(
            user_id=user.id,
            role=user.role,
            action=action,
            target=target,
            ip=request.client.host,
        )
    )


@router.post("/claims/{claim_id}/status")
def change(
    claim_id: ClaimID, data: Change, request: Request, db: DB, user: Officer
) -> Detail:
    claim = authorized(db, claim_id, user)
    if data.status not in NEXT[claim.status]:
        raise HTTPException(409, "invalidTransition")
    if data.status == Status.verified and not db.get(Verification, claim.id):
        raise HTTPException(409, "needsEvidence")
    changed = db.execute(
        update(Claim)
        .where(Claim.id == claim.id, Claim.status == claim.status)
        .values(status=data.status)
    )
    if changed.rowcount != 1:
        raise HTTPException(409, "invalidTransition")
    db.add(Transition(claim_id=claim.id, actor_id=user.id, status=data.status))
    audit(db, user, request, "status_change", claim.id)
    db.commit()
    return detail(claim_id, db, user)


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
def monthly(month: Month, db: DB, user: Officer) -> Monthly:
    return report(db, month)


@router.get("/reports/monthly.csv")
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
