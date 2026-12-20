import json

import pytest
from sqlalchemy.orm import Session


@pytest.mark.parametrize(
    "raw, expected",
    [
        (" PADDY ", "rice"),
        ("धान", "rice"),
        ("మొక్కజొన్న", "maize"),
        ("Corn", "maize"),
        ("कपास", "cotton"),
        ("పత్తి", "cotton"),
        ("गेहूँ", "wheat"),
        ("groundnut", "groundnut"),
        ("rice bean", "rice bean"),
        ("corn and cotton", "corn and cotton"),
        (None, None),
    ],
)
def test_crop_aliases(raw, expected):
    from app.groq import CropTurn, Fields

    facts = dict.fromkeys(Fields.model_fields) | {"crop": raw}
    assert Fields(**facts).crop == expected
    turn = CropTurn(facts=facts, correction=True, next_field="village", response="")
    assert turn.facts.crop == expected


def test_registered_village_in_draft():
    from app.claims import record
    from app.db import Conversation, Role, User, engine
    from app.geography import load
    from app.groq import Fields, Transcript

    with Session(engine) as db:
        load(db)
        user = User(username="test", role=Role.farmer, password_hash=b"unused")
        db.add(user)
        db.flush()
        note = Transcript(language="te", text="డెమో 2")
        facts = Fields(**(dict.fromkeys(Fields.model_fields) | {"village": note.text}))
        assert record(db, user, note, facts, "test") == "crop"
        draft = json.loads(db.get(Conversation, user.id).draft_json)
        assert draft["fields"]["village"] == "East Bank"
        assert draft["notes"] == [note.text]


def test_unknown_and_ambiguous_names_are_preserved():
    from app.db import Village, engine
    from app.geography import canonical_village, load, unique_village

    with Session(engine) as db:
        load(db)
        assert canonical_village(db, "river   bend") == "River Bend"
        assert canonical_village(db, "River Bend South") == "River Bend South"
        second = db.query(Village).filter_by(name="East Bank").one()
        second.name = "River Bend"
        assert unique_village(db, "River Bend") is None
        assert canonical_village(db, "డెమో 2") == "డెమో 2"
