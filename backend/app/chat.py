import re
from datetime import UTC, datetime, timedelta
from hashlib import sha256

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .accounts import grant, pair
from .channel import Channel, Incoming, media_bytes, send
from .db import (
    ChatPhoto,
    Claim,
    Contact,
    Conversation,
    PhotoTarget,
    Receipt,
    Status,
    User,
    Verification,
)
from .evidence import verify_batch
from .messages import message
from .photos import parse_photo
from .speech import Language


def reply(db: Session, cfg: Channel, note: Incoming, body: str) -> None:
    db.add(Receipt(sid=note.sid))
    db.commit()
    send(cfg, note.sender, body=body)


def link_account(db: Session, cfg: Channel, note: Incoming) -> None:
    code = note.body.strip().partition(" ")[2]
    try:
        pair(db, note.sender, code)
        key = "linked"
    except HTTPException as exc:
        db.rollback()
        key = "linkedElsewhere" if exc.status_code == 409 else "badCode"
    reply(db, cfg, note, "\n".join(message(key, lang) for lang in ("en", "hi", "te")))


def portal(
    db: Session, cfg: Channel, user: User, language: Language, claim_id: str | None
) -> str:
    code = grant(db, user, "login")
    query = f"?claim={claim_id}" if claim_id else ""
    return f"{message('privateLink', language)}\n{cfg.public_base_url}/portal/{query}#access={code}"


def select_claim(db: Session, user: User, body: str) -> list[Claim]:
    query = (
        select(Claim)
        .outerjoin(Verification)
        .where(
            Claim.farmer_id == user.id,
            Verification.claim_id.is_(None),
            Claim.status.in_([Status.submitted, Status.under_review]),
        )
    )
    match = re.search(r"KV-[0-9]{4}-[0-9]{6}", body, re.I)
    if match:
        query = query.where(Claim.id == match[0].upper())
    elif (target := db.get(PhotoTarget, user.id)) and target.expires > datetime.now(
        UTC
    ).replace(tzinfo=None):
        query = query.where(Claim.id == target.claim_id)
    return list(db.scalars(query.order_by(Claim.id.desc())))


def photo(
    db: Session, cfg: Channel, note: Incoming, user: User, language: Language
) -> str:
    claims = select_claim(db, user, note.body)
    if not claims:
        return message("noPending", language)
    if len(claims) > 1:
        return (
            message("pickClaim", language) + "\n" + "\n".join(c.id for c in claims[:10])
        )
    claim = claims[0]
    try:
        raw, _ = media_bytes(cfg, note, {"image/jpeg", "application/octet-stream"})
        parsed = parse_photo(raw, "image/jpeg")
    except (HTTPException, ValueError) as error:
        key = "tooLarge" if "8 MiB" in str(error) else "needOriginal"
        return message(key, language) + "\n" + portal(db, cfg, user, language, claim.id)
    digest = sha256(raw).hexdigest()
    pending = list(
        db.scalars(
            select(ChatPhoto)
            .where(ChatPhoto.claim_id == claim.id)
            .order_by(ChatPhoto.received)
        )
    )
    if any(p.digest == digest for p in pending):
        return message("different", language)
    if len(pending) < 2:
        db.add(ChatPhoto(claim_id=claim.id, digest=digest, jpeg=raw))
        return f"{claim.id} · {len(pending) + 1}/3\n" + message("nextPhoto", language)
    batch = [parse_photo(p.jpeg, "image/jpeg") for p in pending] + [parsed]
    db.add(Receipt(sid=note.sid))
    try:
        result = verify_batch(db, claim, batch)
    except HTTPException as error:
        db.rollback()
        if error.status_code == 503:
            return message("retryThird", language)
        raise
    return (
        f"{claim.id} · 3/3\n"
        + message(result.outcome, language)
        + f"\nstatus {claim.id}"
    )


def handle(db: Session, cfg: Channel, note: Incoming, user: User) -> bool:
    contact = db.get_one(Contact, user.id)
    text = note.body.strip().lower()
    language = contact.language
    if note.count:
        if not (note.mime or "").startswith(("image/", "application/octet-stream")):
            return False
        if not language:
            reply(
                db,
                cfg,
                note,
                "\n".join(message("start", lang) for lang in ("en", "hi", "te")),
            )
            return True
        body = photo(db, cfg, note, user, language)
        if db.get(Receipt, note.sid):
            send(cfg, note.sender, body=body)
            return True
    elif re.fullmatch(r"photos kv-[0-9]{4}-[0-9]{6}", text):
        options = select_claim(db, user, text)
        if not options:
            body = (
                message("noPending", language)
                if language
                else "\n".join(
                    message("noPending", lang) for lang in ("en", "hi", "te")
                )
            )
        else:
            db.merge(
                PhotoTarget(
                    farmer_id=user.id,
                    claim_id=options[0].id,
                    expires=datetime.now(UTC).replace(tzinfo=None)
                    + timedelta(minutes=30),
                )
            )
            body = (
                options[0].id
                + "\n"
                + (
                    message("selected", language)
                    if language
                    else "\n".join(
                        message("start", lang) for lang in ("en", "hi", "te")
                    )
                )
            )
    elif db.get(Conversation, user.id) and text not in (
        "login",
        "portal",
        "help",
        "menu",
        "status",
    ):
        return False
    elif text in ("en", "te"):
        contact.language = text
        body = message("start", text)
    elif text in (
        "hindi",
        "हिन्दी",
        "हिंदी",
        "2",
        "telugu",
        "తెలుగు",
        "3",
        "english",
        "1",
    ):
        contact.language = (
            "hi"
            if text in ("hindi", "हिन्दी", "हिंदी", "2")
            else "te"
            if text in ("telugu", "తెలుగు", "3")
            else "en"
        )
        body = message("start", contact.language)
    elif text in ("login", "portal"):
        if not language:
            body = (
                "\n".join(message("privateLink", lang) for lang in ("hi", "te"))
                + "\n"
                + portal(db, cfg, user, "en", None)
            )
        else:
            body = portal(db, cfg, user, language, None)
    elif text in ("hi", "hello", "start", "help", "menu"):
        body = (
            message("start", language)
            if language
            else "\n".join(message("start", lang) for lang in ("en", "hi", "te"))
        )
    elif text == "status":
        rows = db.scalars(
            select(Claim)
            .where(Claim.farmer_id == user.id)
            .order_by(Claim.id.desc())
            .limit(10)
        )
        items = [f"{claim.id} · {claim.status.value}" for claim in rows]
        body = (
            "\n".join(items)
            if items
            else "\n".join(message("start", lang) for lang in ("en", "hi", "te"))
        )
    else:
        return False
    reply(db, cfg, note, body)
    return True
