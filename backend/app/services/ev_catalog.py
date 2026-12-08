"""
EV catalog service.

This module is the single access point for EV model data. It is deliberately
kept free of any FastAPI/HTTP concerns so that:
  (a) it's independently unit-testable, and
  (b) a future 'Specification Agent' (per the FF-180 synopsis) can call this
      same function directly instead of going through HTTP.
"""

import json
from functools import lru_cache
from typing import Optional

from app.config import EV_MODELS_PATH
from app.db.database import database_is_reachable, get_session_factory
from app.db.repositories import VehicleRepository
from app.models.ev_model import CatalogFilterOptions, EVModel


@lru_cache(maxsize=1)
def _load_raw() -> dict:
    with open(EV_MODELS_PATH, "r") as f:
        return json.load(f)


def get_catalog_metadata() -> dict:
    """Returns the disclaimer + last_updated fields shipped with the seed data."""
    if database_is_reachable():
        try:
            session = get_session_factory()()
            try:
                models = VehicleRepository(session).list_ev_models()
                if models:
                    verified_count = sum(1 for m in models if m.verified)
                    return {
                        "disclaimer": (
                            "Seed catalog records are demo data; official-source ingestion is pending."
                            if verified_count == 0
                            else f"{verified_count} of {len(models)} catalog entries are verified."
                        ),
                        "last_updated": "database",
                        "source_type": "mixed" if 0 < verified_count < len(models) else ("official" if verified_count == len(models) else "demo"),
                        "verified": verified_count == len(models),
                        "total_count": len(models),
                        "verified_count": verified_count,
                    }
            finally:
                session.close()
        except Exception:
            pass
    raw = _load_raw()
    return {"disclaimer": raw.get("_disclaimer"), "last_updated": raw.get("last_updated")}


def _filter_fallback(
    items: list[EVModel],
    *,
    vehicle_type: str | None = None,
    manufacturer: str | None = None,
    body_type: str | None = None,
    status: str | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    min_seats: int | None = None,
    min_speed: float | None = None,
    search: str | None = None,
    sort: str | None = None,
    require_computational: bool = False,
) -> list[EVModel]:
    term = search.strip().lower() if search else ""
    filtered: list[EVModel] = []
    for m in items:
        if require_computational and (m.price_inr is None or m.battery_kwh is None or m.range_km is None):
            continue
        if vehicle_type and vehicle_type.lower() != "all" and m.vehicle_type != vehicle_type:
            continue
        if manufacturer and manufacturer.lower() != "all" and m.make.lower() != manufacturer.lower():
            continue
        if body_type and body_type.lower() != "all" and m.body_type != body_type:
            continue
        if status and status.lower() != "all" and m.status != status:
            continue
        if min_price is not None and (m.price_inr is None or m.price_inr < min_price):
            continue
        if max_price is not None and (m.price_inr is None or m.price_inr > max_price):
            continue
        if min_seats is not None and (m.seats is None or m.seats < min_seats):
            continue
        if min_speed is not None and (m.top_speed_kmph is None or m.top_speed_kmph < min_speed):
            continue
        if term and term not in f"{m.make} {m.model} {m.body_type}".lower():
            continue
        filtered.append(m)

    if sort == "price_desc":
        filtered.sort(key=lambda m: (m.price_inr is None, -(m.price_inr or 0.0)))
    elif sort in ("price", "price_asc"):
        filtered.sort(key=lambda m: (m.price_inr is None, m.price_inr or 0.0))
    elif sort in ("range", "range_desc"):
        filtered.sort(key=lambda m: (m.range_km is None, -(m.range_km or 0.0)))
    elif sort in ("speed", "speed_desc"):
        filtered.sort(key=lambda m: (m.top_speed_kmph is None, -(m.top_speed_kmph or 0.0)))
    elif sort in ("battery", "battery_desc"):
        filtered.sort(key=lambda m: (m.battery_kwh is None, -(m.battery_kwh or 0.0)))
    return filtered


def list_ev_models(
    *,
    vehicle_type: str | None = None,
    manufacturer: str | None = None,
    body_type: str | None = None,
    status: str | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    min_seats: int | None = None,
    min_speed: float | None = None,
    search: str | None = None,
    sort: str | None = None,
    require_computational: bool = False,
) -> list[EVModel]:
    """Read the catalog through the DB repository with filters, with legacy JSON fallback."""
    if database_is_reachable():
        try:
            session = get_session_factory()()
            try:
                repo = VehicleRepository(session)
                if repo.list_ev_models():
                    return repo.list_ev_models(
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
                        require_computational=require_computational,
                    )
            finally:
                session.close()
        except Exception:
            pass
    raw = _load_raw()
    models = [EVModel(**m) for m in raw["models"]]
    return _filter_fallback(
        models,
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
        require_computational=require_computational,
    )


def get_filter_options(*, vehicle_type: str | None = None) -> CatalogFilterOptions:
    if database_is_reachable():
        try:
            session = get_session_factory()()
            try:
                repo = VehicleRepository(session)
                if repo.list_ev_models():
                    return repo.get_filter_options(vehicle_type=vehicle_type)
            finally:
                session.close()
        except Exception:
            pass
    all_items = list_ev_models()
    counts: dict[str, int] = {"all": len(all_items), "car": 0, "two_wheeler": 0}
    for m in all_items:
        counts[m.vehicle_type] = counts.get(m.vehicle_type, 0) + 1
    items = (
        [m for m in all_items if m.vehicle_type == vehicle_type]
        if vehicle_type and vehicle_type.lower() != "all"
        else all_items
    )
    prices = [m.price_inr for m in items if m.price_inr is not None]
    speeds = [m.top_speed_kmph for m in items if m.top_speed_kmph is not None]
    return CatalogFilterOptions(
        vehicle_types=sorted({m.vehicle_type for m in all_items if m.vehicle_type}),
        manufacturers=sorted({m.make for m in items if m.make}),
        body_types=sorted({m.body_type for m in items if m.body_type}),
        statuses=sorted({m.status for m in items if m.status}),
        seats=sorted({m.seats for m in items if m.seats is not None}),
        price_min_inr=min(prices) if prices else None,
        price_max_inr=max(prices) if prices else None,
        top_speed_max_kmph=max(speeds) if speeds else None,
        counts=counts,
    )


def get_ev_model(model_id: str) -> Optional[EVModel]:
    for m in list_ev_models():
        if m.id == model_id:
            return m
    return None
