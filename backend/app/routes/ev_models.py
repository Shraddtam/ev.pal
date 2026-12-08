from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.models.ev_model import CatalogFilterOptions, EVModel
from app.services import ev_catalog, range_estimator, tco_calculator

router = APIRouter()


class CompareVehiclesRequest(BaseModel):
    model_ids: list[str] = Field(..., min_length=2, max_length=3)
    state: str = Field(default="Maharashtra")
    annual_km: float = Field(default=12000, gt=0)
    ownership_years: int = Field(default=5, ge=1, le=20)


@router.get("/", response_model=list[EVModel])
def list_models(
    vehicle_type: Annotated[str | None, Query(description="car, two_wheeler, three_wheeler, or all")] = None,
    manufacturer: Annotated[str | None, Query()] = None,
    body_type: Annotated[str | None, Query()] = None,
    status: Annotated[str | None, Query(description="on_sale, upcoming, discontinued, or all")] = None,
    min_price: Annotated[float | None, Query(ge=0)] = None,
    max_price: Annotated[float | None, Query(ge=0)] = None,
    min_seats: Annotated[int | None, Query(ge=1)] = None,
    min_speed: Annotated[float | None, Query(ge=0)] = None,
    search: Annotated[str | None, Query()] = None,
    sort: Annotated[str | None, Query(description="price_asc, price_desc, range_desc, speed_desc, battery_desc")] = None,
):
    """Return EV models from the database with optional catalog filters."""
    return ev_catalog.list_ev_models(
        vehicle_type=vehicle_type,
        manufacturer=manufacturer,
        body_type=body_type,
        status=status,
        min_price=min_price,
        max_price=max_price,
        min_seats=min_seats,
        min_speed=min_speed,
        search=search,
        sort=sort,
    )


@router.get("/filters", response_model=CatalogFilterOptions)
def catalog_filters(
    vehicle_type: Annotated[str | None, Query(description="Optional category scope: car, two_wheeler, or all")] = None,
):
    """Return available filter facets derived from the database catalog."""
    return ev_catalog.get_filter_options(vehicle_type=vehicle_type)


@router.get("/meta")
def catalog_meta():
    """Disclaimer + last-updated date for the seed data (it's illustrative, not live)."""
    return ev_catalog.get_catalog_metadata()


@router.post("/compare")
def compare_models(req: CompareVehiclesRequest):
    """Compare 2–3 EV models side by side across specs, real-world range, and 5-year TCO."""
    items = []
    for mid in req.model_ids:
        model = ev_catalog.get_ev_model(mid)
        if model is None:
            raise HTTPException(status_code=404, detail=f"EV model '{mid}' not found")
        tco_data = None
        if model.price_inr is not None and model.battery_kwh is not None and model.range_km is not None:
            tco_data = tco_calculator.calculate_tco(
                model=model,
                annual_km=req.annual_km,
                state=req.state,
                payment_mode="cash",
                ownership_years=req.ownership_years,
            )
        rng_data = None
        if model.battery_kwh is not None and model.range_km is not None:
            rng_data = range_estimator.estimate_range(
                battery_kwh=model.battery_kwh,
                claimed_range_km=model.range_km,
                vehicle_type=model.vehicle_type,
                model_id=model.id,
            )
        items.append(
            {
                "model": model.model_dump(),
                "real_world_range_km": rng_data["full_charge_real_world_km"] if rng_data else None,
                "highway_range_km": rng_data["highway_range_km"] if rng_data else None,
                "city_range_km": rng_data["city_range_km"] if rng_data else None,
                "tco_5yr_inr": tco_data["total_cost_of_ownership_inr"] if tco_data else None,
                "effective_price_inr": tco_data["effective_purchase_price_inr"] if tco_data else model.price_inr,
                "running_cost_per_km_inr": round(
                    tco_data["running_cost_annual_inr"] / req.annual_km, 2
                ) if tco_data else None,
            }
        )
    return {"state": req.state, "ownership_years": req.ownership_years, "items": items}


@router.get("/{model_id}", response_model=EVModel)
def get_model(model_id: str):
    model = ev_catalog.get_ev_model(model_id)
    if model is None:
        raise HTTPException(status_code=404, detail=f"EV model '{model_id}' not found")
    return model
