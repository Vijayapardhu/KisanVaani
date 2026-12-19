"""Telegram claim tracking, scoped to the signed-in farmer."""

from datetime import UTC

from sqlalchemy import func, select

from .db import ChatPhoto, Claim, Status, Transition, Verification
from .farmer_steps import OPTIONS, local
from .groq import IST
from .telegram_ui import choices, say

PAGE = 5


def crop_name(crop, lang):
    for value, *labels in OPTIONS["crop"]:
        if value == crop.casefold():
            return local(lang, *labels)
    return crop


def narration(body, lang):
    if body.startswith(say("status", lang)):
        return ". ".join(line.split(" · ", 1)[-1] for line in body.split("\n\n")[1:])
    if "\n📍 " in body:
        return ". ".join(
            line.removeprefix("📍 ").removeprefix("📷 ")
            for line in body.splitlines()[1:]
            if not line.startswith("✓")
        )
    return body


def requested(text):
    words = text.casefold().strip(" .!?।").replace("\u200c", "").replace("క్లైమ్", "క్లెయిమ్")
    return words in {
        "my claims",
        "my claim",
        "claim status",
        "track claim",
        "track my claim",
        "my claims status",
        "what is my claim status",
        "status",
        "myclaims",
        "నా క్లెయిములు",
        "నా క్లెయిమ్స్ చూపించు",
        "నా క్లెయిమ్లు",
        "నా క్లెయిమ్స్",
        "నా క్లెయిమ్ స్థితి",
        "నా క్లెయిమ్ స్టేటస్",
        "నా క్లెయిమ్ ఎలా ఉంది",
        "నా క్లెయిమ్ స్టేటస్ ఏంటి",
        "मेरे दावे",
        "मेरे दावे की स्थिति",
        "मेरा दावा",
        "मेरे दावे का क्या हुआ",
    }


def stage(claim, complete, lang):
    if claim.status == Status.submitted:
        return say("awaiting" if complete else "reported", lang)
    return say(claim.status.value, lang)


def history(db, user, lang, page=0):
    rows = db.execute(
        select(Claim, Verification.claim_id)
        .outerjoin(Verification)
        .where(Claim.farmer_id == user.id)
        .order_by(Claim.created_at.desc(), Claim.id.desc())
        .offset(page * PAGE)
        .limit(PAGE + 1)
    ).all()
    if not rows:
        if page:
            return history(db, user, lang)
        return say("empty", lang), choices(lang, "report", "menu")
    buttons = []
    lines = [say("status", lang)]
    for claim, verified in rows[:PAGE]:
        crop = crop_name(claim.crop, lang)
        lines.append(f"{claim.id} · {crop} · {stage(claim, bool(verified), lang)}")
        buttons.append([(f"{crop} · {claim.id}", "track:" + claim.id)])
    nav = []
    if page:
        nav.append(("◀", f"claims:{page - 1}"))
    if len(rows) > PAGE:
        nav.append(("▶", f"claims:{page + 1}"))
    if nav:
        buttons.append(nav)
    lines.append(say("choose_claim", lang))
    return "\n\n".join(lines), buttons + choices(lang, "menu")


def detail(db, user, lang, claim_id):
    claim = db.scalar(
        select(Claim).where(Claim.id == claim_id, Claim.farmer_id == user.id)
    )
    if claim is None:
        return history(db, user, lang)
    verified = db.get(Verification, claim.id)
    events = [(claim.created_at, say("reported", lang))]
    if verified:
        events.append((verified.timestamp, say("received", lang)))
    for change in db.scalars(
        select(Transition)
        .where(Transition.claim_id == claim.id)
        .order_by(Transition.id)
    ):
        if change.status != Status.submitted:
            events.append((change.timestamp, say(change.status.value, lang)))
    lines = [
        f"{crop_name(claim.crop, lang)} · {claim.id}",
        "📍 " + stage(claim, bool(verified), lang),
    ]
    buttons = []
    if not verified and claim.status in (Status.submitted, Status.under_review):
        count = db.scalar(
            select(func.count())
            .select_from(ChatPhoto)
            .where(ChatPhoto.claim_id == claim.id)
        )
        lines.append(f"📷 {count}/3 · " + say("remaining", lang).format(n=3 - count))
        buttons.append([(say("photos", lang), "photos:" + claim.id)])
    for stamp, label in sorted(events, key=lambda item: item[0]):
        date = stamp.replace(tzinfo=UTC).astimezone(IST)
        lines.append(f"✓ {label} · {date:%d/%m/%Y %H:%M}")
    buttons.append([(say("pdf", lang), "pdf:" + claim.id)])
    buttons.append([(say("refresh", lang), "track:" + claim.id)])
    return "\n".join(lines), buttons + choices(lang, "status","profile")
