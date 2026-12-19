"""Authenticated, read-only view of the scheme data that Telegram renders."""

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from . import myscheme
from .accounts import limiter
from .alerts import recent
from .auth import current
from .db import engine
from .discovery import health
from .schemes import LINKS, public_listing, scheme_data
from .speech import Language

router = APIRouter(prefix="/api/schemes", dependencies=[Depends(current)])


@router.get("")
@limiter.limit("60/minute")
def listing(request: Request, state: str, lang: Language = "en"):
    if state not in LINKS:
        raise HTTPException(404, "Unknown state")
    feed = myscheme.listing(state, lang)
    if feed:
        return {
            "state": state,
            "language": lang,
            "mode": "myscheme",
            "schemes": [
                {"id": k, "title": v["title"], "checked_at": v["checked_at"]}
                for k, v in feed.items()
            ],
        }
    items = public_listing(state, lang)
    return {
        "mode": "government"
        if any(i["mode"] == "government" for i in items)
        else "saved_guide",
        "state": state,
        "language": lang,
        "schemes": items,
    }


@router.get("/announcements")
@limiter.limit("60/minute")
def announcements(request: Request, state: str, lang: Language = "en"):
    if state not in LINKS:
        raise HTTPException(404, "Unknown state")
    with Session(engine) as db:
        return {
            "state": state,
            "language": lang,
            "announcements": recent(db, state, lang),
            "sources": health(db, state),
        }


@router.get("/{key}")
@limiter.limit("60/minute")
def detail(request: Request, key: str, state: str, lang: Language = "en"):
    if state not in LINKS:
        raise HTTPException(404, "Unknown scheme for this state")
    try:
        return scheme_data(state, lang, key)
    except KeyError as err:
        raise HTTPException(404, "Unknown scheme for this state") from err
