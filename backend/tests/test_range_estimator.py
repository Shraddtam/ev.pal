import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.models.range import RangeRequest
from app.routes import range as range_route
from app.services import range_estimator


def test_estimate_range_is_deterministic():
    kwargs = dict(
        battery_kwh=40.5,
        claimed_range_km=465.0,
        vehicle_type="car",
        soc_pct=90.0,
        reserve_soc_pct=10.0,
        soh_pct=96.0,
        ambient_temp_c=30.0,
        ac_on=True,
        driving_mix="mixed",
        payload_kg=150.0,
        terrain="flat",
        driving_style="normal",
        regen_level="medium",
    )
    r1 = range_estimator.estimate_range(**kwargs)
    r2 = range_estimator.estimate_range(**kwargs)
    assert r1 == r2
    assert 0 < r1["usable_range_from_current_soc_km"] < r1["full_charge_real_world_km"] < r1["claimed_range_km"]


def test_city_range_exceeds_highway_range():
    result = range_estimator.estimate_range(
        battery_kwh=40.0,
        claimed_range_km=400.0,
        vehicle_type="car",
        ac_on=True,
        ambient_temp_c=28.0,
    )
    assert result["city_range_km"] > result["highway_range_km"]


def test_ac_reduces_car_range_but_not_two_wheeler():
    car_ac = range_estimator.estimate_range(battery_kwh=40.0, claimed_range_km=400.0, vehicle_type="car", ac_on=True)
    car_no_ac = range_estimator.estimate_range(battery_kwh=40.0, claimed_range_km=400.0, vehicle_type="car", ac_on=False)
    assert car_ac["full_charge_real_world_km"] < car_no_ac["full_charge_real_world_km"]

    tw_ac = range_estimator.estimate_range(battery_kwh=3.7, claimed_range_km=150.0, vehicle_type="two_wheeler", ac_on=True)
    tw_no_ac = range_estimator.estimate_range(battery_kwh=3.7, claimed_range_km=150.0, vehicle_type="two_wheeler", ac_on=False)
    assert tw_ac["full_charge_real_world_km"] == tw_no_ac["full_charge_real_world_km"]


def test_range_route_with_catalog_model_and_validation():
    req = RangeRequest(
        model_id="tata-nexon-ev",
        soc_pct=85,
        reserve_soc_pct=10,
        soh_pct=95,
        ambient_temp_c=43,
        ac_on=True,
        driving_mix="highway",
    )
    body = range_route.estimate(req)
    assert body["model_id"] == "tata-nexon-ev"
    assert len(body["warnings"]) >= 1
    assert "ambient_temperature" in body["factor_breakdown"]


def test_range_request_rejects_invalid_soc_window():
    with pytest.raises(ValidationError):
        RangeRequest(battery_kwh=40, claimed_range_km=400, soc_pct=10, reserve_soc_pct=15)


def test_range_route_unknown_model_404():
    with pytest.raises(HTTPException) as exc:
        range_route.estimate(RangeRequest(model_id="nonexistent-ev"))
    assert exc.value.status_code == 404
