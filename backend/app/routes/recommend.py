from fastapi import APIRouter

from app.models.recommend import RecommendRequest, RecommendResponse
from app.services import recommend as recommend_service

router = APIRouter()


@router.post("/", response_model=RecommendResponse)
def recommend(req: RecommendRequest):
    results = recommend_service.generate_recommendations(
        budget_inr=req.budget_inr,
        daily_km=req.daily_km,
        state=req.state,
        payment_mode=req.payment_mode,
        ownership_years=req.ownership_years,
        assumed_climate_zone=req.assumed_climate_zone,
        assumed_fast_charge_pct=req.assumed_fast_charge_pct,
        weights=req.weights,
        city=req.city,
        vehicle_type=req.vehicle_type,
        charging_access=req.charging_access,
        trip_pattern=req.trip_pattern,
        longest_weekly_trip_km=req.longest_weekly_trip_km,
        preferred_brands=req.preferred_brands,
        body_types=req.body_types,
        min_seats=req.min_seats,
    )
    sensitivity = recommend_service.compute_ranking_sensitivity(results)
    return {"weights_used": req.weights, "results": results, "sensitivity": sensitivity}
