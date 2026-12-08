from typing import Literal

from pydantic import BaseModel, Field


class SohRequest(BaseModel):
    age_months: float = Field(ge=0, le=240, description="Vehicle age in months")
    mileage_km: float = Field(ge=0, le=1_000_000, description="Total odometer reading in km")
    fast_charge_pct: float = Field(ge=0, le=100, description="% of charges that are DC fast-charging")
    climate_zone: Literal["hot", "temperate", "cold"]
    # Extended battery & usage inputs
    chemistry: Literal["unknown", "LFP", "NMC", "NCA"] = "unknown"
    pack_size_kwh: float | None = Field(default=None, gt=0, le=250)
    avg_soc_pct: float | None = Field(default=None, ge=0, le=100)
    cycle_count: int | None = Field(default=None, ge=0, le=10000)
    parking_condition: Literal["shaded_garage", "covered", "open_sun"] = "covered"
    depth_of_discharge_pct: float | None = Field(default=None, gt=0, le=100)
    driving_style: Literal["gentle", "normal", "aggressive"] = "normal"


class SohResponse(BaseModel):
    estimated_soh_pct: float
    base_ml_soh_pct: float
    confidence_interval_low_pct: float | None = None
    confidence_interval_high_pct: float | None = None
    estimated_years_to_80pct_soh: float | None = None
    feature_contributions: dict[str, float] = Field(default_factory=dict)
    estimated_cycles: int | None = None
    adjustment_breakdown: dict[str, float] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    training_range: dict[str, list[float]] = Field(default_factory=dict)
    model_type: str
    is_illustrative: bool = True
    note: str
