from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.models.range import RangeRequest, RangeResponse
from app.services import ev_catalog, range_estimator, trip_planner

router = APIRouter()


class TripPlanRequest(BaseModel):
    origin: str = Field(..., min_length=2, max_length=160)
    destination: str = Field(..., min_length=2, max_length=160)
    model_id: str | None = None
    battery_kwh: float | None = Field(default=None, gt=0, le=300)
    claimed_range_km: float | None = Field(default=None, gt=0, le=2000)
    vehicle_type: str = "car"
    start_soc_pct: float = Field(default=90.0, ge=10, le=100)
    reserve_soc_pct: float = Field(default=15.0, ge=5, le=40)
    ambient_temp_c: float = Field(default=32.0, ge=-10, le=55)
    ac_on: bool = True


@router.post("/trip-plan")
def plan_trip(req: TripPlanRequest):
    try:
        return trip_planner.plan_ev_trip(
            origin=req.origin,
            destination=req.destination,
            model_id=req.model_id,
            battery_kwh=req.battery_kwh,
            claimed_range_km=req.claimed_range_km,
            vehicle_type=req.vehicle_type,
            start_soc_pct=req.start_soc_pct,
            reserve_soc_pct=req.reserve_soc_pct,
            ambient_temp_c=req.ambient_temp_c,
            ac_on=req.ac_on,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/estimate", response_model=RangeResponse)
def estimate(req: RangeRequest):
    battery_kwh = req.battery_kwh
    claimed_range_km = req.claimed_range_km
    vehicle_type = req.vehicle_type or "car"

    if req.model_id:
        model = ev_catalog.get_ev_model(req.model_id)
        if model is None:
            raise HTTPException(status_code=404, detail=f"EV model '{req.model_id}' not found")
        if battery_kwh is None:
            battery_kwh = model.battery_kwh
        if claimed_range_km is None:
            claimed_range_km = model.range_km
        if req.vehicle_type is None:
            vehicle_type = model.vehicle_type

    if battery_kwh is None or claimed_range_km is None:
        raise HTTPException(
            status_code=422,
            detail="Selected vehicle is missing battery_kwh or claimed_range_km; supply custom values to estimate range.",
        )

    return range_estimator.estimate_range(
        battery_kwh=battery_kwh,
        claimed_range_km=claimed_range_km,
        vehicle_type=vehicle_type,
        model_id=req.model_id,
        soc_pct=req.soc_pct,
        reserve_soc_pct=req.reserve_soc_pct,
        soh_pct=req.soh_pct,
        ambient_temp_c=req.ambient_temp_c,
        ac_on=req.ac_on,
        driving_mix=req.driving_mix,
        avg_speed_kmph=req.avg_speed_kmph,
        payload_kg=req.payload_kg,
        terrain=req.terrain,
        driving_style=req.driving_style,
        regen_level=req.regen_level,
    )
