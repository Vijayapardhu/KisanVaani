"""Small, localized choices for one Telegram question at a time."""

import json
import re
import secrets
from datetime import datetime, timedelta

from .groq import IST
from .telegram_ui import say


def local(lang, en, hi, te):
    return {"en": en, "hi": hi, "te": te}[lang]


OPTIONS = {
    "crop": [
        ("rice", "Rice", "धान", "వరి"),
        ("cotton", "Cotton", "कपास", "పత్తి"),
        ("maize", "Maize", "मक्का", "మొక్కజొన్న"),
        ("wheat", "Wheat", "गेहूँ", "గోధుమ"),
    ],
    "damage_type": [
        ("flood", "Flood", "बाढ़", "వరద"),
        ("drought", "Drought", "सूखा", "కరువు"),
        ("pest", "Pests", "कीड़े", "పురుగులు"),
        ("hail/lodging", "Hail / fallen crop", "ओले / फसल गिरना", "వడగళ్లు / పంట పడటం"),
    ],
    "area_acres": [
        (
            str(n),
            f"{n} acre" + ("s" if n > 1 else ""),
            f"{n} एकड़",
            f"{n} ఎకరం" if n == 1 else f"{n} ఎకరాలు",
        )
        for n in (1, 2, 3, 5)
    ],
}


def options(field):
    if field == "loss_date":
        today = datetime.now(IST).date()
        return [
            (today.isoformat(), "Today", "आज", "ఈ రోజు"),
            ((today - timedelta(days=1)).isoformat(), "Yesterday", "कल", "నిన్న"),
        ]
    return OPTIONS.get(field, [])


def crop_buttons(draft, lang):
    field = draft.pending_field
    state = json.loads(draft.draft_json)
    state.pop("crop_options", None)
    rows = None
    if items := options(field):
        token = secrets.token_hex(6)
        state["crop_options"] = {
            "field": field,
            "token": token,
            "values": [i[0] for i in items],
        }
        buttons = [
            (local(lang, *labels), f"crop:{token}:{idx}")
            for idx, (_, *labels) in enumerate(items)
        ]
        rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    draft.draft_json = json.dumps(state)
    return rows


def crop_answer(draft, text):
    if not draft or not draft.pending_field:
        return None
    field = draft.pending_field
    if match := re.fullmatch(r"crop:([a-f0-9]{12}):([0-4])", text):
        saved = json.loads(draft.draft_json).get("crop_options", {})
        if (
            saved.get("field") == field
            and saved.get("token") == match[1]
            and int(match[2]) < len(saved["values"])
        ):
            return saved["values"][int(match[2])]
        return None
    words = text.casefold().strip(" .!।?")
    for value, *labels in options(field):
        if words in [label.casefold() for label in labels] or words == value:
            return value
    return None


def topic_question(lang, title):
    return (
        title
        + "\n"
        + local(
            lang,
            "What would you like to know?",
            "आप क्या जानना चाहते हैं?",
            "ఏం తెలుసుకోవాలనుకుంటున్నారు?",
        )
    )


def topic_buttons(lang, key, skip=None):
    return [
        [(say(topic, lang), f"guide:{key}:{topic}")]
        for topic in ("benefits", "who", "docs", "apply")
        if topic != skip
    ]
