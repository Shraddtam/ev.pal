from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app.config import settings
from app.models.charger import CityPreset, GeocodeResult, NearbyChargersResponse
from app.services import chargers_service

router = APIRouter()


@router.get("/config")
def charger_provider_config():
    """Return status and browser Maps JS key for configured charging station providers."""
    return {
        "google_maps_configured": settings.google_maps_configured,
        "google_maps_js_key": settings.google_maps_api_key,
        "openchargemap_configured": settings.openchargemap_configured,
        "osm_overpass_enabled": True,
    }


@router.get("/cities", response_model=list[CityPreset])
def list_preset_cities():
    """Return preset Indian city coordinates for quick map lookup."""
    return chargers_service.PRESET_CITIES


@router.get("/nearby", response_model=NearbyChargersResponse)
def nearby_chargers(
    lat: Annotated[float, Query(ge=-90, le=90)],
    lon: Annotated[float, Query(ge=-180, le=180)],
    radius_km: Annotated[float, Query(gt=0, le=100)] = 15.0,
    connector_type: Annotated[str | None, Query()] = None,
    min_power_kw: Annotated[float | None, Query(ge=0)] = None,
    live: Annotated[bool, Query(description="Query live OpenStreetMap Overpass API with DB fallback")] = True,
):
    """Find EV charging stations near (lat, lon) sorted by distance."""
    return chargers_service.find_nearby_chargers(
        lat=lat,
        lon=lon,
        radius_km=radius_km,
        connector_type=connector_type,
        min_power_kw=min_power_kw,
        include_live_osm=live,
    )


@router.get("/geocode", response_model=GeocodeResult)
def geocode(q: Annotated[str, Query(min_length=2)]):
    """Resolve an Indian city/area name to coordinates."""
    result = chargers_service.geocode_place(q)
    if result is None:
        raise HTTPException(status_code=404, detail=f"Could not resolve location '{q}' in India.")
    return result
