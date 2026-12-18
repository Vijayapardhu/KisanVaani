from collections.abc import Iterator
from datetime import date, datetime
from enum import StrEnum
from sqlite3 import Connection

from sqlalchemy import URL, ForeignKey, create_engine, event, func
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from .config import settings

engine = create_engine(URL.create("sqlite", database=str(settings.database_path)))


@event.listens_for(engine, "connect")
def foreign_keys(connection: Connection, record: object) -> None:
    connection.execute("PRAGMA foreign_keys=ON")


def session() -> Iterator[Session]:
    with Session(engine) as db:
        yield db


class Role(StrEnum):
    farmer = "farmer"
    officer = "officer"
    admin = "admin"


class Status(StrEnum):
    submitted = "submitted"
    under_review = "under_review"
    verified = "verified"
    approved = "approved"
    rejected = "rejected"
    settled = "settled"


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[bytes]
    role: Mapped[Role]
    phone: Mapped[str | None] = mapped_column(unique=True)


class Claim(Base):
    __tablename__ = "claims"
    id: Mapped[str] = mapped_column(primary_key=True)
    farmer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    crop: Mapped[str]
    damage_type: Mapped[str]
    loss_date: Mapped[date]
    area_acres: Mapped[float]
    village: Mapped[str]
    survey_no: Mapped[str]
    transcript: Mapped[str | None]
    status: Mapped[Status]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Conversation(Base):
    __tablename__ = "conversations"
    farmer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    language: Mapped[str]
    draft_json: Mapped[str]
    pending_field: Mapped[str | None]


class Evidence(Base):
    __tablename__ = "evidence"
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"))
    path: Mapped[str]
    latitude: Mapped[float]
    longitude: Mapped[float]
    taken_at: Mapped[datetime]
    phash: Mapped[str]
    label: Mapped[str]
    confidence: Mapped[float]


class Transition(Base):
    __tablename__ = "transitions"
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"))
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    status: Mapped[Status]
    timestamp: Mapped[datetime] = mapped_column(server_default=func.now())


class Audit(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    role: Mapped[Role]
    action: Mapped[str]
    target: Mapped[str]
    timestamp: Mapped[datetime] = mapped_column(server_default=func.now())
    ip: Mapped[str]


class Receipt(Base):
    __tablename__ = "receipts"
    sid: Mapped[str] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(server_default=func.now())


class Original(Base):
    __tablename__ = "originals"
    evidence_id: Mapped[int] = mapped_column(
        ForeignKey("evidence.id"), primary_key=True
    )
    jpeg: Mapped[bytes]


class Verification(Base):
    __tablename__ = "verifications"
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(index=True)
    result_json: Mapped[str]
    timestamp: Mapped[datetime] = mapped_column(server_default=func.now())


class Contact(Base):
    __tablename__ = "contacts"
    farmer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    encrypted_address: Mapped[bytes | None]
    last_inbound: Mapped[datetime]
    language: Mapped[str | None]


class Reminder(Base):
    __tablename__ = "reminders"
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), primary_key=True)
    hour: Mapped[int] = mapped_column(primary_key=True)
    outcome: Mapped[str]
    sid: Mapped[str | None] = mapped_column(unique=True)
    timestamp: Mapped[datetime] = mapped_column(server_default=func.now())


class AccessCode(Base):
    __tablename__ = "access_codes"
    digest: Mapped[str] = mapped_column(primary_key=True)
    farmer_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    purpose: Mapped[str]
    expires: Mapped[datetime]


class ChatPhoto(Base):
    __tablename__ = "chat_photos"
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), primary_key=True)
    digest: Mapped[str] = mapped_column(primary_key=True)
    jpeg: Mapped[bytes]
    received: Mapped[datetime] = mapped_column(server_default=func.now())


class PhotoTarget(Base):
    __tablename__ = "photo_targets"
    farmer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"))
    expires: Mapped[datetime]
