import json
import logging
import re
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from urllib.parse import parse_qsl

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session
from twilio.base.exceptions import TwilioRestException
from twilio.request_validator import RequestValidator

from . import claim_progress, farmer_steps, scheme_history, villages
from .accounts import chat_farmer
from .alerts import bind_message
from .channel import (
    SID,
    Channel,
    Incoming,
    MetaAPIError,
    download,
    send,
    send_voice,
)
from .chat import (
    handle,
    link_account,
    step_reply,
    telegram_menu,
    updated_document,
    welcome,
)
from .chat import reply as chat_reply
from .claims import crop_context, followup, new_facts, record
from .db import (
    Claim,
    Contact,
    Conversation,
    FarmerState,
    PhotoTarget,
    Receipt,
    Reminder,
    SchemeTopic,
    User,
    engine,
)
from .dialogue import dialogue
from .discovery import now
from .groq import CropTurn, Fields, Transcript, extract
from .groq import transcribe as whisper
from .messages import message
from .packet import allocate, media, packet
from .reminders import failure, inbound
from .schemes import catalog
from .speech import Language, speak
from .telegram_ui import choices, say
from .voice_schemes import reply_context

router = APIRouter()
log = logging.getLogger(__name__)
serial = Lock()


@router.api_route("/media/{filename}", methods=["GET", "HEAD"])
def file(filename: str) -> FileResponse:
    if not re.fullmatch(r"[a-f0-9]{64}\.(mp3|pdf)", filename):
        raise HTTPException(404)
    path = media / filename
    if not path.is_file() or time.time() - path.stat().st_mtime > 3600:
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "private, no-store"})


def transcribe(key, audio, extension, language, scheme=False, sarvam=None):
    if sarvam:
        try:
            from sarvamai import SarvamAI

            result = SarvamAI(
                api_subscription_key=sarvam.get_secret_value()
            ).speech_to_text.transcribe(
                file=("voice." + extension, audio),
                model="saaras:v4",
                mode="transcribe",
                language_code=f"{language}-IN" if language else "unknown",
                request_options={"timeout_in_seconds": 15, "max_retries": 0},
            )
            text = result.transcript.strip()
            if any(c.isalnum() for c in text):
                return Transcript(
                    text=text, language=language or result.language_code.split("-")[0]
                )
        except Exception as exc:  # noqa: BLE001 - provider errors must not expose audio or keys
            log.warning("Sarvam unavailable (%s), using Whisper", type(exc).__name__)
    return whisper(key, audio, extension, language, scheme)


def spoken_step(db, cfg, incoming, user, lang, text, pending):
    words = text.casefold().strip(" .!?।")
    if claim_progress.requested(words):
        body, rows = claim_progress.history(db, user, lang)
        step_reply(
            db,
            cfg,
            incoming,
            lang,
            body,
            rows,
            action="status",
            narration=claim_progress.narration(body, lang),
        )
        return True
    if words in (
        "schemes",
        "government schemes",
        "govt schemes",
        "ప్రభుత్వ పథకాలు",
        "పథకాలు",
        "सरकारी योजनाएं",
        "सरकारी योजनाएँ",
    ):
        action = "schemes"
    elif words in (
        "report damage",
        "crop loss",
        "పంట నష్టం",
        "ఫసల్ నష్టం",
        "फसल का नुकसान",
    ):
        action = "report"
    else:
        saved = db.get(FarmerState, user.id)
        if not saved:
            return False
        history = scheme_history.read(db, user.id, saved.state)
        items = history[-1].get("list", []) if history else []
        key = next(
            (item["id"] for item in items if words == item["title"].casefold()), ""
        )
        if not key and not (pending and words.isdigit()) and len(words.split()) <= 2:
            key = scheme_history.ordinal(words, items)
        active, _ = scheme_history.focus(history)
        topic = next(
            (
                t
                for t in ("benefits", "who", "docs", "apply")
                if words == say(t, lang).casefold()
            ),
            None,
        )
        if key and not key.startswith("notice:"):
            action = "pick:" + key
        elif (
            topic
            and active
            and (active in catalog(saved.state) or active.startswith("m"))
        ):
            action = f"guide:{active}:{topic}"
        else:
            return False
    step_reply(
        db,
        cfg,
        incoming,
        lang,
        *telegram_menu(db, user, lang, action),
        user=user,
        action=action,
    )
    return True


def clarify(db, cfg, incoming, lang, *, unheard=False):
    line = say("voice_retry" if unheard else "clarify", lang)
    chat_reply(db, cfg, incoming, line)
    if incoming.count:
        try:
            with TemporaryDirectory() as folder:
                path = Path(folder) / "clarify.mp3"
                speak(line, lang, path)
                send_voice(cfg, incoming.sender, path.read_bytes())
        except Exception as exc:  # noqa: BLE001 - text already delivered
            log.warning("Clarification audio unavailable (%s)", type(exc).__name__)


def respond(cfg: Channel, incoming: Incoming, ip: str, db: Session, user: User) -> None:
    sender = incoming.sender
    draft = db.get(Conversation, user.id)
    status = re.fullmatch(
        r"status\s+(KV-\d{4}-\d{6})", incoming.body.strip(), re.IGNORECASE
    )
    if not incoming.count and status:
        claim = db.scalar(
            select(Claim).where(
                Claim.id == status[1].upper(), Claim.farmer_id == user.id
            )
        )
        send(
            cfg,
            sender,
            body=f"{claim.id} {claim.status.value}" if claim else "Claim not found",
        )
        return

    key = cfg.groq_api_key.get_secret_value()
    contact = db.get_one(Contact, user.id)
    telegram = sender.startswith("telegram:")
    pending = draft.pending_field if draft else None
    crop_reply = bool(
        telegram
        and draft
        and incoming.reply_id
        and incoming.reply_id in json.loads(draft.draft_json).get("crop_messages", [])
    )
    survey = (
        telegram
        and pending == "survey_no"
        and not incoming.count
        and not incoming.reply_id
        and re.fullmatch(
            r"\d{1,6}(?:[/-][\w]{1,6}){0,3}[a-zA-Z]?", incoming.body.strip()
        )
    )
    chosen = (
        villages.selection(draft, incoming.body)
        if telegram and not incoming.count
        else None
    )
    picked = (
        farmer_steps.crop_answer(draft, incoming.body)
        if telegram and not incoming.count
        else None
    )
    if picked:
        note = Transcript(text=picked, language=draft.language)
    elif chosen or survey:
        note = Transcript(text=chosen or incoming.body.strip(), language=draft.language)
    elif incoming.count:
        try:
            audio, extension = download(cfg, incoming)
        except ValueError:
            if telegram:
                if contact.language:
                    chat_reply(
                        db,
                        cfg,
                        incoming,
                        say("upload", contact.language),
                        choices(contact.language, "report", "file"),
                    )
                else:
                    chat_reply(db, cfg, incoming, *welcome(incoming))
                return
            send(
                cfg,
                sender,
                body=message("invalid", draft.language)
                if draft
                else "\n".join(message("invalid", lang) for lang in ("en", "hi", "te")),
            )
            return
        prior = db.get(SchemeTopic, user.id) if telegram else None
        scheme_hint = not crop_reply and bool(
            incoming.reply_voice
            or incoming.reply_text.startswith(("🌾", "🧪"))
            or (prior and prior.expires > now() and not draft)
        )
        try:
            note = transcribe(
                key,
                audio,
                extension,
                contact.language
                if telegram and contact.language
                else (draft.language if draft else contact.language),
                scheme_hint,
                cfg.sarvam_api_key if telegram else None,
            )
        except Exception as exc:
            if not telegram:
                raise
            log.warning("Transcription unavailable (%s)", type(exc).__name__)
            lang = contact.language or "en"
            if draft and pending and not scheme_hint:
                step_reply(
                    db,
                    cfg,
                    incoming,
                    lang,
                    *telegram_menu(db, user, lang, "report"),
                    user=user,
                )
                return
            clarify(db, cfg, incoming, lang, unheard=True)
            return
        if telegram:
            lang = contact.language or note.language
            if not note.uncertain and claim_progress.requested(note.text):
                spoken_step(db, cfg, incoming, user, lang, note.text, pending)
                return
            if note.uncertain and pending and not scheme_hint:
                step_reply(
                    db,
                    cfg,
                    incoming,
                    lang,
                    *telegram_menu(db, user, lang, "report"),
                    user=user,
                )
                return
            if not note.uncertain and (not incoming.reply_id or crop_reply):
                picked = farmer_steps.crop_answer(draft, note.text)
                chosen = villages.selection(draft, note.text.strip(" .!।?"))
                if (
                    not picked
                    and not chosen
                    and not crop_reply
                    and spoken_step(db, cfg, incoming, user, lang, note.text, pending)
                ):
                    return

            def read_old_voice():
                # Only older bot voice messages lack the stored Telegram message ID.
                original = incoming.model_copy(
                    update={
                        "url": incoming.reply_voice,
                        "mime": incoming.reply_mime or "audio/ogg",
                    }
                )
                try:
                    data, ext = download(cfg, original)
                    return transcribe(
                        key, data, ext, lang, True, cfg.sarvam_api_key
                    ).text
                except Exception as exc:  # noqa: BLE001
                    log.warning(
                        "Old voice could not be identified (%s)", type(exc).__name__
                    )
                    return ""

            context = (
                None
                if crop_reply
                else reply_context(db, user, incoming, read_old_voice)
            )
            before = db.get(SchemeTopic, user.id)
            previous_expiry = before.expires if before else None
            response = (
                None
                if crop_reply or picked or chosen
                else dialogue(
                    db,
                    user,
                    lang,
                    note,
                    context,
                    key,
                    draft.pending_field if draft else None,
                )
            )
            if response:
                contact.language = lang
                body, rows, spoken = response
                message_id = chat_reply(db, cfg, incoming, body, rows)
                current = db.get(SchemeTopic, user.id)
                linked = current and current.expires != previous_expiry
                if linked:
                    bind_message(db, user.id, message_id, current.state, current.scheme)
                    db.commit()
                try:
                    with TemporaryDirectory() as folder:
                        path = Path(folder) / "scheme.mp3"
                        speak(spoken.replace("🌾", "").strip(), lang, path)
                        voice_id = send_voice(cfg, sender, path.read_bytes())
                        if linked:
                            bind_message(
                                db, user.id, voice_id, current.state, current.scheme
                            )
                            db.commit()
                except Exception as exc:  # noqa: BLE001 - text was delivered already
                    log.warning("Scheme voice unavailable (%s)", type(exc).__name__)
                return
    elif telegram and contact.language and incoming.body.strip():
        note = Transcript(text=incoming.body.strip(), language=contact.language)
        context = None if crop_reply else reply_context(db, user, incoming, lambda: "")
        before = db.get(SchemeTopic, user.id)
        previous_expiry = before.expires if before else None
        response = (
            None
            if crop_reply
            else dialogue(
                db,
                user,
                contact.language,
                note,
                context,
                key,
                draft.pending_field if draft else None,
            )
        )
        if response:
            message_id = chat_reply(db, cfg, incoming, *response[:2])
            current = db.get(SchemeTopic, user.id)
            if current and current.expires != previous_expiry:
                bind_message(db, user.id, message_id, current.state, current.scheme)
                db.commit()
            return
    elif draft and incoming.body.strip():
        note = Transcript(text=incoming.body.strip(), language=draft.language)
    elif telegram:
        if contact.language:
            chat_reply(
                db, cfg, incoming, *telegram_menu(db, user, contact.language, "menu")
            )
        else:
            chat_reply(db, cfg, incoming, *welcome(incoming))
        return
    else:
        send(
            cfg,
            sender,
            body="\n".join(message("invalid", lang) for lang in ("en", "hi", "te")),
        )
        return

    language: Language = (
        draft.language if draft else (contact.language or note.language)
    )
    contact.language = language
    if telegram and note.uncertain:
        clarify(db, cfg, incoming, language, unheard=True)
        return
    context_data = crop_context(draft, language) if telegram else None
    if chosen or survey or picked:
        turn = Fields.model_validate(
            dict.fromkeys(Fields.model_fields)
            | {pending: picked or chosen or note.text}
        )
    elif telegram:
        turn = extract(key, note.text, pending, context_data)
    else:
        turn = extract(key, note.text, pending)
    facts = new_facts(turn, context_data)
    if telegram and not draft and not facts.model_dump(exclude_none=True):
        clarify(db, cfg, incoming, language)
        return
    village_label = villages.display_name(draft, chosen, language) if chosen else None
    result = record(db, user, note, facts, ip)
    prompt = message(result if isinstance(result, str) else "complete", language)
    if telegram and isinstance(result, str):
        prompt = followup(turn, result, language, prompt)
        if (
            result == "survey_no"
            and pending == "survey_no"
            and not facts.model_dump(exclude_none=True)
        ):
            prompt = say("survey_explain", language)
        if (
            isinstance(turn, CropTurn)
            and turn.correction
            and facts.area_acres
            and prompt == message(result, language)
        ):
            prompt = (
                say("area_updated", language).format(area=f"{facts.area_acres:g}")
                + " "
                + prompt
            )
        if village_label:
            prompt = (
                say("village_saved", language).format(village=village_label)
                + " "
                + prompt
            )
        active = db.get_one(Conversation, user.id)
        if result == "village":
            question, rows = telegram_menu(db, user, language, "report")
            prompt = question
            if isinstance(turn, CropTurn) and turn.correction and facts.area_acres:
                prompt = (
                    say("area_updated", language).format(area=f"{facts.area_acres:g}")
                    + " "
                    + question
                )
            state = json.loads(active.draft_json)
            state["question"] = prompt.split("\n\n")[0]
            active.draft_json = json.dumps(state)
            step_reply(db, cfg, incoming, language, prompt, rows, user=user)
            return
        state = json.loads(active.draft_json)
        state["question"] = prompt
        active.draft_json = json.dumps(state)
    reply = prompt
    buttons = choices(language, "menu", "status") if telegram else None
    if isinstance(turn, CropTurn):
        buttons = None
    if telegram and isinstance(result, str):
        buttons = farmer_steps.crop_buttons(db.get_one(Conversation, user.id), language)
    if telegram and pending == "village" and not buttons:
        buttons = [[("", "remove_keyboard")]]
    pdf = None
    if isinstance(result, Claim):
        previous = db.get(PhotoTarget, user.id)
        if previous:
            db.delete(previous)
        if not telegram:
            pdf = allocate(".pdf")
            from .farmer_info import load

            profile = load(db, user.id)
            phone = profile.phone if profile else sender.removeprefix("whatsapp:")
            packet(result, profile.name if profile else None, pdf, phone)
        reply = f"{result.id}\n{prompt}\nstatus {result.id}"
        if telegram:
            prompt = say("done", language)
            reply = f"{prompt}\n{result.id}"
            buttons = [
                [
                    (say("photos", language), "photos:" + result.id),
                    (say("status", language), "act:status"),
                ]
            ]
            from .farmer_info import load as load_profile

            if not load_profile(db, user.id):
                prompt = say("contact_prompt", language)
                reply = f"{result.id}\n{prompt}"
                buttons = [[(say("share_contact", language), "request_contact")]]
    audio_path = None
    if not telegram:
        audio_path = allocate(".mp3")
        speak(prompt, language, audio_path)
    db.add(Receipt(sid=incoming.sid))
    db.commit()
    if telegram:
        ids = [send(cfg, sender, body=reply, buttons=buttons)]
        if prompt:
            try:
                with TemporaryDirectory() as folder:
                    path = Path(folder) / "crop.mp3"
                    speak(prompt, language, path)
                    ids.append(send_voice(cfg, sender, path.read_bytes()))
            except Exception as exc:  # noqa: BLE001
                log.warning("Crop voice unavailable (%s)", type(exc).__name__)
        if isinstance(result, str):
            active = db.get_one(Conversation, user.id)
            state = json.loads(active.draft_json)
            state["crop_messages"] = (
                state.get("crop_messages", [])
                + [int(i) for i in ids if str(i).isdigit()]
            )[-12:]
            active.draft_json = json.dumps(state)
            db.commit()
    else:
        send(cfg, sender, body=reply)
    if telegram and isinstance(result, Claim):
        if not updated_document(cfg, incoming, result, user, photos_received=False):
            send(
                cfg,
                sender,
                body=say("pdf_retry", language),
                buttons=[[(say("pdf", language), "pdf:" + result.id)]],
            )
    if pdf:
        send(cfg, sender, media=f"{cfg.public_base_url}/media/{pdf.name}")
    if audio_path:
        send(cfg, sender, media=f"{cfg.public_base_url}/media/{audio_path.name}")


def process(cfg: Channel, incoming: Incoming, ip: str) -> None:
    # Single sandbox worker serializes draft updates and annual sequence allocation.
    with serial, Session(engine) as db:
        try:
            if db.get(Receipt, incoming.sid):
                return
            if not incoming.count and incoming.body.strip().lower().startswith(
                "connect "
            ):
                link_account(db, cfg, incoming)
                return
            user = chat_farmer(db, incoming.sender)
            inbound(db, user, incoming.sender)
            if handle(db, cfg, incoming, user):
                return
            respond(cfg, incoming, ip, db, user)
        except Exception as exc:
            db.rollback()
            if isinstance(exc, TwilioRestException) and exc.code == 21654:
                log.error(
                    "Twilio 21654: this sender requires a ContentSid. "
                    "Trial templates cannot deliver custom KisanVaani replies."
                )
                return
            if isinstance(exc, MetaAPIError):
                log.error("Meta Cloud API rejected the message (code %s)", exc.code)
                return
            log.exception(
                "WhatsApp processing or delivery failed (%s)", type(exc).__name__
            )
            if not db.get(Receipt, incoming.sid):
                try:
                    send(
                        cfg,
                        incoming.sender,
                        body="\n".join(
                            message("retry", lang) for lang in ("en", "hi", "te")
                        ),
                    )
                except Exception as error:
                    log.error("Error notification failed (%s)", type(error).__name__)


async def signed(request: Request, path: str) -> tuple[Channel, dict[str, str]]:
    signature = request.headers.get("x-twilio-signature")
    if (
        not signature
        or request.headers.get("content-type", "").split(";")[0]
        != "application/x-www-form-urlencoded"
    ):
        raise HTTPException(403)
    try:
        cfg = Channel()
    except ValidationError as error:
        log.error("Missing or invalid WhatsApp configuration")
        raise HTTPException(403) from error
    if not cfg.twilio_auth_token:
        raise HTTPException(403)
    raw = bytearray()
    async for block in request.stream():
        if len(raw) + len(block) > 65536:
            raise HTTPException(413)
        raw.extend(block)
    try:
        pairs = parse_qsl(
            raw.decode(),
            keep_blank_values=True,
            strict_parsing=True,
            max_num_fields=100,
        )
    except ValueError as error:
        raise HTTPException(403) from error
    form = dict(pairs)
    validator = RequestValidator(cfg.twilio_auth_token.get_secret_value())
    if (
        len(form) != len(pairs)
        or request.url.query
        or not validator.validate(cfg.public_base_url + path, form, signature)
    ):
        raise HTTPException(403)
    return cfg, form


@router.post("/webhook/whatsapp")
async def webhook(request: Request, tasks: BackgroundTasks) -> Response:
    cfg, form = await signed(request, "/webhook/whatsapp")
    try:
        incoming = Incoming.model_validate(form)
    except ValidationError as error:
        raise HTTPException(422, "Invalid WhatsApp form") from error
    if incoming.recipient != cfg.twilio_whatsapp_number or not request.client:
        raise HTTPException(403)
    if cfg.twilio_inbound_only:
        logging.getLogger("uvicorn.error").info(
            "WhatsApp trial received signed message: text=%s media_count=%d",
            bool(incoming.body),
            incoming.count,
        )
        return Response(status_code=204, media_type="text/plain")
    tasks.add_task(process, cfg, incoming, request.client.host)
    return Response("<Response/>", media_type="application/xml")


class Delivery(BaseModel):
    sid: SID = Field(alias="MessageSid")
    status: str = Field(alias="MessageStatus", max_length=32)
    code: int | None = Field(None, alias="ErrorCode", ge=0)


@router.post("/webhook/reminder")
async def delivery(request: Request) -> Response:
    _, form = await signed(request, "/webhook/reminder")
    try:
        event = Delivery.model_validate(form)
    except ValidationError as error:
        raise HTTPException(422, "Invalid delivery update") from error
    with Session(engine) as db:
        attempt = db.scalar(select(Reminder).where(Reminder.sid == event.sid))
        if event.status in ("failed", "undelivered"):
            reason = failure(event.code)
            if attempt:
                attempt.outcome = reason
        elif attempt and event.status in ("delivered", "read"):
            attempt.outcome = "delivered"
        db.commit()
    return Response(status_code=204)
