from getpass import getpass

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .channel import Address, identity
from .db import Role, User, engine


def link() -> None:
    username = input("Demo farmer username: ")
    address = getpass("Sender address (whatsapp:+... or telegram:<chat_id>): ")
    try:
        TypeAdapter(Address).validate_python(address)
    except ValidationError:
        raise ValueError("Invalid address") from None
    with Session(engine) as db:
        user = db.scalars(
            select(User).where(User.username == username, User.role == Role.farmer)
        ).one()
        if user.phone and user.phone != identity(address):
            raise ValueError("Already linked to another sender")
        user.phone = identity(address)
        db.commit()


if __name__ == "__main__":
    link()
