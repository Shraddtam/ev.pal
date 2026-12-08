"""SQLAlchemy 2.0 normalized relational schema for EV Pal (PostgreSQL & SQLite)."""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class VehicleType(str, Enum):
    CAR = "car"
    TWO_WHEELER = "two_wheeler"
    THREE_WHEELER = "three_wheeler"


class VehicleStatus(str, Enum):
    ON_SALE = "on_sale"
    UPCOMING = "upcoming"
    DISCONTINUED = "discontinued"


class SourceType(str, Enum):
    OFFICIAL = "official"
    REGULATOR = "regulator"
    THIRD_PARTY = "third_party"
    DEMO = "demo"


class ScenarioTab(str, Enum):
    TCO = "tco"
    SOH = "soh"
    RECOMMENDER = "recommender"
    POLICY = "policy"
    RANGE = "range"


class UserRole(str, Enum):
    USER = "user"
    ADMIN = "admin"


# ---------------------------------------------------------------------------
# 1. EV Catalog & Data Provenance Domain
# ---------------------------------------------------------------------------


class Manufacturer(Base):
    __tablename__ = "manufacturers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    country: Mapped[str | None] = mapped_column(String(80))
    website: Mapped[str | None] = mapped_column(String(2048))
    models: Mapped[list[VehicleModel]] = relationship(back_populates="manufacturer")


class VehicleModel(Base):
    __tablename__ = "vehicle_models"
    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    manufacturer_id: Mapped[int] = mapped_column(ForeignKey("manufacturers.id", ondelete="RESTRICT"), index=True)
    name: Mapped[str] = mapped_column(String(160), index=True)
    vehicle_type: Mapped[VehicleType] = mapped_column(SAEnum(VehicleType, native_enum=False), index=True)
    segment: Mapped[str | None] = mapped_column(String(80))
    body_type: Mapped[str | None] = mapped_column(String(80))
    launch_year: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[VehicleStatus] = mapped_column(SAEnum(VehicleStatus, native_enum=False), default=VehicleStatus.ON_SALE, index=True)
    manufacturer: Mapped[Manufacturer] = relationship(back_populates="models")
    variants: Mapped[list[Variant]] = relationship(back_populates="model", cascade="all, delete-orphan")
    __table_args__ = (CheckConstraint("launch_year IS NULL OR launch_year >= 1900", name="ck_vehicle_models_launch_year"),)


class Source(Base):
    __tablename__ = "sources"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    url: Mapped[str] = mapped_column(String(2048), unique=True)
    source_type: Mapped[SourceType] = mapped_column(SAEnum(SourceType, native_enum=False), index=True)
    title: Mapped[str | None] = mapped_column(String(500))
    publisher: Mapped[str | None] = mapped_column(String(255))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now())
    checksum: Mapped[str | None] = mapped_column(String(128), index=True)


class Variant(Base):
    __tablename__ = "variants"
    id: Mapped[str] = mapped_column(String(160), primary_key=True)
    model_id: Mapped[str] = mapped_column(ForeignKey("vehicle_models.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    price_ex_showroom_inr: Mapped[float | None] = mapped_column(Float)
    price_source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id", ondelete="SET NULL"), index=True)
    price_date: Mapped[date | None] = mapped_column(Date)
    seats: Mapped[int | None] = mapped_column(Integer)
    colors: Mapped[dict | list | None] = mapped_column(JSON)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    model: Mapped[VehicleModel] = relationship(back_populates="variants")
    specs: Mapped[VariantSpec | None] = relationship(back_populates="variant", cascade="all, delete-orphan", uselist=False)
    __table_args__ = (
        CheckConstraint("price_ex_showroom_inr IS NULL OR price_ex_showroom_inr >= 0", name="ck_variants_price_nonnegative"),
        CheckConstraint("seats IS NULL OR seats > 0", name="ck_variants_seats_positive"),
    )


class VariantSpec(Base):
    __tablename__ = "variant_specs"
    variant_id: Mapped[str] = mapped_column(ForeignKey("variants.id", ondelete="CASCADE"), primary_key=True)
    battery_gross_kwh: Mapped[float | None] = mapped_column(Float)
    battery_usable_kwh: Mapped[float | None] = mapped_column(Float)
    chemistry: Mapped[str | None] = mapped_column(String(40))
    voltage_v: Mapped[float | None] = mapped_column(Float)
    claimed_range_km: Mapped[float | None] = mapped_column(Float)
    range_standard: Mapped[str | None] = mapped_column(String(40))
    motor_power_kw: Mapped[float | None] = mapped_column(Float)
    torque_nm: Mapped[float | None] = mapped_column(Float)
    top_speed_kmph: Mapped[float | None] = mapped_column(Float)
    drivetrain: Mapped[str | None] = mapped_column(String(80))
    ac_charge_kw: Mapped[float | None] = mapped_column(Float)
    dc_charge_kw: Mapped[float | None] = mapped_column(Float)
    charge_time_10_80_min: Mapped[float | None] = mapped_column(Float)
    charge_time_full_ac_h: Mapped[float | None] = mapped_column(Float)
    battery_warranty_years: Mapped[float | None] = mapped_column(Float)
    battery_warranty_km: Mapped[float | None] = mapped_column(Float)
    vehicle_warranty_years: Mapped[float | None] = mapped_column(Float)
    swappable_battery: Mapped[bool | None] = mapped_column(Boolean)
    v2l: Mapped[bool | None] = mapped_column(Boolean)
    safety_rating_stars: Mapped[float | None] = mapped_column(Float)
    safety_rating_body: Mapped[str | None] = mapped_column(String(100))
    boot_l: Mapped[float | None] = mapped_column(Float)
    ground_clearance_mm: Mapped[float | None] = mapped_column(Float)
    weight_kg: Mapped[float | None] = mapped_column(Float)
    variant: Mapped[Variant] = relationship(back_populates="specs")
    __table_args__ = (
        CheckConstraint("battery_gross_kwh IS NULL OR battery_gross_kwh > 0", name="ck_specs_battery_gross_positive"),
        CheckConstraint("battery_usable_kwh IS NULL OR battery_usable_kwh > 0", name="ck_specs_battery_usable_positive"),
        CheckConstraint("claimed_range_km IS NULL OR claimed_range_km > 0", name="ck_specs_range_positive"),
        CheckConstraint("motor_power_kw IS NULL OR motor_power_kw >= 0", name="ck_specs_motor_power_nonnegative"),
        CheckConstraint("top_speed_kmph IS NULL OR top_speed_kmph > 0", name="ck_specs_top_speed_positive"),
        CheckConstraint("safety_rating_stars IS NULL OR (safety_rating_stars >= 0 AND safety_rating_stars <= 5)", name="ck_specs_safety_range"),
    )


class FieldProvenance(Base):
    __tablename__ = "field_provenance"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    variant_id: Mapped[str] = mapped_column(ForeignKey("variants.id", ondelete="CASCADE"), index=True)
    field_name: Mapped[str] = mapped_column(String(120))
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="RESTRICT"), index=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    last_checked: Mapped[date] = mapped_column(Date)
    __table_args__ = (UniqueConstraint("variant_id", "field_name", "source_id", name="uq_field_provenance_value"),)


# ---------------------------------------------------------------------------
# 2. Policy, Charging & TCO Reference Domain
# ---------------------------------------------------------------------------


class StatePolicy(Base):
    __tablename__ = "state_policies"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    state: Mapped[str] = mapped_column(String(100), index=True)
    vehicle_type: Mapped[VehicleType] = mapped_column(SAEnum(VehicleType, native_enum=False), index=True)
    incentive_type: Mapped[str] = mapped_column(String(120), index=True)
    amount_or_rule: Mapped[str] = mapped_column(Text)
    valid_from: Mapped[date | None] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="RESTRICT"), index=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, index=True)


class PolicyDocument(Base):
    __tablename__ = "policy_documents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(500))
    state: Mapped[str | None] = mapped_column(String(100), index=True)
    doc_date: Mapped[date | None] = mapped_column(Date)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="RESTRICT"), index=True)
    file_path: Mapped[str] = mapped_column(String(1024), unique=True)
    chunks: Mapped[list[PolicyChunk]] = relationship(back_populates="document", cascade="all, delete-orphan")


class PolicyChunk(Base):
    __tablename__ = "policy_chunks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("policy_documents.id", ondelete="CASCADE"), index=True)
    chunk_text: Mapped[str] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer)
    section: Mapped[str | None] = mapped_column(String(255))
    document: Mapped[PolicyDocument] = relationship(back_populates="chunks")


class Charger(Base):
    __tablename__ = "chargers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    operator: Mapped[str | None] = mapped_column(String(255))
    city: Mapped[str | None] = mapped_column(String(120), index=True)
    state: Mapped[str | None] = mapped_column(String(100), index=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    connector_type: Mapped[str | None] = mapped_column(String(100))
    power_kw: Mapped[float | None] = mapped_column(Float)
    price_per_kwh: Mapped[float | None] = mapped_column(Float)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="RESTRICT"), index=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    __table_args__ = (CheckConstraint("power_kw IS NULL OR power_kw > 0", name="ck_chargers_power_positive"),)


class TcoAssumption(Base):
    __tablename__ = "tco_assumptions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    state: Mapped[str | None] = mapped_column(String(100), index=True)
    key: Mapped[str] = mapped_column(String(160), index=True)
    value: Mapped[str] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(String(60))
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="RESTRICT"), index=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    __table_args__ = (UniqueConstraint("state", "key", name="uq_tco_assumption_state_key"),)


# ---------------------------------------------------------------------------
# 3. Identity, Authentication, Sessions & Security Audit Domain
# ---------------------------------------------------------------------------


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str | None] = mapped_column(String(255), unique=True, index=True, nullable=True)
    email_hash: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True, index=True)
    full_name: Mapped[str] = mapped_column(String(160), default="EV Pal User")
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    city: Mapped[str | None] = mapped_column(String(100), nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(512), nullable=True)
    role: Mapped[UserRole] = mapped_column(SAEnum(UserRole, native_enum=False), default=UserRole.USER, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    sessions: Mapped[list[UserSession]] = relationship(back_populates="user", cascade="all, delete-orphan")
    vehicles: Mapped[list[OwnerVehicle]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    scenarios: Mapped[list[SavedScenario]] = relationship(back_populates="user", cascade="all, delete-orphan")
    agent_conversations: Mapped[list[AgentConversation]] = relationship(back_populates="user", cascade="all, delete-orphan")
    security_events: Mapped[list[SecurityEvent]] = relationship(back_populates="user")
    __table_args__ = (CheckConstraint("failed_login_attempts >= 0", name="ck_users_failed_attempts_nonneg"),)


class UserSession(Base):
    """Stateful refresh-token session allowing instant revocation & reuse detection."""

    __tablename__ = "user_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    refresh_token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now())
    last_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)

    user: Mapped[User] = relationship(back_populates="sessions")


class SecurityEvent(Base):
    """Immutable security audit trail (logins, lockouts, revocations, rate limits)."""

    __tablename__ = "security_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(80), index=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    user_agent: Mapped[str | None] = mapped_column(String(512), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    details_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), index=True)

    user: Mapped[User | None] = relationship(back_populates="security_events")


# ---------------------------------------------------------------------------
# 4. Personal Workspace: Saved Scenarios, Owner Garage, Issues & Maintenance
# ---------------------------------------------------------------------------


class SavedScenario(Base):
    __tablename__ = "saved_scenarios"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    tab: Mapped[ScenarioTab] = mapped_column(SAEnum(ScenarioTab, native_enum=False), index=True)
    inputs_json: Mapped[dict] = mapped_column(JSON)
    outputs_json: Mapped[dict] = mapped_column(JSON)
    model_version: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), index=True)

    user: Mapped[User | None] = relationship(back_populates="scenarios")


class OwnerVehicle(Base):
    __tablename__ = "owner_vehicles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    catalog_model_id: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    nickname: Mapped[str | None] = mapped_column(String(160))
    make: Mapped[str] = mapped_column(String(120), index=True)
    model: Mapped[str] = mapped_column(String(160), index=True)
    variant_name: Mapped[str | None] = mapped_column(String(160))
    vehicle_type: Mapped[VehicleType] = mapped_column(SAEnum(VehicleType, native_enum=False), default=VehicleType.CAR, index=True)
    registration_number: Mapped[str | None] = mapped_column(String(40), index=True)
    vin: Mapped[str | None] = mapped_column(String(64))
    color: Mapped[str | None] = mapped_column(String(80))
    purchase_date: Mapped[date | None] = mapped_column(Date)
    purchase_price_inr: Mapped[float | None] = mapped_column(Float)
    odometer_km: Mapped[float] = mapped_column(Float, default=0.0)
    battery_kwh: Mapped[float | None] = mapped_column(Float)
    claimed_range_km: Mapped[float | None] = mapped_column(Float)
    fast_charge_pct: Mapped[float] = mapped_column(Float, default=20.0)
    climate_zone: Mapped[str] = mapped_column(String(32), default="temperate")
    warranty_expiry_date: Mapped[date | None] = mapped_column(Date)
    insurance_provider: Mapped[str | None] = mapped_column(String(160))
    insurance_policy_no: Mapped[str | None] = mapped_column(String(120))
    insurance_expiry_date: Mapped[date | None] = mapped_column(Date)
    service_center_name: Mapped[str | None] = mapped_column(String(200))
    service_center_email: Mapped[str | None] = mapped_column(String(255))
    service_center_phone: Mapped[str | None] = mapped_column(String(60))
    service_center_address: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    owner: Mapped[User | None] = relationship(back_populates="vehicles")
    issues: Mapped[list[VehicleIssue]] = relationship(back_populates="vehicle", cascade="all, delete-orphan")
    maintenance_logs: Mapped[list[VehicleMaintenanceLog]] = relationship(back_populates="vehicle", cascade="all, delete-orphan")
    __table_args__ = (
        CheckConstraint("odometer_km >= 0", name="ck_owner_vehicles_odometer_nonneg"),
        CheckConstraint("purchase_price_inr IS NULL OR purchase_price_inr >= 0", name="ck_owner_vehicles_price_nonneg"),
    )


class VehicleMaintenanceLog(Base):
    """Scheduled/completed maintenance records for an owned EV."""

    __tablename__ = "vehicle_maintenance_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey("owner_vehicles.id", ondelete="CASCADE"), index=True)
    service_date: Mapped[date] = mapped_column(Date, index=True)
    odometer_km: Mapped[float | None] = mapped_column(Float)
    service_type: Mapped[str] = mapped_column(String(120), index=True)
    provider_name: Mapped[str | None] = mapped_column(String(200))
    cost_inr: Mapped[float | None] = mapped_column(Float)
    notes: Mapped[str | None] = mapped_column(Text)
    next_due_date: Mapped[date | None] = mapped_column(Date)
    next_due_km: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now())

    vehicle: Mapped[OwnerVehicle] = relationship(back_populates="maintenance_logs")
    __table_args__ = (
        CheckConstraint("cost_inr IS NULL OR cost_inr >= 0", name="ck_maintenance_cost_nonneg"),
        CheckConstraint("odometer_km IS NULL OR odometer_km >= 0", name="ck_maintenance_odometer_nonneg"),
    )


class VehicleIssue(Base):
    __tablename__ = "vehicle_issues"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey("owner_vehicles.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(240))
    category: Mapped[str] = mapped_column(String(80), default="other", index=True)
    severity: Mapped[str] = mapped_column(String(40), default="medium", index=True)
    status: Mapped[str] = mapped_column(String(40), default="open", index=True)
    occurred_at: Mapped[date | None] = mapped_column(Date)
    odometer_km: Mapped[float | None] = mapped_column(Float)
    symptoms: Mapped[str] = mapped_column(Text)
    warning_lights: Mapped[str | None] = mapped_column(String(255))
    environment_notes: Mapped[str | None] = mapped_column(Text)
    resolution_notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), onupdate=func.now())
    vehicle: Mapped[OwnerVehicle] = relationship(back_populates="issues")
    attachments: Mapped[list[VehicleIssueAttachment]] = relationship(back_populates="issue", cascade="all, delete-orphan")
    dispatches: Mapped[list[VehicleIssueDispatch]] = relationship(back_populates="issue", cascade="all, delete-orphan")


class VehicleIssueAttachment(Base):
    __tablename__ = "vehicle_issue_attachments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    issue_id: Mapped[int] = mapped_column(ForeignKey("vehicle_issues.id", ondelete="CASCADE"), index=True)
    original_filename: Mapped[str] = mapped_column(String(255))
    stored_path: Mapped[str] = mapped_column(String(1024))
    content_type: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int] = mapped_column(Integer)
    caption: Mapped[str | None] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now())
    issue: Mapped[VehicleIssue] = relationship(back_populates="attachments")
    __table_args__ = (CheckConstraint("size_bytes > 0", name="ck_issue_attachments_size_positive"),)


class VehicleIssueDispatch(Base):
    __tablename__ = "vehicle_issue_dispatches"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    issue_id: Mapped[int] = mapped_column(ForeignKey("vehicle_issues.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(String(60), index=True)
    recipient_name: Mapped[str | None] = mapped_column(String(200))
    recipient_contact: Mapped[str] = mapped_column(String(320))
    subject: Mapped[str | None] = mapped_column(String(300))
    message_body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(60), index=True)
    delivery_detail: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), index=True)
    issue: Mapped[VehicleIssue] = relationship(back_populates="dispatches")


# ---------------------------------------------------------------------------
# 5. ML Registry, LLM Telemetry & Data Operations Domain
# ---------------------------------------------------------------------------


class SohModel(Base):
    __tablename__ = "soh_models"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[str] = mapped_column(String(120), unique=True)
    trained_on: Mapped[str] = mapped_column(String(500))
    feature_schema_hash: Mapped[str] = mapped_column(String(128))
    metrics_json: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now())


class LLMCall(Base):
    __tablename__ = "llm_calls"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[str] = mapped_column(String(64), index=True)
    provider: Mapped[str] = mapped_column(String(60))
    model: Mapped[str] = mapped_column(String(160))
    purpose: Mapped[str] = mapped_column(String(120))
    tab: Mapped[str | None] = mapped_column(String(60), index=True)
    status: Mapped[str] = mapped_column(String(60), index=True)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), index=True)
    __table_args__ = (CheckConstraint("latency_ms IS NULL OR latency_ms >= 0", name="ck_llm_calls_latency_nonnegative"),)


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_summary: Mapped[str | None] = mapped_column(Text)
    rows_read: Mapped[int] = mapped_column(Integer, default=0)
    rows_accepted: Mapped[int] = mapped_column(Integer, default=0)
    rows_rejected: Mapped[int] = mapped_column(Integer, default=0)
    rows_duplicate: Mapped[int] = mapped_column(Integer, default=0)
    error_summary: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (CheckConstraint("rows_read >= 0 AND rows_accepted >= 0 AND rows_rejected >= 0 AND rows_duplicate >= 0", name="ck_ingestion_counts_nonnegative"),)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity: Mapped[str] = mapped_column(String(100), index=True)
    entity_id: Mapped[str] = mapped_column(String(160), index=True)
    field: Mapped[str] = mapped_column(String(160))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id", ondelete="SET NULL"), index=True)
    actor: Mapped[str] = mapped_column(String(100), default="system")
    request_id: Mapped[str | None] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), index=True)


class AgentConversation(Base):
    __tablename__ = "agent_conversations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200), default="EV Pal Chat")
    workspace_mode: Mapped[str] = mapped_column(String(32), default="buyer")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), onupdate=func.now())

    user: Mapped[User] = relationship(back_populates="agent_conversations")
    messages: Mapped[list[AgentMessage]] = relationship(back_populates="conversation", cascade="all, delete-orphan")


class AgentMessage(Base):
    __tablename__ = "agent_messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("agent_conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(24))
    content: Mapped[str] = mapped_column(Text)
    specialist: Mapped[str | None] = mapped_column(String(60), nullable=True)
    tool_calls_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    grounding_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now(), index=True)

    conversation: Mapped[AgentConversation] = relationship(back_populates="messages")


# Composite indexes for hot multi-tenant & catalog queries
Index("ix_variant_model_active", Variant.model_id, Variant.is_active)
Index("ix_owner_vehicles_user_created", OwnerVehicle.user_id, OwnerVehicle.created_at)
Index("ix_vehicle_issues_vehicle_status", VehicleIssue.vehicle_id, VehicleIssue.status)
Index("ix_saved_scenarios_user_tab", SavedScenario.user_id, SavedScenario.tab, SavedScenario.created_at)
Index("ix_chargers_city_state", Charger.city, Charger.state)
Index("ix_state_policies_state_vtype", StatePolicy.state, StatePolicy.vehicle_type)
Index("ix_security_events_user_type", SecurityEvent.user_id, SecurityEvent.event_type, SecurityEvent.created_at)
Index("ix_user_sessions_user_active", UserSession.user_id, UserSession.revoked_at, UserSession.expires_at)
