"""Short-lived Telegram scheme context, isolated per farmer and state."""

import base64
import hashlib
import json
import re
from datetime import timedelta

from cryptography.fernet import Fernet, InvalidToken

from .config import settings
from .db import SchemeHistory, SchemeTopic
from .discovery import now

WINDOW = timedelta(hours=24)
LIMIT = 10


def cipher(farmer_id):
    key = settings.jwt_secret.get_secret_value().encode()
    digest = hashlib.sha256(f"scheme-chat:{farmer_id}:".encode() + key).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def redact(text):
    return re.sub(
        r"(?:\d[ -]?){7,}|\S+@\S+|https?://\S+|\b(?:otp|pin|aadhaar|aadhar|password)\s*[:=-]?\s*\d+",
        "[private]",
        text or "",
        flags=re.IGNORECASE,
    )[:800]


def read(db, farmer_id, state):
    record = db.get(SchemeHistory, farmer_id)
    if not record or record.state != state or record.expires <= now():
        return []
    try:
        turns = json.loads(cipher(farmer_id).decrypt(record.encrypted))
    except (InvalidToken, ValueError):
        return []
    cutoff = (now() - WINDOW).isoformat()
    return [turn for turn in turns if turn["time"] > cutoff]


def append(
    db, farmer_id, state, *, question="", reply="", scheme="", topic="", listing=None
):
    if not state:
        return
    history = read(db, farmer_id, state)
    stamp = now()
    turn = {
        "time": stamp.isoformat(),
        "farmer": redact(question),
        "assistant": redact(reply),
        "scheme": scheme,
        "topic": topic,
    }
    if listing:
        turn["list"] = listing
    history.append(turn)
    encrypted = cipher(farmer_id).encrypt(
        json.dumps(history[-LIMIT:], ensure_ascii=False).encode()
    )
    db.merge(
        SchemeHistory(
            farmer_id=farmer_id,
            state=state,
            encrypted=encrypted,
            expires=stamp + WINDOW,
        )
    )


def forget(db, farmer_id):
    for model in (SchemeHistory, SchemeTopic):
        record = db.get(model, farmer_id)
        if record:
            db.delete(record)


def focus(history):
    for turn in reversed(history):
        if turn["scheme"]:
            return turn["scheme"], turn["topic"]
        if turn.get("list"):
            items = turn["list"]
            return (items[0]["id"] if len(items) == 1 else ""), ""
    return "", ""


def last_list(history):
    return next((t["list"] for t in reversed(history) if t.get("list")), [])


def ordinal(text, items):
    """Resolve explicit references only. Avoid treating acreage or amounts as positions."""
    q = text.casefold().strip(" ?.।!")
    if re.search(
        r"\b(?:install?ment|payment|phase|year|acre|month)s?\b|किस्त|విడత|చెల్లింపు", q
    ):
        return ""
    words = [
        r"first|1st|पहली|पहला|మొదటి|ఫస్ట్",
        r"second|2nd|दूसरी|दूसरा|రెండో|రెండవ|సెకండ్",
        r"third|3rd|तीसरी|तीसरा|మూడో|మూడవ|థర్డ్",
        r"fourth|4th|चौथी|चौथा|నాలుగో|నాల్గవ",
        r"fifth|5th|पाँचवीं|पांचवीं|ఐదో|ఐదవ",
    ]
    positions = []
    for i, item in enumerate(items[:5]):
        if q == str(i + 1) or re.search(
            r"(?<!\w)(?:" + words[i] + r")(?=\s|$|ది|దాని|దా|వాటి)", q
        ):
            positions.append(item["id"])
    return positions[0] if len(positions) == 1 else ""
