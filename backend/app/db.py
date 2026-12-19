from collections.abc import Iterator
from datetime import date, datetime
from enum import StrEnum
from sqlite3 import Connection

from sqlalchemy import URL, ForeignKey, create_engine, event, func, inspect, text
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
    officer = "officer"  # legacy alias for VAA
    vaa = "vaa"
    mao = "mao"
    admin = "admin"


class Status(StrEnum):
    submitted = "submitted"
    under_review = "under_review"
    vaa_review = "vaa_review"
    mao_review = "mao_review"
    returned_to_vaa = "returned_to_vaa"
    verified = "verified"
    approved = "approved"
    rejected = "rejected"
    settled = "settled"
    withdrawn = "withdrawn"
    insurer_assessment = "insurer_assessment"


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[bytes]
    role: Mapped[Role]
    phone: Mapped[str | None] = mapped_column(unique=True)
    name: Mapped[str | None]
    org_id: Mapped[str | None]
    scope_type: Mapped[str | None]  # e.g. "mandal"
    scope_codes: Mapped[str | None]  # JSON array of LGD codes
    active: Mapped[bool] = mapped_column(default=True, server_default="1")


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
    village_lgd: Mapped[str | None]
    mandal_lgd: Mapped[str | None]
    district_lgd: Mapped[str | None]
    reported_at: Mapped[datetime | None]
    deadline_at: Mapped[datetime | None]
    assigned_vaa_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    forwarded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))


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
    source: Mapped[str] = mapped_column(server_default="exif")
    accuracy_m: Mapped[float | None]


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
    claim_id: Mapped[str | None] = mapped_column(ForeignKey("claims.id"), index=True)
    timestamp: Mapped[datetime] = mapped_column(server_default=func.now())
    ip: Mapped[str]


class ClaimEvent(Base):
    """Append-only decision/status history for a claim (PRD FR-H1)."""
    __tablename__ = "claim_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    from_status: Mapped[str | None]
    to_status: Mapped[str]
    reason: Mapped[str | None]
    note: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ClaimFlag(Base):
    __tablename__ = "claim_flags"
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    flag_type: Mapped[str]
    value: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ParcelCheck(Base):
    __tablename__ = "parcel_checks"
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True, unique=True)
    result: Mapped[str]  # inside|ambiguous|outside|no_map
    parcel_id: Mapped[str | None]
    accuracy_m: Mapped[float | None]
    source: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    claim_id: Mapped[str | None] = mapped_column(ForeignKey("claims.id"), index=True)
    kind: Mapped[str]
    message: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    read_at: Mapped[datetime | None]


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


class SchemeMessage(Base):
    __tablename__ = "scheme_messages"
    farmer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    message_id: Mapped[int] = mapped_column(primary_key=True)
    state: Mapped[str]
    scheme: Mapped[str]


class SchemeHistory(Base):
    __tablename__ = "scheme_history"
    farmer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    state: Mapped[str]
    encrypted: Mapped[bytes]
    expires: Mapped[datetime]


class SchemeTopic(Base):
    __tablename__ = "scheme_topics"
    last_topic: Mapped[str | None]
    farmer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    state: Mapped[str]
    scheme: Mapped[str]
    expires: Mapped[datetime]


class SchemeSubscription(Base):
    __tablename__ = "scheme_subscriptions"
    farmer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    encrypted_address: Mapped[bytes]
    since: Mapped[datetime]


class DiscoverySource(Base):
    __tablename__ = "discovery_sources"
    url: Mapped[str] = mapped_column(primary_key=True)
    checked: Mapped[datetime | None]
    failed: Mapped[bool] = mapped_column(default=False)


class Announcement(Base):
    __tablename__ = "scheme_announcements"
    key: Mapped[str] = mapped_column(primary_key=True)
    state: Mapped[str]
    title: Mapped[str]
    url: Mapped[str]
    discovered: Mapped[datetime] = mapped_column(index=True)
    baseline: Mapped[bool]
    translations: Mapped[str | None]


class SchemeDelivery(Base):
    __tablename__ = "scheme_deliveries"
    farmer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    announcement: Mapped[str] = mapped_column(
        ForeignKey("scheme_announcements.key"), primary_key=True
    )
    status: Mapped[str]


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
    source: Mapped[str] = mapped_column(server_default="exif")
    latitude: Mapped[float | None]
    longitude: Mapped[float | None]
    taken_at: Mapped[datetime | None]
    accuracy_m: Mapped[float | None]


class PhotoTarget(Base):
    __tablename__ = "photo_targets"
    farmer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"))
    expires: Mapped[datetime]


class FarmerProfile(Base):
    __tablename__ = "farmer_profiles"
    farmer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    details: Mapped[bytes | None]


class FieldPin(Base):
    __tablename__ = "claim_field_pins"
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), primary_key=True)
    latitude: Mapped[float]
    longitude: Mapped[float]
    accuracy_m: Mapped[float | None]
    captured: Mapped[datetime]


class StatusNotice(Base):
    __tablename__ = "status_notices"
    event_id: Mapped[int] = mapped_column(ForeignKey("transitions.id"), primary_key=True)
    delivery: Mapped[str]
    attempts: Mapped[int] = mapped_column(default=0)
    retry_at: Mapped[datetime | None]


class FarmerState(Base):
    __tablename__ = "farmer_states"
    farmer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    state: Mapped[str]


class ChatLocation(Base):
    __tablename__ = "chat_locations"
    farmer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    latitude: Mapped[float]
    longitude: Mapped[float]
    accuracy_m: Mapped[float | None]
    expires: Mapped[datetime]


def migrate() -> None:
    """Add nullable/defaulted columns to databases created before later versions."""
    additions = {
        "scheme_topics": {"last_topic": "VARCHAR"},
        "evidence": {
            "source": "VARCHAR NOT NULL DEFAULT 'exif'",
            "accuracy_m": "FLOAT",
        },
        "chat_photos": {
            "source": "VARCHAR NOT NULL DEFAULT 'exif'",
            "latitude": "FLOAT",
            "longitude": "FLOAT",
            "taken_at": "DATETIME",
            "accuracy_m": "FLOAT",
        },
        "users": {
            "name": "VARCHAR",
            "org_id": "VARCHAR",
            "scope_type": "VARCHAR",
            "scope_codes": "VARCHAR",
            "active": "BOOLEAN NOT NULL DEFAULT 1",
        },
        "claims": {
            "village_lgd": "VARCHAR",
            "mandal_lgd": "VARCHAR",
            "district_lgd": "VARCHAR",
            "reported_at": "DATETIME",
            "deadline_at": "DATETIME",
            "assigned_vaa_id": "INTEGER",
            "forwarded_by_id": "INTEGER",
        },
        "audit_log": {
            "claim_id": "VARCHAR",
        },
    }
    with engine.begin() as connection:
        inspector = inspect(connection)
        tables = set(inspector.get_table_names())
        for table, columns in additions.items():
            if table not in tables:
                continue
            existing = {column["name"] for column in inspector.get_columns(table)}
            for name, definition in columns.items():
                if name not in existing:
                    connection.execute(
                        text(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
                    )
