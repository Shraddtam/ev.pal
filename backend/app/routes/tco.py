from fastapi import APIRouter, HTTPException

from app.models.tco import TcoBreakdown, TcoRequest
from app.services import ev_catalog, tco_calculator

router = APIRouter()


@router.post("/calculate", response_model=TcoBreakdown)
def calculate(req: TcoRequest):
    model = ev_catalog.get_ev_model(req.model_id)
    if model is None:
        raise HTTPException(status_code=404, detail=f"EV model '{req.model_id}' not found")
    if model.price_inr is None or model.battery_kwh is None or model.range_km is None:
        raise HTTPException(
            status_code=422,
            detail=f"EV model '{req.model_id}' is missing required published specs (price, battery, or range).",
        )

    result = tco_calculator.calculate_tco(
        model=model,
        annual_km=req.annual_km,
        state=req.state,
        payment_mode=req.payment_mode,
        ownership_years=req.ownership_years,
        home_tariff_inr_per_kwh=req.home_tariff_inr_per_kwh,
        public_tariff_inr_per_kwh=req.public_tariff_inr_per_kwh,
        home_charging_share_pct=req.home_charging_share_pct,
        loan_down_payment_pct=req.loan_down_payment_pct,
        loan_interest_rate_pct=req.loan_interest_rate_pct,
        loan_tenure_years=req.loan_tenure_years,
        resale_mode=req.resale_mode,
        annual_resale_depreciation_pct=req.annual_resale_depreciation_pct,
        custom_resale_pct=req.custom_resale_pct,
        custom_resale_inr=req.custom_resale_inr,
        include_ice_comparison=req.include_ice_comparison,
        ice_vehicle_price_inr=req.ice_vehicle_price_inr,
        ice_mileage_km_per_litre=req.ice_mileage_km_per_litre,
        fuel_price_inr_per_litre=req.fuel_price_inr_per_litre,
        ice_annual_maintenance_pct=req.ice_annual_maintenance_pct,
        include_sensitivity=True,
    )
    return result
