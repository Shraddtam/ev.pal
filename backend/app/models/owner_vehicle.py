from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

IssueCategory = Literal[
    "battery",
    "charging",
    "motor_drivetrain",
    "brakes_suspension",
    "software_infotainment",
    "hvac_thermal",
    "body_exterior",
    "other",
]
IssueSeverity = Literal["low", "medium", "high", "critical"]
IssueStatus = Literal["open", "reported", "in_service", "resolved"]
DispatchChannel = Literal["smtp_email", "mailto", "gmail_web", "whatsapp", "webhook"]


class OwnerVehicleCreate(BaseModel):
    catalog_model_id: str | None = None
    nickname: str | None = Field(default=None, max_length=160)
    make: str = Field(min_length=1, max_length=120)
    model: str = Field(min_length=1, max_length=160)
    variant_name: str | None = Field(default=None, max_length=160)
    vehicle_type: Literal["car", "two_wheeler", "three_wheeler"] = "car"
    registration_number: str | None = Field(default=None, max_length=40)
    vin: str | None = Field(default=None, max_length=64)
    color: str | None = Field(default=None, max_length=80)
    purchase_date: date | None = None
    purchase_price_inr: float | None = Field(default=None, ge=0)
    odometer_km: float = Field(default=0.0, ge=0, le=2_000_000)
    battery_kwh: float | None = Field(default=None, gt=0, le=300)
    claimed_range_km: float | None = Field(default=None, gt=0, le=2000)
    fast_charge_pct: float = Field(default=20.0, ge=0, le=100)
    climate_zone: Literal["hot", "temperate", "cold"] = "temperate"
    warranty_expiry_date: date | None = None
    insurance_provider: str | None = Field(default=None, max_length=160)
    insurance_policy_no: str | None = Field(default=None, max_length=120)
    insurance_expiry_date: date | None = None
    service_center_name: str | None = Field(default=None, max_length=200)
    service_center_email: str | None = Field(default=None, max_length=255)
    service_center_phone: str | None = Field(default=None, max_length=60)
    service_center_address: str | None = Field(default=None, max_length=1000)
    notes: str | None = Field(default=None, max_length=4000)


class OwnerVehicleUpdate(BaseModel):
    catalog_model_id: str | None = None
    nickname: str | None = Field(default=None, max_length=160)
    make: str | None = Field(default=None, min_length=1, max_length=120)
    model: str | None = Field(default=None, min_length=1, max_length=160)
    variant_name: str | None = Field(default=None, max_length=160)
    vehicle_type: Literal["car", "two_wheeler", "three_wheeler"] | None = None
    registration_number: str | None = Field(default=None, max_length=40)
    vin: str | None = Field(default=None, max_length=64)
    color: str | None = Field(default=None, max_length=80)
    purchase_date: date | None = None
    purchase_price_inr: float | None = Field(default=None, ge=0)
    odometer_km: float | None = Field(default=None, ge=0, le=2_000_000)
    battery_kwh: float | None = Field(default=None, gt=0, le=300)
    claimed_range_km: float | None = Field(default=None, gt=0, le=2000)
    fast_charge_pct: float | None = Field(default=None, ge=0, le=100)
    climate_zone: Literal["hot", "temperate", "cold"] | None = None
    warranty_expiry_date: date | None = None
    insurance_provider: str | None = Field(default=None, max_length=160)
    insurance_policy_no: str | None = Field(default=None, max_length=120)
    insurance_expiry_date: date | None = None
    service_center_name: str | None = Field(default=None, max_length=200)
    service_center_email: str | None = Field(default=None, max_length=255)
    service_center_phone: str | None = Field(default=None, max_length=60)
    service_center_address: str | None = Field(default=None, max_length=1000)
    notes: str | None = Field(default=None, max_length=4000)


class VehicleHealthSnapshot(BaseModel):
    age_months: float
    estimated_soh_pct: float | None = None
    estimated_real_range_km: float | None = None
    open_issues_count: int = 0


class OwnerVehicleOut(BaseModel):
    id: int
    catalog_model_id: str | None
    nickname: str | None
    make: str
    model: str
    variant_name: str | None
    vehicle_type: str
    registration_number: str | None
    vin: str | None
    color: str | None
    purchase_date: date | None
    purchase_price_inr: float | None
    odometer_km: float
    battery_kwh: float | None
    claimed_range_km: float | None
    fast_charge_pct: float
    climate_zone: str
    warranty_expiry_date: date | None
    insurance_provider: str | None
    insurance_policy_no: str | None
    insurance_expiry_date: date | None
    service_center_name: str | None
    service_center_email: str | None
    service_center_phone: str | None
    service_center_address: str | None
    notes: str | None
    documents: dict[str, str | None] = Field(default_factory=dict)
    health_snapshot: VehicleHealthSnapshot
    created_at: datetime


class IssueAttachmentOut(BaseModel):
    id: int
    issue_id: int
    original_filename: str
    content_type: str
    size_bytes: int
    caption: str | None
    url: str
    is_image: bool
    created_at: datetime


class IssueDispatchOut(BaseModel):
    id: int
    issue_id: int
    channel: str
    recipient_name: str | None
    recipient_contact: str
    subject: str | None
    status: str
    delivery_detail: str | None
    created_at: datetime


class VehicleIssueCreate(BaseModel):
    title: str = Field(min_length=3, max_length=240)
    category: IssueCategory = "other"
    severity: IssueSeverity = "medium"
    status: IssueStatus = "open"
    occurred_at: date | None = None
    odometer_km: float | None = Field(default=None, ge=0, le=2_000_000)
    symptoms: str = Field(min_length=5, max_length=8000)
    warning_lights: str | None = Field(default=None, max_length=255)
    environment_notes: str | None = Field(default=None, max_length=2000)
    resolution_notes: str | None = Field(default=None, max_length=2000)


class VehicleIssueUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=240)
    category: IssueCategory | None = None
    severity: IssueSeverity | None = None
    status: IssueStatus | None = None
    occurred_at: date | None = None
    odometer_km: float | None = Field(default=None, ge=0, le=2_000_000)
    symptoms: str | None = Field(default=None, min_length=5, max_length=8000)
    warning_lights: str | None = Field(default=None, max_length=255)
    environment_notes: str | None = Field(default=None, max_length=2000)
    resolution_notes: str | None = Field(default=None, max_length=2000)


class VehicleIssueOut(BaseModel):
    id: int
    vehicle_id: int
    title: str
    category: str
    severity: str
    status: str
    occurred_at: date | None
    odometer_km: float | None
    symptoms: str
    warning_lights: str | None
    environment_notes: str | None
    resolution_notes: str | None
    attachments: list[IssueAttachmentOut] = Field(default_factory=list)
    dispatches: list[IssueDispatchOut] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class DraftIssueMessageRequest(BaseModel):
    recipient_name: str | None = Field(default=None, max_length=200)
    custom_note: str | None = Field(default=None, max_length=1000)
    use_ai: bool = True


class DraftIssueMessageResponse(BaseModel):
    subject: str
    body: str
    generated_by: str


class DispatchIssueRequest(BaseModel):
    channel: DispatchChannel
    recipient_contact: str = Field(min_length=3, max_length=320)
    recipient_name: str | None = Field(default=None, max_length=200)
    subject: str | None = Field(default=None, max_length=300)
    message_body: str | None = Field(default=None, max_length=10000)
    custom_note: str | None = Field(default=None, max_length=1000)
    use_ai_draft_if_empty: bool = True


class DispatchIssueResponse(BaseModel):
    dispatch: IssueDispatchOut
    subject: str
    message_body: str
    action_url: str | None = None
    secondary_url: str | None = None
    smtp_sent: bool = False
    instructions: str
    extra: dict[str, Any] = Field(default_factory=dict)
