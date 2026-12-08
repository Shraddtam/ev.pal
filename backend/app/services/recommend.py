"""
Recommendation service.

This is the MVP stand-in for the full "Recommendation Agent" + MCDM scoring
described in the synopsis. It's a transparent, weighted-sum scoring formula
over normalized criteria — deliberately simple and auditable rather than a
black-box ranker, and the weights are exposed to the frontend so the user
can adjust them and see the ranking change live.

It calls the TCO calculator and SOH estimator services directly (no HTTP
hop, no orchestrator yet) — this is exactly the "clean service-layer
boundary" the project brief asks the MVP to leave, so a real orchestrator
agent can be dropped in later to call these same functions.
"""

from app.models.recommend import RecommendWeights
from app.services import ev_catalog, range_estimator, soh_estimator, tco_calculator

_CHARGING_ACCESS_DEFAULTS = {
    "home_only": {"home_share_pct": 95.0, "fast_charge_pct": 5.0},
    "home_and_public": {"home_share_pct": 80.0, "fast_charge_pct": 20.0},
    "workplace": {"home_share_pct": 70.0, "fast_charge_pct": 25.0},
    "public_only": {"home_share_pct": 15.0, "fast_charge_pct": 75.0},
}

_TRIP_PATTERN_TO_MIX = {
    "city_commute": "city",
    "mixed": "mixed",
    "frequent_highway": "highway",
}


def _normalize(values: list[float], higher_is_better: bool) -> list[float]:
    """Min-max normalize a list of values to [0, 1]. If all values are equal,
    everyone gets a neutral 0.5 score rather than a divide-by-zero."""
    if not values:
        return []
    lo, hi = min(values), max(values)
    if hi == lo:
        return [0.5 for _ in values]
    if higher_is_better:
        return [(v - lo) / (hi - lo) for v in values]
    return [(hi - v) / (hi - lo) for v in values]


def _normalized_weights(weights: RecommendWeights) -> tuple[float, float, float, float]:
    total_weight = weights.cost + weights.range + weights.battery_health + weights.charging_speed
    if total_weight <= 0:
        return 0.25, 0.25, 0.25, 0.25
    return (
        weights.cost / total_weight,
        weights.range / total_weight,
        weights.battery_health / total_weight,
        weights.charging_speed / total_weight,
    )


def generate_recommendations(
    budget_inr: float,
    daily_km: float,
    state: str,
    payment_mode: str,
    ownership_years: int,
    assumed_climate_zone: str,
    assumed_fast_charge_pct: float,
    weights: RecommendWeights,
    *,
    city: str | None = None,
    vehicle_type: str = "all",
    charging_access: str = "home_and_public",
    trip_pattern: str = "mixed",
    longest_weekly_trip_km: float | None = None,
    preferred_brands: list[str] | None = None,
    body_types: list[str] | None = None,
    min_seats: int | None = None,
) -> list[dict]:
    annual_km = daily_km * 365
    models = ev_catalog.list_ev_models(
        vehicle_type=None if vehicle_type == "all" else vehicle_type,
        min_seats=min_seats,
        require_computational=True,
    )
    if preferred_brands:
        brand_set = {b.strip().lower() for b in preferred_brands if b.strip()}
        if brand_set:
            models = [m for m in models if m.make.lower() in brand_set]
    if body_types:
        body_set = {b.strip().lower() for b in body_types if b.strip()}
        if body_set:
            models = [m for m in models if m.body_type.lower() in body_set]

    if not models:
        return []

    access_cfg = _CHARGING_ACCESS_DEFAULTS.get(charging_access, _CHARGING_ACCESS_DEFAULTS["home_and_public"])
    home_share = access_cfg["home_share_pct"] if charging_access != "home_and_public" else 100.0
    effective_fast_charge = (
        access_cfg["fast_charge_pct"]
        if charging_access != "home_and_public"
        else assumed_fast_charge_pct
    )
    driving_mix = _TRIP_PATTERN_TO_MIX.get(trip_pattern, "mixed")
    ambient_temp = 33.0 if assumed_climate_zone == "hot" else (14.0 if assumed_climate_zone == "cold" else 27.0)

    raw_rows = []
    for model in models:
        tco = tco_calculator.calculate_tco(
            model=model,
            annual_km=annual_km,
            state=state,
            payment_mode=payment_mode,
            ownership_years=ownership_years,
            home_charging_share_pct=home_share,
        )

        age_months = ownership_years * 12
        mileage_km = annual_km * ownership_years
        projected_soh = soh_estimator.predict_soh(
            age_months=age_months,
            mileage_km=mileage_km,
            fast_charge_pct=effective_fast_charge,
            climate_zone=assumed_climate_zone,
        )

        real_range = range_estimator.estimate_range(
            battery_kwh=model.battery_kwh,
            claimed_range_km=model.range_km,
            vehicle_type=model.vehicle_type,
            model_id=model.id,
            ambient_temp_c=ambient_temp,
            driving_mix=driving_mix,
        )

        raw_rows.append(
            {
                "model": model,
                "tco": tco,
                "projected_soh_pct": round(projected_soh, 2),
                "estimated_real_range_km": real_range["full_charge_real_world_km"],
            }
        )

    # --- normalize criteria across the candidate set ---
    costs = [r["tco"]["total_cost_of_ownership_inr"] for r in raw_rows]
    ranges = [r["model"].range_km for r in raw_rows]
    sohs = [r["projected_soh_pct"] for r in raw_rows]
    charge_speeds = [r["model"].charging_speed_kw or 0.0 for r in raw_rows]

    cost_scores = _normalize(costs, higher_is_better=False)
    range_scores = _normalize(ranges, higher_is_better=True)
    soh_scores = _normalize(sohs, higher_is_better=True)
    charge_scores = _normalize(charge_speeds, higher_is_better=True)

    w_cost, w_range, w_soh, w_charge = _normalized_weights(weights)

    results = []
    for i, row in enumerate(raw_rows):
        c_contrib = w_cost * cost_scores[i]
        r_contrib = w_range * range_scores[i]
        s_contrib = w_soh * soh_scores[i]
        ch_contrib = w_charge * charge_scores[i]
        score = c_contrib + r_contrib + s_contrib + ch_contrib

        model = row["model"]
        tco = row["tco"]
        soh = row["projected_soh_pct"]
        est_range = row["estimated_real_range_km"]
        meets_trip = True if longest_weekly_trip_km is None else est_range >= longest_weekly_trip_km

        if soh >= 92:
            resale_note = (
                f"Projected battery health ~{soh}% after {ownership_years} yrs — "
                "above-average condition; the straight-line resale estimate may be conservative."
            )
        elif soh >= 85:
            resale_note = (
                f"Projected battery health ~{soh}% after {ownership_years} yrs — "
                "roughly in line with the straight-line resale estimate."
            )
        else:
            resale_note = (
                f"Projected battery health ~{soh}% after {ownership_years} yrs — "
                "below-average condition for this usage profile; actual resale value may run "
                "below the straight-line estimate."
            )

        results.append(
            {
                "model_id": model.id,
                "make": model.make,
                "model": model.model,
                "vehicle_type": model.vehicle_type,
                "body_type": model.body_type,
                "within_budget": tco["effective_purchase_price_inr"] <= budget_inr,
                "meets_trip_requirement": meets_trip,
                "estimated_real_range_km": est_range,
                "score": round(score, 4),
                "score_breakdown": {
                    "cost_score": round(cost_scores[i], 4),
                    "range_score": round(range_scores[i], 4),
                    "battery_health_score": round(soh_scores[i], 4),
                    "charging_speed_score": round(charge_scores[i], 4),
                    "cost_contrib": round(c_contrib, 4),
                    "range_contrib": round(r_contrib, 4),
                    "battery_health_contrib": round(s_contrib, 4),
                    "charging_speed_contrib": round(ch_contrib, 4),
                },
                "tco": tco,
                "projected_soh_pct": soh,
                "soh_adjusted_resale_note": resale_note,
            }
        )

    # Within-budget models first, then trip-capable, then score descending.
    results.sort(key=lambda r: (not r["within_budget"], -r["score"]))
    return results


def compute_ranking_sensitivity(results: list[dict]) -> list[dict]:
    """Evaluate how the #1 pick shifts across alternate weight profiles."""
    if not results:
        return []
    profiles = [
        ("Cost-focused (70/10/10/10)", RecommendWeights(cost=70, range=10, battery_health=10, charging_speed=10)),
        ("Range-focused (10/70/10/10)", RecommendWeights(cost=10, range=70, battery_health=10, charging_speed=10)),
        ("Battery-focused (10/10/70/10)", RecommendWeights(cost=10, range=10, battery_health=70, charging_speed=10)),
        ("Charging-focused (10/10/10/70)", RecommendWeights(cost=10, range=10, battery_health=10, charging_speed=70)),
        ("Balanced (25/25/25/25)", RecommendWeights(cost=25, range=25, battery_health=25, charging_speed=25)),
    ]
    sensitivity: list[dict] = []
    for label, w in profiles:
        wc, wr, ws, wch = _normalized_weights(w)
        rescored = []
        for r in results:
            sb = r["score_breakdown"]
            sc = wc * sb["cost_score"] + wr * sb["range_score"] + ws * sb["battery_health_score"] + wch * sb["charging_speed_score"]
            rescored.append((not r["within_budget"], -sc, r, sc))
        rescored.sort(key=lambda item: (item[0], item[1]))
        _, _, top, top_score = rescored[0]
        sensitivity.append(
            {
                "scenario": label,
                "weights": {"cost": w.cost, "range": w.range, "battery_health": w.battery_health, "charging_speed": w.charging_speed},
                "top_model_id": top["model_id"],
                "top_model_name": f"{top['make']} {top['model']}",
                "top_score": round(top_score, 4),
                "top_within_budget": top["within_budget"],
            }
        )
    return sensitivity
