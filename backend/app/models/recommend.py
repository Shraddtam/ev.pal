from typing import Literal

from pydantic import BaseModel, Field


class RecommendWeights(BaseModel):
    """Weights must be non-negative; they're normalized internally so they
    don't need to sum to 1 — the frontend sliders can be intuitive 0-100."""
    cost: float = Field(default=40, ge=0)
    range: float = Field(default=25, ge=0)
    battery_health: float = Field(default=20, ge=0)
    charging_speed: float = Field(default=15, ge=0)


class RecommendRequest(BaseModel):
    budget_inr: float = Field(gt=0)
    daily_km: float = Field(gt=0)
    state: str
    payment_mode: Literal["cash", "loan"] = "cash"
    ownership_years: int = Field(default=5, gt=0, le=20)
    # Assume a representative usage profile for the SOH-adjusted resale note,
    # since the recommendation view doesn't collect full SOH inputs.
    assumed_climate_zone: Literal["hot", "temperate", "cold"] = "temperate"
    assumed_fast_charge_pct: float = Field(default=20, ge=0, le=100)
    weights: RecommendWeights = Field(default_factory=RecommendWeights)
    # Extended buyer preferences & filters
    city: str | None = None
    vehicle_type: Literal["all", "car", "two_wheeler"] = "all"
    charging_access: Literal["home_and_public", "home_only", "public_only", "workplace"] = "home_and_public"
    trip_pattern: Literal["city_commute", "mixed", "frequent_highway"] = "mixed"
    longest_weekly_trip_km: float | None = Field(default=None, ge=0, le=2000)
    preferred_brands: list[str] = Field(default_factory=list)
    body_types: list[str] = Field(default_factory=list)
    min_seats: int | None = Field(default=None, ge=1, le=12)
    priority_preference: Literal["balanced", "lowest_tco", "max_range", "fast_charging", "battery_longevity"] = "balanced"


class ScoreBreakdown(BaseModel):
    cost_score: float
    range_score: float
    battery_health_score: float
    charging_speed_score: float
    cost_contrib: float
    range_contrib: float
    battery_health_contrib: float
    charging_speed_contrib: float


class RecommendedModel(BaseModel):
    model_id: str
    make: str
    model: str
    vehicle_type: str = "car"
    body_type: str = "SUV"
    within_budget: bool
    meets_trip_requirement: bool = True
    estimated_real_range_km: float = 0.0
    score: float
    score_breakdown: ScoreBreakdown | None = None
    tco: dict
    projected_soh_pct: float
    soh_adjusted_resale_note: str


class SensitivityScenario(BaseModel):
    scenario: str
    weights: dict[str, float]
    top_model_id: str
    top_model_name: str
    top_score: float
    top_within_budget: bool


class RecommendResponse(BaseModel):
    weights_used: RecommendWeights
    results: list[RecommendedModel]
    sensitivity: list[SensitivityScenario] = Field(default_factory=list)
