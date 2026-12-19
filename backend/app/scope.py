"""Village scope helpers shared by VAA routes and session issuing."""

from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .auth import require
from .db import Claim, Role, User, VaaVillage, village_key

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


def vaa_claim(db: Session, claim_id: str, user: User) -> Claim:
    """Return a claim only when it belongs to one of the VAA's villages."""
    claim = db.get(Claim, claim_id)
    key = village_key(claim.village) if claim else ""
    if claim is None or (claim.village_key or key) not in village_keys(db, user.id):
        raise HTTPException(404, "unknownClaim")
    return claim
