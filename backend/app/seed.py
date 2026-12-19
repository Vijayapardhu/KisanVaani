import os
import bcrypt
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Base, Role, User, engine, migrate


def seed() -> None:
    Base.metadata.create_all(engine)
    migrate()
    with Session(engine) as db:
        for role in Role:
            password = os.environ[f"{role.name.upper()}_PASSWORD"].encode()
            if not 12 <= len(password) <= 72:
                raise ValueError(f"{role} password must be 12–72 bytes")
            user = db.scalar(select(User).where(User.username == role.value))
            if user is None:
                digest = bcrypt.hashpw(password, bcrypt.gensalt())
                db.add(User(username=role.value, role=role, password_hash=digest))
            elif not bcrypt.checkpw(password, user.password_hash):
                raise ValueError(f"{role} password differs from the seeded database")
        db.commit()


if __name__ == "__main__":
    seed()
