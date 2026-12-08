from pydantic import BaseModel, Field


class VehicleDocuments(BaseModel):
    official_page_url: str | None = None
    brochure_url: str | None = None
    manual_url: str | None = None
    source_title: str | None = None


class EVModel(BaseModel):
    id: str
    make: str
    model: str
    body_type: str
    vehicle_type: str = "car"
    segment: str | None = None
    status: str = "on_sale"
    launch_year: int | None = None
    variant_id: str | None = None
    variant_name: str | None = None
    price_inr: float | None = None
    battery_kwh: float | None = None
    battery_usable_kwh: float | None = None
    chemistry: str | None = None
    range_km: float | None = None
    range_standard: str | None = None
    charging_speed_kw: float | None = None
    ac_charge_kw: float | None = None
    dc_charge_kw: float | None = None
    fast_charge_10_80_min: float | None = None
    charge_time_full_ac_h: float | None = None
    motor_power_kw: float | None = None
    torque_nm: float | None = None
    top_speed_kmph: float | None = None
    seats: int | None = None
    warranty_years: float | None = None
    warranty_km: float | None = None
    safety_rating_stars: float | None = None
    ground_clearance_mm: float | None = None
    weight_kg: float | None = None
    source_type: str = "demo"
    verified: bool = False
    documents: VehicleDocuments = Field(default_factory=VehicleDocuments)


class CatalogFilterOptions(BaseModel):
    vehicle_types: list[str] = Field(default_factory=list)
    manufacturers: list[str] = Field(default_factory=list)
    body_types: list[str] = Field(default_factory=list)
    statuses: list[str] = Field(default_factory=list)
    seats: list[int] = Field(default_factory=list)
    price_min_inr: float | None = None
    price_max_inr: float | None = None
    top_speed_max_kmph: float | None = None
    counts: dict[str, int] = Field(default_factory=dict)
