"""
Deterministic EV Trip & Route Charger Planner.

Combines geocoding (`chargers_service.geocode_place`), OSRM road routing
(with Haversine x 1.22x road-tortuosity fallback), deterministic real-world
highway range (`range_estimator.estimate_range`), and corridor charging-stop
discovery (`chargers_service.find_nearby_chargers`).
"""

from __future__ import annotations

from typing import Any
import requests

from app.services import chargers_service, ev_catalog, range_estimator


def _osrm_route_km(lat1: float, lon1: float, lat2: float, lon2: float) -> tuple[float, str]:
    """Query public OSRM road distance; fall back to Haversine * 1.22 if offline."""
    try:
        url = (
            f"https://router.project-osrm.org/route/v1/driving/"
            f"{lon1:.6f},{lat1:.6f};{lon2:.6f},{lat2:.6f}?overview=false"
        )
        resp = requests.get(url, timeout=6, headers={"User-Agent": "ev-pal/1.0"})
        if resp.status_code == 200:
            routes = resp.json().get("routes") or []
            if routes and routes[0].get("distance"):
                return round(float(routes[0]["distance"]) / 1000.0, 1), "osrm"
    except Exception:
        pass
    straight = chargers_service.haversine_km(lat1, lon1, lat2, lon2)
    return round(straight * 1.22, 1), "haversine_road_proxy"


def plan_ev_trip(
    *,
    origin: str,
    destination: str,
    model_id: str | None = None,
    battery_kwh: float | None = None,
    claimed_range_km: float | None = None,
    vehicle_type: str = "car",
    start_soc_pct: float = 90.0,
    reserve_soc_pct: float = 15.0,
    ambient_temp_c: float = 32.0,
    ac_on: bool = True,
) -> dict[str, Any]:
    if model_id:
        model = ev_catalog.get_ev_model(model_id)
        if model is None:
            raise LookupError(f"EV model '{model_id}' not found")
        battery_kwh = battery_kwh or model.battery_kwh
        claimed_range_km = claimed_range_km or model.range_km
        vehicle_type = model.vehicle_type

    if not battery_kwh or not claimed_range_km:
        raise ValueError("Vehicle battery_kwh and claimed_range_km are required to plan a trip.")

    orig_geo = chargers_service.geocode_place(origin)
    dest_geo = chargers_service.geocode_place(destination)
    if orig_geo is None:
        raise ValueError(f"Could not locate origin '{origin}'. Try an Indian city name.")
    if dest_geo is None:
        raise ValueError(f"Could not locate destination '{destination}'. Try an Indian city name.")

    route_km, route_source = _osrm_route_km(
        orig_geo["lat"], orig_geo["lon"], dest_geo["lat"], dest_geo["lon"]
    )

    rng_first = range_estimator.estimate_range(
        battery_kwh=battery_kwh,
        claimed_range_km=claimed_range_km,
        vehicle_type=vehicle_type,
        model_id=model_id,
        soc_pct=start_soc_pct,
        reserve_soc_pct=reserve_soc_pct,
        ambient_temp_c=ambient_temp_c,
        ac_on=ac_on,
        driving_mix="highway",
    )
    rng_80 = range_estimator.estimate_range(
        battery_kwh=battery_kwh,
        claimed_range_km=claimed_range_km,
        vehicle_type=vehicle_type,
        model_id=model_id,
        soc_pct=80.0,
        reserve_soc_pct=reserve_soc_pct,
        ambient_temp_c=ambient_temp_c,
        ac_on=ac_on,
        driving_mix="highway",
    )

    first_leg_km = max(30.0, float(rng_first["usable_range_from_current_soc_km"]))
    subsequent_leg_km = max(30.0, float(rng_80["usable_range_from_current_soc_km"]))

    stops: list[dict[str, Any]] = []
    if route_km > first_leg_km:
        covered = first_leg_km * 0.90  # Aim to stop with safe buffer
        leg_idx = 1
        while covered < route_km and leg_idx <= 6:
            frac = min(0.95, covered / route_km)
            wp_lat = orig_geo["lat"] + (dest_geo["lat"] - orig_geo["lat"]) * frac
            wp_lon = orig_geo["lon"] + (dest_geo["lon"] - orig_geo["lon"]) * frac
            nearby = chargers_service.find_nearby_chargers(
                lat=wp_lat,
                lon=wp_lon,
                radius_km=35.0,
                include_live_osm=False,
            )
            suggested = nearby["chargers"][0] if nearby["chargers"] else None
            stops.append(
                {
                    "stop_number": leg_idx,
                    "at_route_km": round(covered, 1),
                    "target_charge_to_soc_pct": 80,
                    "waypoint_lat": round(wp_lat, 5),
                    "waypoint_lon": round(wp_lon, 5),
                    "suggested_charger": suggested,
                }
            )
            covered += subsequent_leg_km * 0.90
            leg_idx += 1

    return {
        "origin": orig_geo,
        "destination": dest_geo,
        "route_distance_km": route_km,
        "route_source": route_source,
        "first_leg_usable_km": round(first_leg_km, 1),
        "highway_80pct_leg_km": round(subsequent_leg_km, 1),
        "charging_stops_needed": len(stops),
        "can_complete_nonstop": len(stops) == 0,
        "stops": stops,
    }
