from typing import Literal

from pydantic import BaseModel, Field, model_validator


class RangeRequest(BaseModel):
    model_id: str | None = None
    battery_kwh: float | None = Field(default=None, gt=0, le=300, description="Gross/usable battery capacity in kWh")
    claimed_range_km: float | None = Field(default=None, gt=0, le=2000, description="Official claimed range in km")
    vehicle_type: Literal["car", "two_wheeler", "three_wheeler"] | None = None
    soc_pct: float = Field(default=100.0, gt=0, le=100, description="Starting State of Charge (%)")
    reserve_soc_pct: float = Field(default=10.0, ge=0, lt=50, description="Buffer reserve State of Charge (%)")
    soh_pct: float = Field(default=100.0, ge=40, le=100, description="Battery State of Health (%)")
    ambient_temp_c: float = Field(default=28.0, ge=-10, le=55, description="Ambient temperature (°C)")
    ac_on: bool = Field(default=True, description="Whether cabin AC/climate control is active (cars)")
    driving_mix: Literal["city", "mixed", "highway"] = "mixed"
    avg_speed_kmph: float | None = Field(default=None, gt=0, le=200, description="Optional explicit average speed")
    payload_kg: float = Field(default=150.0, ge=0, le=1000, description="Total passenger + cargo load in kg")
    terrain: Literal["flat", "rolling", "hilly"] = "flat"
    driving_style: Literal["eco", "normal", "spirited"] = "normal"
    regen_level: Literal["low", "medium", "high"] = "medium"

    @model_validator(mode="after")
    def _validate_inputs(self) -> "RangeRequest":
        if not self.model_id and (self.battery_kwh is None or self.claimed_range_km is None):
            raise ValueError("Provide either model_id or both battery_kwh and claimed_range_km.")
        if self.reserve_soc_pct >= self.soc_pct:
            raise ValueError("reserve_soc_pct must be lower than soc_pct.")
        return self


class RangeResponse(BaseModel):
    model_id: str | None
    vehicle_type: str
    battery_kwh: float
    claimed_range_km: float
    effective_usable_kwh: float
    full_charge_real_world_km: float
    usable_range_from_current_soc_km: float
    city_range_km: float
    highway_range_km: float
    efficiency_wh_per_km: float
    range_retention_vs_claimed_pct: float
    factor_breakdown: dict[str, float]
    warnings: list[str]
    is_illustrative: bool = True
    methodology_note: str
