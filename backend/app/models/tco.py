from typing import Literal

from pydantic import BaseModel, Field


class TcoRequest(BaseModel):
    model_id: str
    annual_km: float = Field(gt=0, description="Estimated km driven per year")
    state: str = Field(description="Indian state, used to look up state subsidy")
    payment_mode: Literal["cash", "loan"] = "cash"
    ownership_years: int = Field(gt=0, le=20, description="Years of ownership to project")
    # Tariff & charging mix
    home_tariff_inr_per_kwh: float | None = Field(default=None, ge=0, le=50)
    public_tariff_inr_per_kwh: float = Field(default=18.0, ge=0, le=80)
    home_charging_share_pct: float = Field(default=80.0, ge=0, le=100)
    # Loan controls
    loan_down_payment_pct: float | None = Field(default=None, ge=0, le=95)
    loan_interest_rate_pct: float | None = Field(default=None, ge=0, le=35)
    loan_tenure_years: int | None = Field(default=None, ge=1, le=15)
    # Resale controls
    resale_mode: Literal["auto", "custom_pct", "custom_value"] = "auto"
    annual_resale_depreciation_pct: float | None = Field(default=None, ge=0, le=40)
    custom_resale_pct: float | None = Field(default=None, ge=0, le=100)
    custom_resale_inr: float | None = Field(default=None, ge=0)
    # ICE comparison
    include_ice_comparison: bool = True
    ice_vehicle_price_inr: float | None = Field(default=None, ge=0)
    ice_mileage_km_per_litre: float | None = Field(default=None, gt=0, le=120)
    fuel_price_inr_per_litre: float = Field(default=105.0, gt=0, le=300)
    ice_annual_maintenance_pct: float = Field(default=2.5, ge=0, le=20)


class LoanBreakdown(BaseModel):
    down_payment_inr: float
    principal_inr: float
    monthly_emi_inr: float
    total_interest_inr: float
    total_paid_inr: float
    interest_rate_pct: float | None = None
    tenure_years: int | None = None
    down_payment_pct: float | None = None


class YearlyComparisonPoint(BaseModel):
    year: int
    ev_cumulative_tco_inr: float
    ice_cumulative_tco_inr: float
    ev_cumulative_outlay_inr: float
    ice_cumulative_outlay_inr: float


class IceComparison(BaseModel):
    ice_price_inr: float
    ice_price_is_assumed: bool
    ice_mileage_km_per_litre: float
    fuel_price_inr_per_litre: float
    ice_fuel_cost_annual_inr: float
    ice_fuel_cost_total_inr: float
    ice_maintenance_total_inr: float
    ice_insurance_total_inr: float
    ice_loan_interest_inr: float
    ice_resale_value_inr: float
    ice_total_cost_of_ownership_inr: float
    net_savings_with_ev_inr: float
    ev_cost_per_km_inr: float
    ice_cost_per_km_inr: float
    break_even_years: float | None
    break_even_km: float | None
    yearly_cumulative: list[YearlyComparisonPoint]


class KmSensitivityPoint(BaseModel):
    label: str
    annual_km: float
    ev_tco_inr: float
    ice_tco_inr: float | None = None
    ev_cost_per_km_inr: float


class TariffSensitivityPoint(BaseModel):
    tariff_inr_per_kwh: float
    ev_tco_inr: float
    ev_running_total_inr: float
    ev_cost_per_km_inr: float


class TcoSensitivity(BaseModel):
    by_annual_km: list[KmSensitivityPoint]
    by_tariff: list[TariffSensitivityPoint]


class TcoBreakdown(BaseModel):
    model_id: str
    base_price_inr: float
    central_subsidy_inr: float
    state_subsidy_inr: float
    total_subsidy_inr: float
    effective_purchase_price_inr: float
    running_cost_annual_inr: float
    running_cost_total_inr: float
    home_charging_cost_total_inr: float = 0.0
    public_charging_cost_total_inr: float = 0.0
    effective_tariff_inr_per_kwh: float = 8.0
    maintenance_cost_annual_inr: float
    maintenance_cost_total_inr: float
    insurance_cost_total_inr: float
    loan: LoanBreakdown | None
    resale_value_inr: float
    total_cost_of_ownership_inr: float
    cost_per_km_inr: float = 0.0
    monthly_cost_inr: float = 0.0
    ownership_years: int
    assumptions_used: dict
    ice_comparison: IceComparison | None = None
    sensitivity: TcoSensitivity | None = None
