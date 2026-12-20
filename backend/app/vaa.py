"""Village Agriculture Assistant (VAA) panel: scoped review and land tools."""

import json
import re
from uuid import uuid4
from datetime import UTC, date as Date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Path,
    Query,
    Request,
    Response,
)
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from .accounts import limiter
from .auth import DB, require
from .db import (
    BoundaryCapture,
    ChatPhoto,
    Claim,
    ClaimEvent,
    Evidence,
    Original,
    Parcel,
    Role,
    Status,
    StatusNotice,
    Transition,
    User,
    VaaAction,
    VaaNotification,
    VaaReview,
    VaaState,
    VaaVillage,
    Verification,
    VillageArea,
    MandalBoundary,
    survey_key,
    village_key,
)
from .evidence import ClaimID, Result
from .farmer_info import load as load_profile
from .groq import IST
from .parcels import area_acres as polygon_acres
from .parcels import check_points, polygons
from .notify import scope_codes
from .scope import vaa_scope, VaaUser, vaa_claim, village_keys, villages_for
from .status_alerts import deliver
from .tracking import audit, deadline, masked

router = APIRouter()

AdminUser = Annotated[User, Depends(require(Role.admin))]
NotifyUser = Annotated[User, Depends(require(Role.vaa, Role.mao))]


class Assignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    village: str = Field(min_length=1, max_length=120)
    district: str | None = Field(default=None, max_length=80)
    state: str | None = Field(default=None, max_length=80)

    @field_validator("village")
    @classmethod
    def normalize(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Village is required")
        return cleaned

    @field_validator("district", "state")
    @classmethod
    def clean_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None


class VillageOut(BaseModel):
    village: str
    village_key: str
    district: str | None
    state: str | None


class Counters(BaseModel):
    new: int = 0
    pending: int = 0
    returned: int = 0
    forwarded: int = 0


class Me(BaseModel):
    id: int
    username: str
    villages: list[VillageOut]
    counters: Counters


def queue_state(status: Status, state: VaaState | None) -> str | None:
    """Map a claim and its review row to one VAA queue bucket."""
    if status in (Status.withdrawn, Status.settled):
        return None
    if status == Status.returned_to_vaa:
        return "pending"
    if status in (Status.insurer_assessment,Status.mao_review) or state == VaaState.forwarded:
        return "forwarded"
    if state == VaaState.returned or (
        state is None and status == Status.returned
    ):
        return "returned"
    if status==Status.vaa_review or state in (VaaState.in_review, VaaState.flagged):
        return "pending"
    if status in (Status.verified, Status.approved, Status.rejected):
        return "forwarded"
    return "new"


def _count_into(counts: Counters, bucket: str | None) -> None:
    if bucket:
        setattr(counts, bucket, getattr(counts, bucket) + 1)


def counters_for(db: Session, user: User) -> Counters:
    keys = {row.village_key for row in villages_for(db, user.id)}
    counts = Counters()
    rows = db.execute(
        select(Claim.status, VaaReview.state)
        .outerjoin(VaaReview, VaaReview.claim_id == Claim.id)
        .where(vaa_scope(db, user, keys))
    ).all()
    for status, state in rows:
        _count_into(counts, queue_state(status, state))
    return counts


def village_out(row: VaaVillage) -> VillageOut:
    return VillageOut(
        village=row.village,
        village_key=row.village_key,
        district=row.district,
        state=row.state,
    )


@router.get("/vaa/me")
def me(db: DB, user: VaaUser) -> Me:
    return Me(
        id=user.id,
        username=user.username,
        villages=[village_out(row) for row in villages_for(db, user.id)],
        counters=counters_for(db, user),
    )


class PhotoOut(BaseModel):
    id: int
    taken_at: datetime
    latitude: float
    longitude: float
    accuracy_m: float | None
    source: str
    label: str
    confidence: float


class FarmerOut(BaseModel):
    name: str | None
    phone: str | None
    village: str
    survey_no: str
    crop: str

    @field_validator("phone", mode="after")
    @classmethod
    def mask_phone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return masked(v)

    @field_validator("survey_no", mode="after")
    @classmethod
    def mask_survey(cls, v: str) -> str:
        if not v:
            return v
        digits = re.sub(r"\D", "", v)
        if len(digits) <= 2:
            return "**"
        return "***" + digits[-2:]


class FlagOut(BaseModel):
    code: str
    detail: str


class ParcelCheckOut(BaseModel):
    source: str="unavailable"
    result: Literal["inside", "ambiguous", "outside", "no_map"]
    survey_no: str
    parcel_id: int | None = None
    area_acres: float | None = None
    distance_m: float | None = None
    geometry: dict | None = None


class HistoryEvent(BaseModel):
    at: datetime
    actor: str
    action: str
    reason: str | None = None


class BoundaryOut(BaseModel):
    geojson: dict | None = None
    area_acres: float | None = None
    captured_at: datetime | None = None
    survey_no: str | None = None
    declared_acres: float | None = None
    difference_acres: float | None = None
    tolerance_acres: float | None = None
    within_tolerance: bool | None = None


class RowBase(BaseModel):
    id: str
    status: Status
    vaa_state: str
    crop: str
    damage_type: str
    village: str
    loss_date: Date
    deadline: datetime
    overdue: bool
    farmer_name: str | None
    survey_no: str


class QueueRow(RowBase):
    parcel_source:str
    parcel_result:str
    hours_remaining:float
    deadline_at:datetime
    flag_count:int
    photo_count: int
    flags: list[str]


class Detail(RowBase):
    satellite:dict|None=None
    can_act:bool
    deadline_at:datetime
    village_lgd:str|None
    mandal_lgd:str|None
    district_lgd:str|None
    timeline:list[dict]
    concerns:list[str]
    verification:Result|None
    area_acres: float
    transcript: str | None
    farmer: FarmerOut
    photos: list[PhotoOut]
    flags: list[FlagOut]
    parcel_check: ParcelCheckOut
    history: list[HistoryEvent]
    actions: list[str]
    boundary: BoundaryOut | None
    weather: dict | None
    village_boundary: dict | None = None


class QueuePage(BaseModel):
    items: list[QueueRow]
    counters: Counters
    total: int


WEATHER_REASONS = {"dryFlood", "wetDrought", "incompleteWeather"}
LOCATION_REASONS = {"gpsMismatch", "weakLocation"}
DUPLICATE_REASONS = {"reusedPhoto", "similarBatch"}
MODEL_REASONS = {"damageMismatch", "uncertain"}


def flag_code(reason: str) -> str:
    if reason in DUPLICATE_REASONS:
        return "duplicatePhoto"
    if reason in MODEL_REASONS:
        return "imageModel"
    if reason in WEATHER_REASONS:
        return "weatherMismatch"
    if reason in LOCATION_REASONS:
        return "locationMismatch"
    return "other"


def flags_for(result: Result | None) -> list[FlagOut]:
    if result is None:
        return [FlagOut(code="noEvidence", detail="awaiting photos")]
    flags: list[FlagOut] = []
    seen: set[str] = set()
    for reason in result.reasons:
        code = flag_code(reason)
        if code not in seen:
            seen.add(code)
            flags.append(FlagOut(code=code, detail=reason))
    return flags


def farmer_name(db: Session, farmer_id: int) -> str | None:
    profile = load_profile(db, farmer_id)
    return getattr(profile, "name", None)


def farmer_details(db: Session, claim: Claim) -> FarmerOut:
    profile = load_profile(db, claim.farmer_id)
    return FarmerOut(
        name=getattr(profile, "name", None),
        phone=getattr(profile, "phone", None),
        village=claim.village,
        survey_no=claim.survey_no,
        crop=claim.crop,
    )


def parcel_lookup(db: Session, claim: Claim) -> Parcel | None:
    return db.scalar(
        select(Parcel).where(
            (Parcel.village_lgd == claim.village_lgd if claim.village_lgd else (Parcel.village_lgd.is_(None) & (Parcel.village_key == claim.village_key))),
            Parcel.survey_key == survey_key(claim.survey_no),
        )
    )


def parcel_check(db: Session, claim: Claim) -> ParcelCheckOut:
    """Classify the claim's photo points against its local parcel polygon."""
    parcel = parcel_lookup(db, claim)
    if parcel is None:
        return ParcelCheckOut(result="no_map", survey_no=claim.survey_no)
    try:
        geometry = json.loads(parcel.geojson)
        photos = db.scalars(
            select(Evidence)
            .where(Evidence.claim_id == claim.id)
            .order_by(Evidence.id)
        ).all()
        from .geography import classify
        result,distance=classify(geometry,photos)
    except (ValueError, json.JSONDecodeError):
        return ParcelCheckOut(result="no_map", survey_no=claim.survey_no)
    return ParcelCheckOut(
        result=result,
        survey_no=claim.survey_no,
        source=parcel.source, parcel_id=parcel.id,
        area_acres=round(parcel.area_acres, 3),
        distance_m=round(distance, 1) if distance is not None else None,
        geometry=geometry,
    )


def flags_for_claim(
    db: Session, claim: Claim, result: Result | None, check: ParcelCheckOut | None = None
) -> list[FlagOut]:
    flags = flags_for(result)
    check = check or parcel_check(db, claim)
    if result is not None and check.result in ("outside", "ambiguous"):
        flags.append(FlagOut(code="parcelMismatch", detail=check.result))
    return flags


def village_boundary(db: Session, claim: Claim) -> dict | None:
    if claim.mandal_lgd:
        scoped = db.get(MandalBoundary, (claim.mandal_lgd, claim.village_key))
        if scoped:
            return json.loads(scoped.geojson)
    row = db.scalar(
        select(VillageArea).where(VillageArea.village_key == claim.village_key)
    )
    return json.loads(row.geojson) if row else None


def boundary_out(capture: BoundaryCapture, claim: Claim) -> BoundaryOut:
    declared = float(claim.area_acres)
    recorded = float(capture.area_acres)
    difference = round(recorded - declared, 3)
    tolerance = round(max(0.1, 0.1 * declared), 3)
    return BoundaryOut(
        geojson=json.loads(capture.geojson),
        area_acres=round(recorded, 3),
        captured_at=capture.captured_at.replace(tzinfo=UTC),
        survey_no=capture.survey_no,
        declared_acres=declared,
        difference_acres=difference,
        tolerance_acres=tolerance,
        within_tolerance=abs(difference) <= tolerance,
    )


def latest_boundary(db: Session, claim: Claim) -> BoundaryOut | None:
    capture = db.scalar(
        select(BoundaryCapture)
        .where(BoundaryCapture.claim_id == claim.id)
        .order_by(BoundaryCapture.id.desc())
        .limit(1)
    )
    return boundary_out(capture, claim) if capture else None


def overdue_for(claim: Claim, bucket: str, now: datetime) -> bool:
    return bucket in ("new", "pending") and now >= deadline(claim)


def row_base(
    claim: Claim, bucket: str, name: str | None, now: datetime
) -> RowBase:
    return RowBase(
        id=claim.id,
        status=claim.status,
        vaa_state=bucket,
        crop=claim.crop,
        damage_type=claim.damage_type,
        village=claim.village,
        loss_date=claim.loss_date,
        deadline=deadline(claim),
        overdue=overdue_for(claim, bucket, now),
        farmer_name=name,
        survey_no=claim.survey_no,
    )


def _result_for(db: Session, claim_id: str) -> Result | None:
    saved = db.get(Verification, claim_id)
    return Result.model_validate_json(saved.result_json) if saved else None


def _bucket(claim: Claim, review: VaaReview | None) -> str:
    return queue_state(claim.status, review.state if review else None) or "closed"


StateFilter = Literal["all", "new", "pending", "returned", "forwarded"]


@router.get("/vaa/claims")
def queue(
    db: DB,
    user: VaaUser,
    status:Status|None=None, overdue:bool|None=None,flag:str|None=None,parcel:str|None=None,
    state: Annotated[StateFilter, Query()] = "all",
    village: Annotated[str | None, Query(max_length=120)] = None,
    crop: Annotated[str | None, Query(max_length=80)] = None,
    date: Annotated[Date | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> QueuePage:
    keys = village_keys(db, user.id)
    now = datetime.now(IST)
    counts = Counters()
    if village is not None:
        key = village_key(village)
    rows = db.execute(
        select(Claim, VaaReview, Verification.result_json)
        .outerjoin(VaaReview, VaaReview.claim_id == Claim.id)
        .outerjoin(Verification, Verification.claim_id == Claim.id)
        .where(
            vaa_scope(db, user, keys),
            Claim.village_key == key if village is not None else True,
            Claim.deleted_at.is_(None),
            Claim.merged_into.is_(None),
        )
        .order_by(Claim.loss_date.asc(), Claim.id.asc())
    ).all()
    names: dict[int, str | None] = {}
    items: list[QueueRow] = []
    total = 0
    needle = q.strip().casefold() if q else ""
    crop_filter = crop.strip().casefold() if crop else ""
    from .notify import VAA_STAGES
    from .mao import ensure_flags
    for claim, review, result_json in sorted(rows,key=lambda r:deadline(r[0])):
        bucket = queue_state(claim.status, review.state if review else None)
        _count_into(counts, bucket)
        if status and status!=claim.status:continue
        if state=="all" and claim.status not in VAA_STAGES:continue
        if overdue is not None and overdue!=overdue_for(claim,bucket,now):continue
        if parcel and parcel_check(db,claim).result!=parcel:continue
        if flag and not any(x.flag_type==flag for x in ensure_flags(db,claim)):continue
        if bucket is None:
            continue
        if state != "all" and bucket != state:
            continue
        if date is not None and claim.loss_date != date:
            continue
        if crop_filter and claim.crop.strip().casefold() != crop_filter:
            continue
        in_page = offset <= total < offset + limit
        name = None
        if needle or in_page:
            if claim.farmer_id not in names:
                names[claim.farmer_id] = farmer_name(db, claim.farmer_id)
            name = names[claim.farmer_id]
            if needle and not any(
                needle in value.casefold()
                for value in (claim.id, claim.survey_no, name or "", claim.village,claim.crop)
            ):
                continue
        total += 1
        if not in_page:
            continue
        result = Result.model_validate_json(result_json) if result_json else None
        check = parcel_check(db, claim)
        items.append(
            QueueRow(
                **row_base(claim, bucket, name, now).model_dump(),
                parcel_source=check.source,parcel_result=check.result,flag_count=len(ensure_flags(db,claim)),
                hours_remaining=round((deadline(claim)-now).total_seconds()/3600,2),deadline_at=deadline(claim),
                photo_count=len(result.photos) if result else 0,
                flags=[
                    flag.code
                    for flag in flags_for_claim(db, claim, result, check)
                ] + (["manualFlag"] if review and review.state == VaaState.flagged else []),
            )
        )
    return QueuePage(items=items, counters=counts, total=total)


def allowed_actions(bucket: str) -> list[str]:
    if bucket == "new":
        return ["confirm", "return", "request", "flag", "boundary"]
    if bucket == "pending":
        return ["confirm", "forward", "return", "request", "flag", "boundary"]
    if bucket == "returned":
        return ["flag", "boundary"]
    return []


def history_for(db: Session, claim: Claim) -> list[HistoryEvent]:
    events: list[HistoryEvent] = []
    usernames = {
        row.id: row.username for row in db.scalars(select(User)).all()
    }
    returns = iter(db.scalars(
        select(ClaimEvent.reason).where(
            ClaimEvent.claim_id == claim.id,
            ClaimEvent.to_status == Status.returned_to_vaa.value,
            ClaimEvent.from_status != Status.returned_to_vaa.value,
        ).order_by(ClaimEvent.id)
    ))
    for transition in db.scalars(
        select(Transition)
        .where(Transition.claim_id == claim.id)
        .order_by(Transition.id)
    ):
        events.append(
            HistoryEvent(
                at=transition.timestamp.replace(tzinfo=UTC),
                actor=usernames.get(transition.actor_id, str(transition.actor_id)),
                action=transition.status.value,
                reason=next(returns, None) if transition.status == Status.returned_to_vaa else None,
            )
        )
    for action in db.scalars(
        select(VaaAction)
        .where(VaaAction.claim_id == claim.id)
        .order_by(VaaAction.id)
    ):
        events.append(
            HistoryEvent(
                at=action.created_at.replace(tzinfo=UTC),
                actor=usernames.get(action.vaa_id, str(action.vaa_id)),
                action=action.action,
                reason=action.reason,
            )
        )
    events.sort(key=lambda item: item.at)
    return events


@router.get("/vaa/claims/{claim_id}")
def detail(claim_id: ClaimID, db: DB, user: VaaUser) -> Detail:
    claim = vaa_claim(db, claim_id, user)
    review = db.get(VaaReview, claim.id)
    bucket = _bucket(claim, review)
    result = _result_for(db, claim.id)
    now = datetime.now(IST)
    photos = db.scalars(
        select(Evidence).where(Evidence.claim_id == claim.id).order_by(Evidence.id)
    ).all()
    check = parcel_check(db, claim)
    from .mao import ensure_flags
    from .db import Audit
    saved_flags=ensure_flags(db,claim)
    db.add(Audit(user_id=user.id,role=user.role,action="view_claim",target=claim.id,claim_id=claim.id,ip="vaa"))
    db.commit()
    from .satellite import detail as satellite_detail
    return Detail(
        satellite=satellite_detail(db,claim.id),
        deadline_at=deadline(claim),village_lgd=claim.village_lgd,mandal_lgd=claim.mandal_lgd,
        district_lgd=claim.district_lgd,verification=result,
        concerns=[f.value for f in saved_flags if f.flag_type=="vaa_concern"],
        timeline=[dict(id=e.id,from_status=e.from_status,to_status=e.to_status,
                       note=masked(e.note) if e.note else None,reason=masked(e.reason) if e.reason else None,created_at=e.created_at)
                  for e in db.scalars(select(ClaimEvent).where(ClaimEvent.claim_id==claim.id).order_by(ClaimEvent.id))],
        can_act=claim.status in (Status.submitted,Status.vaa_review,Status.returned_to_vaa),
        **row_base(
            claim, bucket, farmer_name(db, claim.farmer_id), now
        ).model_dump(),
        area_acres=claim.area_acres,
        transcript=masked(claim.transcript) if claim.transcript else None,
        farmer=farmer_details(db, claim),
        photos=[
            PhotoOut(
                id=photo.id,
                taken_at=photo.taken_at,
                latitude=photo.latitude,
                longitude=photo.longitude,
                accuracy_m=photo.accuracy_m,
                source=photo.source,
                label=photo.label,
                confidence=photo.confidence,
            )
            for photo in photos
        ],
        flags=flags_for_claim(db, claim, result, check),
        parcel_check=check,
        history=history_for(db, claim),
        actions=allowed_actions(bucket),
        boundary=latest_boundary(db, claim),
        weather=result.weather.model_dump() if result else None,
        village_boundary=village_boundary(db, claim),
    )


@router.get("/vaa/claims/{claim_id}/photos/{photo_id}")
def photo(
    claim_id: ClaimID,
    photo_id: Annotated[int, Path(gt=0)],
    db: DB,
    user: VaaUser,
) -> Response:
    claim = vaa_claim(db, claim_id, user)
    evidence = db.get(Evidence, photo_id)
    if evidence is None or evidence.claim_id != claim.id:
        raise HTTPException(404, "unknownPhoto")
    original = db.get(Original, photo_id)
    if original is None:
        raise HTTPException(404, "unknownPhoto")
    return Response(
        original.jpeg,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, no-store"},
    )


def audit_event(
    db: Session, user: User, request: Request, action: str, target: str
) -> None:
    audit(db, user, request, action, target)


class ClientAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    client_id: str = Field(
        min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$"
    )


def _clean_reason(value: str) -> str:
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValueError("Reason is required")
    return cleaned


class Confirm(ClientAction):
    survey_no: str | None = Field(default=None, max_length=40)
    note: str | None = Field(default=None, max_length=500)

    @field_validator("survey_no")
    @classmethod
    def clean_survey(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return " ".join(value.split()) or None


class NoteAction(ClientAction):
    evidence_confirmed: bool=False
    survey_confirmed: bool=False
    note: str | None = Field(default=None, max_length=500)

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return " ".join(value.split()) or None


class ReturnAction(ClientAction):
    reason: str = Field(min_length=1, max_length=500)
    missing: list[str] = Field(min_length=1, max_length=10)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        return _clean_reason(value)

    @field_validator("missing")
    @classmethod
    def clean_missing(cls, value: list[str]) -> list[str]:
        cleaned = [" ".join(item.split()) for item in value]
        cleaned = [item for item in cleaned if item]
        if not cleaned:
            raise ValueError("List what is missing")
        if any(len(item) > 80 for item in cleaned):
            raise ValueError("Missing item is too long")
        return list(dict.fromkeys(cleaned))


class RequestAction(ClientAction):
    kind: Literal["rephoto", "site_visit"]
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        return _clean_reason(value)


class FlagAction(ClientAction):
    client_id:str=Field(default_factory=lambda:uuid4().hex,min_length=8,max_length=64,pattern=r"^[A-Za-z0-9_-]+$")
    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str) -> str:
        return _clean_reason(value)


def replay(
    db: Session, claim_id: str, user: User, client_id: str
) -> Detail | None:
    existing = db.scalar(
        select(VaaAction).where(VaaAction.client_id == client_id)
    )
    if existing is None:
        return None
    if existing.claim_id != claim_id or existing.vaa_id != user.id:
        raise HTTPException(409, "conflict")
    return detail(claim_id, db, user)


def review_row(db: Session, claim: Claim) -> VaaReview:
    row = db.get(VaaReview, claim.id)
    if row is None:
        row = VaaReview(claim_id=claim.id, state=VaaState.new)
        db.add(row)
    return row


def record_action(
    db: Session,
    claim: Claim,
    user: User,
    client_id: str,
    action: str,
    reason: str | None = None,
    note: str | None = None,
    payload: dict | None = None,
) -> None:
    db.add(
        VaaAction(
            claim_id=claim.id,
            vaa_id=user.id,
            client_id=client_id,
            action=action,
            reason=reason,
            note=note,
            payload_json=(
                json.dumps(payload, ensure_ascii=False) if payload else None
            ),
            created_at=datetime.now(UTC).replace(tzinfo=None),
        )
    )


def notify(
    db: Session,
    user_ids: list[int],
    claim_id: str,
    kind: str,
    body: str | None = None,
) -> None:
    for user_id in user_ids:
        db.add(
            VaaNotification(
                user_id=user_id, claim_id=claim_id, kind=kind, body=body
            )
        )


def mao_ids(db: Session, claim: Claim) -> list[int]:
    return [
        u.id for u in db.scalars(select(User).where(User.role == Role.mao))
        if u.active and (claim.mandal_lgd in scope_codes(u) or "*" in scope_codes(u))
    ]


def move(
    db: Session,
    tasks: BackgroundTasks,
    claim: Claim,
    actor: User,
    status: Status,
) -> None:
    changed = db.execute(
        update(Claim)
        .where(Claim.id == claim.id, Claim.status == claim.status)
        .values(status=status)
    )
    if changed.rowcount != 1:
        raise HTTPException(409, "invalidTransition")
    event = Transition(
        claim_id=claim.id,
        actor_id=actor.id,
        status=status,
        timestamp=datetime.now(UTC).replace(tzinfo=None),
    )
    db.add(event)
    db.flush()
    db.add(StatusNotice(event_id=event.id, delivery="pending"))
    tasks.add_task(deliver, event.id)
    claim.status = status


def finish(
    db: Session,
    claim_id: str,
    user: User,
    request: Request,
    action_name: str,
) -> Detail:
    audit(db, user, request, action_name, claim_id, claim_id=claim_id)
    db.commit()
    return detail(claim_id, db, user)


@router.post("/vaa/claims/{claim_id}/confirm")
@limiter.limit("60/minute")
def confirm(
    claim_id: ClaimID,
    data: Confirm,
    request: Request,
    tasks: BackgroundTasks,
    db: DB,
    user: VaaUser,
) -> Detail:
    claim = vaa_claim(db, claim_id, user)
    if (replayed := replay(db, claim_id, user, data.client_id)) is not None:
        return replayed
    bucket = _bucket(claim, db.get(VaaReview, claim.id))
    if bucket not in ("new", "pending"):
        raise HTTPException(409, "invalidTransition")
    row = review_row(db, claim)
    payload: dict[str, str] = {}
    if data.survey_no is not None and data.survey_no != claim.survey_no:
        payload["survey_no_before"] = claim.survey_no
        payload["survey_no_after"] = data.survey_no
        claim.survey_no = data.survey_no
    row.state = VaaState.in_review
    row.vaa_id = user.id
    if data.note:
        row.note = data.note
        row.reason = None
    record_action(
        db,
        claim,
        user,
        data.client_id,
        "confirm",
        note=data.note,
        payload=payload or None,
    )
    return finish(db, claim_id, user, request, "vaa_confirm")


@router.post("/vaa/claims/{claim_id}/forward")
@limiter.limit("60/minute")
def forward(
    claim_id: ClaimID,
    data: NoteAction,
    request: Request,
    tasks: BackgroundTasks,
    db: DB,
    user: VaaUser,
) -> Detail:
    claim = vaa_claim(db, claim_id, user)
    if (replayed := replay(db, claim_id, user, data.client_id)) is not None:
        return replayed
    row = db.get(VaaReview, claim.id)
    bucket = _bucket(claim, row)
    if bucket == "new":
        raise HTTPException(409, "confirmFirst")
    if bucket != "pending" or row is None:
        raise HTTPException(409, "invalidTransition")
    row.state = VaaState.forwarded
    row.vaa_id = user.id
    row.note = data.note
    row.reason = None
    row.missing_json = None
    if claim.status not in {Status.submitted, Status.under_review, Status.vaa_review, Status.returned_to_vaa}:
        raise HTTPException(409, "invalidTransition")
    from .mao import handoff

    handoff(db, claim, user, request, data.note,data)
    record_action(
        db, claim, user, data.client_id, "forward", note=data.note
    )
    notify(db, mao_ids(db, claim), claim.id, "forwarded", claim.id)
    return finish(db, claim_id, user, request, "vaa_forward")


@router.post("/vaa/claims/{claim_id}/return")
@limiter.limit("60/minute")
def return_claim(
    claim_id: ClaimID,
    data: ReturnAction,
    request: Request,
    tasks: BackgroundTasks,
    db: DB,
    user: VaaUser,
) -> Detail:
    claim = vaa_claim(db, claim_id, user)
    if (replayed := replay(db, claim_id, user, data.client_id)) is not None:
        return replayed
    bucket = _bucket(claim, db.get(VaaReview, claim.id))
    if bucket not in ("new", "pending"):
        raise HTTPException(409, "invalidTransition")
    row = review_row(db, claim)
    row.state = VaaState.returned
    row.vaa_id = user.id
    row.reason = data.reason
    row.missing_json = json.dumps(data.missing, ensure_ascii=False)
    row.note = None
    record_action(
        db,
        claim,
        user,
        data.client_id,
        "return",
        reason=data.reason,
        payload={"missing": data.missing},
    )
    move(db, tasks, claim, user, Status.returned)
    return finish(db, claim_id, user, request, "vaa_return")


@router.post("/vaa/claims/{claim_id}/request")
@limiter.limit("60/minute")
def request_action(
    claim_id: ClaimID,
    data: RequestAction,
    request: Request,
    tasks: BackgroundTasks,
    db: DB,
    user: VaaUser,
) -> Detail:
    claim = vaa_claim(db, claim_id, user)
    if (replayed := replay(db, claim_id, user, data.client_id)) is not None:
        return replayed
    bucket = _bucket(claim, db.get(VaaReview, claim.id))
    if bucket not in ("new", "pending"):
        raise HTTPException(409, "invalidTransition")
    row = review_row(db, claim)
    row.vaa_id = user.id
    action_payload: dict | None = None
    if data.kind == "rephoto":
        row.state = VaaState.returned
        row.reason = data.reason
        row.missing_json = json.dumps(["photos"])
        row.note = None
        old_ids = list(
            db.scalars(select(Evidence.id).where(Evidence.claim_id == claim.id))
        )
        if old_ids:
            db.execute(delete(Original).where(Original.evidence_id.in_(old_ids)))
            db.execute(delete(Evidence).where(Evidence.id.in_(old_ids)))
        db.execute(delete(Verification).where(Verification.claim_id == claim.id))
        from .db import SatelliteCheck,ClaimFlag
        db.execute(delete(SatelliteCheck).where(SatelliteCheck.claim_id==claim.id))
        db.execute(delete(ClaimFlag).where(ClaimFlag.claim_id==claim.id,ClaimFlag.flag_type!="vaa_concern"))
        db.execute(delete(ChatPhoto).where(ChatPhoto.claim_id == claim.id))
        action_payload = {"cleared_photos": len(old_ids)}
        move(db, tasks, claim, user, Status.returned)
        action_name = "vaa_rephoto"
    else:
        if row.state == VaaState.new:
            row.state = VaaState.in_review
        row.reason = data.reason
        from .operations import request_visit

        request_visit(db, claim, user, data.reason)
        notify(db, mao_ids(db, claim), claim.id, "site_visit", claim.id)
        action_name = "vaa_site_visit"
    record_action(
        db,
        claim,
        user,
        data.client_id,
        data.kind,
        reason=data.reason,
        payload=action_payload,
    )
    return finish(db, claim_id, user, request, action_name)


class PointIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lat: float = Field(ge=-90, le=90, allow_inf_nan=False)
    lon: float = Field(ge=-180, le=180, allow_inf_nan=False)


class BoundaryAction(ClientAction):
    survey_no: str = Field(min_length=1, max_length=40)
    points: list[PointIn] = Field(min_length=3, max_length=200)

    @field_validator("survey_no")
    @classmethod
    def clean_survey(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Survey number is required")
        return cleaned


def boundary_polygon(points: list[PointIn]) -> dict:
    coords = [[point.lon, point.lat] for point in points]
    if len(coords) > 3 and coords[0] == coords[-1]:
        coords.pop()
    if len({tuple(pair) for pair in coords}) < 3:
        raise HTTPException(422, "invalidPolygon")
    ring = [*coords, coords[0]]
    geojson = {"type": "Polygon", "coordinates": [ring]}
    try:
        polygons(geojson)
    except ValueError as error:
        raise HTTPException(422, "invalidPolygon") from error
    return geojson


@router.post("/vaa/claims/{claim_id}/boundary")
@limiter.limit("60/minute")
def capture_boundary(
    claim_id: ClaimID,
    data: BoundaryAction,
    request: Request,
    db: DB,
    user: VaaUser,
) -> BoundaryOut:
    claim = vaa_claim(db, claim_id, user)
    existing = db.scalar(
        select(VaaAction).where(VaaAction.client_id == data.client_id)
    )
    if existing is not None:
        if existing.claim_id != claim_id or existing.vaa_id != user.id:
            raise HTTPException(409, "conflict")
        payload = json.loads(existing.payload_json or "{}")
        capture = db.get(BoundaryCapture, payload.get("capture_id"))
        if capture is None:
            raise HTTPException(409, "conflict")
        return boundary_out(capture, claim)
    bucket = _bucket(claim, db.get(VaaReview, claim.id))
    if "boundary" not in allowed_actions(bucket):
        raise HTTPException(409, "invalidTransition")
    geojson = boundary_polygon(data.points)
    from .geography import validate_boundary
    validate_boundary(db,claim,geojson)
    try:
        acres = polygon_acres(geojson)
    except ValueError as error:
        raise HTTPException(422, "invalidPolygon") from error
    key = survey_key(data.survey_no)
    parcel = db.scalar(
        select(Parcel).where(
            Parcel.village_key == claim.village_key, Parcel.survey_key == key
        )
    )
    serialized = json.dumps(geojson)
    now = datetime.now(UTC).replace(tzinfo=None)
    if parcel is None:
        parcel = Parcel(
            village=claim.village,
            village_key=claim.village_key,
            survey_no=data.survey_no,
            survey_key=key,
            geojson=serialized,
            area_acres=round(acres, 6),
            updated_by=user.id,
            updated_at=now,
        )
        db.add(parcel)
    else:
        parcel.village = claim.village
        parcel.survey_no = data.survey_no
        parcel.geojson = serialized
        parcel.area_acres = round(acres, 6)
        parcel.updated_by = user.id
        parcel.updated_at = now
    if parcel.source=="official" or (parcel.village_lgd and parcel.village_lgd!=claim.village_lgd):
        raise HTTPException(409,"conflict")
    parcel.source="field_survey"
    parcel.village_lgd=claim.village_lgd
    parcel.created_by=parcel.created_by or user.id
    capture = BoundaryCapture(
        claim_id=claim.id,
        survey_no=data.survey_no,
        geojson=serialized,
        area_acres=round(acres, 6),
        captured_by=user.id,
        captured_at=now,
    )
    db.add(capture)
    db.flush()
    record_action(
        db,
        claim,
        user,
        data.client_id,
        "boundary",
        payload={
            "capture_id": capture.id,
            "survey_no": data.survey_no,
            "area_acres": round(acres, 3),
        },
    )
    audit(db, user, request, "vaa_boundary", claim.id, claim_id=claim.id)
    db.commit()
    return boundary_out(capture, claim)


@router.post("/vaa/claims/{claim_id}/flag")
@limiter.limit("60/minute")
def flag(
    claim_id: ClaimID,
    data: FlagAction,
    request: Request,
    db: DB,
    user: VaaUser,
) -> Detail:
    claim = vaa_claim(db, claim_id, user)
    if (replayed := replay(db, claim_id, user, data.client_id)) is not None:
        return replayed
    bucket = _bucket(claim, db.get(VaaReview, claim.id))
    if bucket not in ("new", "pending", "returned"):
        raise HTTPException(409, "invalidTransition")
    row = review_row(db, claim)
    from .mao import ensure_flags,log_event
    from .db import ClaimFlag
    from .notify import notify_maos
    ensure_flags(db,claim)
    db.add(ClaimFlag(claim_id=claim.id,flag_type="vaa_concern",value=data.reason))
    log_event(db,claim,user,claim.status,data.reason,"vaa_concern")
    notify_maos(db,claim,"vaa_concern",claim.id)
    row.state = VaaState.flagged
    row.vaa_id = user.id
    row.reason = data.reason
    row.missing_json = None
    record_action(
        db, claim, user, data.client_id, "flag", reason=data.reason
    )
    notify(db, mao_ids(db, claim), claim.id, "flagged", claim.id)
    return finish(db, claim_id, user, request, "vaa_flag")


class NotificationOut(BaseModel):
    id: int
    claim_id: str | None
    kind: str
    body: str | None
    created_at: datetime
    read_at: datetime | None


def ensure_notifications(db: Session, user: User) -> None:
    """Materialize new-claim and approaching-deadline alerts for a VAA."""
    if user.role != Role.vaa:
        return
    keys = village_keys(db, user.id)
    now = datetime.now(IST)
    rows = db.execute(
        select(Claim, VaaReview.state)
        .outerjoin(VaaReview, VaaReview.claim_id == Claim.id)
        .where(vaa_scope(db, user, keys))
    ).all()
    seen = {
        (row.claim_id, row.kind)
        for row in db.scalars(
            select(VaaNotification).where(VaaNotification.user_id == user.id)
        )
    }
    pending: list[VaaNotification] = []
    for claim, state in rows:
        bucket = queue_state(claim.status, state)
        if bucket == "new" and (claim.id, "new") not in seen:
            pending.append(
                VaaNotification(
                    user_id=user.id, claim_id=claim.id, kind="new", body=claim.id
                )
            )
        if bucket in ("new", "pending"):
            due = deadline(claim)
            if (
                now < due <= now + timedelta(hours=12)
                and (claim.id, "deadline") not in seen
            ):
                pending.append(
                    VaaNotification(
                        user_id=user.id,
                        claim_id=claim.id,
                        kind="deadline",
                        body=claim.id,
                    )
                )
    if pending:
        db.add_all(pending)
        db.commit()


@router.get("/vaa/notifications")
def notifications(
    db: DB, user: NotifyUser, before: Annotated[int | None, Query(gt=0)] = None,
) -> list[NotificationOut]:
    if before is None:
        ensure_notifications(db, user)
    from .operations import jurisdiction
    rows = db.scalars(
        select(VaaNotification)
        .where(VaaNotification.claim_id.in_(select(Claim.id).where(jurisdiction(db,user))))
        .where(VaaNotification.user_id == user.id)
        .where(VaaNotification.id < before if before is not None else True)
        .order_by(VaaNotification.id.desc())
        .limit(50)
    )
    return [
        NotificationOut(
            id=row.id,
            claim_id=row.claim_id,
            kind=row.kind,
            body=row.body,
            created_at=row.created_at.replace(tzinfo=UTC),
            read_at=(
                row.read_at.replace(tzinfo=UTC) if row.read_at else None
            ),
        )
        for row in rows
    ]


@router.post("/vaa/notifications/read")
def read_notifications(
    db: DB, user: NotifyUser, notification_id: Annotated[int | None, Query(gt=0)] = None,
) -> dict[str, int]:
    from .operations import jurisdiction

    changed = db.execute(
        update(VaaNotification)
        .where(VaaNotification.claim_id.in_(select(Claim.id).where(jurisdiction(db, user))))
        .where(VaaNotification.id == notification_id if notification_id is not None else True)
        .where(
            VaaNotification.user_id == user.id,
            VaaNotification.read_at.is_(None),
        )
        .values(read_at=datetime.now(UTC).replace(tzinfo=None))
    )
    db.commit()
    return {"read": changed.rowcount}


class VaaAccount(BaseModel):
    id: int
    username: str
    villages: list[VillageOut]


@router.get("/admin/vaa")
def list_vaa(db: DB, user: AdminUser) -> list[VaaAccount]:
    accounts = db.scalars(select(User).where(User.role == Role.vaa).order_by(User.id))
    return [
        VaaAccount(
            id=account.id,
            username=account.username,
            villages=[village_out(row) for row in villages_for(db, account.id)],
        )
        for account in accounts
    ]


@router.post("/admin/vaa/{user_id}/villages")
def assign_village(
    user_id: int,
    data: Assignment,
    request: Request,
    db: DB,
    user: AdminUser,
) -> VillageOut:
    account = db.get(User, user_id)
    if account is None:
        raise HTTPException(404, "unknownAccount")
    if account.role != Role.vaa:
        raise HTTPException(409, "notVaa")
    key = village_key(data.village)
    row = db.scalar(
        select(VaaVillage).where(
            VaaVillage.user_id == account.id, VaaVillage.village_key == key
        )
    )
    if row is None:
        row = VaaVillage(
            user_id=account.id,
            village=data.village,
            village_key=key,
            district=data.district,
            state=data.state,
            active=True,
        )
        db.add(row)
    else:
        row.village = data.village
        row.district = data.district
        row.state = data.state
        row.active = True
    audit_event(db, user, request, "vaa_village_assign", f"{account.id}:{key}")
    db.commit()
    return village_out(row)


@router.delete("/admin/vaa/{user_id}/villages/{key}")
def remove_village(
    user_id: int, key: str, request: Request, db: DB, user: AdminUser
) -> dict[str, bool]:
    row = db.scalar(
        select(VaaVillage).where(
            VaaVillage.user_id == user_id, VaaVillage.village_key == village_key(key)
        )
    )
    if row is None:
        raise HTTPException(404, "unknownVillage")
    row.active=False
    audit_event(db, user, request, "vaa_village_remove", f"{user_id}:{row.village_key}")
    db.commit()
    return {"removed": True}


class GeoUpload(BaseModel):
    mandal_lgd: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{1,32}$")
    model_config = ConfigDict(extra="forbid")
    geojson: dict
    village: str | None = Field(default=None, max_length=120)

    @field_validator("village")
    @classmethod
    def clean_village(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        return cleaned or None


class ParcelUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    village_lgd:str|None=None
    source:Literal["demo","official"]="demo"
    village: str = Field(min_length=1, max_length=120)
    survey_no: str = Field(min_length=1, max_length=40)
    geojson: dict

    @field_validator("village", "survey_no")
    @classmethod
    def clean_required(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Value is required")
        return cleaned


def validated_geojson(value: dict) -> tuple[dict, float]:
    try:
        polygons(value)
        acres = polygon_acres(value)
    except ValueError as error:
        raise HTTPException(422, "invalidPolygon") from error
    return value, acres


@router.post("/admin/villages/{key}/boundary")
def upload_village_boundary(
    key: str,
    data: GeoUpload,
    request: Request,
    db: DB,
    user: AdminUser,
) -> dict:
    geojson, acres = validated_geojson(data.geojson)
    village_key_value = village_key(key)
    if not village_key_value:
        raise HTTPException(422, "invalidVillage")
    row = (db.get(MandalBoundary, (data.mandal_lgd, village_key_value))
           if data.mandal_lgd else db.scalar(
               select(VillageArea).where(VillageArea.village_key == village_key_value)
           ))
    village = data.village
    if village is None:
        if row is not None:
            village = row.village
        else:
            sample = db.scalar(
                select(Claim.village)
                .where(Claim.village_key == village_key_value)
                .limit(1)
            )
            village = sample or key
    if row is None:
        model = MandalBoundary if data.mandal_lgd else VillageArea
        row = model(
            **({"mandal_lgd": data.mandal_lgd} if data.mandal_lgd else {}),
            village=village,
            village_key=village_key_value,
            geojson=json.dumps(geojson),
            updated_by=user.id,
        )
        db.add(row)
    else:
        row.village = village
        row.geojson = json.dumps(geojson)
        row.updated_by = user.id
        row.updated_at = datetime.now(UTC).replace(tzinfo=None)
    audit_event(db, user, request, "village_boundary_upload", village_key_value)
    db.commit()
    return {
        "village": village,
        "village_key": village_key_value,
        "geojson": geojson,
        "area_acres": round(acres, 3),
    }


@router.post("/admin/parcels")
def upload_parcel(
    data: ParcelUpload,
    request: Request,
    db: DB,
    user: AdminUser,
) -> dict:
    geojson, acres = validated_geojson(data.geojson)
    vkey = village_key(data.village)
    skey = survey_key(data.survey_no)
    row = db.scalar(
        select(Parcel).where(
            Parcel.village_key == vkey, Parcel.survey_key == skey
        )
    )
    now = datetime.now(UTC).replace(tzinfo=None)
    if row is None:
        row = Parcel(
            village=data.village,
            village_key=vkey,
            survey_no=data.survey_no,
            survey_key=skey,
            geojson=json.dumps(geojson),
            area_acres=round(acres, 6),
            updated_by=user.id,
            updated_at=now,
        )
        db.add(row)
    else:
        row.village = data.village
        row.survey_no = data.survey_no
        row.geojson = json.dumps(geojson)
        row.area_acres = round(acres, 6)
        row.updated_by = user.id
        row.updated_at = now
    if data.village_lgd:
        from .geography import lookup
        if not lookup(db,data.village_lgd):raise HTTPException(422,"unknownGeography")
    if row.village_lgd and row.village_lgd!=data.village_lgd:raise HTTPException(409,"conflict")
    row.village_lgd=data.village_lgd
    row.source=data.source
    row.created_by=row.created_by or user.id
    db.flush()
    audit_event(db, user, request, "parcel_upload", f"{vkey}:{skey}")
    db.commit()
    return {
        "id": row.id,
        "village": row.village,
        "village_key": vkey,
        "survey_no": row.survey_no,
        "survey_key": skey,
        "geojson": geojson,
        "area_acres": round(acres, 3),
    }

@router.get("/vaa/counters")
def counts(db:DB,user:VaaUser):
    from collections import Counter
    from .notify import VAA_STAGES
    claims=db.scalars(select(Claim).where(vaa_scope(db,user,village_keys(db,user.id)),Claim.status.in_(VAA_STAGES))).all()
    return dict(by_status=Counter(c.status for c in claims),overdue=sum(deadline(c)<=datetime.now(UTC) for c in claims))

@router.get("/vaa/activity")
def activity(db:DB,user:VaaUser,days:int=Query(7,ge=1,le=30)):
    return db.scalars(select(ClaimEvent).join(Claim).where(ClaimEvent.user_id==user.id,
        ClaimEvent.created_at>=datetime.now(UTC)-timedelta(days=days),vaa_scope(db,user,village_keys(db,user.id))).order_by(ClaimEvent.id.desc())).all()

@router.post("/vaa/claims/{cid}/start")
def start_review(cid:ClaimID,request:Request,db:DB,user:VaaUser):
    from .mao import log_event
    c=vaa_claim(db,cid,user)
    old=c.status
    if old not in (Status.submitted,Status.returned_to_vaa) or not db.execute(update(Claim).where(Claim.id==cid,Claim.status==old).values(status=Status.vaa_review)).rowcount:
        raise HTTPException(409,"invalidTransition")
    review_row(db,c).state=VaaState.in_review
    log_event(db,c,user,c.status,from_status=old)
    db.add(Transition(claim_id=cid,actor_id=user.id,status=c.status))
    return finish(db,cid,user,request,"vaa_start")

class Info(BaseModel):
    model_config=ConfigDict(str_strip_whitespace=True)
    message:str=Field(min_length=1,max_length=1000)
    reupload:bool=False

@router.post("/vaa/claims/{cid}/request-info")
def request_info(cid:ClaimID,data:Info,request:Request,db:DB,user:VaaUser,tasks:BackgroundTasks):
    from .mao import log_event
    from .notify import notify,VAA_STAGES
    c=vaa_claim(db,cid,user)
    if c.status not in VAA_STAGES:raise HTTPException(409,"invalidTransition")
    log_event(db,c,user,c.status,data.message,"info_requested")
    from .status_alerts import deliver_info
    message=("Re-upload: " if data.reupload else "")+data.message
    notify(db,c.farmer_id,c.id,"info_requested",message)
    tasks.add_task(deliver_info,c.id,message)
    return finish(db,cid,user,request,"info_requested")
