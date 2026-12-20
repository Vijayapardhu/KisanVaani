from datetime import UTC, datetime
from hashlib import sha256
import json
from statistics import median
from threading import Lock
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Path,
    Request,
    Response,
    UploadFile,
)
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .limits import limiter
from .auth import DB, require
from .db import (
    ChatLocation,
    ChatPhoto,
    Claim,
    Evidence,
    EvidenceAccess,
    MandalBoundary,
    Original,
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
    VillageArea,
)
from .status_alerts import deliver
from .model import predict
from .photos import (
    LIVE_MAX_ACCURACY_M,
    LIVE_MAX_AGE_SECONDS,
    LIVE_WEAK_ACCURACY_M,
    MAX_BYTES,
    Photo,
    compress_jpeg,
    jpeg_image,
    near_duplicate,
    read_live_photo,
    read_photo,
    read_photo_from_raw,
    scan_for_malware,
)
from .parcels import locate, polygons
from .weather import Weather, lookup, mismatch

router = APIRouter()
ClaimID = Annotated[str, Path(pattern=r"^KV-[0-9]{4}-[0-9]{6}$")]
Reader = Annotated[User, Depends(require(Role.farmer, Role.officer, Role.vaa, Role.mao))]
Farmer = Annotated[User, Depends(require(Role.farmer))]
write_lock = Lock()


class Prediction(BaseModel):
    id: int
    label: str
    confidence: float = Field(ge=0, le=1)
    source: str = "exif"
    accuracy_m: float | None = None


class Result(BaseModel):
    claim_id: str
    outcome: Literal["pass", "flag"]
    reasons: list[str]
    photos: list[Prediction]
    weather: Weather


def _scope_codes(user: User) -> set[str]:
    if not user.scope_codes:
        return set()
    try:
        data = json.loads(user.scope_codes)
    except Exception:
        return {s.strip() for s in user.scope_codes.split(",") if s.strip()}
    return {str(x) for x in data} if isinstance(data, list) else set()


def vaa_in_scope(db,user,claim):
    from .scope import vaa_scope,village_keys
    return bool(db.scalar(select(Claim.id).where(Claim.id==claim.id,vaa_scope(db,user,village_keys(db,user.id)))))

def authorized(db: Session, claim_id: str, user: User) -> Claim:
    claim = db.get(Claim, claim_id)
    if not claim or (user.role == Role.farmer and claim.farmer_id != user.id):
        raise HTTPException(404, "unknownClaim")
    if user.role == Role.vaa:
        from .scope import vaa_claim
        return vaa_claim(db,claim_id,user)
    if user.role == Role.mao:
        codes = _scope_codes(user)
        if not codes or (claim.mandal_lgd not in codes and "*" not in codes):
            raise HTTPException(403, "Access denied")
    return claim


def fingerprint(claim: Claim) -> str:
    crop, village = (
        " ".join(v.casefold().split()) for v in (claim.crop, claim.village)
    )
    return sha256(
        f"{claim.farmer_id}|{claim.loss_date}|{crop}|{village}".encode()
    ).hexdigest()


def duplicate_claim(db: Session, claim: Claim) -> bool:
    others = select(Claim).where(
        Claim.id != claim.id,
        Claim.status != Status.withdrawn,
        Claim.farmer_id == claim.farmer_id,
        Claim.loss_date == claim.loss_date,
    )
    key = fingerprint(claim)
    return any(fingerprint(other) == key for other in db.scalars(others))


def reasons_for(
    db: Session,
    claim: Claim,
    photos: list[Photo],
    predictions: list[Evidence],
    weather: Weather,
) -> list[str]:
    reasons = mismatch(weather, claim.damage_type)
    if duplicate_claim(db, claim):
        reasons.append("duplicateClaim")
    if any(p.label != claim.damage_type for p in predictions):
        reasons.append("damageMismatch")
    if any(p.confidence < 0.6 for p in predictions):
        reasons.append("uncertain")
    if any(not 0 <= (p.taken_at.date() - claim.loss_date).days <= 3 for p in photos):
        reasons.append("dateMismatch")
    for values in ([p.latitude for p in photos], [p.longitude for p in photos]):
        if max(values) - min(values) > 0.05:
            reasons.append("gpsMismatch")
            break
    if any(
        p.source == "telegram_location"
        or (
            p.source != "exif"
            and (p.accuracy_m is None or p.accuracy_m > LIVE_WEAK_ACCURACY_M)
        )
        for p in photos
    ):
        reasons.append("weakLocation")
    hashes = [photo.phash for photo in photos]
    if any(near_duplicate(a, b) for i, a in enumerate(hashes) for b in hashes[:i]):
        reasons.append("similarBatch")
    # The current batch is still in memory when checking stored evidence.
    if any(
        near_duplicate(old, h)
        for old in db.scalars(select(Evidence.phash))
        for h in hashes
    ):
        reasons.append("reusedPhoto")
    return reasons


def save_batch(
    db: Session,
    claim: Claim,
    photos: list[Photo],
    scores: list[tuple[str, float]],
    weather: Weather,
    tasks: BackgroundTasks | None = None,
) -> Result:
    if db.get(Verification, claim.id):
        raise HTTPException(409, "alreadyUploaded")

    # Geofence: if a village boundary exists, all photo points must be within it (+5km tolerance)
    boundary_row = db.scalar(
        select(VillageArea).where(VillageArea.village_key == claim.village_key)
    )
    if boundary_row is None:
        boundary_row = db.scalar(
            select(MandalBoundary).where(
                MandalBoundary.village_key == claim.village_key
            )
        )
    if boundary_row is not None:
        try:
            shapes = polygons(json.loads(boundary_row.geojson))
        except (ValueError, json.JSONDecodeError):
            shapes = None
        if shapes:
            for photo in photos:
                inside, distance = locate(
                    photo.latitude, photo.longitude, shapes
                )
                tolerance = max(5000.0, (photo.accuracy_m or 0.0) * 2.0)
                if not inside and distance > tolerance:
                    raise HTTPException(
                        422, "photoOutsideVillage"
                    )

    stored = []
    for i, (photo, (label, score)) in enumerate(zip(photos, scores, strict=True)):
        item = Evidence(
            claim_id=claim.id,
            path=f"sqlite:{claim.id}/{i}",
            latitude=photo.latitude,
            longitude=photo.longitude,
            taken_at=photo.taken_at,
            phash=photo.phash,
            label=label,
            confidence=score,
            source=photo.source,
            accuracy_m=photo.accuracy_m,
            camera_make=photo.camera_make,
            camera_model=photo.camera_model,
            device_hash=photo.device_hash,
        )
        stored.append(item)
    reasons = reasons_for(db, claim, photos, stored, weather)
    db.add_all(stored)
    db.flush()
    predictions = []
    for row, photo in zip(stored, photos, strict=True):
        db.add(Original(evidence_id=row.id, jpeg=compress_jpeg(photo.original)))
        predictions.append(
            Prediction(
                id=row.id,
                label=row.label,
                confidence=row.confidence,
                source=row.source,
                accuracy_m=row.accuracy_m,
            )
        )
    result = Result(
        claim_id=claim.id,
        outcome="flag" if reasons else "pass",
        reasons=reasons,
        photos=predictions,
        weather=weather,
    )
    db.add(
        Verification(
            claim_id=claim.id,
            fingerprint=fingerprint(claim),
            result_json=result.model_dump_json(),
        )
    )
    db.execute(delete(PhotoTarget).where(PhotoTarget.claim_id == claim.id))
    db.execute(delete(ChatPhoto).where(ChatPhoto.claim_id == claim.id))
    db.execute(delete(ChatLocation).where(ChatLocation.farmer_id == claim.farmer_id))
    if claim.status == Status.returned:
        claim.status = Status.under_review
        event = Transition(
            claim_id=claim.id,
            actor_id=claim.farmer_id,
            status=Status.under_review,
            timestamp=datetime.now(UTC).replace(tzinfo=None),
        )
        db.add(event)
        db.flush()
        db.add(StatusNotice(event_id=event.id, delivery="pending"))
        if tasks is not None:
            tasks.add_task(deliver, event.id)
        review = db.get(VaaReview, claim.id)
        if review is not None:
            review.state = VaaState.new
            review.reason = None
            review.missing_json = None
            review.note = None
        for vaa_id in db.scalars(
            select(VaaVillage.user_id).where(
                VaaVillage.village_key == claim.village_key,
                VaaVillage.active.is_(True),
            )
        ):
            db.add(
                VaaNotification(
                    user_id=vaa_id,
                    claim_id=claim.id,
                    kind="resubmitted",
                    body=claim.id,
                )
            )
    db.commit()
    from .config import settings
    if settings.satellite_enabled and not settings.demo_mode:
        from .satellite import pool,check
        pool.submit(check,claim.id)
    return result


@router.post("/claims/{claim_id}/evidence", status_code=201)
@limiter.limit("5/minute")
def upload(
    claim_id: ClaimID,
    request: Request,
    db: DB,
    user: Farmer,
    photos: Annotated[list[UploadFile], File()],
    tasks: BackgroundTasks,
) -> Result:
    claim = authorized(db, claim_id, user)
    if claim.status not in (
        Status.submitted,
        Status.under_review,
        Status.returned,
    ) or db.get(Verification, claim_id):
        raise HTTPException(409, "alreadyUploaded")
    if not 3 <= len(photos) <= 6:
        raise HTTPException(422, "photoCount")
    batch = []
    for upload in photos:
        raw = upload.file.read(MAX_BYTES + 1)
        scan_for_malware(raw)
        batch.append(read_photo_from_raw(raw, upload.content_type))
    return verify_batch(db, claim, batch, tasks)


@router.post("/claims/{claim_id}/evidence/live", status_code=201)
@limiter.limit("5/minute")
def upload_live(
    claim_id: ClaimID,
    request: Request,
    db: DB,
    user: Farmer,
    latitude: Annotated[float, Form()],
    longitude: Annotated[float, Form()],
    accuracy: Annotated[float, Form()],
    captured_at: Annotated[int, Form()],
    photos: Annotated[list[UploadFile], File()],
    tasks: BackgroundTasks,
) -> Result:
    claim = authorized(db, claim_id, user)
    if claim.status not in (
        Status.submitted,
        Status.under_review,
        Status.returned,
    ) or db.get(Verification, claim_id):
        raise HTTPException(409, "alreadyUploaded")
    if not 3 <= len(photos) <= 6:
        raise HTTPException(422, "photoCount")
    moment = datetime.now(UTC)
    age_ms = moment.timestamp() * 1000 - captured_at
    if not -10_000 <= age_ms <= LIVE_MAX_AGE_SECONDS * 1000:
        raise HTTPException(422, "locationStale")
    if not 0 < accuracy <= LIVE_MAX_ACCURACY_M:
        raise HTTPException(422, "locationWeak")
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise HTTPException(422, "locationWeak")
    taken_at = moment.replace(tzinfo=None)
    batch = []
    for upload in photos:
        raw = upload.file.read(MAX_BYTES + 1)
        scan_for_malware(raw)
        image, phash = jpeg_image(raw, upload.content_type)
        batch.append(
            Photo(
                original=raw,
                image=image,
                latitude=latitude,
                longitude=longitude,
                taken_at=taken_at,
                phash=phash,
                source="live",
                accuracy_m=accuracy,
            )
        )
    return verify_batch(db, claim, batch, tasks)


def verify_batch(
    db: Session,
    claim: Claim,
    batch: list[Photo],
    tasks: BackgroundTasks | None = None,
) -> Result:
    if len({sha256(p.original).digest() for p in batch}) != len(batch):
        raise HTTPException(422, "sameFile")
    weather = lookup(
        claim.loss_date,
        median(p.latitude for p in batch),
        median(p.longitude for p in batch),
    )
    scores = predict([p.image for p in batch])
    with write_lock:
        db.refresh(claim, ["status"])
        if claim.status not in (
            Status.submitted,
            Status.under_review,
            Status.returned,
        ):
            raise HTTPException(409, "invalidTransition")
        return save_batch(db, claim, batch, scores, weather, tasks)


@router.get("/claims/{claim_id}/verification")
@limiter.limit("30/minute")
def verification(claim_id: ClaimID, request: Request, db: DB, user: Reader) -> Result | None:
    authorized(db, claim_id, user)
    saved = db.get(Verification, claim_id)
    return Result.model_validate_json(saved.result_json) if saved else None


@router.get("/claims/{claim_id}/photos/{photo_id}")
@limiter.limit("30/minute")
def evidence_photo(
    claim_id: ClaimID, photo_id: Annotated[int, Path(gt=0)], request: Request, db: DB, user: Reader
) -> Response:
    authorized(db, claim_id, user)
    photo = db.get(Evidence, photo_id)
    if not photo or photo.claim_id != claim_id:
        raise HTTPException(404, "unknownPhoto")
    original = db.get_one(Original, photo_id)
    ip = request.client.host if request.client else "unknown"
    db.add(
        EvidenceAccess(
            claim_id=claim_id,
            evidence_id=photo_id,
            user_id=user.id,
            ip=ip,
            action="download",
        )
    )
    db.commit()
    return Response(
        original.jpeg,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, no-store"},
    )
