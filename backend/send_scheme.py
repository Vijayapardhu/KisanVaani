"""Send a selected scheme guide to subscribed Telegram farmers from CMD."""

import argparse
import os
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import ForeignKey, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    load_dotenv(ROOT / ".env")
    os.environ["DATABASE_PATH"] = str(ROOT / "local.db")
    if not (ROOT / "local.db").is_file():
        sys.exit("Start KisanVaani first to create local.db.")

from app import alerts, scheme_history
from app.channel import Channel, identity
from app.db import Base, Contact, FarmerState, Role, SchemeSubscription, User, engine
from app.groq import IST
from app.reminders import cipher
from app.schemes import STATES, catalog, scheme_data, tr
from app.telegram_ui import say


class ManualNotice(Base):
    __tablename__ = "manual_scheme_notices"
    farmer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    scheme: Mapped[str] = mapped_column(primary_key=True)
    campaign: Mapped[str] = mapped_column(primary_key=True)
    status: Mapped[str]


def recipient(db, uid, args):
    sub = db.get(SchemeSubscription, uid)
    place = db.get(FarmerState, uid)
    contact = db.get(Contact, uid)
    user = db.get(User, uid)
    if (
        not sub
        or not user
        or user.role != Role.farmer
        or not place
        or place.state not in STATES
    ):
        return None
    if not contact or contact.language not in ("en", "hi", "te"):
        return None
    if (
        args.state
        and place.state != args.state
        or args.language
        and contact.language != args.language
    ):
        return None
    if args.scheme not in catalog(place.state):
        return None
    address = cipher().decrypt(sub.encrypted_address).decode()
    if (
        not re.fullmatch(r"telegram:[1-9][0-9]{0,19}", address)
        or identity(address) != user.phone
    ):
        return None
    return address, place.state, contact.language


def compose(state, lang, key):
    guide = scheme_data(state, lang, key)
    lines = [guide["title"]]
    for topic in ("benefits", "who", "apply"):
        text = guide["sections"][topic]["text"]
        if len(text) > 420:
            text = tr(catalog(state)[key][0][topic], lang)
        lines.append(say(topic, lang) + " — " + text)
    lines.append(say("verify_rules", lang))
    buttons = [
        [(say(topic, lang), f"guide:{key}:{topic}") for topic in pair]
        for pair in (("benefits", "who"), ("docs", "apply"))
    ]
    buttons.append(
        [
            (say("official", lang), guide["source"]),
            (say("unsubscribe", lang), "act:unsubscribe"),
        ]
    )
    return "\n\n".join(lines), buttons


def run(args):
    if args.send:
        cfg = Channel()
        if not cfg.telegram_bot_token:
            raise ValueError("Missing Telegram configuration")
        ManualNotice.__table__.create(engine, checkfirst=True)
    recorded = inspect(engine).has_table(ManualNotice.__tablename__)
    counts = Counter()
    previews = set()
    with Session(engine) as db:
        ids = list(db.scalars(select(SchemeSubscription.farmer_id)))
        for uid in ids:
            db.expire_all()
            target = recipient(db, uid, args)
            if not target:
                continue
            address, state, lang = target
            key = (uid, args.scheme, args.campaign)
            previous = db.get(ManualNotice, key) if recorded else None
            if previous:
                counts["skipped-" + previous.status] += 1
                continue
            body, buttons = compose(state, lang, args.scheme)
            if not args.send:
                counts["eligible"] += 1
                if (state, lang) not in previews:
                    print(f"\n[{state} / {lang}]\n{body}\n")
                    previews.add((state, lang))
                continue
            audio = alerts.voice_audio(body, lang)
            db.expire_all()
            if recipient(db, uid, args) != target:
                counts["preferences-changed"] += 1
                continue
            job = ManualNotice(
                farmer_id=uid,
                scheme=args.scheme,
                campaign=args.campaign,
                status="reserved",
            )
            db.add(job)
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                counts["skipped-concurrent"] += 1
                continue
            try:
                mid = alerts.send(cfg, address, body=body, buttons=buttons)
                alerts.bind_message(db, uid, mid, state, args.scheme)
                scheme_history.append(db, uid, state, scheme=args.scheme, reply=body)
                job.status = "text-only"
                db.commit()
                if recipient(db, uid, args) == target:
                    mid = alerts.send_voice(cfg, address, audio)
                    alerts.bind_message(db, uid, mid, state, args.scheme)
                    job.status = "sent"
                    db.commit()
                counts[job.status] += 1
            except Exception:
                db.rollback()
                job = db.get_one(ManualNotice, key)
                job.status = (
                    "voice-unconfirmed"
                    if job.status == "text-only"
                    else "text-unconfirmed"
                )
                db.commit()
                counts[job.status] += 1
    print(
        "SEND" if args.send else "PREVIEW (nothing sent)",
        args.scheme,
        args.campaign,
        dict(counts) or "No matching subscribers",
    )
    return int(any("unconfirmed" in k or k == "text-only" for k in counts))


def main():
    codes = {
        key: tr(card["title"], "en")
        for state in STATES
        for key, (card, _) in catalog(state).items()
    }
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scheme", nargs="?", choices=sorted(codes), default="kisan")
    parser.add_argument("--list", action="store_true", help="List scheme codes")
    parser.add_argument("--state", choices=STATES)
    parser.add_argument("--language", choices=["en", "te", "hi"])
    parser.add_argument(
        "--campaign",
        default=datetime.now(IST).date().isoformat(),
        help="Duplicate protection ID, default today in India",
    )
    parser.add_argument(
        "--send",
        action="store_true",
        help="Send text and voice. Otherwise preview only.",
    )
    args = parser.parse_args()
    if args.list:
        for code, title in sorted(codes.items()):
            print(f"{code:8} {title}")
        return 0
    return run(args)


if __name__ == "__main__":
    try:
        result = main()
    except Exception as error:
        print(
            f"Stopped ({type(error).__name__}). Check .env, local.db and network access.",
            file=sys.stderr,
        )
        result = 1
    sys.exit(result)
