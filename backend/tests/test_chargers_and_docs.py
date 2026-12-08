import pytest
from fastapi import HTTPException

from app.routes import chargers, ev_models, policy
from app.services import chargers_service, policy_rag


def test_verified_models_expose_official_documents_and_demo_does_not():
    nexon = ev_models.get_model("tata-nexon-ev")
    assert nexon.verified is True
    assert nexon.documents.official_page_url is not None
    assert nexon.documents.brochure_url is not None
    assert nexon.documents.manual_url is not None

    kona = ev_models.get_model("hyundai-kona-electric")
    assert kona.verified is False
    assert kona.documents.brochure_url is None
    assert kona.documents.manual_url is None


def test_policy_documents_and_official_portals():
    listing = policy.list_policy_documents()
    assert len(listing["documents"]) >= 11
    collections = {d.get("collection") for d in listing["documents"]}
    assert {"policy", "manuals"} <= collections
    assert len(listing["official_portals"]) >= 5

    doc = policy.get_policy_document("fame_ii_overview.md")
    assert doc["filename"] == "fame_ii_overview.md"
    assert len(doc["content"]) > 50

    with pytest.raises(HTTPException) as exc:
        policy.get_policy_document("../secret.md")
    assert exc.value.status_code in (400, 404)

    with pytest.raises(HTTPException) as bad_exc:
        policy.get_policy_document("bad name!.md")
    assert bad_exc.value.status_code == 400

    win_path_doc = policy.get_policy_document(r"D:\x\y\fame_ii_overview.md")
    assert win_path_doc["filename"] == "fame_ii_overview.md"
    assert len(win_path_doc["content"]) > 50


def test_policy_rag_returns_clean_basename_that_loads_document():
    policy_rag.build_index.cache_clear()
    results = policy_rag.retrieve("public charging standards", top_k=3)
    assert len(results) > 0
    for item in results:
        fn = item["source_filename"]
        assert "\\" not in fn and "/" not in fn
        assert fn.endswith(".md")
    loaded = policy.get_policy_document(results[0]["source_filename"])
    assert loaded["filename"] == results[0]["source_filename"]
    assert len(loaded["content"]) > 50


def test_chargers_nearby_haversine_and_filters():
    cities = chargers.list_preset_cities()
    assert any(c["name"] == "Bengaluru" for c in cities)

    # Search near Bengaluru with live=False (pure DB/seed deterministic mode)
    nearby = chargers.nearby_chargers(lat=12.9716, lon=77.5946, radius_km=25.0, live=False)
    assert nearby["count"] >= 3
    distances = [c["distance_km"] for c in nearby["chargers"]]
    assert distances == sorted(distances)

    # Filter by minimum power >= 55 kW
    fast_only = chargers.nearby_chargers(lat=12.9716, lon=77.5946, radius_km=25.0, min_power_kw=55.0, live=False)
    assert all(c["power_kw"] >= 55.0 for c in fast_only["chargers"])


def test_chargers_geocode_preset_and_overpass_mock(monkeypatch):
    hit = chargers.geocode(q="Mumbai")
    assert hit["lat"] == pytest.approx(19.0760)
    assert hit["source"] == "preset"

    monkeypatch.setattr(
        chargers_service,
        "fetch_live_osm_chargers",
        lambda lat, lon, radius_km: (
            [
                {
                    "id": "osm-n-999",
                    "name": "Mock Live OSM Station",
                    "operator": "BESCOM",
                    "city": "Bengaluru",
                    "state": "Karnataka",
                    "lat": lat + 0.002,
                    "lon": lon + 0.002,
                    "connector_type": "CCS2",
                    "power_kw": 60.0,
                    "price_per_kwh": None,
                    "source": "OpenStreetMap (live)",
                    "verified": True,
                }
            ],
            None,
        ),
    )
    res = chargers.nearby_chargers(lat=12.9716, lon=77.5946, radius_km=10.0, live=True)
    assert res["live_osm_used"] is True
    assert any(c["id"] == "osm-n-999" for c in res["chargers"])


def test_overpass_mirror_failover(monkeypatch):
    chargers_service._OSM_CACHE.clear()
    calls = []

    class FakeResp:
        def __init__(self, ok_json=None, status=200):
            self._ok_json = ok_json
            self.status_code = status

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

        def json(self):
            return self._ok_json

    def fake_get(url, **_kwargs):
        calls.append(url)
        if len(calls) == 1:
            return FakeResp(status=502)
        return FakeResp(
            ok_json={
                "elements": [
                    {
                        "type": "node",
                        "id": 42,
                        "lat": 28.615,
                        "lon": 77.210,
                        "tags": {"operator": "EESL", "socket:type2": "1"},
                    }
                ]
            }
        )

    monkeypatch.setattr(chargers_service.requests, "get", fake_get)
    items, err = chargers_service.fetch_live_osm_chargers(28.6139, 77.2090, 15.0)
    assert err is None
    assert len(calls) == 2
    assert items[0]["name"] == "EESL Charging Station"


def test_google_places_and_provider_config(monkeypatch):
    cfg = chargers.charger_provider_config()
    assert "google_maps_configured" in cfg
    assert cfg["osm_overpass_enabled"] is True

    class FakePostResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "places": [
                    {
                        "id": "ChIJ123",
                        "displayName": {"text": "Tata Power EZ Charge - Mall"},
                        "formattedAddress": "MG Road, Bengaluru",
                        "location": {"latitude": 12.975, "longitude": 77.605},
                        "evChargeOptions": {
                            "connectorAggregation": [
                                {
                                    "type": "EV_CONNECTOR_TYPE_CCS_COMBO_2",
                                    "maxChargeRateKw": 60,
                                    "count": 2,
                                    "availableCount": 1,
                                }
                            ]
                        },
                    }
                ]
            }

    monkeypatch.setattr(chargers_service.requests, "post", lambda *_a, **_kw: FakePostResp())
    items, err = chargers_service.fetch_google_places_chargers(12.9716, 77.5946, 10.0, "fake-key")
    assert err is None
    assert len(items) == 1
    assert items[0]["name"] == "Tata Power EZ Charge - Mall"
    assert items[0]["power_kw"] == 60.0
    assert "Ccs Combo 2" in items[0]["connector_type"]
    assert items[0]["availability_note"] == "1/2 connectors available"
