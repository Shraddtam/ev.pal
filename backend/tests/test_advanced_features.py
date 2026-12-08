from app.routes import ev_models as ev_models_route
from app.routes import range as range_route
from app.services import soh_estimator


def test_soh_confidence_interval_rul_attributions_and_csv_import():
    res = soh_estimator.predict_soh_detailed(
        age_months=36,
        mileage_km=45000,
        fast_charge_pct=30,
        climate_zone="hot",
    )
    assert res["confidence_interval_low_pct"] is not None
    assert res["confidence_interval_high_pct"] is not None
    assert res["confidence_interval_low_pct"] <= res["estimated_soh_pct"] <= res["confidence_interval_high_pct"]
    assert res["estimated_years_to_80pct_soh"] is not None and res["estimated_years_to_80pct_soh"] > 0
    assert "age_months" in res["feature_contributions"]

    csv_bytes = (
        b"age_months,odometer_km,fast_charge_pct,climate_zone,soh_pct,pack_temp_c\n"
        b"24,30000,20,temperate,94.5,33\n"
        b"30,42000,35,hot,91.0,46\n"
    )
    imported = soh_estimator.analyze_bms_csv(csv_bytes)
    assert imported["rows_parsed"] == 2
    assert imported["reported_bms_soh_pct"] == 91.0
    assert any("High pack temperature" in a for a in imported["anomalies"])


def test_side_by_side_vehicle_comparison():
    req = ev_models_route.CompareVehiclesRequest(
        model_ids=["tata-nexon-ev", "mg-windsor-ev"],
        state="Maharashtra",
        annual_km=12000,
        ownership_years=5,
    )
    out = ev_models_route.compare_models(req)
    assert len(out["items"]) == 2
    assert out["items"][0]["real_world_range_km"] > 0
    assert out["items"][0]["tco_5yr_inr"] > 0


def test_ev_trip_and_route_charger_planner(monkeypatch):
    # Mock OSRM offline so test is deterministic and network-free
    from app.services import trip_planner
    monkeypatch.setattr(trip_planner, "_osrm_route_km", lambda *_args: (520.0, "haversine_road_proxy"))

    req = range_route.TripPlanRequest(
        origin="Pune",
        destination="Bengaluru",
        model_id="tata-tiago-ev",
        start_soc_pct=90,
        reserve_soc_pct=15,
    )
    plan = range_route.plan_trip(req)
    assert plan["route_distance_km"] == 520.0
    assert plan["charging_stops_needed"] >= 1
    assert plan["can_complete_nonstop"] is False
    assert len(plan["stops"]) == plan["charging_stops_needed"]
