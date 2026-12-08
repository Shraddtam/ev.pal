"""
Deterministic tool registry for EV Pal's Agentic AI orchestrator.

Every tool wraps an existing pure service in `app/services/` so all numeric
computations, ML estimates, policy retrievals, and charger lookups remain
100% deterministic/grounded and auditable.
"""

from __future__ import annotations

import time
from typing import Any

from app.db.database import get_session_factory
from app.models.recommend import RecommendWeights
from app.services import (
    chargers_service,
    ev_catalog,
    issue_dispatcher,
    owner_garage,
    policy_eligibility,
    policy_rag,
    range_estimator,
    recommend,
    soh_estimator,
    tco_calculator,
)

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "search_ev_catalog",
        "description": "Search and filter India-market EV cars and two-wheelers in the EV Pal database.",
        "parameters": {
            "type": "object",
            "properties": {
                "vehicle_type": {"type": "string", "description": "car, two_wheeler, or all"},
                "manufacturer": {"type": "string", "description": "Brand e.g. Tata, MG, Hyundai, Ather, TVS, Bajaj"},
                "body_type": {"type": "string", "description": "SUV, Hatchback, Scooter"},
                "max_price_inr": {"type": "number", "description": "Maximum ex-showroom price in INR"},
                "search": {"type": "string", "description": "Model name search term"},
            },
        },
    },
    {
        "name": "calculate_tco",
        "description": "Compute deterministic Total Cost of Ownership (TCO), subsidies, ICE comparison, and break-even for an EV model.",
        "parameters": {
            "type": "object",
            "properties": {
                "model_id": {"type": "string", "description": "Catalog model ID e.g. tata-nexon-ev, mg-windsor-ev, ather-450x"},
                "annual_km": {"type": "number", "description": "Annual driving distance in km (default 12000)"},
                "state": {"type": "string", "description": "Indian state: Delhi, Maharashtra, Gujarat, Karnataka, Tamil Nadu, Other"},
                "payment_mode": {"type": "string", "description": "cash or loan"},
                "ownership_years": {"type": "integer", "description": "Years of ownership (1-20, default 5)"},
                "home_charging_share_pct": {"type": "number", "description": "Percentage of charging done at home (0-100, default 80)"},
            },
            "required": ["model_id", "state"],
        },
    },
    {
        "name": "estimate_range",
        "description": "Compute deterministic real-world EV range for a catalog model under specified driving, temperature, AC, and terrain conditions.",
        "parameters": {
            "type": "object",
            "properties": {
                "model_id": {"type": "string", "description": "Catalog model ID"},
                "soc_pct": {"type": "number", "description": "Starting SOC % (default 100)"},
                "soh_pct": {"type": "number", "description": "Battery SOH % (default 100)"},
                "ambient_temp_c": {"type": "number", "description": "Ambient temperature in Celsius (default 28)"},
                "ac_on": {"type": "boolean", "description": "Whether cabin AC is active (default true)"},
                "driving_mix": {"type": "string", "description": "city, mixed, or highway"},
                "terrain": {"type": "string", "description": "flat, rolling, or hilly"},
            },
            "required": ["model_id"],
        },
    },
    {
        "name": "estimate_battery_soh",
        "description": "Estimate battery State of Health (SOH %) using the trained RandomForest model and validated range warnings.",
        "parameters": {
            "type": "object",
            "properties": {
                "age_months": {"type": "number", "description": "Vehicle age in months (0-240)"},
                "mileage_km": {"type": "number", "description": "Total odometer reading in km"},
                "fast_charge_pct": {"type": "number", "description": "Share of DC fast charging % (0-100)"},
                "climate_zone": {"type": "string", "description": "hot, temperate, or cold"},
                "chemistry": {"type": "string", "description": "unknown, LFP, NMC, or NCA"},
                "parking_condition": {"type": "string", "description": "shaded_garage, covered, or open_sun"},
            },
            "required": ["age_months", "mileage_km", "fast_charge_pct", "climate_zone"],
        },
    },
    {
        "name": "check_policy_eligibility",
        "description": "Evaluate rule-based central & state EV subsidy eligibility (illustrative demo rules).",
        "parameters": {
            "type": "object",
            "properties": {
                "state": {"type": "string", "description": "Indian state"},
                "vehicle_type": {"type": "string", "description": "car, two_wheeler, or three_wheeler"},
                "body_type": {"type": "string", "description": "Hatchback, SUV, Scooter, etc."},
                "ex_showroom_price_inr": {"type": "number", "description": "Ex-showroom price in INR"},
                "battery_kwh": {"type": "number", "description": "Battery pack size in kWh"},
                "has_old_vehicle_to_scrap": {"type": "boolean"},
            },
            "required": ["state", "vehicle_type", "body_type", "ex_showroom_price_inr", "battery_kwh"],
        },
    },
    {
        "name": "search_policy_docs",
        "description": "Retrieve relevant policy passages from the local EV policy corpus using hybrid RRF search.",
        "parameters": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "Policy question or keywords"},
                "state_filter": {"type": "string", "description": "Optional state name filter/boost"},
                "top_k": {"type": "integer", "description": "Number of passages (1-6, default 3)"},
            },
            "required": ["question"],
        },
    },
    {
        "name": "find_nearby_chargers",
        "description": "Find EV charging stations near an Indian city, area, or coordinates.",
        "parameters": {
            "type": "object",
            "properties": {
                "location_or_city": {"type": "string", "description": "Indian city or neighborhood name e.g. Pune, Hinjewadi, Connaught Place Delhi"},
                "radius_km": {"type": "number", "description": "Search radius in km (default 10)"},
                "min_power_kw": {"type": "number", "description": "Optional minimum charger power in kW"},
            },
            "required": ["location_or_city"],
        },
    },
    {
        "name": "rank_recommendations",
        "description": "Rank EV models by weighted TCO, range, projected SOH, and charging speed.",
        "parameters": {
            "type": "object",
            "properties": {
                "budget_inr": {"type": "number", "description": "Max effective purchase budget in INR"},
                "daily_km": {"type": "number", "description": "Average daily distance in km"},
                "state": {"type": "string", "description": "Indian state"},
                "vehicle_type": {"type": "string", "description": "all, car, or two_wheeler"},
                "charging_access": {"type": "string", "description": "home_and_public, home_only, public_only, workplace"},
                "trip_pattern": {"type": "string", "description": "city_commute, mixed, or frequent_highway"},
                "ownership_years": {"type": "integer", "description": "Ownership years (default 5)"},
            },
            "required": ["budget_inr", "daily_km", "state"],
        },
    },
    {
        "name": "list_my_vehicles",
        "description": "List the owner's registered EV(s) in My Vehicle, including odometer, warranty, SOH/range health snapshot, and preferred service center contact.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "list_my_vehicle_issues",
        "description": "List logged problem/issue entries and attached photos/files for the owner's vehicle(s).",
        "parameters": {
            "type": "object",
            "properties": {
                "vehicle_id": {"type": "integer", "description": "Optional owner vehicle ID"},
            },
        },
    },
    {
        "name": "search_owner_manuals",
        "description": "Search OEM owner's manuals, dashboard warning light guides, and CCS2/Type-2 charging error troubleshooting passages.",
        "parameters": {
            "type": "object",
            "properties": {
                "question": {"type": "string", "description": "Warning light, error code, or EV diagnostic question"},
                "top_k": {"type": "integer", "description": "Number of passages (1-5, default 3)"},
            },
            "required": ["question"],
        },
    },
    {
        "name": "dispatch_vehicle_issue",
        "description": "Prepare a Human-in-the-Loop (HITL) preview or send a logged vehicle problem report to a service center. By default confirmed=false returns a draft preview for owner approval; pass confirmed=true only when the user explicitly confirms immediate sending.",
        "parameters": {
            "type": "object",
            "properties": {
                "issue_id": {"type": "integer", "description": "Logged vehicle issue ID"},
                "channel": {"type": "string", "description": "smtp_email, gmail_web, mailto, whatsapp, or webhook"},
                "recipient_contact": {"type": "string", "description": "Email address, phone/WhatsApp number, or webhook URL (optional if vehicle has service center email/phone)"},
                "recipient_name": {"type": "string", "description": "Optional recipient or service center name"},
                "custom_note": {"type": "string", "description": "Optional extra instruction from the owner"},
                "confirmed": {"type": "boolean", "description": "Set false (default) to generate an owner confirmation preview; true to execute immediately."},
            },
            "required": ["issue_id"],
        },
    },
]


def execute_tool(
    name: str,
    args: dict[str, Any],
    *,
    user_id: int | None = None,
    require_auth_for_owner: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Execute a registered deterministic tool. Returns (payload, trace_meta)."""
    started = time.perf_counter()
    ok = True
    summary = ""
    result: dict[str, Any]
    try:
        if name == "search_ev_catalog":
            models = ev_catalog.list_ev_models(
                vehicle_type=args.get("vehicle_type"),
                manufacturer=args.get("manufacturer"),
                body_type=args.get("body_type"),
                max_price=args.get("max_price_inr"),
                search=args.get("search"),
            )
            items = [
                {
                    "id": m.id,
                    "make": m.make,
                    "model": m.model,
                    "vehicle_type": m.vehicle_type,
                    "body_type": m.body_type,
                    "price_inr": m.price_inr,
                    "battery_kwh": m.battery_kwh,
                    "range_km": m.range_km,
                    "verified": m.verified,
                    "source_type": m.source_type,
                }
                for m in models[:10]
            ]
            result = {"count": len(models), "models": items}
            summary = f"Found {len(models)} EV models"

        elif name == "calculate_tco":
            model = ev_catalog.get_ev_model(str(args["model_id"]))
            if model is None:
                raise ValueError(f"Unknown model_id '{args['model_id']}'")
            if model.price_inr is None or model.battery_kwh is None or model.range_km is None:
                raise ValueError(f"Model '{model.id}' lacks required published specs")
            calc = tco_calculator.calculate_tco(
                model=model,
                annual_km=float(args.get("annual_km", 12000)),
                state=str(args.get("state", "Delhi")),
                payment_mode=str(args.get("payment_mode", "cash")),
                ownership_years=int(args.get("ownership_years", 5)),
                home_charging_share_pct=float(args.get("home_charging_share_pct", 80.0)),
                include_ice_comparison=True,
            )
            # Keep payload compact for the model context.
            calc.pop("assumptions_used", None)
            result = calc
            summary = f"TCO ₹{round(calc['total_cost_of_ownership_inr']):,} ({calc['ownership_years']} yr)"

        elif name == "estimate_range":
            model = ev_catalog.get_ev_model(str(args["model_id"]))
            if model is None:
                raise ValueError(f"Unknown model_id '{args['model_id']}'")
            if model.battery_kwh is None or model.range_km is None:
                raise ValueError(f"Model '{model.id}' lacks battery_kwh or range_km")
            result = range_estimator.estimate_range(
                battery_kwh=model.battery_kwh,
                claimed_range_km=model.range_km,
                vehicle_type=model.vehicle_type,
                model_id=model.id,
                soc_pct=float(args.get("soc_pct", 100.0)),
                soh_pct=float(args.get("soh_pct", 100.0)),
                ambient_temp_c=float(args.get("ambient_temp_c", 28.0)),
                ac_on=bool(args.get("ac_on", True)),
                driving_mix=str(args.get("driving_mix", "mixed")),
                terrain=str(args.get("terrain", "flat")),
            )
            summary = f"Real range {result['full_charge_real_world_km']} km ({args.get('driving_mix', 'mixed')})"

        elif name == "estimate_battery_soh":
            result = soh_estimator.predict_soh_detailed(
                age_months=float(args["age_months"]),
                mileage_km=float(args["mileage_km"]),
                fast_charge_pct=float(args["fast_charge_pct"]),
                climate_zone=str(args["climate_zone"]),
                chemistry=str(args.get("chemistry", "unknown")),
                parking_condition=str(args.get("parking_condition", "covered")),
            )
            summary = f"SOH {result['estimated_soh_pct']}% (ML base {result['base_ml_soh_pct']}%)"

        elif name == "check_policy_eligibility":
            result = policy_eligibility.check_eligibility(
                state=str(args["state"]),
                vehicle_type=str(args["vehicle_type"]),
                body_type=str(args["body_type"]),
                buyer_category="individual",
                ex_showroom_price_inr=float(args["ex_showroom_price_inr"]),
                battery_kwh=float(args["battery_kwh"]),
                has_old_vehicle_to_scrap=bool(args.get("has_old_vehicle_to_scrap", False)),
            )
            summary = f"Demo subsidy ₹{round(result['total_estimated_subsidy_inr']):,}"

        elif name == "search_policy_docs":
            passages = policy_rag.retrieve(
                str(args["question"]),
                top_k=int(args.get("top_k", 3)),
                state_filter=args.get("state_filter"),
                collection="policy",
            )
            result = {"count": len(passages), "passages": passages}
            summary = f"Retrieved {len(passages)} policy passages"

        elif name == "search_owner_manuals":
            passages = policy_rag.retrieve(
                str(args["question"]),
                top_k=min(max(int(args.get("top_k", 3)), 1), 5),
                collection="manuals",
            )
            result = {"count": len(passages), "passages": passages}
            summary = f"Retrieved {len(passages)} manual/diagnostic passages"

        elif name == "find_nearby_chargers":
            loc = chargers_service.geocode_place(str(args["location_or_city"]))
            if loc is None:
                raise ValueError(f"Could not geocode '{args['location_or_city']}'")
            nearby = chargers_service.find_nearby_chargers(
                lat=loc["lat"],
                lon=loc["lon"],
                radius_km=float(args.get("radius_km", 10.0)),
                min_power_kw=args.get("min_power_kw"),
                include_live_osm=True,
            )
            nearby["chargers"] = nearby["chargers"][:8]
            result = {"resolved_location": loc["label"], **nearby}
            summary = f"{nearby['count']} chargers near {loc['label']}"

        elif name == "rank_recommendations":
            ranked = recommend.generate_recommendations(
                budget_inr=float(args["budget_inr"]),
                daily_km=float(args["daily_km"]),
                state=str(args["state"]),
                payment_mode="cash",
                ownership_years=int(args.get("ownership_years", 5)),
                assumed_climate_zone="temperate",
                assumed_fast_charge_pct=20.0,
                weights=RecommendWeights(),
                vehicle_type=str(args.get("vehicle_type", "all")),
                charging_access=str(args.get("charging_access", "home_and_public")),
                trip_pattern=str(args.get("trip_pattern", "mixed")),
            )
            compact = [
                {
                    "model_id": r["model_id"],
                    "name": f"{r['make']} {r['model']}",
                    "within_budget": r["within_budget"],
                    "score": r["score"],
                    "effective_price_inr": r["tco"]["effective_purchase_price_inr"],
                    "tco_inr": r["tco"]["total_cost_of_ownership_inr"],
                    "estimated_real_range_km": r["estimated_real_range_km"],
                    "projected_soh_pct": r["projected_soh_pct"],
                }
                for r in ranked[:5]
            ]
            result = {"top_recommendations": compact}
            summary = f"Ranked {len(ranked)} models"

        elif name == "list_my_vehicles":
            if require_auth_for_owner and user_id is None:
                raise PermissionError("Please sign in to your EV Pal account to view your personal vehicles.")
            session = get_session_factory()()
            try:
                vehicles = owner_garage.list_vehicles(session, user_id=user_id)
            finally:
                session.close()
            result = {"count": len(vehicles), "vehicles": vehicles}
            summary = f"Found {len(vehicles)} owner vehicle(s)"

        elif name == "list_my_vehicle_issues":
            if require_auth_for_owner and user_id is None:
                raise PermissionError("Please sign in to your EV Pal account to view your vehicle issues.")
            session = get_session_factory()()
            try:
                vid = int(args["vehicle_id"]) if args.get("vehicle_id") is not None else None
                issues = owner_garage.list_issues(session, vehicle_id=vid, user_id=user_id)
            finally:
                session.close()
            result = {"count": len(issues), "issues": issues}
            summary = f"Found {len(issues)} logged vehicle issue(s)"

        elif name == "dispatch_vehicle_issue":
            if require_auth_for_owner and user_id is None:
                raise PermissionError("Please sign in to your EV Pal account before dispatching a vehicle issue report.")
            session = get_session_factory()()
            try:
                issue_id = int(args["issue_id"])
                iss = owner_garage.get_issue_row(session, issue_id, user_id=user_id)
                if iss is None or iss.vehicle is None:
                    raise ValueError(f"Issue '{issue_id}' not found")
                channel = str(args.get("channel") or "smtp_email")
                contact = args.get("recipient_contact")
                if not contact:
                    if channel == "whatsapp":
                        contact = iss.vehicle.service_center_phone
                    else:
                        contact = iss.vehicle.service_center_email
                if not contact:
                    raise ValueError("No recipient_contact provided and no default service center contact saved on the vehicle.")
                rec_name = args.get("recipient_name") or iss.vehicle.service_center_name
                confirmed = bool(args.get("confirmed", False))

                if not confirmed:
                    draft = issue_dispatcher.draft_service_message(
                        iss.vehicle,
                        iss,
                        recipient_name=rec_name,
                        custom_note=args.get("custom_note"),
                        use_ai=False,
                    )
                    result = {
                        "status": "awaiting_confirmation",
                        "issue_id": issue_id,
                        "channel": channel,
                        "recipient_contact": str(contact),
                        "recipient_name": rec_name,
                        "subject": draft["subject"],
                        "message_body": draft["body"],
                        "attachments_count": len(iss.attachments or []),
                        "export_pdf_url": f"/api/my-vehicle/issues/{issue_id}/export?format=pdf",
                        "instructions": "Review this draft and click Confirm & Send to dispatch it to the service center.",
                    }
                    summary = f"Prepared HITL confirmation preview for issue #{issue_id} ({channel})"
                else:
                    dispatched = issue_dispatcher.dispatch_issue_report(
                        session,
                        issue_id=issue_id,
                        channel=channel,
                        recipient_contact=str(contact),
                        recipient_name=rec_name,
                        custom_note=args.get("custom_note"),
                        use_ai_draft_if_empty=False,
                        user_id=user_id,
                    )
                    result = {
                        "status": dispatched["dispatch"]["status"],
                        "issue_id": issue_id,
                        "channel": channel,
                        "recipient_contact": str(contact),
                        "smtp_sent": dispatched["smtp_sent"],
                        "action_url": dispatched["action_url"],
                        "secondary_url": dispatched["secondary_url"],
                        "instructions": dispatched["instructions"],
                        "export_pdf_url": f"/api/my-vehicle/issues/{issue_id}/export?format=pdf",
                    }
                    summary = f"Dispatched issue #{issue_id} via {channel} ({result['status']})"
            finally:
                session.close()

        else:
            raise ValueError(f"Unknown tool '{name}'")
    except Exception as exc:
        ok = False
        result = {"error": str(exc)}
        summary = f"Error: {exc}"

    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    return result, {"tool": name, "args": args, "duration_ms": duration_ms, "ok": ok, "summary": summary}
