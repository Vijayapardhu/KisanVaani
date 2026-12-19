from datetime import UTC, datetime
from sqlalchemy import select, func
from sqlalchemy.dialects.sqlite import insert
from .db import Claim, User, Transition, Role, Status, Escalation
from .config import settings
from .notify import VAA_STAGES, notify, notify_maos, scope_codes


def clock(db, c, now=None):
    now = (now or datetime.now(UTC)).replace(tzinfo=None)
    recent = db.scalar(
        select(func.max(Transition.timestamp)).where(
            Transition.claim_id == c.id, Transition.status == c.status
        )
    )
    start = (
        c.created_at
        if c.status in VAA_STAGES and c.status != Status.returned_to_vaa
        else recent or c.created_at
    )
    level = (
        db.scalar(select(func.max(Escalation.level)).where(Escalation.claim_id == c.id))
        or 0
    )
    limit = (
        settings.sla_vaa_hours
        if c.status in VAA_STAGES
        else settings.sla_mao_hours
        if c.status == Status.mao_review
        else None
    )
    return dict(
        stage=c.status,
        hours_in_stage=round((now - start).total_seconds() / 3600, 2),
        limit_hours=limit,
        escalated_level=level,
    )


def scan_sla(db, now=None):
    from .mao import log_event

    now = (now or datetime.now(UTC)).replace(tzinfo=None)
    count = 0
    for c in db.scalars(
        select(Claim).where(Claim.status.in_((*VAA_STAGES, Status.mao_review)))
    ):
        info = clock(db, c, now)
        if info["hours_in_stage"] <= info["limit_hours"]:
            continue
        level = 2 if c.status == Status.mao_review else 1
        if level == 1 and info["escalated_level"]:
            first = db.scalar(
                select(Escalation.created_at).where(
                    Escalation.claim_id == c.id, Escalation.level == 1
                )
            )
            if first and (now - first).total_seconds() > settings.sla_dao_hours * 3600:
                level = 2
        kind = f"escalated_level_{level}"
        if not db.execute(
            insert(Escalation)
            .values(claim_id=c.id, level=level, reason=c.status.value, created_at=now)
            .on_conflict_do_nothing()
        ).rowcount:
            continue
        db.execute(
            insert(User)
            .values(username="@sla", role=Role.officer, password_hash=b"", active=False)
            .on_conflict_do_nothing()
        )
        actor = db.scalar(select(User).where(User.username == "@sla"))
        log_event(db, c, actor, c.status, note=kind)
        if level == 1:
            notify_maos(db, c, kind, c.id)
        else:
            for u in db.scalars(
                select(User).where(User.active, User.role.in_([Role.admin, Role.dao]))
            ):
                if u.role == Role.admin or (
                    u.scope_type == "district" and c.district_lgd in scope_codes(u)
                ):
                    notify(db, u.id, c.id, kind, c.id)
        count += 1
    db.commit()
    return count
