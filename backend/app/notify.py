"""In-app notifications for MAO panel events (PRD FR-N1..N3)."""

from datetime import UTC, datetime, timedelta
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Claim, Notification, Role, Status, User


def scope_codes(user: User) -> set[str]:
    if not user.scope_codes:
        return set()
    import json

    try:
        data = json.loads(user.scope_codes)
    except Exception:
        return {s.strip() for s in user.scope_codes.split(",") if s.strip()}
    return {str(x) for x in data} if isinstance(data, list) else set()


def notify(
    db: Session,
    user_id: int,
    claim_id: str | None,
    kind: str,
    message: str,
    dedupe: bool = False,
) -> Notification | None:
    if dedupe and claim_id:
        existing = db.scalar(
            select(Notification).where(
                Notification.user_id == user_id,
                Notification.claim_id == claim_id,
                Notification.kind == kind,
            )
        )
        if existing:
            return None
    row = Notification(user_id=user_id, claim_id=claim_id, kind=kind, message=message)
    db.add(row)
    return row


def notify_maos(
    db: Session, claim: Claim, kind: str, message: str, dedupe: bool = False
) -> list[Notification]:
    users = db.scalars(select(User).where(User.role == Role.mao)).all()
    sent: list[Notification] = []
    for user in users:
        if getattr(user, "active", True) is False:
            continue
        codes = scope_codes(user)
        if "*" in codes or (claim.mandal_lgd and claim.mandal_lgd in codes):
            row = notify(db, user.id, claim.id, kind, message, dedupe=dedupe)
            if row is not None:
                sent.append(row)
    return sent


def deadline_at(claim: Claim) -> datetime:
    from .groq import IST
    from datetime import date, time

    if isinstance(claim, date):
        return datetime.combine(claim, time.min, IST) + timedelta(hours=72)
    if claim.deadline_at:
        return (
            claim.deadline_at
            if claim.deadline_at.tzinfo
            else claim.deadline_at.replace(tzinfo=UTC)
        )
    return deadline_at(claim.loss_date)


VAA_STAGES = (
    Status.submitted,
    Status.under_review,
    Status.vaa_review,
    Status.returned_to_vaa,
)


def notify_vaas(db, claim, kind, message, dedupe=False):
    from .evidence import vaa_in_scope

    return [
        row
        for user in db.scalars(select(User).where(User.active, User.role == Role.vaa))
        if vaa_in_scope(db, user, claim)
        and (row := notify(db, user.id, claim.id, kind, message, dedupe))
    ]


def scan_deadlines(db: Session, now: datetime | None = None) -> int:
    """Notify MAOs when a claim in mao_review is within 24 hours of / past its deadline."""
    now = now or datetime.now(UTC)
    count = 0
    claims = db.scalars(
        select(Claim).where(Claim.status.in_((*VAA_STAGES, Status.mao_review)))
    ).all()
    for claim in claims:
        due = deadline_at(claim)
        if not due:
            continue
        remaining = (due - now).total_seconds()
        if remaining <= 24 * 3600:
            message = (
                f"Claim {claim.id} is overdue for review."
                if remaining <= 0
                else f"Claim {claim.id} is approaching its review deadline ({max(1, int(remaining // 3600))}h left)."
            )
            send = notify_maos if claim.status == Status.mao_review else notify_vaas
            sent = send(db, claim, "deadline_approaching", message, dedupe=True)
            count += len(sent)
    db.commit()
    return count
