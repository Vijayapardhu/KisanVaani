from types import SimpleNamespace
from unittest.mock import Mock

from sqlalchemy.orm import Session


def test_manual_notification(monkeypatch):
    import send_scheme as cmd
    from app.db import Contact, FarmerState, Role, SchemeSubscription, User, engine
    from app.discovery import now

    address = "telegram:12345"
    with Session(engine) as db:
        user = User(
            username="recipient",
            role=Role.farmer,
            password_hash=b"x",
            phone=cmd.identity(address),
        )
        db.add(user)
        db.flush()
        uid = user.id
        db.add(Contact(farmer_id=uid, last_inbound=now(), language="te"))
        db.add(FarmerState(farmer_id=uid, state="Andhra Pradesh"))
        db.add(
            SchemeSubscription(
                farmer_id=uid,
                since=now(),
                encrypted_address=cmd.cipher().encrypt(address.encode()),
            )
        )
        db.commit()
    text = Mock(return_value=101)
    voice = Mock(return_value=102)
    monkeypatch.setattr(
        cmd, "Channel", lambda: SimpleNamespace(telegram_bot_token=True)
    )
    monkeypatch.setattr(cmd.alerts, "send", text)
    monkeypatch.setattr(cmd.alerts, "send_voice", voice)
    monkeypatch.setattr(cmd.alerts, "voice_audio", lambda body, lang: b"audio")
    args = SimpleNamespace(
        scheme="kisan", campaign="test", state=None, language=None, send=False
    )
    assert cmd.run(args) == 0
    text.assert_not_called()
    args.send = True
    args.state = "Bihar"
    cmd.run(args)
    text.assert_not_called()
    args.state = None
    assert cmd.run(args) == 0
    assert cmd.run(args) == 0
    text.assert_called_once()
    voice.assert_called_once()
    assert "guide:kisan:benefits" in str(text.call_args.kwargs["buttons"])
    assert cmd.say("apply", "te") in text.call_args.kwargs["body"]
    with Session(engine) as db:
        db.delete(db.get_one(SchemeSubscription, uid))
        db.commit()
    args.campaign = "second"
    cmd.run(args)
    text.assert_called_once()
