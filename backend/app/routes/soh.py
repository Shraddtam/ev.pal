from fastapi import APIRouter, File, HTTPException, UploadFile

from app.models.soh import SohRequest, SohResponse
from app.services import soh_estimator

router = APIRouter()


@router.post("/estimate", response_model=SohResponse)
def estimate(req: SohRequest):
    try:
        details = soh_estimator.predict_soh_detailed(
            age_months=req.age_months,
            mileage_km=req.mileage_km,
            fast_charge_pct=req.fast_charge_pct,
            climate_zone=req.climate_zone,
            chemistry=req.chemistry,
            pack_size_kwh=req.pack_size_kwh,
            avg_soc_pct=req.avg_soc_pct,
            cycle_count=req.cycle_count,
            parking_condition=req.parking_condition,
            depth_of_discharge_pct=req.depth_of_discharge_pct,
            driving_style=req.driving_style,
        )
    except FileNotFoundError:
        raise HTTPException(
            status_code=503,
            detail="SOH model artifact not found. Run ml/train_soh_model.py first.",
        )

    return SohResponse(
        estimated_soh_pct=details["estimated_soh_pct"],
        base_ml_soh_pct=details["base_ml_soh_pct"],
        confidence_interval_low_pct=details.get("confidence_interval_low_pct"),
        confidence_interval_high_pct=details.get("confidence_interval_high_pct"),
        estimated_years_to_80pct_soh=details.get("estimated_years_to_80pct_soh"),
        feature_contributions=details.get("feature_contributions", {}),
        estimated_cycles=details["estimated_cycles"],
        adjustment_breakdown=details["adjustment_breakdown"],
        warnings=details["warnings"],
        training_range=details["training_range"],
        model_type="RandomForestRegressor (200 trees, 90% CI + RUL + local attribution)",
        note=(
            "Baseline SOH and 90% confidence interval come from the scikit-learn RandomForestRegressor "
            "(200 trees) trained on synthetic fleet aging data. Chemistry, SOC/DoD, cycle, parking, and "
            "driving-style modifiers are deterministic heuristics."
        ),
    )


@router.post("/import-csv")
async def import_bms_csv(file: UploadFile = File(...)):
    """Ingest an OBD-II / BMS telemetry CSV log and compute SOH + anomaly report."""
    raw = await file.read()
    if not raw or len(raw) > 5 * 1024 * 1024:
        raise HTTPException(status_code=422, detail="CSV file must be non-empty and under 5 MB.")
    try:
        return soh_estimator.analyze_bms_csv(raw)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/explain")
def explain(
    age_months: float,
    mileage_km: float,
    fast_charge_pct: float,
    climate_zone: str,
):
    """Return local feature sensitivity attributions for the SOH prediction."""
    return soh_estimator.explain_soh(age_months, mileage_km, fast_charge_pct, climate_zone)
