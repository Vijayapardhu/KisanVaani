from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .speech import Language

IST = ZoneInfo("Asia/Kolkata")
API = "https://api.groq.com/openai/v1"

# Match whole extracted values only. Never infer a crop from a mention in a note.
CROP_NAMES = {
    alias: name
    for name, aliases in {
        "rice": ("paddy", "paddy rice", "धान", "चावल", "వరి", "vari", "dhan"),
        "maize": ("corn", "मक्का", "मकई", "మొక్కజొన్న", "makka", "mokkajonna"),
        "cotton": ("कपास", "పత్తి", "kapas", "patti"),
        "wheat": ("गेहूँ", "गेहूं", "గోధుమ", "gehun"),
        "groundnut": ("peanut", "मूंगफली", "వేరుశెనగ"),
        "sorghum": ("jowar", "ज्वार", "జొన్న"),
    }.items()
    for alias in (name, *aliases)
}


class Fields(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    crop: str | None = Field(min_length=1, max_length=40)
    damage_type: Literal["flood", "drought", "pest", "hail/lodging"] | None
    loss_date: date | None
    area_acres: float | None = Field(gt=0, le=100000, allow_inf_nan=False)
    village: str | None = Field(min_length=1, max_length=60)
    survey_no: str | None = Field(min_length=1, max_length=25)

    @field_validator("crop")
    @classmethod
    def canonical_crop(cls, value: str | None) -> str | None:
        return CROP_NAMES.get(value.casefold(), value) if value else None

    @field_validator("loss_date")
    @classmethod
    def past(cls, value: date | None) -> date | None:
        if value and value > datetime.now(IST).date():
            raise ValueError("Loss date cannot be in the future")
        return value

    @field_validator("crop", "village", "survey_no")
    @classmethod
    def safe(cls, value: str | None) -> str | None:
        if value and (not value.isprintable() or sum(c.isdigit() for c in value) >= 10):
            raise ValueError("Invalid field or personal identifier")
        return value


class Transcript(BaseModel):
    alternate: str | None = Field(default=None, exclude=True)
    uncertain: bool = Field(default=False, exclude=True)
    text: str = Field(min_length=1, max_length=4000)
    language: Language

    @field_validator("language", mode="before")
    @classmethod
    def normalize(cls, value: str) -> str:
        return {"telugu": "te", "hindi": "hi", "english": "en"}.get(
            value.lower(), value.lower()
        )


# Whisper uses examples of natural speech as a prefix, not instructions.
SCHEME_PROMPTS = {
    "en": "Which farmers qualify for this scheme? How do I apply, and what documents do I need? PM Kisan, Rythu Bharosa, Annadata Sukhibhava.",
    "hi": "इस योजना का लाभ किसे मिलेगा? आवेदन कैसे करें? क्या कागज़ चाहिए? पीएम किसान, फसल बीमा, पात्रता और सब्सिडी।",
    "te": "ఈ పథకానికి నేను ఎలా దరఖాస్తు చేయాలి? నాకు అర్హత ఉందా? ఏ పత్రాలు కావాలి? అన్నదాత సుఖీభవ, రైతు భరోసా, పీఎం కిసాన్, సబ్సిడీ.",
}
TRANSCRIBE_PROMPTS = {
    "en": "My village, survey number, acres, rice, maize, wheat, cotton, flood, drought, hail and pests. What help can I get for my crop?",
    "hi": "गाँव, सर्वे नंबर, एकड़, धान, गेहूँ, कपास, बाढ़, सूखा, फसल नुकसान। किसानों के लिए कौन सी नई योजनाएँ हैं?",
    "te": "గ్రామం, సర్వే నంబర్, ఎకరాలు, వరి, పత్తి, మొక్కజొన్న, వరద, కరువు, పంట నష్టం. రైతులకు కొత్త పథకాలు ఏమున్నాయి?",
}


def transcribe(
    key: str,
    audio: bytes,
    extension: str,
    language: Language | None = None,
    scheme: bool = False,
) -> Transcript:
    def decode(hint):
        data = {
            "model": "whisper-large-v3",
            "response_format": "verbose_json",
            "temperature": "0",
        }
        if hint:
            data.update(
                language=hint,
                prompt=(SCHEME_PROMPTS if scheme else TRANSCRIBE_PROMPTS)[hint],
            )
        response = httpx.post(
            API + "/audio/transcriptions",
            headers={"Authorization": "Bearer " + key},
            timeout=30,
            files={"file": ("note." + extension, audio)},
            data=data,
        )
        response.raise_for_status()
        result = response.json()
        segments = result.get("segments") or []
        if segments and all(seg.get("no_speech_prob", 0) > 0.85 for seg in segments):
            raise ValueError("No clear speech")
        note = Transcript.model_validate(result)
        note.uncertain = any(
            seg.get("avg_logprob", 0) < -0.85 or seg.get("compression_ratio", 0) > 2.4
            for seg in segments
        )
        return note

    first = decode(language)
    if language and first.uncertain:
        try:
            other = decode(None)
        except (ValueError, httpx.HTTPError):
            return first
        if other.text.strip() != first.text.strip():
            first.alternate = other.text
        elif not other.uncertain:
            first.uncertain = False
    return first


class CropTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    facts: Fields
    correction: bool
    next_field: Literal[
        "crop",
        "damage_type",
        "loss_date",
        "area_acres",
        "village",
        "survey_no",
        "complete",
    ]
    response: str
