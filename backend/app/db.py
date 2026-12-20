from collections.abc import Iterator
from datetime import date, datetime
from enum import StrEnum
from sqlite3 import Connection

from sqlalchemy import (
    URL,
    ForeignKey,
    String,
    UniqueConstraint,
    create_engine,
    event,
    func,
    inspect,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from .config import settings

engine = create_engine(URL.create("sqlite", database=str(settings.database_path)))


def village_key(value: str) -> str:
    """Normalize a village name for scope and parcel matching."""
    return " ".join(value.split()).casefold()


def survey_key(value: str) -> str:
    """Normalize a survey number for parcel matching."""
    return "".join(value.split()).casefold()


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
    dao = "dao"
    insurer_assessor="insurer_assessor"


class Status(StrEnum):
    submitted = "submitted"
    under_review = "under_review"
    returned = "returned"
    vaa_review = "vaa_review"
    mao_review = "mao_review"
    returned_to_vaa = "returned_to_vaa"
    verified = "verified"
    approved = "approved"
    rejected = "rejected"
    appeal_review = "appeal_review"
    settled = "settled"
    withdrawn = "withdrawn"
    insurer_assessment = "insurer_assessment"


class VaaState(StrEnum):
    new = "new"
    in_review = "in_review"
    returned = "returned"
    forwarded = "forwarded"
    flagged = "flagged"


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
    mandal_lgd: Mapped[str | None]
    org_id: Mapped[str | None]
    scope_type: Mapped[str | None]  # e.g. "mandal"
    scope_codes: Mapped[str | None]  # JSON array of LGD codes
    notification_preferences: Mapped[str | None] = mapped_column(default=None)  # JSON: sms_opt_in, whatsapp_opt_in
    active: Mapped[bool] = mapped_column(default=True, server_default="1")
    last_activity: Mapped[datetime | None] = mapped_column(
        server_default=func.now()
    )


class UserSession(Base):
    """Tracks active user sessions for concurrent session management and idle timeout."""
    __tablename__ = "user_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(index=True)  # SHA-256 of refresh token
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_activity: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]
    ip: Mapped[str | None]
    user_agent: Mapped[str | None]
    revoked: Mapped[bool] = mapped_column(default=False, server_default="0")


class Claim(Base):
    __tablename__ = "claims"
    id: Mapped[str] = mapped_column(primary_key=True)
    farmer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    crop: Mapped[str]
    damage_type: Mapped[str]
    loss_date: Mapped[date]
    area_acres: Mapped[float]
    village: Mapped[str]
    village_key: Mapped[str] = mapped_column(default="", index=True)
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
    deleted_at: Mapped[datetime | None]
    deleted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    merged_into: Mapped[str | None] = mapped_column(ForeignKey("claims.id"))


@event.listens_for(Claim, "before_insert")
def _claim_village_key_insert(mapper: object, connection: object, target: Claim) -> None:
    target.village_key = village_key(target.village or "")


@event.listens_for(Claim, "before_update")
def _claim_village_key_update(mapper: object, connection: object, target: Claim) -> None:
    if target.village is not None:
        target.village_key = village_key(target.village)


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
    camera_make: Mapped[str | None] = mapped_column(String(80))
    camera_model: Mapped[str | None] = mapped_column(String(80))
    device_hash: Mapped[str | None] = mapped_column(String(128))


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
    prev_hash:Mapped[str|None]
    hash:Mapped[str|None]
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    from_status: Mapped[str | None]
    to_status: Mapped[str]
    reason: Mapped[str | None]
    note: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class FieldTask(Base):
    __tablename__ = "field_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    # NULL after review permits a subsequent independent request.
    active_key: Mapped[str | None] = mapped_column(unique=True)
    kind: Mapped[str]
    state: Mapped[str]
    requested_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    due: Mapped[date | None]
    reason: Mapped[str]
    observations: Mapped[str | None]
    evidence_ids: Mapped[str | None]
    photo: Mapped[bytes | None] = mapped_column(deferred=True)
    completed_at: Mapped[datetime | None]
    reviewed_at: Mapped[datetime | None]
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    review_note: Mapped[str | None]
    check_in_at: Mapped[datetime | None]
    check_out_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AlertReceipt(Base):
    __tablename__ = "alert_receipts"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    alert_key: Mapped[str] = mapped_column(primary_key=True)
    acknowledged_at: Mapped[datetime] = mapped_column(server_default=func.now())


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


class ReceiptSignature(Base):
    __tablename__ = "receipt_signatures"
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), primary_key=True)
    signature: Mapped[str]
    signed_at: Mapped[datetime | None]


class EvidenceAccess(Base):
    __tablename__ = "evidence_access"
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    evidence_id: Mapped[int] = mapped_column(ForeignKey("evidence.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    accessed_at: Mapped[datetime] = mapped_column(server_default=func.now())
    ip: Mapped[str]
    action: Mapped[str]  # view, download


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


class VaaVillage(Base):
    __tablename__ = "vaa_villages"
    __table_args__ = (
        UniqueConstraint("user_id", "village_key", name="uq_vaa_village"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    village: Mapped[str]
    village_key: Mapped[str] = mapped_column(index=True)
    district: Mapped[str | None]
    state: Mapped[str | None]
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Parcel(Base):
    __tablename__ = "parcels"
    village_lgd: Mapped[str | None]
    source: Mapped[str] = mapped_column(default="demo",server_default="demo")
    created_by: Mapped[int | None]
    created_at: Mapped[datetime | None] = mapped_column(server_default=func.now())
    __table_args__ = (
        UniqueConstraint("village_key", "survey_key", name="uq_parcel"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    village: Mapped[str]
    village_key: Mapped[str] = mapped_column(index=True)
    survey_no: Mapped[str]
    survey_key: Mapped[str] = mapped_column(index=True)
    geojson: Mapped[str]
    area_acres: Mapped[float]
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )


class MandalBoundary(Base):
    __tablename__ = "mandal_boundaries"
    mandal_lgd: Mapped[str] = mapped_column(primary_key=True)
    village_key: Mapped[str] = mapped_column(primary_key=True)
    village: Mapped[str]
    geojson: Mapped[str]
    updated_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class VillageArea(Base):
    __tablename__ = "village_areas"
    id: Mapped[int] = mapped_column(primary_key=True)
    village: Mapped[str]
    village_key: Mapped[str] = mapped_column(unique=True, index=True)
    geojson: Mapped[str]
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )


class VaaReview(Base):
    __tablename__ = "vaa_reviews"
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), primary_key=True)
    state: Mapped[VaaState] = mapped_column(default=VaaState.new)
    vaa_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str | None]
    missing_json: Mapped[str | None]
    note: Mapped[str | None]
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )


class VaaAction(Base):
    __tablename__ = "vaa_actions"
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    vaa_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    client_id: Mapped[str] = mapped_column(unique=True)
    action: Mapped[str]
    reason: Mapped[str | None]
    note: Mapped[str | None]
    payload_json: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class BoundaryCapture(Base):
    __tablename__ = "boundary_captures"
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True)
    survey_no: Mapped[str]
    geojson: Mapped[str]
    area_acres: Mapped[float]
    captured_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    captured_at: Mapped[datetime] = mapped_column(server_default=func.now())


class VaaNotification(Base):
    __tablename__ = "vaa_notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    claim_id: Mapped[str | None] = mapped_column(ForeignKey("claims.id"))
    kind: Mapped[str]
    body: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    read_at: Mapped[datetime | None]


class Grievance(Base):
    __tablename__ = "grievances"
    id: Mapped[int] = mapped_column(primary_key=True)
    farmer_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    claim_id: Mapped[str | None] = mapped_column(ForeignKey("claims.id"), index=True)
    officer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    complaint_type: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(default="open")  # open, investigating, resolved, rejected
    resolution: Mapped[str | None] = mapped_column(String(1000))
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    resolved_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class MandalRegistry(Base):
    """Verified mandal registry keyed by official LGD code."""
    __tablename__ = "mandal_registry"
    mandal_code: Mapped[str] = mapped_column(primary_key=True)
    mandal_name: Mapped[str]
    district: Mapped[str | None]
    state: Mapped[str | None]
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class VillageRegistry(Base):
    """Verified village registry keyed by official village key."""
    __tablename__ = "village_registry"
    village_key: Mapped[str] = mapped_column(primary_key=True)
    village_name: Mapped[str]
    mandal_code: Mapped[str | None] = mapped_column(index=True)
    official_code: Mapped[str | None]
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class OfficerAppointment(Base):
    """Effective-dated MAO appointments (lead / additional)."""
    __tablename__ = "officer_appointments"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    mandal_code: Mapped[str] = mapped_column(index=True)
    role_type: Mapped[str]  # "lead" or "additional"
    start_date: Mapped[date]
    end_date: Mapped[date | None]
    active: Mapped[bool] = mapped_column(default=True)
    reason: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class VaaAssignment(Base):
    """Effective-dated VAA -> village assignments."""
    __tablename__ = "vaa_assignments"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    village_key: Mapped[str] = mapped_column(index=True)
    mandal_code: Mapped[str | None]
    start_date: Mapped[date]
    end_date: Mapped[date | None]
    active: Mapped[bool] = mapped_column(default=True)
    reason: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class CoverageRequest(Base):
    """Tracked coverage requests: pending -> needs_info -> approved/declined/cancelled."""
    __tablename__ = "coverage_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    requester_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    target_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    village_keys: Mapped[str]  # JSON array
    mandal_code: Mapped[str | None]
    proposed_vaa_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    start_date: Mapped[date]
    end_date: Mapped[date | None]
    reason: Mapped[str]
    state: Mapped[str]  # pending | needs_info | approved | declined | cancelled
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    decided_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class CommodityMap(Base):
    """Map internal commodity IDs to external e-NAM / Agmarknet codes."""
    __tablename__ = "commodity_map"
    id: Mapped[int] = mapped_column(primary_key=True)
    internal_id: Mapped[str] = mapped_column(index=True)
    name: Mapped[str] = mapped_column()
    enam_code: Mapped[str | None] = mapped_column()
    agmarknet_code: Mapped[str | None] = mapped_column()
    state_code: Mapped[str] = mapped_column(index=True)
    active: Mapped[bool] = mapped_column(default=True, server_default="1")
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    __table_args__ = (
        UniqueConstraint("internal_id", "state_code", name="uq_commodity_map_internal_state"),
    )


class CommodityPrice(Base):
    """Wholesale/retail mandi price for a commodity in a state/district/market."""
    __tablename__ = "commodity_prices"
    id: Mapped[int] = mapped_column(primary_key=True)
    commodity_id: Mapped[str] = mapped_column(index=True)
    state_code: Mapped[str] = mapped_column(index=True)
    district_code: Mapped[str | None] = mapped_column(index=True)
    market_code: Mapped[str | None] = mapped_column(index=True)
    market_name: Mapped[str | None] = mapped_column()
    modal_price: Mapped[float | None] = mapped_column()
    min_price: Mapped[float | None] = mapped_column()
    max_price: Mapped[float | None] = mapped_column()
    price_unit: Mapped[str] = mapped_column(server_default="quintal")
    price_date: Mapped[date] = mapped_column(index=True)
    price_time: Mapped[str | None] = mapped_column()
    source: Mapped[str] = mapped_column()
    fetched_at: Mapped[datetime] = mapped_column(server_default=func.now())


def migrate() -> None:
    """Add nullable/defaulted columns to databases created before later versions."""
    additions = {
        "claim_events":{"prev_hash":"VARCHAR","hash":"VARCHAR"},
        "parcels":{"source":"VARCHAR DEFAULT 'demo'","village_lgd":"VARCHAR","created_by":"INTEGER","created_at":"DATETIME"},
        "scheme_topics": {"last_topic": "VARCHAR"},
        "evidence": {
            "source": "VARCHAR NOT NULL DEFAULT 'exif'",
            "accuracy_m": "FLOAT",
            "camera_make": "VARCHAR(80)",
            "camera_model": "VARCHAR(80)",
            "device_hash": "VARCHAR(128)",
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
            "mandal_lgd": "VARCHAR",
            "scope_type": "VARCHAR",
            "scope_codes": "VARCHAR",
            "notification_preferences": "VARCHAR",
            "active": "BOOLEAN NOT NULL DEFAULT 1",
            "last_activity": "DATETIME",
        },
        "claims": {
            "village_lgd": "VARCHAR",
            "mandal_lgd": "VARCHAR",
            "district_lgd": "VARCHAR",
            "reported_at": "DATETIME",
            "deadline_at": "DATETIME",
            "assigned_vaa_id": "INTEGER",
            "forwarded_by_id": "INTEGER",
            "deleted_at": "DATETIME",
            "deleted_by": "INTEGER",
            "merged_into": "VARCHAR",
        },
        "audit_log": {
            "claim_id": "VARCHAR",
        },
        "field_tasks": {
            "check_in_at": "DATETIME",
            "check_out_at": "DATETIME",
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
        if "claims" in tables:
            connection.execute(text("CREATE INDEX IF NOT EXISTS ix_claim_scope_date ON claims (mandal_lgd, loss_date, status)"))
            connection.execute(text("CREATE INDEX IF NOT EXISTS ix_claim_owner ON claims (mandal_lgd, assigned_vaa_id)"))
            existing = {column["name"] for column in inspector.get_columns("claims")}
            if "village_key" not in existing:
                connection.execute(
                    text(
                        "ALTER TABLE claims ADD COLUMN village_key VARCHAR NOT NULL DEFAULT ''"
                    )
                )
            rows = connection.execute(text("SELECT id, village FROM claims")).all()
            for row in rows:
                connection.execute(
                    text("UPDATE claims SET village_key = :key WHERE id = :id"),
                    {"key": village_key(row.village or ""), "id": row.id},
                )
            connection.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_claims_village_key ON claims (village_key)"
                )
            )
            connection.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS ix_claims_deleted_at ON claims (deleted_at)"
                )
            )


class WeatherAlert(Base):
    __tablename__ = "weather_alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    alert_type: Mapped[str]
    severity: Mapped[str]
    message: Mapped[str]
    effective_from: Mapped[datetime]
    effective_to: Mapped[datetime | None]
    district: Mapped[str | None]
    state: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class CropCalendar(Base):
    """Crop planting/harvest seasons by crop type and region."""
    __tablename__ = "crop_calendar"
    id: Mapped[int] = mapped_column(primary_key=True)
    crop: Mapped[str] = mapped_column(index=True)
    district: Mapped[str | None] = mapped_column(index=True)
    state: Mapped[str | None] = mapped_column(index=True)
    planting_start: Mapped[date | None]
    planting_end: Mapped[date | None]
    harvest_start: Mapped[date | None]
    harvest_end: Mapped[date | None]
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class HolidayCalendar(Base):
    """Holidays that affect deadline calculation."""
    __tablename__ = "holiday_calendar"
    id: Mapped[int] = mapped_column(primary_key=True)
    holiday_name: Mapped[str] = mapped_column(index=True)
    holiday_date: Mapped[date] = mapped_column(index=True)
    district: Mapped[str | None] = mapped_column(index=True)
    state: Mapped[str | None] = mapped_column(index=True)
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class PaymentRecord(Base):
    """Payment tracking for approved claims."""
    __tablename__ = "payment_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.id"), index=True, unique=True)
    payment_status: Mapped[str] = mapped_column(default="pending")
    transaction_id: Mapped[str | None] = mapped_column(index=True)
    amount: Mapped[float | None]
    payment_date: Mapped[datetime | None]
    failure_reason: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class EscalationRule(Base):
    """Configurable escalation thresholds."""
    __tablename__ = "escalation_rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    rule_name: Mapped[str] = mapped_column(index=True)
    trigger_hours: Mapped[int]
    trigger_level: Mapped[str]
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class PerformanceMetric(Base):
    """Officer/MAO performance metrics."""
    __tablename__ = "performance_metrics"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    metric_type: Mapped[str] = mapped_column(index=True)
    metric_value: Mapped[float]
    period_start: Mapped[date]
    period_end: Mapped[date]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())



class Village(Base):
    __tablename__ = "villages"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    name_te: Mapped[str | None]
    village_lgd: Mapped[str] = mapped_column(unique=True)
    mandal_lgd: Mapped[str]
    district_lgd: Mapped[str]
    latitude: Mapped[float]
    longitude: Mapped[float]
    source: Mapped[str] = mapped_column(default="demo")


class Escalation(Base):
    __tablename__="escalations"
    __table_args__=(UniqueConstraint("claim_id","level"),)
    id:Mapped[int]=mapped_column(primary_key=True)
    claim_id:Mapped[str]=mapped_column(ForeignKey("claims.id"))
    level:Mapped[int]
    reason:Mapped[str]
    created_at:Mapped[datetime]


class CalamityAlert(Base):
    __tablename__="calamity_alerts"
    cluster_id:Mapped[str]=mapped_column(primary_key=True)
    payload:Mapped[str]
    created_by:Mapped[int]=mapped_column(ForeignKey("users.id"))
    created_at:Mapped[datetime]=mapped_column(server_default=func.now())


class InsurerAssignment(Base):
    __tablename__="insurer_assignments"
    district_lgd:Mapped[str]=mapped_column(primary_key=True)
    org_id:Mapped[str]

class DemoRecord(Base):
    __tablename__="demo_records"
    claim_id:Mapped[str]=mapped_column(ForeignKey("claims.id"),primary_key=True)


class Assessment(Base):
    __tablename__="assessments"
    claim_id:Mapped[str]=mapped_column(ForeignKey("claims.id"),primary_key=True)
    assessor_id:Mapped[int]=mapped_column(ForeignKey("users.id"))
    org_id:Mapped[str]
    decision:Mapped[str]
    notes:Mapped[str]
    loss_percent:Mapped[float]
    created_at:Mapped[datetime]=mapped_column(server_default=func.now())


class SatelliteCheck(Base):
    __tablename__="satellite_checks"
    claim_id:Mapped[str]=mapped_column(ForeignKey("claims.id"),primary_key=True)
    result:Mapped[str]
    before:Mapped[str|None]
    after:Mapped[str|None]
    scenes:Mapped[str]
