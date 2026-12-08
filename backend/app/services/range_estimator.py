"""
Deterministic real-world EV range estimator.

Pure physics-proxy adjustments over homologated (ARAI/MIDC/WMTC) range and
battery capacity. Every adjustment factor is deterministic and itemized in the
response so no figure is ever guessed or hallucinated.
"""

from __future__ import annotations

import hashlib

from app.observability import log_event

_HOMOLOGATION_FACTOR = {
    "car": 0.80,
    "two_wheeler": 0.78,
    "three_wheeler": 0.78,
}

_DRIVING_MIX_FACTOR = {
    "city": 1.04,
    "mixed": 1.00,
    "highway": 0.86,
}

_TERRAIN_FACTOR = {
    "flat": 1.00,
    "rolling": 0.94,
    "hilly": 0.85,
}

_STYLE_FACTOR = {
    "eco": 1.07,
    "normal": 1.00,
    "spirited": 0.88,
}

_REGEN_FACTOR = {
    "low": 0.96,
    "medium": 1.00,
    "high": 1.03,
}


def _temperature_factor(ambient_temp_c: float) -> float:
    if ambient_temp_c < 20.0:
        return round(max(0.72, 1.0 - (20.0 - ambient_temp_c) * 0.008), 4)
    if ambient_temp_c > 32.0:
        return round(max(0.88, 1.0 - (ambient_temp_c - 32.0) * 0.004), 4)
    return 1.0


def _speed_factor(vehicle_type: str, driving_mix: str, avg_speed_kmph: float | None) -> float:
    if avg_speed_kmph is None:
        return _DRIVING_MIX_FACTOR[driving_mix]
    ref_speed = 50.0 if vehicle_type == "car" else 35.0
    if avg_speed_kmph <= ref_speed:
        # Lower speeds reduce aerodynamic drag slightly, capped for auxiliary loads.
        bonus = min(0.08, (ref_speed - avg_speed_kmph) * 0.003)
        return round(1.0 + bonus, 4)
    penalty = (avg_speed_kmph - ref_speed) * (0.0045 if vehicle_type == "car" else 0.0065)
    return round(max(0.62, 1.0 - penalty), 4)


def _ac_factor(vehicle_type: str, ac_on: bool, ambient_temp_c: float) -> float:
    if vehicle_type != "car" or not ac_on:
        return 1.0
    return 0.89 if ambient_temp_c >= 35.0 else 0.92


def _payload_factor(vehicle_type: str, payload_kg: float) -> float:
    extra_kg = max(payload_kg - 75.0, 0.0)
    rate = 0.00025 if vehicle_type == "car" else 0.0008
    return round(max(0.82, 1.0 - extra_kg * rate), 4)


def estimate_range(
    *,
    battery_kwh: float,
    claimed_range_km: float,
    vehicle_type: str = "car",
    model_id: str | None = None,
    soc_pct: float = 100.0,
    reserve_soc_pct: float = 10.0,
    soh_pct: float = 100.0,
    ambient_temp_c: float = 28.0,
    ac_on: bool = True,
    driving_mix: str = "mixed",
    avg_speed_kmph: float | None = None,
    payload_kg: float = 150.0,
    terrain: str = "flat",
    driving_style: str = "normal",
    regen_level: str = "medium",
) -> dict:
    """Compute real-world full-charge and usable-SOC range deterministically."""
    vtype = vehicle_type if vehicle_type in _HOMOLOGATION_FACTOR else "car"
    homologation = _HOMOLOGATION_FACTOR[vtype]
    soh_factor = round(soh_pct / 100.0, 4)
    speed_factor = _speed_factor(vtype, driving_mix, avg_speed_kmph)
    temp_factor = _temperature_factor(ambient_temp_c)
    ac_factor = _ac_factor(vtype, ac_on, ambient_temp_c)
    payload_factor = _payload_factor(vtype, payload_kg)
    terrain_factor = _TERRAIN_FACTOR[terrain]
    style_factor = _STYLE_FACTOR[driving_style]
    regen_factor = _REGEN_FACTOR[regen_level]
    if regen_level == "high" and driving_mix == "city":
        regen_factor = round(regen_factor + 0.02, 4)

    combined_conditions_factor = (
        homologation
        * speed_factor
        * temp_factor
        * ac_factor
        * payload_factor
        * terrain_factor
        * style_factor
        * regen_factor
    )

    full_charge_real_world_km = claimed_range_km * soh_factor * combined_conditions_factor
    usable_soc_fraction = max(soc_pct - reserve_soc_pct, 0.0) / 100.0
    usable_range_km = claimed_range_km * soh_factor * usable_soc_fraction * combined_conditions_factor
    effective_usable_kwh = battery_kwh * soh_factor * usable_soc_fraction

    # Quick city vs highway reference at the same SOH, temp, AC, payload, terrain, style.
    non_speed_factor = (
        homologation
        * soh_factor
        * temp_factor
        * ac_factor
        * payload_factor
        * terrain_factor
        * style_factor
        * _REGEN_FACTOR[regen_level]
    )
    city_range_km = claimed_range_km * non_speed_factor * _DRIVING_MIX_FACTOR["city"] * (1.02 if regen_level == "high" else 1.0)
    highway_range_km = claimed_range_km * non_speed_factor * _DRIVING_MIX_FACTOR["highway"]

    full_pack_usable_kwh = battery_kwh * soh_factor
    efficiency_wh_per_km = (
        (full_pack_usable_kwh * 1000.0) / full_charge_real_world_km
        if full_charge_real_world_km > 0
        else 0.0
    )

    warnings: list[str] = []
    if ambient_temp_c >= 42.0:
        warnings.append("High ambient heat (>=42°C) increases cabin AC draw and battery thermal cooling demand.")
    elif ambient_temp_c <= 5.0:
        warnings.append("Cold ambient temperature (<=5°C) increases battery internal resistance and reduces effective range.")
    if soc_pct - reserve_soc_pct < 15.0:
        warnings.append("Available SOC above your reserve buffer is below 15%; plan a charging stop soon.")
    if soh_pct < 80.0:
        warnings.append("Battery SOH below 80% noticeably reduces usable pack energy compared to factory specs.")
    if avg_speed_kmph is not None and avg_speed_kmph >= 100.0 and vtype == "car":
        warnings.append("Sustained highway speeds >=100 km/h significantly raise aerodynamic drag and cut EV range.")

    result = {
        "model_id": model_id,
        "vehicle_type": vtype,
        "battery_kwh": round(battery_kwh, 2),
        "claimed_range_km": round(claimed_range_km, 1),
        "effective_usable_kwh": round(effective_usable_kwh, 2),
        "full_charge_real_world_km": round(full_charge_real_world_km, 1),
        "usable_range_from_current_soc_km": round(usable_range_km, 1),
        "city_range_km": round(city_range_km, 1),
        "highway_range_km": round(highway_range_km, 1),
        "efficiency_wh_per_km": round(efficiency_wh_per_km, 1),
        "range_retention_vs_claimed_pct": round((full_charge_real_world_km / claimed_range_km) * 100.0, 1),
        "factor_breakdown": {
            "homologation_to_real_world": round(homologation, 3),
            "battery_soh": round(soh_factor, 3),
            "speed_and_driving_mix": round(speed_factor, 3),
            "ambient_temperature": round(temp_factor, 3),
            "ac_climate_load": round(ac_factor, 3),
            "payload": round(payload_factor, 3),
            "terrain": round(terrain_factor, 3),
            "driving_style": round(style_factor, 3),
            "regenerative_braking": round(regen_factor, 3),
        },
        "warnings": warnings,
        "methodology_note": (
            "Deterministic physics-proxy adjustment starting from claimed/homologated range "
            "and scaling by battery SOH, usable SOC window, speed/driving mix, temperature, AC, "
            "payload, terrain, driving style, and regen. Illustrative estimate, not a telematics reading."
        ),
    }
    log_event(
        "ml",
        "range_estimated",
        model_id=model_id,
        vehicle_type=vtype,
        input_feature_hash=hashlib.sha256(
            f"{model_id}|{battery_kwh}|{claimed_range_km}|{soc_pct}|{soh_pct}|{driving_mix}|{ambient_temp_c}".encode()
        ).hexdigest()[:16],
        full_charge_real_world_km=result["full_charge_real_world_km"],
        usable_range_from_current_soc_km=result["usable_range_from_current_soc_km"],
        model_version="range-v1",
    )
    return result
