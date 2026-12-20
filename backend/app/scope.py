"""Village scope helpers shared by VAA routes and session issuing."""

from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .notify import scope_codes
from .auth import require
from .db import Claim, Role, User, VaaVillage

VaaUser = Annotated[User, Depends(require(Role.vaa))]


def villages_for(db: Session, user_id: int) -> list[VaaVillage]:
    return list(
        db.scalars(
            select(VaaVillage)
            .where(VaaVillage.user_id == user_id, VaaVillage.active.is_(True))
            .order_by(VaaVillage.village_key)
        )
    )


def village_keys(db: Session, user_id: int) -> set[str]:
    return {row.village_key for row in villages_for(db, user_id)}


def scopes_for(db: Session, user: User) -> list[str]:
    if user.role != Role.vaa:
        return []
    return [row.village for row in villages_for(db, user.id)]


def village_routes(db: Session, keys: set[str]) -> dict[str, tuple[str, list[int]]]:
    """Resolve only villages whose active VAAs agree on one mandal."""
    rows = db.execute(
        select(VaaVillage.village_key, User)
        .join(User, User.id == VaaVillage.user_id)
        .where(
            VaaVillage.active.is_(True),
            VaaVillage.village_key.in_(keys),
            User.active.is_(True),
            User.role == Role.vaa,
        )
    )
    routes: dict[str, tuple[str, list[int]]] = {}
    ambiguous = set()
    for key, officer in rows:
        codes = scope_codes(officer) - {"*", ""}
        if len(codes) != 1:
            ambiguous.add(key)
            continue
        code = next(iter(codes))
        current, ids = routes.setdefault(key, (code, []))
        if current != code:
            ambiguous.add(key)
        ids.append(officer.id)
    return {key: route for key, route in routes.items() if key not in ambiguous}


def vaa_scope(db: Session, user: User, keys: set[str]):
    codes = scope_codes(user) - {"*", ""}
    if not scope_codes(user):
        return False
    if not keys and not db.scalar(
        select(VaaVillage.id).where(VaaVillage.user_id == user.id)
    ):
        return (
            Claim.assigned_vaa_id.is_(None) | (Claim.assigned_vaa_id == user.id)
        ) & (
            Claim.village_lgd.in_(codes)
            | Claim.mandal_lgd.in_(codes)
            | Claim.village_key.in_([x.strip().casefold() for x in codes])
            | ("*" in scope_codes(user))
        )
    routed = village_routes(db, keys)
    return (
        ((Claim.mandal_lgd.is_(None) & Claim.village_key.in_(list(routed)))
         | Claim.mandal_lgd.in_(codes))
        & (
            (Claim.assigned_vaa_id == user.id)
            | (Claim.assigned_vaa_id.is_(None) & Claim.village_key.in_(keys))
        )
        & Claim.deleted_at.is_(None)
        & Claim.merged_into.is_(None)
    )


def vaa_claim(db: Session, claim_id: str, user: User) -> Claim:
    claim = db.scalar(
        select(Claim).where(
            Claim.id == claim_id, vaa_scope(db, user, village_keys(db, user.id))
        )
    )
    if claim is None:
        if db.get(Claim, claim_id):
            from .db import Audit

            db.add(
                Audit(
                    user_id=user.id,
                    role=user.role,
                    action="scope_denied",
                    target=claim_id,
                    claim_id=claim_id,
                    ip="scope",
                )
            )
            db.commit()
            raise HTTPException(403, "Access denied")
        raise HTTPException(404, "unknownClaim")
    return claim
