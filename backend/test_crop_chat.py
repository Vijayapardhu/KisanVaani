import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_telegram import configure, message, update, webhook


def test_telegram_sarvam_and_backup(monkeypatch):
    from unittest.mock import Mock

    import sarvamai
    from app import whatsapp
    from app.groq import Transcript
    from pydantic import SecretStr

    api = Mock()
    request = api.return_value.speech_to_text.transcribe
    request.return_value.transcript = "వరి."
    monkeypatch.setattr(sarvamai, "SarvamAI", api)
    backup = Mock(return_value=Transcript(text="వరి", language="te"))
    monkeypatch.setattr(whatsapp, "whisper", backup)
    args = ("test", b"audio", "ogg", "te", False, SecretStr("test"))
    assert whatsapp.transcribe(*args).text == "వరి."
    assert request.call_args.kwargs["language_code"] == "te-IN"
    backup.assert_not_called()
    request.side_effect = TimeoutError()
    assert whatsapp.transcribe(*args).text == "వరి"
    backup.assert_called_once()


@pytest.mark.parametrize("reply_by_voice", [False, True])
def test_tap_and_speak_crop_steps(monkeypatch, reply_by_voice):
    from app import channel, whatsapp
    from app.db import Conversation, engine
    from app.groq import Transcript
    from app.main import app

    configure(monkeypatch)
    sent, spoken = [], []

    def post(cfg, method, data, **kwargs):
        if method == "sendMessage":
            sent.append(data)
        return {"message_id": len(sent)}

    monkeypatch.setattr(channel, "_telegram_post", post)
    monkeypatch.setattr(whatsapp, "download", lambda *_: (b"voice", "ogg"))
    monkeypatch.setattr(
        whatsapp, "transcribe", lambda *_: Transcript(language="te", text="వరి.")
    )
    monkeypatch.setattr(whatsapp, "send_voice", lambda *args: spoken.append(args) or 44)
    client = TestClient(app)

    def tap(n, data):
        query = {
            "id": str(n),
            "from": {"id": 8211},
            "data": data,
            "message": {"message_id": n, "chat": {"id": 8211, "type": "private"}},
        }
        assert (
            webhook(client, {"update_id": n, "callback_query": query}).status_code
            == 200
        )

    def first():
        return json.loads(sent[-1]["reply_markup"])["inline_keyboard"][0][0][
            "callback_data"
        ]

    tap(1, "lang:te")
    assert (
        webhook(
            client,
            update(
                message(8211, 80, location={"latitude": 13.6288, "longitude": 79.4192}),
                80,
            ),
        ).status_code
        == 200
    )
    tap(2, "act:report")
    assert "పంట" in sent[-1]["text"]
    assert (
        webhook(
            client,
            update(
                message(
                    8211,
                    3,
                    voice={"file_id": "VoiceNoteExample", "mime_type": "audio/ogg"},
                ),
                3,
            ),
        ).status_code
        == 200
    )
    damage = first()
    tap(4, damage)
    tap(5, damage)
    assert "తేదీ" in sent[-1]["text"]
    tap(6, first())
    prompts = []

    def capture(text, language, path):
        prompts.append(text)
        path.write_bytes(b"audio")

    monkeypatch.setattr("app.chat.speak", capture)
    tap(7, first())
    assert len(spoken) == 3
    assert "తిరుపతి" in prompts[-1] and "అవిలాల" in prompts[-1]
    assert "request_location" not in sent[-1]["reply_markup"]
    assert "లొకేషన్" not in sent[-1]["text"]
    assert first().startswith("village:")
    with Session(engine) as db:
        draft = db.query(Conversation).one()
        assert draft.pending_field == "village"
        fields = json.loads(draft.draft_json)["fields"]
        assert fields["crop"] == "rice" and fields["damage_type"] == "flood"
        assert fields["area_acres"] == 1
    if reply_by_voice:
        monkeypatch.setattr(
            whatsapp,
            "transcribe",
            lambda *_: Transcript(language="te", text="మా ఊరు తిరుపతి."),
        )
        assert (
            webhook(
                client,
                update(
                    message(
                        8211,
                        8,
                        voice={"file_id": "VoiceNoteExample", "mime_type": "audio/ogg"},
                    ),
                    8,
                ),
            ).status_code
            == 200
        )
    else:
        tap(8, first())
    assert "తిరుపతి" in sent[-1]["text"]
    with Session(engine) as db:
        draft = db.query(Conversation).one()
        assert draft.pending_field == "survey_no"
        assert json.loads(draft.draft_json)["fields"]["village"] == "Tirupati"


def test_localized_village_options():
    from unittest.mock import Mock

    from app import villages
    from app.claims import crop_context, record
    from app.db import Conversation
    from app.groq import Fields, Transcript

    for lang, label in (("te", "తిరుపతి"), ("hi", "तिरुपति"), ("en", "Tirupati")):
        draft = Conversation(
            draft_json='{"fields":{},"notes":[]}', pending_field="village"
        )
        _, rows = villages.suggest(draft, 13.6288, 79.4192, lang)
        assert rows[0][0][0] == label
        assert villages.selection(draft, rows[0][0][1]) == "Tirupati"
        assert villages.selection(draft, label) == "Tirupati"
        assert villages.display_name(draft, "Tirupati", lang) == label
        db = Mock()
        db.get.return_value = draft
        facts = Fields.model_validate(
            dict.fromkeys(Fields.model_fields) | {"village": "Tirupati"}
        )
        record(
            db, Mock(), Transcript(text="Tirupati", language=lang), facts, "127.0.0.1"
        )
        assert json.loads(draft.draft_json)["fields"]["village"] == "Tirupati"
        assert crop_context(draft, lang)["known"]["village"] == label
        assert crop_context(draft, lang)["recent_answers"] == [label]


def test_location_during_crop_conversation(monkeypatch):
    from app import channel, whatsapp
    from app.accounts import chat_farmer
    from app.db import ChatLocation, Claim, Conversation, engine
    from app.groq import CropTurn, Fields, Transcript
    from app.main import app
    from app.reminders import inbound

    configure(monkeypatch)
    sent = []

    def post(cfg, method, data, **kwargs):
        if method == "sendMessage":
            sent.append(data)
        return {"message_id": 100 + len(sent)}

    monkeypatch.setattr(channel, "_telegram_post", post)
    monkeypatch.setattr(whatsapp, "packet", lambda *_: None)
    monkeypatch.setattr(whatsapp, "dialogue", lambda *_: None)
    monkeypatch.setattr(whatsapp, "download", lambda *_: (b"audio", "ogg"))
    monkeypatch.setattr(
        whatsapp,
        "transcribe",
        lambda *_: Transcript(
            text="Yesterday two acres of rice flooded", language="en"
        ),
    )
    monkeypatch.setattr(
        whatsapp, "speak", lambda text, lang, path: path.write_bytes(b"voice")
    )
    monkeypatch.setattr(whatsapp, "send_voice", lambda *_: 800)
    monkeypatch.setattr(channel, "send_voice", lambda *args, **kwargs: 800)

    def extract(key, text, pending, context):
        if pending == "crop":
            values = {
                "crop": "rice",
                "area_acres": 2,
                "loss_date": date.today() - timedelta(days=1),
                "damage_type": "flood",
            }
        else:
            assert context["known"]["crop"] == "rice"
            assert context["known"]["area_acres"] == 2
            assert "village" in context["previous_question"]
            values = {"area_acres": 3}
        facts = Fields.model_validate(dict.fromkeys(Fields.model_fields) | values)
        return CropTurn(
            facts=facts,
            correction=bool(pending),
            next_field="village",
            response="Which village is your rice field in?"
            if not pending
            else "What is your survey number?",
        )

    monkeypatch.setattr(whatsapp, "extract", extract)
    client = TestClient(app)
    with Session(engine) as db:
        user = chat_farmer(db, "telegram:8111")
        inbound(db, user, "telegram:8111").language = "en"
        db.commit()
        uid = user.id

    def tell(n, **kwargs):
        assert webhook(client, update(message(8111, n, **kwargs), n)).status_code == 200
        return sent[-1]

    def tap(n, button):
        payload = {
            "update_id": n,
            "callback_query": {
                "id": "crop" + str(n),
                "from": {"id": 8111},
                "message": {"message_id": 100, "chat": {"id": 8111, "type": "private"}},
                "data": button,
            },
        }
        assert webhook(client, payload).status_code == 200
        return sent[-1]

    tell(1, text="/report")
    first = tell(2, voice={"file_id": "VoiceNoteExample", "mime_type": "audio/ogg"})
    assert "village" in first["text"] and "reply_markup" not in first
    monkeypatch.setattr(
        whatsapp,
        "dialogue",
        lambda *_: (_ for _ in ()).throw(AssertionError("wrong scheme route")),
    )
    changed = tell(
        3,
        text="Actually three acres",
        reply_to_message={
            "message_id": 800,
            "chat": {"id": 8111, "type": "private"},
            "from": {"id": 23, "is_bot": True},
            "voice": {"file_id": "VoiceReplyExample"},
        },
    )
    assert "3 acres" in changed["text"] and "survey number" not in changed["text"]
    options = tell(4, location={"latitude": 13.6288, "longitude": 79.4192})
    rows = json.loads(options["reply_markup"])["inline_keyboard"]
    assert rows[0][0]["text"] == "Tirupati"
    assert "GeoNames" in options["text"]
    with Session(engine) as db:
        draft = db.get(Conversation, uid)
        assert draft.pending_field == "village"
        assert "village" not in json.loads(draft.draft_json)["fields"]
        assert db.get(ChatLocation, uid)
    assert "land records" in tap(5, "village:000000000000:0")["text"]
    confirmed = tap(6, rows[0][0]["callback_data"])
    assert "Tirupati" in confirmed["text"] and "survey number" in confirmed["text"]
    assert json.loads(confirmed["reply_markup"])["remove_keyboard"]
    tell(7, text="42/B")
    with Session(engine) as db:
        claim = db.query(Claim).one()
        assert (
            claim.village == "Tirupati"
            and claim.area_acres == 3
            and claim.survey_no == "42/B"
        )
        assert not db.get(Conversation, uid)
        assert "13.6288" not in claim.transcript


def test_manual_village_when_offline_index_cannot_match():
    from app.db import Conversation
    from app.villages import selection, suggest

    draft = Conversation(draft_json='{"fields":{},"notes":[]}', pending_field="village")
    for lang in ("hi", "te", "en"):
        body, buttons = suggest(draft, 0, 0, lang)
        assert body and buttons is None
        assert not selection(draft, "village:000000000000:0")
