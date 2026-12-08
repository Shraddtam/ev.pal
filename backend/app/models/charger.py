from pydantic import BaseModel, Field


class ChargerStation(BaseModel):
    id: str
    name: str
    operator: str | None = None
    city: str | None = None
    state: str | None = None
    lat: float
    lon: float
    connector_type: str | None = None
    power_kw: float | None = None
    price_per_kwh: float | None = None
    address: str | None = None
    availability_note: str | None = None
    ocpi_status: str = "UNKNOWN"
    tariff_note: str | None = None
    distance_km: float
    source: str
    verified: bool = False
    google_maps_url: str
    osm_url: str


class NearbyChargersResponse(BaseModel):
    center_lat: float
    center_lon: float
    radius_km: float
    count: int
    live_osm_used: bool
    live_osm_note: str | None = None
    providers_used: list[str] = Field(default_factory=list)
    google_maps_configured: bool = False
    openchargemap_configured: bool = False
    chargers: list[ChargerStation] = Field(default_factory=list)


class CityPreset(BaseModel):
    name: str
    state: str
    lat: float
    lon: float


class GeocodeResult(BaseModel):
    query: str
    label: str
    lat: float
    lon: float
    source: str
