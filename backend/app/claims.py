import json
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Audit, Claim, Conversation, Status, Transition, User
from .groq import IST, Fields, Transcript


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
    db.add(Transition(claim_id=claim.id, actor_id=user.id, status=claim.status))
    db.add(
        Audit(
            user_id=user.id,
            role=user.role,
            action="claim_create",
            target=claim.id,
            ip=ip,
        )
    )
    if draft in db:
        db.delete(draft)
    return claim
