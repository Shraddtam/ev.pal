"""
Charging station discovery & geospatial Maps API service.

Supports:
1. Google Places API (New) (`GOOGLE_MAPS_API_KEY`) for official Google Maps EV stations
2. OpenChargeMap API (`OPENCHARGEMAP_API_KEY`)
3. Live OpenStreetMap Overpass API mirrors (zero-key, up to 250 stations)
4. Local `chargers` database table / JSON seed (Haversine offline fallback)
"""

from __future__ import annotations

import json
import math
import time
from typing import Any

import requests
from sqlalchemy import select

from app.config import CHARGERS_PATH, settings
from app.db.database import database_is_reachable, get_session_factory
from app.db.models import Charger
from app.observability import log_event

OVERPASS_MIRRORS = (
    "https://overpass.openstreetmap.fr/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
)
GOOGLE_PLACES_NEARBY_URL = "https://places.googleapis.com/v1/places:searchNearby"
GOOGLE_GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"
OPENCHARGEMAP_URL = "https://api.openchargemap.io/v3/poi"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
_OSM_CACHE: dict[tuple[float, float, float], tuple[float, list[dict]]] = {}
_OSM_CACHE_TTL_S = 300.0

PRESET_CITIES: list[dict[str, Any]] = [
    {"name": "Delhi", "state": "Delhi", "lat": 28.6139, "lon": 77.2090},
    {"name": "Gurugram", "state": "Haryana", "lat": 28.4595, "lon": 77.0266},
    {"name": "Noida", "state": "Uttar Pradesh", "lat": 28.5355, "lon": 77.3910},
    {"name": "Mumbai", "state": "Maharashtra", "lat": 19.0760, "lon": 72.8777},
    {"name": "Pune", "state": "Maharashtra", "lat": 18.5204, "lon": 73.8567},
    {"name": "Bengaluru", "state": "Karnataka", "lat": 12.9716, "lon": 77.5946},
    {"name": "Chennai", "state": "Tamil Nadu", "lat": 13.0827, "lon": 80.2707},
    {"name": "Hyderabad", "state": "Telangana", "lat": 17.3850, "lon": 78.4867},
    {"name": "Ahmedabad", "state": "Gujarat", "lat": 23.0225, "lon": 72.5714},
    {"name": "Jaipur", "state": "Rajasthan", "lat": 26.9124, "lon": 75.7873},
    {"name": "Chandigarh", "state": "Chandigarh", "lat": 30.7333, "lon": 76.7794},
    {"name": "Kochi", "state": "Kerala", "lat": 9.9312, "lon": 76.2673},
    {"name": "Kolkata", "state": "West Bengal", "lat": 22.5726, "lon": 88.3639},
]


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two coordinates in kilometers."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _map_urls(lat: float, lon: float) -> tuple[str, str]:
    gmaps = f"https://www.google.com/maps/search/?api=1&query={lat:.6f},{lon:.6f}"
    osm = f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lon:.6f}#map=16/{lat:.6f}/{lon:.6f}"
    return gmaps, osm


def _load_db_chargers() -> list[dict]:
    if database_is_reachable():
        try:
            session = get_session_factory()()
            try:
                rows = session.scalars(select(Charger)).all()
                if rows:
                    return [
                        {
                            "id": f"db-{r.id}",
                            "name": r.name,
                            "operator": r.operator,
                            "city": r.city,
                            "state": r.state,
                            "lat": r.lat,
                            "lon": r.lon,
                            "connector_type": r.connector_type,
                            "power_kw": r.power_kw,
                            "price_per_kwh": r.price_per_kwh,
                            "address": None,
                            "availability_note": None,
                            "source": "Local DB (demo seed)",
                            "verified": bool(r.verified),
                        }
                        for r in rows
                        if r.lat is not None and r.lon is not None
                    ]
            finally:
                session.close()
        except Exception:
            pass
    if CHARGERS_PATH.exists():
        raw = json.loads(CHARGERS_PATH.read_text(encoding="utf-8"))
        return [
            {
                "id": f"seed-{idx}",
                "name": item["name"],
                "operator": item.get("operator"),
                "city": item.get("city"),
                "state": item.get("state"),
                "lat": item["lat"],
                "lon": item["lon"],
                "connector_type": item.get("connector_type"),
                "power_kw": item.get("power_kw"),
                "price_per_kwh": item.get("price_per_kwh"),
                "address": None,
                "availability_note": None,
                "source": "Local JSON (demo seed)",
                "verified": False,
            }
            for idx, item in enumerate(raw.get("chargers", []))
        ]
    return []


def _parse_osm_connectors(tags: dict[str, Any]) -> tuple[str | None, float | None]:
    connectors = []
    max_kw: float | None = None
    mapping = (
        ("socket:type2_combo", "CCS2"),
        ("socket:ccs", "CCS2"),
        ("socket:type2", "Type 2"),
        ("socket:chademo", "CHAdeMO"),
        ("socket:bharat_dc_001", "Bharat DC-001"),
        ("socket:bharat_ac_001", "Bharat AC-001"),
    )
    for tag_key, label in mapping:
        if tags.get(tag_key):
            connectors.append(label)
        output_val = tags.get(f"{tag_key}:output")
        if output_val:
            try:
                kw = float(str(output_val).lower().replace("kw", "").strip())
                max_kw = kw if max_kw is None else max(max_kw, kw)
            except ValueError:
                pass
    if max_kw is None and tags.get("maxpower"):
        try:
            max_kw = float(str(tags["maxpower"]).lower().replace("kw", "").strip())
        except ValueError:
            pass
    return (" / ".join(dict.fromkeys(connectors)) if connectors else None), max_kw


def fetch_live_osm_chargers(lat: float, lon: float, radius_km: float) -> tuple[list[dict], str | None]:
    """Query OpenStreetMap Overpass mirrors for real EV charging stations near (lat, lon)."""
    cache_key = (round(lat, 3), round(lon, 3), round(radius_km, 1))
    now = time.monotonic()
    cached = _OSM_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _OSM_CACHE_TTL_S:
        return cached[1], None

    radius_m = int(min(radius_km, 50.0) * 1000)
    query = (
        f"[out:json][timeout:12];"
        f'nwr["amenity"="charging_station"](around:{radius_m},{lat},{lon});'
        f"out center 250;"
    )

    elements: list[dict] | None = None
    last_error: str | None = None
    for mirror_url in OVERPASS_MIRRORS:
        try:
            resp = requests.get(
                mirror_url,
                params={"data": query},
                headers={"User-Agent": "EVPal-MVP/0.2"},
                timeout=8,
            )
            resp.raise_for_status()
            payload = resp.json()
            if not isinstance(payload, dict) or "elements" not in payload:
                raise ValueError("Unexpected Overpass response shape")
            elements = payload["elements"]
            break
        except Exception as exc:
            last_error = f"{mirror_url}: {exc}"
            continue

    if elements is None:
        log_event("app", "overpass_fallback", reason=last_error or "all_mirrors_failed")
        return [], "Live OpenStreetMap Overpass lookup unavailable; showing local seeded stations."

    parsed: list[dict] = []
    for el in elements:
        tags = el.get("tags", {})
        c_lat = el.get("lat") if "lat" in el else el.get("center", {}).get("lat")
        c_lon = el.get("lon") if "lon" in el else el.get("center", {}).get("lon")
        if c_lat is None or c_lon is None:
            continue
        conn_str, power_kw = _parse_osm_connectors(tags)
        brand_or_op = tags.get("brand") or tags.get("operator")
        display_name = (
            tags.get("name")
            or tags.get("name:en")
            or (f"{brand_or_op} Charging Station" if brand_or_op else None)
            or "EV Charging Station (OSM)"
        )
        parsed.append(
            {
                "id": f"osm-{el.get('type', 'n')}-{el.get('id')}",
                "name": display_name,
                "operator": tags.get("operator") or tags.get("brand"),
                "city": tags.get("addr:city"),
                "state": tags.get("addr:state"),
                "lat": float(c_lat),
                "lon": float(c_lon),
                "connector_type": conn_str,
                "power_kw": power_kw,
                "price_per_kwh": None,
                "address": tags.get("addr:full") or tags.get("addr:street"),
                "availability_note": None,
                "source": "OpenStreetMap (live)",
                "verified": True,
            }
        )
    _OSM_CACHE[cache_key] = (now, parsed)
    return parsed, None


def fetch_google_places_chargers(
    lat: float,
    lon: float,
    radius_km: float,
    api_key: str,
) -> tuple[list[dict], str | None]:
    """Query Google Places API (New) for EV charging stations near (lat, lon)."""
    radius_m = float(min(radius_km, 50.0) * 1000.0)
    body = {
        "includedTypes": ["electric_vehicle_charging_station"],
        "maxResultCount": 20,
        "rankPreference": "DISTANCE",
        "locationRestriction": {
            "circle": {
                "center": {"latitude": lat, "longitude": lon},
                "radius": radius_m,
            }
        },
    }
    headers = {
        "Content-Type": "application/json",
        "X-Goog-Api-Key": api_key,
        "X-Goog-FieldMask": "places.id,places.displayName,places.formattedAddress,places.location,places.evChargeOptions",
    }
    try:
        resp = requests.post(GOOGLE_PLACES_NEARBY_URL, json=body, headers=headers, timeout=8)
        resp.raise_for_status()
        places = resp.json().get("places", [])
    except Exception as exc:
        log_event("app", "google_places_fallback", reason=str(exc))
        return [], f"Google Places lookup failed ({exc}); using fallback providers."

    parsed: list[dict] = []
    for place in places:
        loc = place.get("location") or {}
        p_lat = loc.get("latitude")
        p_lon = loc.get("longitude")
        if p_lat is None or p_lon is None:
            continue
        ev_opts = place.get("evChargeOptions") or {}
        aggs = ev_opts.get("connectorAggregation") or []
        conn_labels: list[str] = []
        max_kw: float | None = None
        avail_sum = 0
        total_sum = 0
        has_avail = False
        for agg in aggs:
            ctype = agg.get("type", "").replace("EV_CONNECTOR_TYPE_", "").replace("_", " ").title()
            if ctype:
                conn_labels.append(ctype)
            rate = agg.get("maxChargeRateKw")
            if rate is not None:
                max_kw = float(rate) if max_kw is None else max(max_kw, float(rate))
            if "availableCount" in agg and "count" in agg:
                has_avail = True
                avail_sum += int(agg.get("availableCount", 0))
                total_sum += int(agg.get("count", 0))
            elif "count" in agg:
                total_sum += int(agg.get("count", 0))

        avail_note = (
            f"{avail_sum}/{total_sum} connectors available"
            if has_avail
            else (f"{total_sum} connectors" if total_sum > 0 else None)
        )
        display_name = (place.get("displayName") or {}).get("text") or "EV Charging Station"
        parsed.append(
            {
                "id": f"gplaces-{place.get('id')}",
                "name": display_name,
                "operator": None,
                "city": None,
                "state": None,
                "lat": float(p_lat),
                "lon": float(p_lon),
                "connector_type": " / ".join(dict.fromkeys(conn_labels)) if conn_labels else None,
                "power_kw": max_kw,
                "price_per_kwh": None,
                "address": place.get("formattedAddress"),
                "availability_note": avail_note,
                "source": "Google Places API",
                "verified": True,
            }
        )
    return parsed, None


def fetch_openchargemap_chargers(
    lat: float,
    lon: float,
    radius_km: float,
    api_key: str,
) -> tuple[list[dict], str | None]:
    """Query OpenChargeMap API when OPENCHARGEMAP_API_KEY is configured."""
    try:
        resp = requests.get(
            OPENCHARGEMAP_URL,
            params={
                "output": "json",
                "latitude": lat,
                "longitude": lon,
                "distance": radius_km,
                "distanceunit": "KM",
                "maxresults": 100,
                "compact": "true",
                "verbose": "false",
            },
            headers={"X-API-Key": api_key, "User-Agent": "EVPal-MVP/0.2"},
            timeout=8,
        )
        resp.raise_for_status()
        rows = resp.json()
    except Exception as exc:
        log_event("app", "openchargemap_fallback", reason=str(exc))
        return [], f"OpenChargeMap lookup failed ({exc})."

    parsed: list[dict] = []
    for row in rows:
        addr = row.get("AddressInfo") or {}
        p_lat = addr.get("Latitude")
        p_lon = addr.get("Longitude")
        if p_lat is None or p_lon is None:
            continue
        conns = row.get("Connections") or []
        max_kw = max((float(c["PowerKW"]) for c in conns if c.get("PowerKW")), default=None)
        parsed.append(
            {
                "id": f"ocm-{row.get('ID')}",
                "name": addr.get("Title") or "EV Charging Station (OCM)",
                "operator": (row.get("OperatorInfo") or {}).get("Title"),
                "city": addr.get("Town"),
                "state": addr.get("StateOrProvince"),
                "lat": float(p_lat),
                "lon": float(p_lon),
                "connector_type": None,
                "power_kw": max_kw,
                "price_per_kwh": None,
                "address": addr.get("AddressLine1"),
                "availability_note": None,
                "source": "OpenChargeMap",
                "verified": True,
            }
        )
    return parsed, None


def find_nearby_chargers(
    *,
    lat: float,
    lon: float,
    radius_km: float = 15.0,
    connector_type: str | None = None,
    min_power_kw: float | None = None,
    include_live_osm: bool = True,
) -> dict:
    db_items = list(_load_db_chargers())
    candidates: list[dict] = []
    providers_used: list[str] = []
    notes: list[str] = []
    live_osm_used = False

    if include_live_osm:
        if settings.google_maps_api_key:
            gp_items, gp_err = fetch_google_places_chargers(lat, lon, radius_km, settings.google_maps_api_key)
            if gp_err is None:
                candidates.extend(gp_items)
                providers_used.append("Google Places API")
            else:
                notes.append(gp_err)

        if settings.openchargemap_api_key:
            ocm_items, ocm_err = fetch_openchargemap_chargers(lat, lon, radius_km, settings.openchargemap_api_key)
            if ocm_err is None:
                candidates.extend(ocm_items)
                providers_used.append("OpenChargeMap")
            else:
                notes.append(ocm_err)

        osm_items, err_note = fetch_live_osm_chargers(lat, lon, radius_km)
        if err_note is None:
            live_osm_used = True
            candidates.extend(osm_items)
            providers_used.append("OpenStreetMap Overpass")
        else:
            notes.append(err_note)

    if not candidates and db_items:
        candidates.extend(db_items)
        providers_used.append("Local DB (seed)")

    results: list[dict] = []
    for item in candidates:
        dist = haversine_km(lat, lon, item["lat"], item["lon"])
        if dist > radius_km:
            continue
        if connector_type and connector_type.lower() != "all":
            ct = (item.get("connector_type") or "").lower()
            if connector_type.lower() not in ct:
                continue
        if min_power_kw is not None:
            pw = item.get("power_kw")
            if pw is None or pw < min_power_kw:
                continue
        # Deduplicate near-identical coordinates (< 80m apart).
        if any(haversine_km(item["lat"], item["lon"], prev["lat"], prev["lon"]) < 0.08 for prev in results):
            continue
        gmaps_url, osm_url = _map_urls(item["lat"], item["lon"])
        avail = str(item.get("availability_note") or "").lower()
        if "operational" in avail or "open" in avail or "available" in avail:
            ocpi_status = "AVAILABLE"
        elif "out" in avail or "offline" in avail or "closed" in avail:
            ocpi_status = "OUTOFSERVICE"
        else:
            ocpi_status = "UNKNOWN"
        price = item.get("price_per_kwh")
        tariff_note = f"₹{price}/kWh" if price is not None else "Tariff via operator app"
        results.append(
            {
                **item,
                "ocpi_status": ocpi_status,
                "tariff_note": tariff_note,
                "distance_km": round(dist, 2),
                "google_maps_url": gmaps_url,
                "osm_url": osm_url,
            }
        )

    results.sort(key=lambda c: c["distance_km"])
    return {
        "center_lat": round(lat, 6),
        "center_lon": round(lon, 6),
        "radius_km": radius_km,
        "count": len(results),
        "live_osm_used": live_osm_used,
        "live_osm_note": " ".join(notes) if notes else None,
        "providers_used": providers_used,
        "google_maps_configured": settings.google_maps_configured,
        "openchargemap_configured": settings.openchargemap_configured,
        "chargers": results,
    }


def geocode_place(query: str) -> dict | None:
    term = query.strip().lower()
    for city in PRESET_CITIES:
        if term in city["name"].lower():
            return {
                "query": query,
                "label": f"{city['name']}, {city['state']}, India",
                "lat": city["lat"],
                "lon": city["lon"],
                "source": "preset",
            }
    if settings.google_maps_api_key:
        try:
            resp = requests.get(
                GOOGLE_GEOCODE_URL,
                params={"address": f"{query}, India", "key": settings.google_maps_api_key},
                timeout=5,
            )
            resp.raise_for_status()
            hits = resp.json().get("results", [])
            if hits:
                hit = hits[0]
                loc = hit["geometry"]["location"]
                return {
                    "query": query,
                    "label": hit.get("formatted_address", query),
                    "lat": float(loc["lat"]),
                    "lon": float(loc["lng"]),
                    "source": "google_geocoding",
                }
        except Exception:
            pass
    try:
        resp = requests.get(
            NOMINATIM_URL,
            params={"q": query, "format": "json", "countrycodes": "in", "limit": 1},
            headers={"User-Agent": "EVPal-MVP/0.2"},
            timeout=5,
        )
        resp.raise_for_status()
        hits = resp.json()
        if hits:
            hit = hits[0]
            return {
                "query": query,
                "label": hit.get("display_name", query),
                "lat": float(hit["lat"]),
                "lon": float(hit["lon"]),
                "source": "nominatim_osm",
            }
    except Exception:
        pass
    return None
