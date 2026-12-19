import os
import bcrypt
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Base, Role, User, engine, migrate


def seed(*, local_demo: bool = False) -> None:
    minimum = 8 if local_demo else 12
    Base.metadata.create_all(engine)
    migrate()
    with Session(engine) as db:
        required = {Role.farmer, Role.officer, Role.admin}
        for role in Role:
            env_name = f"{role.name.upper()}_PASSWORD"
            raw = os.environ.get(env_name)
            if not raw:
                if role in required:
                    raise KeyError(env_name)
                continue
            password = raw.encode()
            if not minimum <= len(password) <= 72:
                raise ValueError(f"{role} password must be {minimum}-72 bytes")
            user = db.scalar(select(User).where(User.username == role.value))
            if user is None:
                digest = bcrypt.hashpw(password, bcrypt.gensalt())
                user = User(username=role.value, role=role, password_hash=digest)
                db.add(user)
            elif not bcrypt.checkpw(password, user.password_hash):
                raise ValueError(f"{role} password differs from the seeded database")
            scope_codes = os.environ.get(f"{role.name.upper()}_SCOPE_CODES")
            scope_type = os.environ.get(f"{role.name.upper()}_SCOPE_TYPE")
            user.mandal_lgd = os.getenv(
                role.name.upper() + "_MANDAL_LGD", user.mandal_lgd
            )
            if role == Role.insurer_assessor:
                user.org_id = os.getenv("INSURER_ASSESSOR_ORG_ID", user.org_id)
            if scope_codes:
                user.scope_codes = scope_codes
            if role == Role.dao:
                scope_type = "district"
            if scope_type:
                user.scope_type = scope_type
            if not user.name:
                user.name = role.name.upper()
        db.commit()


if __name__ == "__main__":
    seed()
