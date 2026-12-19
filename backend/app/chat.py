import json
import logging
import re
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import channel, claim_progress, farmer_steps, scheme_history, villages
from .accounts import grant, pair
from .alerts import bind_message, preferences, recent
from .channel import Channel, Incoming, media_bytes, send
from .db import (
    ChatLocation,
    ChatPhoto,
    Claim,
    Contact,
    Conversation,
    FarmerState,
    FieldPin,
    PhotoTarget,
    Receipt,
    Status,
    User,
    Verification,
)
from .evidence import verify_batch
from .greetings import INTRO, LOCATION, SUPPORT, audio_path
from .messages import message
from .packet import packet
from .photos import LIVE_MAX_ACCURACY_M, Photo, parse_live_photo, parse_photo
from .schemes import catalog, save_state, scheme_data, scheme_menu, schemes
from .speech import Language, speak
from .states import state_at
from .telegram_ui import GUIDE_ACTION, Keyboard, choices, say
from .voice_schemes import remember

LANGUAGE_BUTTONS = [[("English", "lang:en"), ("हिंदी", "lang:hi"), ("తెలుగు", "lang:te")]]


def welcome(note: Incoming) -> tuple[str, list[list[tuple[str, str]]] | None]:
    if note.sender.startswith("telegram:"):
        return (
            "🌱 KisanVaani\n\n"
            + "\n".join(
                message("language", lang).rstrip(":") for lang in ("en", "hi", "te")
            ),
            LANGUAGE_BUTTONS,
        )
    return (
        "\n".join(message("start", lang) for lang in ("en", "hi", "te")),
        None,
    )


def reply(
    db: Session,
    cfg: Channel,
    note: Incoming,
    body: str,
    buttons: list[list[tuple[str, str]]] | None = None,
) -> str:
    db.add(Receipt(sid=note.sid))
    db.commit()
    return send(cfg, note.sender, body=body, buttons=buttons)


def greet(db, cfg, note, lang, step, user=None):
    first = step == "intro"
    has_claims = user and db.scalar(
        select(Claim.id).where(Claim.farmer_id == user.id).limit(1)
    )
    voice_buttons = LANGUAGE_BUTTONS if first else None
    if first:
        # Clear any lingering location keyboard before offering language choices.
        reply(
            db,
            cfg,
            note,
            "🌱 " + "\n".join(INTRO.values()),
            [[("", "remove_keyboard")]],
        )
    elif step == "support":
        rows = choices(lang, "report") + choices(lang, "schemes")
        if has_claims:
            rows += choices(lang, "status")
        reply(db, cfg, note, SUPPORT[lang], rows)
    else:
        reply(db, cfg, note, LOCATION[lang], villages.location_button(lang))
        if has_claims:
            voice_buttons = choices(lang, "status")
    try:
        channel.send_voice(
            cfg,
            note.sender,
            audio_path("intro" if first else f"{step}_{lang}").read_bytes(),
            buttons=voice_buttons,
        )
    except (httpx.HTTPError, OSError, ValueError, KeyError, TypeError) as exc:
        logging.getLogger(__name__).warning(
            "Welcome audio failed (%s)", type(exc).__name__
        )
        if first:
            body, buttons = welcome(note)
            send(cfg, note.sender, body=body, buttons=buttons)


def link_account(db: Session, cfg: Channel, note: Incoming) -> None:
    code = note.body.strip().partition(" ")[2]
    try:
        pair(db, note.sender, code)
        key = "linked"
    except HTTPException as exc:
        db.rollback()
        key = "linkedElsewhere" if exc.status_code == 409 else "badCode"
    buttons = None
    if key == "linked" and note.sender.startswith("telegram:"):
        buttons = [[(say("share_contact", "en"), "request_contact")]]
    reply(
        db,
        cfg,
        note,
        "\n".join(message(key, lang) for lang in ("en", "hi", "te")),
        buttons,
    )


def portal(
    db: Session, cfg: Channel, user: User, language: Language, claim_id: str | None
) -> str:
    code = grant(db, user, "login")
    query = f"?claim={claim_id}" if claim_id else ""
    return f"{message('privateLink', language)}\n{cfg.public_base_url}/portal/{query}#access={code}"


def select_claim(
    db: Session, user: User, body: str, *, all_pending: bool = False
) -> list[Claim]:
    query = (
        select(Claim)
        .outerjoin(Verification)
        .where(
            Claim.farmer_id == user.id,
            Verification.claim_id.is_(None),
            Claim.status.in_([Status.submitted, Status.under_review]),
        )
    )
    match = re.search(r"KV-[0-9]{4}-[0-9]{6}", body, re.IGNORECASE)
    if match:
        query = query.where(Claim.id == match[0].upper())
    elif (
        not all_pending
        and (target := db.get(PhotoTarget, user.id))
        and target.expires > datetime.now(UTC).replace(tzinfo=None)
    ):
        query = query.where(Claim.id == target.claim_id)
    return list(db.scalars(query.order_by(Claim.id.desc())))


def stored_photo(location: ChatPhoto) -> Photo:
    if location.source == "exif":
        return parse_photo(location.jpeg, "image/jpeg")
    if (
        location.latitude is None
        or location.longitude is None
        or location.taken_at is None
    ):
        raise HTTPException(422, "missingExif")
    return parse_live_photo(
        location.jpeg,
        "image/jpeg",
        location.latitude,
        location.longitude,
        location.taken_at,
        location.accuracy_m,
        location.source,
    )


def active_pin(db: Session, user: User) -> ChatLocation | None:
    pin = db.get(ChatLocation, user.id)
    if pin and pin.expires > datetime.now(UTC).replace(tzinfo=None):
        return pin
    return None


def photo(
    db: Session, cfg: Channel, note: Incoming, user: User, language: Language
) -> str:
    telegram = note.sender.startswith("telegram:")
    claims = select_claim(db, user, note.body)
    if not claims:
        return message("noPending", language)
    if len(claims) > 1:
        return (
            message("pickClaim", language) + "\n" + "\n".join(c.id for c in claims[:10])
        )
    claim = claims[0]
    now = datetime.now(UTC).replace(tzinfo=None)
    try:
        raw, _ = media_bytes(cfg, note, {"image/jpeg", "application/octet-stream"})
        location = active_pin(db, user) if telegram else None
        parsed = None
        if not note.compressed:
            try:
                parsed = parse_photo(raw, "image/jpeg")
            except HTTPException as error:
                if error.detail != "missingExif":
                    raise
        if parsed is None:
            if location is None:
                raise HTTPException(422, "missingExif")
            accuracy = (
                location.accuracy_m
                if location.accuracy_m is not None
                and 0 < location.accuracy_m <= LIVE_MAX_ACCURACY_M
                else None
            )
            parsed = parse_live_photo(
                raw,
                "image/jpeg",
                location.latitude,
                location.longitude,
                now,
                accuracy,
                "telegram_location",
            )
    except (HTTPException, ValueError) as error:
        key = (
            "tooLarge"
            if "8 MiB" in str(error) or getattr(error, "status_code", None) == 413
            else "needOriginal"
        )
        if telegram:
            if key == "tooLarge":
                return message(key, language)
            if isinstance(error, HTTPException) and error.detail == "missingExif":
                return say("missing", language)
            return say("upload", language)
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
        db.add(
            ChatPhoto(
                claim_id=claim.id,
                digest=digest,
                jpeg=raw,
                source=parsed.source,
                latitude=parsed.latitude,
                longitude=parsed.longitude,
                taken_at=parsed.taken_at,
                accuracy_m=parsed.accuracy_m,
            )
        )
        if telegram:
            return (
                say("last" if pending else "next", language)
                + f"\n{claim.id} · {len(pending) + 1}/3"
            )
        return f"{claim.id} · {len(pending) + 1}/3\n" + message("nextPhoto", language)
    try:
        batch = [stored_photo(p) for p in pending] + [parsed]
    except HTTPException:
        if telegram:
            return say("missing", language)
        return (
            message("needOriginal", language)
            + "\n"
            + portal(db, cfg, user, language, claim.id)
        )
    db.add(Receipt(sid=note.sid))
    try:
        result = verify_batch(db, claim, batch)
    except HTTPException as error:
        db.rollback()
        if error.status_code == 503:
            return message("retryThird", language)
        raise
    if telegram:
        outcome = (
            say("pass", language)
            if result.outcome == "pass"
            else message(result.outcome, language)
        )
        return f"{outcome}\n{claim.id} · 3/3"
    return (
        f"{claim.id} · 3/3\n"
        + message(result.outcome, language)
        + f"\nstatus {claim.id}"
    )


def photo_choices(claims: list[Claim], lang: Language) -> tuple[str, Keyboard]:
    if not claims:
        return say("none", lang), choices(lang, "report", "status")
    rows = [[(f"{item.crop} · {item.id}", "photos:" + item.id)] for item in claims[:10]]
    return say("pick", lang), rows + choices(lang, "menu")


def updated_document(
    cfg: Channel, note: Incoming, claim: Claim, user: User, *, photos_received=True
) -> bool:
    try:
        with TemporaryDirectory() as folder:
            path = Path(folder) / "claim.pdf"
            from sqlalchemy.orm import object_session

            from .farmer_info import load

            session = object_session(user)
            profile = load(session, user.id) if session else None
            packet(
                claim,
                profile.name if profile else None,
                path,
                phone=profile.phone if profile else None,
                photos_received=photos_received,
            )
            channel.send_claim_pdf(cfg, note.sender, claim.id, path.read_bytes())
        return True
    except Exception as exc:  # noqa: BLE001 - a saved submission can be downloaded again
        logging.getLogger(__name__).warning(
            "Claim PDF unavailable (%s)", type(exc).__name__
        )
        return False


def step_reply(
    db,
    cfg,
    note,
    lang,
    body,
    buttons,
    *,
    user=None,
    action="report",
    recorded=False,
    narration=None,
):
    ids = [
        send(cfg, note.sender, body=body, buttons=buttons)
        if recorded
        else reply(db, cfg, note, body, buttons)
    ]
    try:
        spoken = narration or body.replace("🌾", "").replace("🔄", "")
        if buttons and buttons[0][0][1].startswith("village:"):
            spoken = spoken.split("\n\n")[0]
        if buttons and buttons[0][0][1].startswith(("pick:", "guide:", "village:")):
            spoken += " " + ". ".join(
                label
                for row in buttons
                for label, value in row
                if value.startswith(("pick:", "guide:", "village:"))
                and not value.endswith(":other")
                and label not in ("‹", "›")
            )
        with TemporaryDirectory() as folder:
            path = Path(folder) / "step.mp3"
            speak(spoken, lang, path)
            ids.append(
                channel.send_voice(cfg, note.sender, path.read_bytes(), buttons=None)
            )
    except Exception as exc:  # noqa: BLE001 - keep the text and buttons available
        logging.getLogger(__name__).warning(
            "Step audio failed (%s)", type(exc).__name__
        )
    if user is not None and action == "report":
        draft = db.get(Conversation, user.id)
        if draft:
            state = json.loads(draft.draft_json)
            state["crop_messages"] = (
                state.get("crop_messages", [])
                + [int(i) for i in ids if str(i).isdigit()]
            )[-12:]
            draft.draft_json = json.dumps(state)
            db.commit()
    elif user is not None and action.startswith(("guide:", "pick:")):
        key = action.split(":")[1]
        saved = db.get(FarmerState, user.id)
        if saved and any(
            value.startswith(f"guide:{key}:") for row in buttons for _, value in row
        ):
            for mid in ids:
                bind_message(db, user.id, mid, saved.state, key)
            db.commit()


def simple_schemes(db, user, lang, text):
    saved = db.get(FarmerState, user.id)
    if not saved:
        return LOCATION[lang], villages.location_button(lang)
    state = saved.state
    if text.startswith("pick:"):
        key = text[5:]
        try:
            title = scheme_data(state, lang, key)["title"]
        except KeyError:
            return simple_schemes(db, user, lang, "schemes")
        remember(db, user, state, key)
        scheme_history.append(db, user.id, state, scheme=key)
        return farmer_steps.topic_question(lang, title), farmer_steps.topic_buttons(
            lang, key
        )
    page = int(text.split(":")[-1]) if text.startswith("list:") else 0
    offline = text == "guides" or text.startswith("list:saved:")
    body, rows = scheme_menu(state, lang, offline=offline)
    entries = [
        (label.removeprefix("🔄 "), value.split(":")[1])
        for row in rows
        for label, value in row
        if value.startswith("guide:")
    ]
    if page * 3 >= len(entries):
        page = 0
    items = entries[page * 3 : page * 3 + 3]
    scheme_history.append(
        db,
        user.id,
        state,
        listing=[{"id": key, "title": label} for label, key in items],
    )
    buttons = [[(label, "pick:" + key)] for label, key in items]
    mode = "saved" if offline else "live"
    nav = [
        (arrow, f"list:{mode}:{target}")
        for arrow, target in (("◀", page - 1), ("▶", page + 1))
        if 0 <= target * 3 < len(entries)
    ]
    if nav:
        buttons.append(nav)
    if not offline and any(value == "act:guides" for row in rows for _, value in row):
        buttons += choices(lang, "guides")
    return body.split("\n")[0] + "\n" + say("voice_choose", lang), buttons


def telegram_menu(
    db: Session, user: User, lang: Language, text: str
) -> tuple[str, Keyboard]:
    if text in ("alerts", "subscribe", "unsubscribe"):
        return preferences(db, user, lang, text)
    if text == "latest":
        saved = db.get(FarmerState, user.id)
        if not saved:
            return say("intro", lang), choices(lang, "states", "menu")
        items = recent(db, saved.state, lang)
        if items:
            scheme_history.append(
                db,
                user.id,
                saved.state,
                listing=[
                    {"id": "notice:" + item["id"], "title": item["title"]}
                    for item in items[:5]
                ],
            )
        body = "\n\n".join(
            f"{i}. {item['title']}" for i, item in enumerate(items[:5], 1)
        )
        rows = [
            [(f"{i}. " + say("official", lang), item["source"])]
            for i, item in enumerate(items[:5], 1)
        ]
        return body or say("empty_news", lang), rows + choices(
            lang, "alerts", "schemes"
        )
    if text in ("schemes", "guides") or text.startswith(("list:", "pick:")):
        return simple_schemes(db, user, lang, text)
    if text == "states" or (
        GUIDE_ACTION.fullmatch(text) or re.fullmatch(r"states?:[0-9]{1,2}", text)
    ):
        if match := GUIDE_ACTION.fullmatch(text):
            saved = db.get(FarmerState, user.id)
            if saved and match[1] in catalog(saved.state):
                remember(db, user, saved.state, match[1])
            if saved:
                body, rows = schemes(db, user, lang, text, concise=True)
                if any(
                    value.startswith(f"guide:{match[1]}:")
                    for row in rows
                    for _, value in row
                ):
                    nav = [row for row in rows if row[0][0] in ("‹", "›")]
                    links = [row for row in rows if row[0][1].startswith("https://")]
                    question = farmer_steps.local(
                        lang,
                        "What else would you like to know?",
                        "और क्या जानना चाहते हैं?",
                        "ఇంకేం తెలుసుకోవాలనుకుంటున్నారు?",
                    )
                    return body + "\n\n" + question, nav + farmer_steps.topic_buttons(
                        lang, match[1], match[2]
                    ) + links + choices(lang, "schemes")
                return body, rows
        return schemes(db, user, lang, text)
    if text == "report":
        draft = db.get(Conversation, user.id)
        if draft and draft.pending_field == "village":
            pin = active_pin(db, user)
            if pin:
                return villages.suggest(draft, pin.latitude, pin.longitude, lang)
            return say("village_manual", lang), None
        if draft is None:
            draft = Conversation(
                farmer_id=user.id,
                language=lang,
                draft_json='{"fields": {}, "notes": []}',
            )
            db.add(draft)
        draft.pending_field = draft.pending_field or "crop"
        prompt = message(draft.pending_field, lang)
        if draft.pending_field == "crop":
            prompt += " " + farmer_steps.local(
                lang,
                "Say the name or tap below.",
                "नाम बोलें या नीचे चुनें।",
                "పేరు చెప్పండి లేదా కింద ఎంచుకోండి.",
            )
        state = json.loads(draft.draft_json)
        state["question"] = prompt
        draft.draft_json = json.dumps(state)
        return prompt, farmer_steps.crop_buttons(draft, lang)
    if text in ("file", "pin"):
        if active_pin(db, user):
            return say("ready", lang), choices(lang, "photos", "menu")
        if text == "file":
            return say("guide", lang), choices(lang, "pin", "menu")
        return say("location", lang), choices(lang, "file", "menu")
    if text == "photos":
        return photo_choices(select_claim(db, user, "", all_pending=True), lang)
    if text == "status":
        return claim_progress.history(db, user, lang)
    body = say("home", lang)
    buttons = choices(lang, "report", "status") + choices(lang, "schemes", "start")
    if not db.get(FarmerState, user.id):
        body += "\n\n" + say("intro", lang)
        buttons += choices(lang, "states")
    return body, buttons


def handle(db: Session, cfg: Channel, note: Incoming, user: User) -> bool:
    contact = db.get_one(Contact, user.id)
    text = note.body.strip().lower()
    language = contact.language
    telegram = note.sender.startswith("telegram:")
    if telegram and not note.count:
        lang = language or "en"
        if (
            note.shared_phone
            or text in ("profile", "profile-retry")
            or text.startswith("profile ")
        ):
            from . import farmer_info

            match = re.fullmatch(
                r"profile\s+(.+?)\s+(\+?\d[\d\s().-]{7,24})",
                note.body.strip(),
                re.IGNORECASE,
            )
            try:
                if note.shared_phone:
                    profile = farmer_info.telegram_profile(
                        note.shared_name, note.shared_phone
                    )
                elif match:
                    profile = farmer_info.Profile(name=match[1], phone=match[2])
                else:
                    raise ValueError
            except ValueError:
                step_reply(
                    db,
                    cfg,
                    note,
                    lang,
                    say(
                        "contact_prompt" if text == "profile" else "contact_retry", lang
                    ),
                    [[(say("share_contact", lang), "request_contact")]],
                    action="profile",
                )
                return True
            if not profile.name and (old := farmer_info.load(db, user.id)) and old.name:
                profile = farmer_info.Profile(name=old.name, phone=profile.phone)
            farmer_info.save(db, user.id, profile)
            db.commit()
            pending = select_claim(db, user, "", all_pending=True)
            msg = say("contact_saved" if profile.name else "mobile_saved", lang)
            if pending:
                msg += "\n" + say("done", lang)
            from .telegram_ui import choices as profile_choices

            rows = (
                profile_choices(lang, "photos", "status")
                if pending
                else profile_choices(lang, "status", "menu")
            )
            latest = db.scalar(
                select(Claim.id)
                .where(Claim.farmer_id == user.id)
                .order_by(Claim.created_at.desc(), Claim.id.desc())
                .limit(1)
            )
            if latest:
                rows.append([(say("pdf", lang) + " · " + latest, "pdf:" + latest)])

            step_reply(
                db,
                cfg,
                note,
                lang,
                msg,
                rows,
                action="profile",
            )
            return True
        if target := re.fullmatch(r"(?:track|status) (kv-[0-9]{4}-[0-9]{6})", text):
            body, rows = claim_progress.detail(db, user, lang, target[1].upper())
            step_reply(
                db,
                cfg,
                note,
                lang,
                body,
                rows,
                action="status",
                narration=claim_progress.narration(body, lang),
            )
            return True
        if claim_progress.requested(text) or re.fullmatch(r"claims:[0-9]{1,6}", text):
            page = int(text.split(":")[1]) if text.startswith("claims:") else 0
            body, rows = claim_progress.history(db, user, lang, page)
            step_reply(
                db,
                cfg,
                note,
                lang,
                body,
                rows,
                action="status",
                narration=claim_progress.narration(body, lang),
            )
            return True
    if (
        telegram
        and not note.count
        and language
        and (text.startswith("crop:") or text in ("1", "2", "3"))
    ):
        draft = db.get(Conversation, user.id)
        if draft and (
            farmer_steps.crop_answer(draft, text)
            or (text.isdigit() and draft.pending_field)
        ):
            return False
        if text.startswith("crop:"):
            if not draft:
                greet(db, cfg, note, language, "support", user)
                return True
            step_reply(
                db,
                cfg,
                note,
                language,
                *telegram_menu(db, user, language, "report"),
                user=user,
            )
            return True
    if telegram and not note.count and text.startswith("village:"):
        draft = db.get(Conversation, user.id)
        if villages.selection(draft, text):
            return False
        lang = language or "en"
        if draft and draft.pending_field == "village":
            step_reply(
                db,
                cfg,
                note,
                lang,
                say("village_manual", lang),
                None,
                user=user,
            )
        else:
            reply(db, cfg, note, *telegram_menu(db, user, lang, "menu"))
        return True
    if telegram and language and not note.count and text in ("1", "2", "3"):
        saved = db.get(FarmerState, user.id)
        if saved and scheme_history.last_list(
            scheme_history.read(db, user.id, saved.state)
        ):
            return False
    if telegram and not note.count and text == "forget":
        scheme_history.forget(db, user.id)
        reply(db, cfg, note, say("forgotten", language or "en"))
        return True
    if telegram and not note.count and re.fullmatch(r"pdf kv-[0-9]{4}-[0-9]{6}", text):
        claim = db.get(Claim, text[4:].upper())
        if not claim or claim.farmer_id != user.id:
            reply(db, cfg, note, *telegram_menu(db, user, language or "en", "status"))
        else:
            if not updated_document(
                cfg,
                note,
                claim,
                user,
                photos_received=bool(db.get(Verification, claim.id)),
            ):
                reply(
                    db,
                    cfg,
                    note,
                    say("pdf_retry", language or "en"),
                    [[(say("pdf", language or "en"), "pdf:" + claim.id)]]
                    + choices(language or "en", "status"),
                )
                return True
            db.add(Receipt(sid=note.sid))
            db.commit()
        return True
    buttons: list[list[tuple[str, str]]] | None = None
    if telegram and not note.count:
        if text in ("en", "english", "1"):
            text = "language en"
        elif text in ("hindi", "हिन्दी", "हिंदी", "2"):
            text = "language hi"
        elif text in ("te", "telugu", "తెలుగు", "3"):
            text = "language te"
    selected = re.fullmatch(r"language (en|hi|te)", text)
    if telegram and not note.count and text == "start":
        greet(db, cfg, note, language or "en", "intro")
        return True
    if selected and not note.count:
        contact.language = selected[1]
        if telegram:
            draft = db.get(Conversation, user.id)
            if draft:
                draft.language = selected[1]
            greet(
                db,
                cfg,
                note,
                selected[1],
                "support" if active_pin(db, user) else "location",
                user,
            )
            return True
        reply(db, cfg, note, message("start", selected[1]))
        return True
    if (
        telegram
        and not note.count
        and (
            (
                GUIDE_ACTION.fullmatch(text)
                or re.fullmatch(r"states?:[0-9]{1,2}", text)
                or (text.startswith(("pick:", "list:")) and ":cb-" in note.sid)
            )
            or text
            in (
                "schemes",
                "guides",
                "alerts",
                "subscribe",
                "unsubscribe",
                "latest",
                "states",
                "menu",
                "hi",
                "hello",
                "help",
                "status",
                "report",
                "photos",
                "file",
                "pin",
            )
        )
    ):
        result = telegram_menu(db, user, language, text) if language else welcome(note)
        if language and (
            text in ("report", "schemes", "guides")
            or text.startswith(("pick:", "list:", "guide:"))
        ):
            step_reply(db, cfg, note, language, *result, user=user, action=text)
            return True
        reply(db, cfg, note, *result)
        return True
    if note.count:
        if not (note.mime or "").startswith(("image/", "application/octet-stream")):
            return False
        if not language:
            body, buttons = welcome(note)
            reply(db, cfg, note, body, buttons)
            return True
        if telegram:
            pending = select_claim(db, user, note.body)
            if len(pending) != 1:
                reply(db, cfg, note, *photo_choices(pending, language))
                return True
            if note.compressed and not active_pin(db, user):
                reply(
                    db,
                    cfg,
                    note,
                    say("compressed", language),
                    choices(language, "pin", "file"),
                )
                return True
            buttons = choices(language, "status", "menu")
        body = photo(db, cfg, note, user, language)
        if telegram and body == say("missing", language) and not active_pin(db, user):
            buttons = choices(language, "pin", "file")
        if db.get(Receipt, note.sid):
            if telegram:
                claim = pending[0]
                delivered = updated_document(cfg, note, claim, user)
                buttons = [
                    [(say("track", language), "track:" + claim.id)],
                    [(say("pdf", language), "pdf:" + claim.id)],
                ] + choices(language, "status")
                notice = say("review_notice", language)
                if not delivered:
                    notice += " " + say("pdf_retry", language)
                step_reply(
                    db,
                    cfg,
                    note,
                    language,
                    body + "\n\n" + notice,
                    buttons,
                    recorded=True,
                    action="status",
                    narration=notice,
                )
                return True
            send(
                cfg,
                note.sender,
                body=body,
                buttons=buttons if telegram else None,
            )
            return True
    elif (
        location := re.fullmatch(
            r"location (-?\d+(?:\.\d+)?) (-?\d+(?:\.\d+)?)(?: (\d+(?:\.\d+)?))?",
            text,
        )
    ) and note.sender.startswith("telegram:"):
        latitude, longitude = float(location[1]), float(location[2])
        accuracy = float(location[3]) if location[3] else None
        if accuracy is not None and (accuracy <= 0 or accuracy > LIVE_MAX_ACCURACY_M):
            accuracy = None
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            return False
        db.merge(
            ChatLocation(
                farmer_id=user.id,
                latitude=latitude,
                longitude=longitude,
                accuracy_m=accuracy,
                expires=datetime.now(UTC).replace(tzinfo=None) + timedelta(minutes=30),
            )
        )
        target = db.get(PhotoTarget, user.id)
        now = datetime.now(UTC).replace(tzinfo=None)
        if target and target.expires > now and select_claim(db, user, ""):
            db.merge(
                FieldPin(
                    claim_id=target.claim_id,
                    latitude=latitude,
                    longitude=longitude,
                    accuracy_m=accuracy,
                    captured=now,
                )
            )
        draft = db.get(Conversation, user.id)
        if draft and draft.pending_field == "village":
            state = state_at(latitude, longitude)
            if state:
                save_state(db, user, state)
            step_reply(
                db,
                cfg,
                note,
                language or draft.language,
                *villages.suggest(
                    draft, latitude, longitude, language or draft.language
                ),
                user=user,
            )
            return True
        state = state_at(latitude, longitude)
        if state:
            save_state(db, user, state)
        if language:
            greet(db, cfg, note, language, "support", user)
            return True
        body, buttons = welcome(note)
    elif re.fullmatch(r"photos kv-[0-9]{4}-[0-9]{6}", text):
        options = select_claim(db, user, text)
        if not options:
            if telegram and language:
                reply(db, cfg, note, *photo_choices([], language))
                return True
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
            if language:
                body = options[0].id + "\n" + message("selected", language)
                if telegram:
                    if active_pin(db, user):
                        body = options[0].id + "\n" + say("ready", language)
                        buttons = choices(language, "status", "menu")
                    else:
                        body = options[0].id + "\n" + say("guide", language)
                        buttons = choices(language, "pin", "menu")
            else:
                welcome_body, _ = welcome(note)
                body = options[0].id + "\n" + welcome_body
    elif db.get(Conversation, user.id) and text not in (
        "login",
        "portal",
        "help",
        "menu",
        "status",
        "start",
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
        if language:
            body, buttons = message("start", language), None
        else:
            body, buttons = welcome(note)
    elif text == "status":
        rows = db.scalars(
            select(Claim)
            .where(Claim.farmer_id == user.id)
            .order_by(Claim.id.desc())
            .limit(10)
        )
        items = [f"{claim.id} · {claim.status.value}" for claim in rows]
        if items:
            body, buttons = "\n".join(items), None
        elif language:
            body, buttons = message("start", language), None
        else:
            body, buttons = welcome(note)
    else:
        return False
    if telegram and contact.language and body == message("start", contact.language):
        body, buttons = telegram_menu(db, user, contact.language, "menu")
    reply(db, cfg, note, body, buttons)
    return True
