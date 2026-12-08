"""
Battery State-of-Health (SOH) estimation service.

Loads the scikit-learn pipeline trained by ml/train_soh_model.py and exposes
a simple predict() function. No LLM is involved in producing the numeric
estimate — it comes entirely from the trained regression model, consistent
with the project's "numbers are computed, not hallucinated" principle.
"""

from functools import lru_cache
import csv
import hashlib
import io
import json
import numpy as np

import joblib
import pandas as pd

from app.config import SOH_MODEL_PATH
from app.observability import log_event

FEATURE_COLUMNS = ["age_months", "mileage_km", "fast_charge_pct", "climate_zone"]


@lru_cache(maxsize=1)
def _load_model():
    return joblib.load(SOH_MODEL_PATH)


def predict_soh(age_months: float, mileage_km: float, fast_charge_pct: float, climate_zone: str) -> float:
    model = _load_model()
    row = pd.DataFrame(
        [{
            "age_months": age_months,
            "mileage_km": mileage_km,
            "fast_charge_pct": fast_charge_pct,
            "climate_zone": climate_zone,
        }],
        columns=FEATURE_COLUMNS,
    )
    prediction = model.predict(row)[0]
    # Clamp to a sane physical range for display purposes.
    result = float(max(0.0, min(100.0, prediction)))
    feature_hash = hashlib.sha256(json.dumps({
        "age_months": age_months, "mileage_km": mileage_km,
        "fast_charge_pct": fast_charge_pct, "climate_zone": climate_zone,
    }, sort_keys=True).encode()).hexdigest()[:16]
    warnings = []
    if age_months > 180 or mileage_km > 250_000:
        warnings.append("out_of_training_range")
    log_event("ml", "soh_predicted", model_version="synthetic-rf-v1", input_feature_hash=feature_hash,
              estimated_soh_pct=round(result, 2), out_of_range_warnings=warnings)
    return result


_TRAINING_RANGE = {
    "age_months": [0.0, 96.0],
    "mileage_km": [0.0, 200_000.0],
    "fast_charge_pct": [0.0, 100.0],
}

_CHEMISTRY_DELTA = {
    "unknown": 0.0,
    "LFP": 0.6,
    "NMC": 0.0,
    "NCA": -0.4,
}

_PARKING_DELTA = {
    "shaded_garage": 0.4,
    "covered": 0.0,
    "open_sun": -0.8,
}

_STYLE_DELTA = {
    "gentle": 0.3,
    "normal": 0.0,
    "aggressive": -0.7,
}


def predict_soh_detailed(
    *,
    age_months: float,
    mileage_km: float,
    fast_charge_pct: float,
    climate_zone: str,
    chemistry: str = "unknown",
    pack_size_kwh: float | None = None,
    avg_soc_pct: float | None = None,
    cycle_count: int | None = None,
    parking_condition: str = "covered",
    depth_of_discharge_pct: float | None = None,
    driving_style: str = "normal",
) -> dict:
    """Combine the RandomForest ML baseline with validated range warnings and
    transparent, deterministic adjustments for extended battery/usage inputs."""
    base_ml = predict_soh(
        age_months=age_months,
        mileage_km=mileage_km,
        fast_charge_pct=fast_charge_pct,
        climate_zone=climate_zone,
    )

    warnings: list[str] = []
    if age_months > 96:
        warnings.append(
            f"Vehicle age ({age_months:.0f} months) exceeds the synthetic model's 0–96 month training range; "
            "tree-based predictions flatten outside training bounds."
        )
    if mileage_km > 200_000:
        warnings.append(
            f"Odometer ({mileage_km:,.0f} km) exceeds the synthetic model's 0–200,000 km training range; "
            "treat extrapolation as directional only."
        )
    if age_months <= 1 and mileage_km > 5_000:
        warnings.append("High odometer reading for a <=1 month old vehicle; verify age and mileage inputs.")

    # Estimate cycle count if pack_size_kwh is provided (~6.5 km/kWh average proxy).
    derived_cycles: int | None = None
    if pack_size_kwh is not None and pack_size_kwh > 0:
        dod_frac = (depth_of_discharge_pct / 100.0) if depth_of_discharge_pct else 0.7
        km_per_full_cycle = pack_size_kwh * 6.5
        derived_cycles = int(round(mileage_km / max(km_per_full_cycle, 1.0)))
        if cycle_count is not None and mileage_km > 1000:
            if cycle_count > derived_cycles * 3.0 or (derived_cycles > 50 and cycle_count < derived_cycles * 0.25):
                warnings.append(
                    f"Reported cycle count ({cycle_count}) differs substantially from ~{derived_cycles} full-equivalent "
                    f"cycles implied by {mileage_km:,.0f} km and a {pack_size_kwh} kWh pack (DoD ~{int(dod_frac * 100)}%)."
                )

    effective_cycles = cycle_count if cycle_count is not None else derived_cycles

    if avg_soc_pct is not None and avg_soc_pct >= 90 and chemistry in ("NMC", "NCA", "unknown"):
        warnings.append("Keeping NMC/NCA packs routinely near 90–100% SOC accelerates calendar fade.")
    if depth_of_discharge_pct is not None and depth_of_discharge_pct >= 85:
        warnings.append("Deep daily discharge cycles (>=85% DoD) increase mechanical stress on battery electrodes.")
    if parking_condition == "open_sun" and climate_zone == "hot":
        warnings.append("Open-sun parking in a hot climate increases thermal soak and accelerates calendar aging.")

    # Scale secondary deterministic adjustments by age exposure (0..1 over 24 months)
    # so brand-new packs stay near base ML output.
    exposure = min(1.0, max(0.15, age_months / 24.0)) if (age_months > 0 or mileage_km > 0) else 0.0
    chemistry_delta = _CHEMISTRY_DELTA.get(chemistry, 0.0) * exposure
    parking_delta = _PARKING_DELTA.get(parking_condition, 0.0) * exposure
    style_delta = _STYLE_DELTA.get(driving_style, 0.0) * exposure

    soc_dod_delta = 0.0
    if avg_soc_pct is not None:
        if avg_soc_pct > 85:
            soc_dod_delta -= ((avg_soc_pct - 85.0) / 15.0) * (0.4 if chemistry == "LFP" else 1.0) * exposure
        elif 45 <= avg_soc_pct <= 75:
            soc_dod_delta += 0.3 * exposure
    if depth_of_discharge_pct is not None and depth_of_discharge_pct > 75:
        soc_dod_delta -= ((depth_of_discharge_pct - 75.0) / 25.0) * 0.6 * exposure

    cycle_delta = 0.0
    if effective_cycles is not None and effective_cycles > 800:
        cycle_delta = -min(3.5, ((effective_cycles - 800) / 400.0) * 1.2)

    pack_delta = 0.0
    if pack_size_kwh is not None and pack_size_kwh < 10.0 and mileage_km > 20_000:
        # Smaller two-wheeler packs accumulate more cycles per km.
        pack_delta = -min(1.5, (mileage_km / 50_000.0) * 0.6)

    total_delta = chemistry_delta + parking_delta + style_delta + soc_dod_delta + cycle_delta + pack_delta
    adjusted = float(max(0.0, min(100.0, base_ml + total_delta)))

    # Compute 90% prediction interval from individual trees in the RandomForest ensemble
    ci_low: float | None = None
    ci_high: float | None = None
    try:
        pipeline = _load_model()
        rf = pipeline.named_steps.get("model")
        pre = pipeline.named_steps.get("preprocess")
        if rf is not None and pre is not None and hasattr(rf, "estimators_"):
            row_df = pd.DataFrame(
                [{"age_months": age_months, "mileage_km": mileage_km, "fast_charge_pct": fast_charge_pct, "climate_zone": climate_zone}],
                columns=FEATURE_COLUMNS,
            )
            X_trans = pre.transform(row_df)
            tree_preds = np.array([float(t.predict(X_trans)[0]) for t in rf.estimators_]) + total_delta
            ci_low = round(float(max(0.0, min(100.0, np.percentile(tree_preds, 5)))), 2)
            ci_high = round(float(max(0.0, min(100.0, np.percentile(tree_preds, 95)))), 2)
    except Exception:
        ci_low = None
        ci_high = None

    # Estimate Remaining Useful Life (RUL) to 80% SOH threshold
    rul_years: float | None = None
    if adjusted <= 80.0:
        rul_years = 0.0
    elif age_months >= 3.0:
        degradation_per_year = max(0.8, (100.0 - adjusted) / (age_months / 12.0))
        rul_years = round(min(25.0, (adjusted - 80.0) / degradation_per_year), 1)
    else:
        rul_years = 10.0

    # Local sensitivity feature contributions relative to a brand-new baseline
    feature_contribs = explain_soh(age_months, mileage_km, fast_charge_pct, climate_zone)["contributions"]

    return {
        "estimated_soh_pct": round(adjusted, 2),
        "base_ml_soh_pct": round(base_ml, 2),
        "confidence_interval_low_pct": ci_low,
        "confidence_interval_high_pct": ci_high,
        "estimated_years_to_80pct_soh": rul_years,
        "feature_contributions": feature_contribs,
        "estimated_cycles": effective_cycles,
        "adjustment_breakdown": {
            "chemistry": round(chemistry_delta, 2),
            "parking": round(parking_delta, 2),
            "driving_style": round(style_delta, 2),
            "soc_and_dod": round(soc_dod_delta, 2),
            "cycle_count": round(cycle_delta, 2),
            "pack_size_effect": round(pack_delta, 2),
        },
        "warnings": warnings,
        "training_range": _TRAINING_RANGE,
    }


def explain_soh(age_months: float, mileage_km: float, fast_charge_pct: float, climate_zone: str) -> dict:
    """Compute local sensitivity feature contributions relative to a new temperate baseline."""
    baseline = predict_soh(0.0, 0.0, 0.0, "temperate")
    after_age = predict_soh(age_months, 0.0, 0.0, "temperate")
    after_miles = predict_soh(age_months, mileage_km, 0.0, "temperate")
    after_fast = predict_soh(age_months, mileage_km, fast_charge_pct, "temperate")
    after_climate = predict_soh(age_months, mileage_km, fast_charge_pct, climate_zone)
    return {
        "status": "ok",
        "baseline_soh_pct": round(baseline, 2),
        "predicted_soh_pct": round(after_climate, 2),
        "contributions": {
            "age_months": round(after_age - baseline, 2),
            "mileage_km": round(after_miles - after_age, 2),
            "fast_charge_pct": round(after_fast - after_miles, 2),
            "climate_zone": round(after_climate - after_fast, 2),
        },
    }


def analyze_bms_csv(csv_bytes: bytes) -> dict:
    """Parse an OBD-II / BMS telemetry CSV log and compute SOH estimates + anomaly flags."""
    text = csv_bytes.decode("utf-8", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        raise ValueError("Uploaded CSV contains no telemetry rows.")

    last = {str(k).strip().lower(): str(v).strip() for k, v in rows[-1].items() if k is not None}
    age_months = float(last.get("age_months") or 24.0)
    mileage_km = float(last.get("mileage_km") or last.get("odometer_km") or 20000.0)
    fast_charge_pct = float(last.get("fast_charge_pct") or 20.0)
    climate = last.get("climate_zone") or "temperate"
    if climate not in {"hot", "temperate", "cold"}:
        climate = "temperate"

    est = predict_soh_detailed(
        age_months=max(0.0, min(240.0, age_months)),
        mileage_km=max(0.0, min(1_000_000.0, mileage_km)),
        fast_charge_pct=max(0.0, min(100.0, fast_charge_pct)),
        climate_zone=climate,
    )
    reported_soh = float(last["soh_pct"]) if last.get("soh_pct") else None
    anomalies: list[str] = []
    if reported_soh is not None and abs(reported_soh - est["estimated_soh_pct"]) > 6.0:
        anomalies.append(
            f"BMS-reported SOH ({reported_soh:.1f}%) diverges by >6 pp from expected fleet baseline ({est['estimated_soh_pct']:.1f}%)."
        )
    if last.get("pack_temp_c") and float(last["pack_temp_c"]) >= 45.0:
        anomalies.append(f"High pack temperature recorded in log ({last['pack_temp_c']}°C).")

    return {
        "rows_parsed": len(rows),
        "latest_inputs": {
            "age_months": age_months,
            "mileage_km": mileage_km,
            "fast_charge_pct": fast_charge_pct,
            "climate_zone": climate,
        },
        "reported_bms_soh_pct": reported_soh,
        "estimate": est,
        "anomalies": anomalies,
    }
