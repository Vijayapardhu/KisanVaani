import json
import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import (
    Audit,
    ChatLocation,
    Claim,
    Conversation,
    FieldPin,
    Status,
    Transition,
    User,
    VaaNotification,
)
from .scope import village_routes
from .groq import IST, CropTurn, Fields, Transcript


def crop_context(draft, lang):
    state = json.loads(draft.draft_json) if draft else {}
    known = dict(state.get("fields", {}))
    if label := state.get("village_display", {}).get(lang):
        known["village"] = label
    if "survey_no" in known:
        known["survey_no"] = "already provided"
    return {
        "language": {"en": "English", "te": "Telugu", "hi": "Hindi"}[lang],
        "known": known,
        "previous_question": state.get("question", ""),
        "recent_answers": [
            re.sub(r"\d{7,}", "[private]", s[:320]) for s in state.get("notes", [])[-4:]
        ],
    }


def new_facts(turn, context):
    if not isinstance(turn, CropTurn):
        return turn
    # Only an explicit correction can overwrite an earlier answer.
    blocked = context["known"] if not turn.correction else {}
    return turn.facts.model_copy(update={name: None for name in blocked})


def followup(turn, field, lang, default):
    if not isinstance(turn, CropTurn) or turn.next_field != field:
        return default
    line = turn.response.strip()
    if field == "village" and (
        not re.search(r"village|गाँव|गांव|గ్రామ|ఊర|ఊళ", line, re.IGNORECASE)
        or re.search(r"survey|सर्वे|సర్వే", line, re.IGNORECASE)
    ):
        return default
    if field == "survey_no" and not re.search(
        r"survey|सर्वे|ఖస్రా|खसरा|సర్వే", line, re.IGNORECASE
    ):
        return default
    if (
        line.count("?") > 1
        or not 5 <= len(line) <= 240
        or not re.search({"te": "[ఀ-౿]", "hi": "[ऀ-ॿ]", "en": "[a-zA-Z]"}[lang], line)
    ):
        return default
    if re.search(
        r"https?:|www\.|@|\d{7,}|\b(?:otp|aadhaar|bank account)\b", line, re.IGNORECASE
    ):
        return default
    return line


def record(
    db: Session, user: User, note: Transcript, facts: Fields, ip: str
) -> Claim | str:
    draft = db.get(Conversation, user.id)
    if draft is None:
        draft = Conversation(
            farmer_id=user.id,
            language=note.language,
            draft_json='{"fields": {}, "notes": []}',
        )

    state = json.loads(draft.draft_json)
    if facts.village:
        from .geography import canonical_village

        options = state.pop("village_options", {})
        state.pop("village_display", None)
        if options.get("labels") and facts.village in options["names"]:
            label = options["labels"][options["names"].index(facts.village)]
            state["village_display"] = {options["language"]: label}
            if note.text == facts.village and note.language == options["language"]:
                note = note.model_copy(update={"text": label})
        else:
            village = canonical_village(db, facts.village)
            facts = Fields.model_validate({**facts.model_dump(), "village": village})
    state["notes"].append(note.text)
    state["fields"].update(facts.model_dump(mode="json", exclude_none=True))
    for key in Fields.model_fields:
        if key not in state["fields"]:
            draft.pending_field = key
            draft.draft_json = json.dumps(state)
            db.add(draft)
            return key

    year = datetime.now(IST).year
    prefix = f"KV-{year}-"
    last = db.scalar(
        select(Claim.id)
        .where(Claim.id.startswith(prefix))
        .order_by(Claim.id.desc())
        .limit(1)
    )
    seq = int(last[-6:]) + 1 if last else 1
    if seq > 999999:
        raise OverflowError("Claim sequence exhausted")
    claim = Claim(
        id=f"{prefix}{seq:06}",
        farmer_id=user.id,
        status=Status.submitted,
        transcript="\n".join(state["notes"]),
        **Fields.model_validate(state["fields"]).model_dump(),
    )
    db.add(claim)
    db.flush()
    pin = db.get(ChatLocation, user.id)
    if pin and pin.expires > datetime.now(UTC).replace(tzinfo=None):
        db.add(
            FieldPin(
                claim_id=claim.id,
                latitude=pin.latitude,
                longitude=pin.longitude,
                accuracy_m=pin.accuracy_m,
                captured=pin.expires - timedelta(minutes=30),
            )
        )
    from .mao import log_event
    log_event(db,claim,user,claim.status,from_status="")
    db.add(Transition(claim_id=claim.id, actor_id=user.id, status=claim.status))
    route = village_routes(db, {claim.village_key}).get(claim.village_key)
    vaas = []
    from .geography import assign_geography
    mapped=assign_geography(db,claim,ip)
    if route and (not mapped or route[0]==claim.mandal_lgd):
        claim.mandal_lgd, vaas = route
        if len(vaas) == 1:
            claim.assigned_vaa_id = vaas[0]
    from .notify import notify_vaas
    notify_vaas(db,claim,"new_claim",claim.id)
    for vaa_id in vaas:
        db.add(
            VaaNotification(
                user_id=vaa_id,
                claim_id=claim.id,
                kind="new",
                body=claim.id,
            )
        )
    db.add(
        Audit(
            user_id=user.id,
            role=user.role,
            action="claim_create",
            claim_id=claim.id,
            target=claim.id,
            ip=ip,
        )
    )
    if draft in db:
        db.delete(draft)
    return claim
