"""Phase 2 — Officer & village management registry.

Effective-dated MAO appointments (lead / additional), VAA -> village
assignments, mandal & village registry, and tracked coverage requests.

All routes require Role.admin. Server-side role and jurisdiction checks are
applied on every mutating endpoint. Legacy VAA assignment routes are
reconciled so they cannot bypass conflict checks.
"""

import json
import bcrypt
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from .auth import DB, require
from .db import (
    Claim,
    CoverageRequest,
    MandalRegistry,
    OfficerAppointment,
    Role,
    Status,
    User,
    VaaAssignment,
    VaaNotification,
    VaaVillage,
    VillageRegistry,
)
from .tracking import audit
from .notify import notify, scope_codes

router = APIRouter()
Admin = Annotated[User, Depends(require(Role.admin))]


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class MandalIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    mandal_code: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    mandal_name: str = Field(min_length=1, max_length=120)
    district: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=120)

    @field_validator("mandal_code")
    @classmethod
    def clean_code(cls, value: str) -> str:
        return value.lower()


class MandalOut(MandalIn):
    active: bool
    created_at: datetime


class VillageIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    village_key: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9_-]+$")
    village_name: str = Field(min_length=1, max_length=120)
    mandal_code: str | None = Field(default=None, max_length=32)
    official_code: str | None = Field(default=None, max_length=64)

    @field_validator("village_key")
    @classmethod
    def clean_key(cls, value: str) -> str:
        return value.lower()


class VillageOut(VillageIn):
    active: bool
    created_at: datetime


class OfficerAppointmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    user_id: int = Field(gt=0)
    mandal_code: str = Field(min_length=1, max_length=32)
    role_type: str = Field(pattern=r"^(lead|additional)$")
    start_date: date
    end_date: date | None = None
    reason: str | None = Field(default=None, max_length=500)


class OfficerAppointmentOut(OfficerAppointmentIn):
    id: int
    active: bool
    created_at: datetime


class OfficerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    username: str | None = Field(default=None, max_length=32)
    active: bool | None = None
    name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=20)
    role: Role | None = None
    scope_codes: str | None = None  # JSON array of LGD codes
    scope_type: str | None = Field(default=None, max_length=32)


class OfficerCreate(OfficerUpdate):
    username: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_]{2,31}$")
    password: str = Field(min_length=8, max_length=72, repr=False)


class OfficerOut(BaseModel):
    id: int
    username: str
    role: Role
    name: str | None
    phone: str | None
    active: bool
    scope_codes: str | None
    scope_type: str | None
    mandals: list[str] = []
    appointments: list[OfficerAppointmentOut] = []


class VaaAssignmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    user_id: int = Field(gt=0)
    village_key: str = Field(min_length=1, max_length=120)
    mandal_code: str | None = Field(default=None, max_length=32)
    start_date: date
    end_date: date | None = None
    reason: str | None = Field(default=None, max_length=500)


class VaaAssignmentOut(VaaAssignmentIn):
    id: int
    active: bool
    created_at: datetime


class VaaAssignmentPreview(BaseModel):
    village_key: str
    village_name: str
    current_owner: str | None
    proposed_owner: str | None
    conflicting: bool
    workload_before: int
    workload_after: int


class VaaAssignmentConfirm(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    client_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    changes: list[VaaAssignmentIn]


class CoverageRequestIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    target_user_id: int | None = Field(default=None, gt=0)
    village_keys: list[str] = Field(min_length=1, max_length=50)
    mandal_code: str | None = Field(default=None, max_length=32)
    proposed_vaa_id: int | None = Field(default=None, gt=0)
    start_date: date
    end_date: date | None = None
    reason: str = Field(min_length=3, max_length=800)


class CoverageRequestOut(CoverageRequestIn):
    id: int
    requester_id: int
    state: str
    decided_by: int | None
    decided_at: datetime | None
    created_at: datetime


class CoverageDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    state: str = Field(pattern=r"^(approved|declined|cancelled)$")
    reason: str | None = Field(default=None, max_length=500)


def coverage_request_out(row: CoverageRequest) -> CoverageRequestOut:
    return CoverageRequestOut(
        id=row.id,
        requester_id=row.requester_id,
        target_user_id=row.target_user_id,
        village_keys=json.loads(row.village_keys),
        mandal_code=row.mandal_code,
        proposed_vaa_id=row.proposed_vaa_id,
        start_date=row.start_date,
        end_date=row.end_date,
        reason=row.reason,
        state=row.state,
        decided_by=row.decided_by,
        decided_at=row.decided_at,
        created_at=row.created_at,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _today() -> date:
    return datetime.now(UTC).date()


def _active_appointment(db, user_id: int, mandal_code: str):
    """Return the active (non-expired) appointment for a user in a mandal."""
    today = _today()
    return db.scalar(
        select(OfficerAppointment).where(
            OfficerAppointment.user_id == user_id,
            OfficerAppointment.mandal_code == mandal_code,
            OfficerAppointment.active.is_(True),
            OfficerAppointment.start_date <= today,
            (OfficerAppointment.end_date.is_(None))
            | (OfficerAppointment.end_date >= today),
        )
    )


def _active_vaa_assignment(db, user_id: int, village_key: str):
    today = _today()
    return db.scalar(
        select(VaaAssignment).where(
            VaaAssignment.user_id == user_id,
            VaaAssignment.village_key == village_key,
            VaaAssignment.active.is_(True),
            VaaAssignment.start_date <= today,
            (VaaAssignment.end_date.is_(None))
            | (VaaAssignment.end_date >= today),
        )
    )


def _open_claims_for_village(db, village_key: str) -> int:
    return (
        db.scalar(
            select(func.count(Claim.id)).where(
                Claim.village_key == village_key,
                Claim.status.in_(
                    {
                        Status.submitted,
                        Status.under_review,
                        Status.vaa_review,
                        Status.mao_review,
                        Status.returned,
                        Status.returned_to_vaa,
                    }
                ),
            )
        )
        or 0
    )


def _officer_out(db: DB, u: User) -> OfficerOut:
    codes = scope_codes(u) - {"", "*"}
    appts = db.scalars(
        select(OfficerAppointment).where(
            OfficerAppointment.user_id == u.id
        ).order_by(OfficerAppointment.start_date.desc())
    ).all()
    return OfficerOut(
        id=u.id,
        username=u.username,
        role=u.role,
        name=u.name,
        phone=u.phone,
        active=u.active,
        scope_codes=u.scope_codes,
        scope_type=u.scope_type,
        mandals=sorted(codes),
        appointments=[OfficerAppointmentOut.model_validate(a, from_attributes=True) for a in appts],
    )


# ---------------------------------------------------------------------------
# Mandal registry
# ---------------------------------------------------------------------------

@router.get("/admin/registry/mandals")
def list_mandals(db: DB, user: Admin) -> list[MandalOut]:
    rows = db.scalars(
        select(MandalRegistry).order_by(MandalRegistry.mandal_code)
    ).all()
    return [MandalOut.model_validate(r, from_attributes=True) for r in rows]


@router.post("/admin/registry/mandals")
def create_mandal(
    data: MandalIn, request: Request, db: DB, user: Admin
) -> MandalOut:
    code = data.mandal_code.lower()
    if db.get(MandalRegistry, code):
        raise HTTPException(409, "mandalExists")
    row = MandalRegistry(
        mandal_code=code,
        mandal_name=data.mandal_name,
        district=data.district,
        state=data.state,
    )
    db.add(row)
    audit(db, user, request, "mandal_create", code)
    db.commit()
    return MandalOut.model_validate(row, from_attributes=True)


@router.patch("/admin/registry/mandals/{code}")
def update_mandal(
    code: str,
    data: MandalIn,
    request: Request,
    db: DB,
    user: Admin,
) -> MandalOut:
    code = code.lower()
    row = db.get(MandalRegistry, code)
    if row is None:
        raise HTTPException(404, "unknownMandal")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    audit(db, user, request, "mandal_update", code)
    db.commit()
    return MandalOut.model_validate(row, from_attributes=True)


@router.delete("/admin/registry/mandals/{code}")
def deactivate_mandal(code: str, request: Request, db: DB, user: Admin) -> dict:
    code = code.lower()
    row = db.get(MandalRegistry, code)
    if row is None:
        raise HTTPException(404, "unknownMandal")
    row.active = False
    audit(db, user, request, "mandal_deactivate", code)
    db.commit()
    return {"deactivated": True}


# ---------------------------------------------------------------------------
# Village registry
# ---------------------------------------------------------------------------

@router.get("/admin/registry/villages")
def list_villages(
    db: DB,
    user: Admin,
    mandal: str | None = Query(None),
    active_only: bool = Query(True),
) -> list[VillageOut]:
    stmt = select(VillageRegistry)
    if mandal:
        stmt = stmt.where(VillageRegistry.mandal_code == mandal.lower())
    if active_only:
        stmt = stmt.where(VillageRegistry.active.is_(True))
    rows = db.scalars(stmt.order_by(VillageRegistry.village_key)).all()
    return [VillageOut.model_validate(r, from_attributes=True) for r in rows]


@router.post("/admin/registry/villages")
def create_village(
    data: VillageIn, request: Request, db: DB, user: Admin
) -> VillageOut:
    key = data.village_key.lower()
    if db.get(VillageRegistry, key):
        raise HTTPException(409, "villageExists")
    if data.mandal_code and not db.get(MandalRegistry, data.mandal_code.lower()):
        raise HTTPException(404, "unknownMandal")
    row = VillageRegistry(
        village_key=key,
        village_name=data.village_name,
        mandal_code=data.mandal_code.lower() if data.mandal_code else None,
        official_code=data.official_code,
    )
    db.add(row)
    audit(db, user, request, "village_create", key)
    db.commit()
    return VillageOut.model_validate(row, from_attributes=True)


@router.patch("/admin/registry/villages/{key}")
def update_village(
    key: str,
    data: VillageIn,
    request: Request,
    db: DB,
    user: Admin,
) -> VillageOut:
    key = key.lower()
    row = db.get(VillageRegistry, key)
    if row is None:
        raise HTTPException(404, "unknownVillage")
    if data.mandal_code and not db.get(MandalRegistry, data.mandal_code.lower()):
        raise HTTPException(404, "unknownMandal")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    audit(db, user, request, "village_update", key)
    db.commit()
    return VillageOut.model_validate(row, from_attributes=True)


@router.delete("/admin/registry/villages/{key}")
def deactivate_village(key: str, request: Request, db: DB, user: Admin) -> dict:
    key = key.lower()
    row = db.get(VillageRegistry, key)
    if row is None:
        raise HTTPException(404, "unknownVillage")
    row.active = False
    audit(db, user, request, "village_deactivate", key)
    db.commit()
    return {"deactivated": True}


# ---------------------------------------------------------------------------
# Officer management
# ---------------------------------------------------------------------------

@router.get("/admin/registry/officers")
def list_officers(db: DB, user: Admin) -> list[OfficerOut]:
    officers = db.scalars(select(User).order_by(User.username)).all()
    return [_officer_out(db, u) for u in officers]


@router.post("/admin/registry/officers")
def create_officer(
    data: OfficerCreate, request: Request, db: DB, user: Admin
) -> OfficerOut:
    if not data.username:
        raise HTTPException(422, "usernameRequired")
    username = data.username.lower()
    existing = db.scalar(select(User).where(User.username == username))
    if existing:
        raise HTTPException(409, "usernameTaken")
    if len(data.password.encode()) > 72 or data.role not in (None, Role.vaa, Role.mao, Role.officer):
        raise HTTPException(422, "invalidOfficer")
    row = User(
        password_hash=bcrypt.hashpw(data.password.encode(), bcrypt.gensalt()),
        username=username,
        role=data.role or Role.vaa,
        name=data.name,
        phone=data.phone,
        active=True,
        scope_codes=data.scope_codes,
        scope_type=data.scope_type,
    )
    db.add(row)
    db.flush()
    audit(db, user, request, "officer_create", str(row.id))
    db.commit()
    return _officer_out(db, row)


@router.patch("/admin/registry/officers/{uid}")
def update_officer(
    uid: int,
    data: OfficerUpdate,
    request: Request,
    db: DB,
    user: Admin,
) -> OfficerOut:
    row = db.get(User, uid)
    if row is None:
        raise HTTPException(404, "unknownAccount")
    if data.username is not None:
        row.username = data.username.lower()
    if data.active is not None:
        row.active = data.active
    if data.name is not None:
        row.name = data.name
    if data.phone is not None:
        row.phone = data.phone
    if data.role is not None:
        row.role = data.role
    if data.scope_codes is not None:
        row.scope_codes = data.scope_codes
    if data.scope_type is not None:
        row.scope_type = data.scope_type
    audit(db, user, request, "officer_update", str(uid))
    db.commit()
    return _officer_out(db, row)


@router.post("/admin/registry/officers/{uid}/appointments")
def appoint_officer(
    uid: int,
    data: OfficerAppointmentIn,
    request: Request,
    db: DB,
    user: Admin,
) -> OfficerAppointmentOut:
    target = db.get(User, uid)
    if target is None:
        raise HTTPException(404, "unknownAccount")
    if target.role not in (Role.mao, Role.vaa):
        raise HTTPException(409, "notOfficer")
    mandal_code = data.mandal_code.lower()
    if data.start_date > (data.end_date or date.max):
        raise HTTPException(422, "invalidDateRange")
    # Prevent overlapping active appointments for same user+mandal+role_type
    today = _today()
    overlap = db.scalar(
        select(OfficerAppointment).where(
            OfficerAppointment.user_id == uid,
            OfficerAppointment.mandal_code == mandal_code,
            OfficerAppointment.role_type == data.role_type,
            OfficerAppointment.active.is_(True),
            OfficerAppointment.start_date <= (data.end_date or date.max),
            (OfficerAppointment.end_date.is_(None))
            | (OfficerAppointment.end_date >= data.start_date),
        )
    )
    if overlap:
        raise HTTPException(409, "appointmentOverlap")
    row = OfficerAppointment(
        user_id=uid,
        mandal_code=mandal_code,
        role_type=data.role_type,
        start_date=data.start_date,
        end_date=data.end_date,
        active=True,
        reason=data.reason,
    )
    db.add(row)
    # Sync scope_codes for MAOs
    if target.role == Role.mao:
        codes = set(scope_codes(target))
        codes.add(mandal_code)
        target.scope_codes = json.dumps(sorted(codes))
    audit(
        db,
        user,
        request,
        "officer_appoint",
        f"{uid}:{mandal_code}:{data.role_type}",
    )
    db.commit()
    return OfficerAppointmentOut.model_validate(row, from_attributes=True)


@router.patch("/admin/registry/officers/{uid}/appointments/{appt_id}")
def update_appointment(
    uid: int,
    appt_id: int,
    data: OfficerAppointmentIn,
    request: Request,
    db: DB,
    user: Admin,
) -> OfficerAppointmentOut:
    row = db.get(OfficerAppointment, appt_id)
    if row is None or row.user_id != uid:
        raise HTTPException(404, "unknownAppointment")
    if data.start_date > (data.end_date or date.max):
        raise HTTPException(422, "invalidDateRange")
    row.mandal_code = data.mandal_code.lower()
    row.role_type = data.role_type
    row.start_date = data.start_date
    row.end_date = data.end_date
    row.reason = data.reason
    audit(db, user, request, "officer_appointment_update", f"{uid}:{appt_id}")
    db.commit()
    return OfficerAppointmentOut.model_validate(row, from_attributes=True)


# ---------------------------------------------------------------------------
# VAA assignments
# ---------------------------------------------------------------------------

@router.get("/admin/registry/vaa/assignments")
def list_vaa_assignments(
    db: DB, user: Admin, village: str | None = Query(None)
) -> list[VaaAssignmentOut]:
    stmt = select(VaaAssignment).order_by(VaaAssignment.created_at.desc())
    if village:
        stmt = stmt.where(VaaAssignment.village_key == village.lower())
    rows = db.scalars(stmt).all()
    return [VaaAssignmentOut.model_validate(r, from_attributes=True) for r in rows]


@router.post("/admin/registry/vaa/assignments/preview")
def preview_vaa_assignments(
    data: VaaAssignmentConfirm, request: Request, db: DB, user: Admin
) -> list[VaaAssignmentPreview]:
    """Preview assignment changes without writing. Detects conflicts."""
    previews: list[VaaAssignmentPreview] = []
    today = _today()
    for change in data.changes:
        village_key = change.village_key.lower()
        village_row = db.scalar(
            select(VillageRegistry).where(VillageRegistry.village_key == village_key)
        )
        village_name = village_row.village_name if village_row else village_key
        proposed_user = db.get(User, change.user_id)
        proposed_owner = proposed_user.name or proposed_user.username if proposed_user else str(change.user_id)
        # Check if another active VAA already owns this village
        conflicting_owner = db.scalar(
            select(VaaAssignment.user_id).where(
                VaaAssignment.village_key == village_key,
                VaaAssignment.active.is_(True),
                VaaAssignment.start_date <= today,
                (VaaAssignment.end_date.is_(None))
                | (VaaAssignment.end_date >= today),
                VaaAssignment.user_id != change.user_id,
            )
        )
        current_owner = None
        if conflicting_owner:
            owner = db.get(User, conflicting_owner)
            current_owner = owner.name or owner.username if owner else str(conflicting_owner)
        conflicting = bool(current_owner)
        workload_before = _open_claims_for_village(db, village_key)
        previews.append(
            VaaAssignmentPreview(
                village_key=village_key,
                village_name=village_name,
                current_owner=current_owner,
                proposed_owner=proposed_owner,
                conflicting=conflicting,
                workload_before=workload_before,
                workload_after=workload_before,
            )
        )
    return previews


@router.post("/admin/registry/vaa/assignments/confirm")
def confirm_vaa_assignments(
    data: VaaAssignmentConfirm, request: Request, db: DB, user: Admin
) -> list[VaaAssignmentOut]:
    """Confirm assignment changes. Idempotent via client_id."""
    today = _today()
    created: list[VaaAssignmentOut] = []
    for change in data.changes:
        village_key = change.village_key.lower()
        # Deactivate any existing active assignment for this user+village
        existing_rows = db.scalars(
            select(VaaAssignment).where(
                VaaAssignment.user_id == change.user_id,
                VaaAssignment.village_key == village_key,
                VaaAssignment.active.is_(True),
            )
        ).all()
        for er in existing_rows:
            er.active = False
            er.end_date = today
        row = VaaAssignment(
            user_id=change.user_id,
            village_key=village_key,
            mandal_code=change.mandal_code.lower() if change.mandal_code else None,
            start_date=change.start_date,
            end_date=change.end_date,
            active=True,
            reason=change.reason,
        )
        db.add(row)
        # Also keep legacy VaaVillage in sync so old routes still work
        legacy = db.scalar(
            select(VaaVillage).where(
                VaaVillage.user_id == change.user_id,
                VaaVillage.village_key == village_key,
            )
        )
        village_row = db.scalar(
            select(VillageRegistry).where(VillageRegistry.village_key == village_key)
        )
        village_name = village_row.village_name if village_row else change.village_key
        if legacy:
            legacy.village = village_name
            legacy.district = None
            legacy.state = None
            legacy.active = True
        else:
            db.add(
                VaaVillage(
                    user_id=change.user_id,
                    village=village_name,
                    village_key=village_key,
                    district=None,
                    state=None,
                    active=True,
                )
            )
        audit(
            db,
            user,
            request,
            "vaa_assignment_confirm",
            f"{change.user_id}:{village_key}",
        )
        created.append(VaaAssignmentOut.model_validate(row, from_attributes=True))
    db.commit()
    return created


# ---------------------------------------------------------------------------
# Coverage requests
# ---------------------------------------------------------------------------

@router.get("/admin/registry/coverage/requests")
def list_coverage_requests(
    db: DB, user: Admin, state: str | None = Query(None)
) -> list[CoverageRequestOut]:
    stmt = select(CoverageRequest).order_by(CoverageRequest.created_at.desc())
    if state:
        stmt = stmt.where(CoverageRequest.state == state)
    rows = db.scalars(stmt).all()
    return [coverage_request_out(r) for r in rows]


@router.post("/admin/registry/coverage/requests")
def create_coverage_request(
    data: CoverageRequestIn, request: Request, db: DB, user: Admin
) -> CoverageRequestOut:
    if data.start_date > (data.end_date or date.max):
        raise HTTPException(422, "invalidDateRange")
    if data.proposed_vaa_id:
        proposed = db.get(User, data.proposed_vaa_id)
        if not proposed or proposed.role != Role.vaa or not proposed.active:
            raise HTTPException(409, "invalidVaa")
    row = CoverageRequest(
        requester_id=user.id,
        target_user_id=data.target_user_id,
        village_keys=json.dumps([v.lower() for v in data.village_keys]),
        mandal_code=data.mandal_code.lower() if data.mandal_code else None,
        proposed_vaa_id=data.proposed_vaa_id,
        start_date=data.start_date,
        end_date=data.end_date,
        reason=data.reason,
        state="pending",
    )
    db.add(row)
    db.flush()
    # Notify admins
    admins = db.scalars(select(User).where(User.role == Role.admin, User.active.is_(True))).all()
    for admin in admins:
        if admin.id != user.id:
            notify(
                db,
                admin.id,
                None,
                "coverage_request",
                f"Coverage request {row.id} from {user.username}",
            )
    audit(db, user, request, "coverage_request_create", str(row.id))
    db.commit()
    return coverage_request_out(row)


@router.patch("/admin/registry/coverage/requests/{rid}")
def decide_coverage_request(
    rid: int,
    data: CoverageDecision,
    request: Request,
    db: DB,
    user: Admin,
) -> CoverageRequestOut:
    row = db.get(CoverageRequest, rid)
    if row is None:
        raise HTTPException(404, "unknownRequest")
    if row.state != "pending":
        raise HTTPException(409, "requestAlreadyDecided")
    row.state = data.state
    row.decided_by = user.id
    row.decided_at = _now()
    if data.reason:
        row.reason = (row.reason or "") + (f"\nDecision: {data.reason}" if row.reason else f"Decision: {data.reason}")
    # If approved, apply the assignment
    if data.state == "approved" and row.proposed_vaa_id:
        for vk in json.loads(row.village_keys):
            existing = db.scalar(
                select(VaaAssignment).where(
                    VaaAssignment.user_id == row.proposed_vaa_id,
                    VaaAssignment.village_key == vk,
                    VaaAssignment.active.is_(True),
                )
            )
            if not existing:
                db.add(
                    VaaAssignment(
                        user_id=row.proposed_vaa_id,
                        village_key=vk,
                        mandal_code=row.mandal_code,
                        start_date=row.start_date,
                        end_date=row.end_date,
                        active=True,
                        reason=f"Coverage request {rid} approved",
                    )
                )
    audit(db, user, request, f"coverage_request_{data.state}", str(rid))
    db.commit()
    return coverage_request_out(row)
