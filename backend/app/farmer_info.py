import csv
import io
import base64
import hashlib
import hmac
import re
import unicodedata
from datetime import UTC, datetime
from io import BytesIO

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import select

from .limits import limiter
from .auth import DB
from .config import settings
from .db import (
    ChatPhoto,
    Claim,
    Evidence,
    FarmerProfile,
    FieldPin,
    ReceiptSignature,
    StatusNotice,
    Transition,
    Verification,
)
from .evidence import ClaimID, Farmer, authorized
from .packet import packet
from .tracking import Officer, audit

router = APIRouter()


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    phone: str

    @field_validator("name")
    @classmethod
    def full_name(cls, v):
        v = " ".join(v.split())
        if (
            not 1 <= len(v) <= 90
            or not any(c.isalpha() for c in v)
            or any(
                unicodedata.category(c)[0] not in "LM" and c not in " .-'’\u200d\u200c"
                for c in v
            )
        ):
            raise ValueError("Invalid name")
        return v

    @field_validator("phone")
    @classmethod
    def number(cls, v):
        normalized = unicodedata.normalize("NFKC", v)
        normalized = "".join(
            str(unicodedata.decimal(c)) if c.isdecimal() else c for c in normalized
        )
        digits = re.sub(
            r"[\s().\-\u200b-\u200f\u202a-\u202e\u2066-\u2069]", "", normalized
        )
        if digits.startswith("00"):
            digits = "+" + digits[2:]
        if re.fullmatch(r"0[6-9][0-9]{9}", digits):
            digits = digits[1:]
        if re.fullmatch(r"[6-9][0-9]{9}", digits):
            digits = "+91" + digits
        elif re.fullmatch(r"91[6-9][0-9]{9}", digits):
            digits = "+" + digits
        if not re.fullmatch(r"\+[1-9][0-9]{7,14}", digits) or (
            digits.startswith("+91") and not re.fullmatch(r"\+91[6-9][0-9]{9}", digits)
        ):
            raise ValueError("Invalid mobile number")
        return digits


class MobileOnly(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: None = None
    phone: str

    @field_validator("phone")
    @classmethod
    def normalize(cls, v):
        return Profile.number(v)


def telegram_profile(name, phone):
    name = unicodedata.normalize("NFKC", name or "")
    cleaned = "".join(
        c if unicodedata.category(c)[0] in "LM" or c in " .-'’\u200d\u200c" else " "
        for c in name
        if c != "\ufe0f"
    )
    if not any(c.isalpha() for c in cleaned):
        return MobileOnly(phone=phone)
    return Profile(name=cleaned.strip(" .-'’\u200d\u200c")[:90], phone=phone)


def cipher(uid):
    secret = settings.jwt_secret.get_secret_value().encode()
    return Fernet(
        base64.urlsafe_b64encode(
            hashlib.sha256(f"profile:{uid}:".encode() + secret).digest()
        )
    )


def save(db, uid, profile):
    db.merge(
        FarmerProfile(
            farmer_id=uid,
            details=cipher(uid).encrypt(profile.model_dump_json().encode()),
        )
    )


def load(db, uid):
    stored = db.get(FarmerProfile, uid)
    if stored and stored.details:
        try:
            raw = cipher(uid).decrypt(stored.details)
            try:
                return Profile.model_validate_json(raw)
            except ValueError:
                return MobileOnly.model_validate_json(raw)
        except (InvalidToken, ValueError):
            return None
    return None


@router.get("/farmer/profile")
@limiter.limit("10/minute")
def own_profile(request: Request, db: DB, user: Farmer, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return load(db, user.id)


@router.post("/farmer/profile")
@limiter.limit("10/minute")
def write_profile(data: Profile, db: DB, user: Farmer, request: Request):
    save(db, user.id, data)
    audit(db, user, request, "profile_update", str(user.id))
    db.commit()
    return {"saved": True}


@router.get("/officer/claims/{claim_id}/farmer")
@limiter.limit("20/minute")
def farmer_info(
    claim_id: ClaimID, db: DB, user: Officer, request: Request, response: Response
):
    claim = authorized(db, claim_id, user)
    response.headers["Cache-Control"] = "no-store"
    pin = db.get(FieldPin, claim.id)
    photos = db.scalars(
        select(Evidence).where(Evidence.claim_id == claim.id).order_by(Evidence.id)
    ).all()
    if not photos:
        photos = db.scalars(
            select(ChatPhoto)
            .where(
                ChatPhoto.claim_id == claim.id,
                ChatPhoto.latitude.is_not(None),
                ChatPhoto.longitude.is_not(None),
            )
            .order_by(ChatPhoto.received)
        ).all()
    locations = []
    if pin:
        locations.append(
            {
                "lat": pin.latitude,
                "lon": pin.longitude,
                "source": "shared",
                "accuracy": pin.accuracy_m,
            }
        )
    for i, photo in enumerate(photos, 1):
        locations.append(
            {
                "lat": photo.latitude,
                "lon": photo.longitude,
                "source": photo.source,
                "accuracy": photo.accuracy_m,
                "photo": i,
            }
        )
    profile = load(db, claim.farmer_id)
    result = {"profile": profile, "locations": locations}
    audit(db, user, request, "view_farmer_contact", claim.id)
    db.commit()
    return result


@router.get("/officer/claims/{claim_id}/delivery")
def delivery(claim_id: ClaimID, db: DB, user: Officer, response: Response):
    authorized(db, claim_id, user)
    response.headers["Cache-Control"] = "no-store"
    latest = db.scalar(
        select(StatusNotice.delivery)
        .join(Transition)
        .where(Transition.claim_id == claim_id)
        .order_by(Transition.id.desc())
        .limit(1)
    )
    return {"delivery": latest}


@router.get("/farmer/land")
@limiter.limit("20/minute")
def land_records(request: Request, db: DB, user: Farmer, response: Response):
    # Reported acreages are claim snapshots, not an ownership register.
    response.headers["Cache-Control"] = "private, no-store"
    rows = db.execute(
        select(
            Claim.id,
            Claim.village,
            Claim.crop,
            Claim.survey_no,
            Claim.area_acres,
            Claim.loss_date,
            Claim.status,
        )
        .where(Claim.farmer_id == user.id, Claim.deleted_at.is_(None), Claim.merged_into.is_(None))
        .order_by(Claim.created_at.desc(), Claim.id.desc())
    )
    return [dict(row) for row in rows.mappings()]


@router.get("/farmer/claims.csv")
@limiter.limit("10/minute")
def farmer_claims_csv(
    request: Request, response: Response, db: DB, user: Farmer
) -> StreamingResponse:
    """Export the farmer's own claims as CSV."""
    response.headers["Cache-Control"] = "private, no-store"
    rows = db.execute(
        select(
            Claim.id,
            Claim.village,
            Claim.crop,
            Claim.damage_type,
            Claim.survey_no,
            Claim.area_acres,
            Claim.loss_date,
            Claim.status,
            Claim.created_at,
        )
        .where(Claim.farmer_id == user.id, Claim.deleted_at.is_(None), Claim.merged_into.is_(None))
        .order_by(Claim.created_at.desc(), Claim.id.desc())
    )
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(
        [
            "claim_id",
            "village",
            "crop",
            "damage_type",
            "survey_no",
            "area_acres",
            "loss_date",
            "status",
            "submitted_at",
        ]
    )
    for row in rows:
        writer.writerow(
            [
                row.id,
                row.village,
                row.crop,
                row.damage_type,
                row.survey_no,
                row.area_acres,
                row.loss_date.isoformat() if row.loss_date else "",
                row.status.value,
                row.created_at.isoformat() if row.created_at else "",
            ]
        )
    content = output.getvalue()
    return StreamingResponse(
        iter([content]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="my-claims.csv"'},
    )


@router.get("/claims/{claim_id}/receipt")
@limiter.limit("10/minute")
def receipt(claim_id: ClaimID, request: Request, db: DB, user: Farmer):
    claim = authorized(db, claim_id, user)
    profile = load(db, user.id)
    pdf = BytesIO()
    packet(
        claim,
        profile.name if profile else None,
        pdf,
        phone=profile.phone if profile else None,
        photos_received=db.get(Verification, claim.id) is not None,
    )
    pdf_bytes = pdf.getvalue()
    # Digital signature: HMAC-SHA256 of PDF bytes using JWT_SECRET
    from .config import settings
    import hmac, hashlib
    signature = hmac.new(
        settings.jwt_secret.get_secret_value().encode(),
        pdf_bytes,
        hashlib.sha256,
    ).hexdigest()
    # Store signature for verification
    from .db import ReceiptSignature
    existing = db.scalar(
        select(ReceiptSignature).where(ReceiptSignature.claim_id == claim_id)
    )
    if existing:
        existing.signature = signature
        existing.signed_at = datetime.now(UTC).replace(tzinfo=None)
    else:
        db.add(
            ReceiptSignature(
                claim_id=claim_id,
                signature=signature,
                signed_at=datetime.now(UTC).replace(tzinfo=None),
            )
        )
    db.commit()
    return Response(
        pdf_bytes,
        media_type="application/pdf",
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'attachment; filename="{claim.id}.pdf"',
            "X-Receipt-Signature": signature,
        },
    )


@router.get("/claims/{claim_id}/receipt/verify")
@limiter.limit("10/minute")
def verify_receipt(claim_id: ClaimID, request: Request, db: DB, user: Farmer):
    claim = authorized(db, claim_id, user)
    sig_row = db.scalar(
        select(ReceiptSignature).where(ReceiptSignature.claim_id == claim_id)
    )
    if not sig_row:
        raise HTTPException(404, "noSignature")
    return {
        "claim_id": claim_id,
        "signed": True,
        "signed_at": sig_row.signed_at.isoformat() if sig_row.signed_at else None,
        "signature": sig_row.signature,
    }


@router.get("/claims/{claim_id}/media")
@limiter.limit("20/minute")
def farmer_media(request: Request, claim_id: ClaimID, db: DB, user: Farmer, response: Response):
    authorized(db, claim_id, user)
    response.headers["Cache-Control"] = "private, no-store"
    pin = db.get(FieldPin, claim_id)
    locations = []
    if pin:
        locations.append(
            {
                "lat": pin.latitude,
                "lon": pin.longitude,
                "accuracy": pin.accuracy_m,
                "photo": None,
            }
        )
    photos = []
    for model, key, folder in (
        (Evidence, Evidence.id, "photos"),
        (ChatPhoto, ChatPhoto.digest, "pending-photos"),
    ):
        query = select(key, model.latitude, model.longitude, model.accuracy_m).where(
            model.claim_id == claim_id
        )
        if model is ChatPhoto:
            query = query.order_by(ChatPhoto.received)
        for identifier, lat, lon, accuracy in db.execute(query.order_by(key)):
            photos.append(f"{folder}/{identifier}")
            if lat is not None and lon is not None:
                locations.append(
                    {"lat": lat, "lon": lon, "accuracy": accuracy, "photo": len(photos)}
                )
        if photos:
            break
    return {"photos": photos, "locations": locations}


@router.get("/claims/{claim_id}/pending-photos/{digest}")
def pending_photo(claim_id: ClaimID, digest: str, db: DB, user: Farmer):
    authorized(db, claim_id, user)
    photo = db.get(ChatPhoto, (claim_id, digest))
    if not photo:
        raise HTTPException(404, "unknownPhoto")
    return Response(
        photo.jpeg,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, no-store"},
    )
