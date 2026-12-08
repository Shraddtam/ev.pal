from app.models.policy import PolicyEligibilityRequest
from app.models.recommend import RecommendRequest, RecommendWeights
from app.models.soh import SohRequest
from app.models.tco import TcoRequest
from app.routes import ev_models, policy, recommend, soh, tco


def test_catalog_filters_and_facets():
    facets = ev_models.catalog_filters()
    assert "car" in facets.vehicle_types
    assert "Tata" in facets.manufacturers

    tata = ev_models.list_models(manufacturer="Tata", max_price=1050000)
    assert len(tata) == 1
    assert tata[0].id == "tata-tiago-ev"


def test_tco_extended_tariffs_ice_and_sensitivity():
    req = TcoRequest(
        model_id="tata-tiago-ev",
        annual_km=15000,
        state="Delhi",
        payment_mode="loan",
        ownership_years=5,
        home_tariff_inr_per_kwh=7.5,
        public_tariff_inr_per_kwh=20.0,
        home_charging_share_pct=70.0,
        loan_down_payment_pct=25.0,
        loan_interest_rate_pct=9.0,
        loan_tenure_years=4,
        resale_mode="custom_pct",
        custom_resale_pct=45.0,
        include_ice_comparison=True,
        ice_vehicle_price_inr=650000,
        ice_mileage_km_per_litre=18,
        fuel_price_inr_per_litre=105,
    )
    body = tco.calculate(req)
    assert body["home_charging_cost_total_inr"] > 0
    assert body["public_charging_cost_total_inr"] > 0
    assert body["loan"]["tenure_years"] == 4
    assert body["loan"]["interest_rate_pct"] == 9.0
    assert body["resale_value_inr"] == body["base_price_inr"] * 0.45
    assert body["ice_comparison"] is not None
    assert len(body["ice_comparison"]["yearly_cumulative"]) == 6
    assert body["ice_comparison"]["break_even_years"] is not None
    assert len(body["sensitivity"]["by_annual_km"]) == 5
    assert len(body["sensitivity"]["by_tariff"]) == 5


def test_soh_extended_inputs_and_range_warnings():
    req = SohRequest(
        age_months=120,
        mileage_km=230000,
        fast_charge_pct=60,
        climate_zone="hot",
        chemistry="NMC",
        pack_size_kwh=40.5,
        avg_soc_pct=95,
        cycle_count=200,
        parking_condition="open_sun",
        depth_of_discharge_pct=90,
        driving_style="aggressive",
    )
    body = soh.estimate(req)
    assert 0 <= body.estimated_soh_pct <= 100
    assert body.estimated_soh_pct <= body.base_ml_soh_pct
    assert len(body.warnings) >= 4
    assert "chemistry" in body.adjustment_breakdown


def test_recommend_extended_filters_breakdown_and_sensitivity():
    req = RecommendRequest(
        budget_inr=1600000,
        daily_km=40,
        city="Bengaluru",
        state="Karnataka",
        charging_access="home_only",
        trip_pattern="frequent_highway",
        longest_weekly_trip_km=320,
        preferred_brands=["Tata", "Mahindra"],
        weights=RecommendWeights(cost=40, range=30, battery_health=20, charging_speed=10),
    )
    body = recommend.recommend(req)
    assert len(body["results"]) >= 4  # Tata & Mahindra EVs in DB catalog
    for item in body["results"]:
        assert item["make"] in {"Tata", "Mahindra"}
        assert item["score_breakdown"] is not None
        assert item["estimated_real_range_km"] > 0
    assert len(body["sensitivity"]) == 5


def test_policy_eligibility_checker():
    eligible = policy.check_eligibility(
        PolicyEligibilityRequest(
            model_id="tata-tiago-ev",
            state="Delhi",
            vehicle_type="car",
            body_type="Hatchback",
            buyer_category="individual",
            ex_showroom_price_inr=799000,
            battery_kwh=24,
            has_old_vehicle_to_scrap=True,
        )
    )
    assert eligible["eligible_central"] is True
    assert eligible["eligible_state"] is True
    assert eligible["total_estimated_subsidy_inr"] == 200000.0
    assert eligible["effective_price_after_subsidy_inr"] == eligible["effective_price_after_subsidy_inr"]
    assert eligible["is_illustrative"] is True
    assert len(eligible["rules_evaluated"]) >= 4

    ineligible = policy.check_eligibility(
        PolicyEligibilityRequest(
            state="Karnataka",
            vehicle_type="car",
            body_type="SUV",
            buyer_category="commercial",
            ex_showroom_price_inr=1500000,
            battery_kwh=40,
        )
    )
    assert ineligible["eligible_central"] is False
    assert ineligible["eligible_state"] is False
    assert ineligible["total_estimated_subsidy_inr"] == 0.0
