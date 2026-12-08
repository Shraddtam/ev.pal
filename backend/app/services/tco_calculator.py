"""
Deterministic Total Cost of Ownership (TCO) calculator.

Every function here is a pure function of its inputs (plus the static
assumptions dict) — no randomness, no network calls, no LLM involved. This
is the module the project's core design principle refers to: "numbers are
computed, not hallucinated". These functions are the ones covered by
backend/tests/test_tco_calculator.py.
"""

import hashlib
import json
from functools import lru_cache

from app.config import TCO_ASSUMPTIONS_PATH
from app.db.database import database_is_reachable, get_session_factory
from app.db.repositories import TcoAssumptionRepository
from app.models.ev_model import EVModel
from app.observability import log_event


@lru_cache(maxsize=1)
def load_assumptions() -> dict:
    if database_is_reachable():
        try:
            session = get_session_factory()()
            try:
                assumptions = TcoAssumptionRepository(session).get_assumptions()
                if assumptions:
                    return assumptions
            finally:
                session.close()
        except Exception:
            pass
    with open(TCO_ASSUMPTIONS_PATH, "r") as f:
        return json.load(f)


def compute_subsidy(model: EVModel, state: str, assumptions: dict) -> tuple[float, float]:
    """Returns (central_subsidy_inr, state_subsidy_inr).

    Simplified, illustrative rule set — see data/tco_assumptions.json for the
    disclaimer. Central subsidy is capped at the lower of a flat max and a
    per-kWh rate, and only applies to the body types listed in assumptions
    (mirrors FAME-II's historical narrow scoping toward smaller vehicles).
    """
    central_cfg = assumptions["central_subsidy"]
    central_subsidy = 0.0
    if model.body_type in central_cfg["applies_to_body_types"]:
        per_kwh_amount = model.battery_kwh * central_cfg["per_kwh_inr"]
        central_subsidy = min(per_kwh_amount, central_cfg["max_subsidy_inr"])

    state_subsidies = assumptions["state_subsidies_inr"]
    state_subsidy = state_subsidies.get(state, state_subsidies.get("Other", 0.0))

    return central_subsidy, float(state_subsidy)


def compute_effective_price(base_price: float, central_subsidy: float, state_subsidy: float) -> float:
    total_subsidy = central_subsidy + state_subsidy
    # Subsidy can never exceed the vehicle price.
    total_subsidy = min(total_subsidy, base_price)
    return base_price - total_subsidy


def compute_running_cost(
    model: EVModel,
    annual_km: float,
    years: int,
    assumptions: dict,
    *,
    home_tariff_inr_per_kwh: float | None = None,
    public_tariff_inr_per_kwh: float = 18.0,
    home_charging_share_pct: float = 100.0,
) -> tuple[float, float]:
    """Returns (annual_running_cost_inr, total_running_cost_inr).

    Cost per km = (battery_kwh / range_km) kWh/km, grossed up for charging
    losses, weighted across home and public charging tariffs.
    """
    kwh_per_km = model.battery_kwh / model.range_km
    home_efficiency = assumptions["home_charging_efficiency"]
    public_efficiency = assumptions.get("public_charging_efficiency", 0.92)
    home_tariff = (
        home_tariff_inr_per_kwh
        if home_tariff_inr_per_kwh is not None
        else assumptions["electricity_price_inr_per_kwh"]
    )
    home_share = max(0.0, min(100.0, home_charging_share_pct)) / 100.0
    public_share = 1.0 - home_share

    home_cost_per_km = (kwh_per_km / home_efficiency) * home_tariff
    public_cost_per_km = (kwh_per_km / public_efficiency) * public_tariff_inr_per_kwh
    cost_per_km = home_share * home_cost_per_km + public_share * public_cost_per_km
    annual_cost = cost_per_km * annual_km
    total_cost = annual_cost * years
    return annual_cost, total_cost


def compute_maintenance_cost(base_price: float, years: int, assumptions: dict) -> tuple[float, float]:
    """Returns (annual_maintenance_inr, total_maintenance_inr). Flat % of base price per year."""
    pct = assumptions["annual_maintenance_pct_of_price"]
    annual = base_price * pct
    return annual, annual * years


def compute_insurance_cost(base_price: float, years: int, assumptions: dict) -> float:
    """Total insurance cost across the ownership period.

    Insurance premium each year is a % of the vehicle's *declining* insured
    value (a simple straight-line-ish depreciation proxy), floored so the
    premium never goes to zero.
    """
    pct = assumptions["annual_insurance_pct_of_price"]
    dep_factor = assumptions["insurance_depreciation_factor_per_year"]

    total = 0.0
    insured_value = base_price
    for _year in range(years):
        total += insured_value * pct
        insured_value = max(insured_value * (1 - dep_factor), 0.0)
    return total


def compute_resale_value(
    base_price: float,
    years: int,
    assumptions: dict,
    *,
    resale_mode: str = "auto",
    annual_resale_depreciation_pct: float | None = None,
    custom_resale_pct: float | None = None,
    custom_resale_inr: float | None = None,
) -> float:
    """Straight-line resale value estimate with a floor, or user-controlled override."""
    if resale_mode == "custom_value" and custom_resale_inr is not None:
        return max(0.0, float(custom_resale_inr))
    if resale_mode == "custom_pct" and custom_resale_pct is not None:
        pct = max(0.0, min(100.0, float(custom_resale_pct))) / 100.0
        return base_price * pct
    annual_dep = (
        annual_resale_depreciation_pct / 100.0
        if annual_resale_depreciation_pct is not None
        else assumptions["annual_resale_depreciation_pct"]
    )
    min_pct = assumptions["min_resale_value_pct"]
    remaining_pct = max(1 - annual_dep * years, min_pct)
    return base_price * remaining_pct


def compute_loan_schedule(
    principal_after_subsidy: float,
    assumptions: dict,
    *,
    loan_down_payment_pct: float | None = None,
    loan_interest_rate_pct: float | None = None,
    loan_tenure_years: int | None = None,
) -> dict:
    """Standard amortizing-loan EMI calculation."""
    down_pct = (
        loan_down_payment_pct / 100.0
        if loan_down_payment_pct is not None
        else assumptions["loan_down_payment_pct"]
    )
    rate_annual = (
        loan_interest_rate_pct / 100.0
        if loan_interest_rate_pct is not None
        else assumptions["loan_interest_rate_annual"]
    )
    tenure_years = (
        loan_tenure_years
        if loan_tenure_years is not None
        else assumptions["loan_tenure_years"]
    )

    down_payment = principal_after_subsidy * down_pct
    principal = principal_after_subsidy - down_payment

    monthly_rate = rate_annual / 12
    n_months = tenure_years * 12

    if n_months <= 0:
        emi = 0.0
        total_paid = principal
    elif monthly_rate == 0:
        emi = principal / n_months
        total_paid = emi * n_months
    else:
        emi = (
            principal
            * monthly_rate
            * (1 + monthly_rate) ** n_months
            / ((1 + monthly_rate) ** n_months - 1)
        )
        total_paid = emi * n_months

    total_interest = max(0.0, total_paid - principal)

    return {
        "down_payment_inr": round(down_payment, 2),
        "principal_inr": round(principal, 2),
        "monthly_emi_inr": round(emi, 2),
        "total_interest_inr": round(total_interest, 2),
        "total_paid_inr": round(total_paid + down_payment, 2),
        "interest_rate_pct": round(rate_annual * 100.0, 2),
        "tenure_years": int(tenure_years),
        "down_payment_pct": round(down_pct * 100.0, 2),
    }


def _loan_interest_accrued_by_year(
    principal_after_subsidy: float,
    years_elapsed: int,
    assumptions: dict,
    *,
    loan_down_payment_pct: float | None = None,
    loan_interest_rate_pct: float | None = None,
    loan_tenure_years: int | None = None,
) -> float:
    """Amortized cumulative interest paid up to the end of `years_elapsed`."""
    down_pct = (
        loan_down_payment_pct / 100.0
        if loan_down_payment_pct is not None
        else assumptions["loan_down_payment_pct"]
    )
    rate_annual = (
        loan_interest_rate_pct / 100.0
        if loan_interest_rate_pct is not None
        else assumptions["loan_interest_rate_annual"]
    )
    tenure_years = (
        loan_tenure_years
        if loan_tenure_years is not None
        else assumptions["loan_tenure_years"]
    )
    principal = principal_after_subsidy * (1.0 - down_pct)
    if principal <= 0 or rate_annual <= 0 or tenure_years <= 0 or years_elapsed <= 0:
        return 0.0
    monthly_rate = rate_annual / 12.0
    n_months = tenure_years * 12
    emi = principal * monthly_rate * (1 + monthly_rate) ** n_months / ((1 + monthly_rate) ** n_months - 1)
    balance = principal
    interest_paid = 0.0
    for _ in range(min(years_elapsed * 12, n_months)):
        month_interest = balance * monthly_rate
        interest_paid += month_interest
        balance = max(0.0, balance - (emi - month_interest))
    return interest_paid


def _compute_ice_comparison(
    *,
    model: EVModel,
    ev_effective_price: float,
    ev_running_annual: float,
    ev_maint_annual: float,
    ev_total_tco: float,
    annual_km: float,
    ownership_years: int,
    payment_mode: str,
    assumptions: dict,
    loan_down_payment_pct: float | None,
    loan_interest_rate_pct: float | None,
    loan_tenure_years: int | None,
    resale_mode: str,
    annual_resale_depreciation_pct: float | None,
    custom_resale_pct: float | None,
    custom_resale_inr: float | None,
    ice_vehicle_price_inr: float | None,
    ice_mileage_km_per_litre: float | None,
    fuel_price_inr_per_litre: float,
    ice_annual_maintenance_pct: float,
) -> dict:
    is_two_wheeler = getattr(model, "vehicle_type", "car") == "two_wheeler"
    ice_price_is_assumed = ice_vehicle_price_inr is None
    ice_price = (
        float(ice_vehicle_price_inr)
        if ice_vehicle_price_inr is not None
        else round(model.price_inr * (0.75 if is_two_wheeler else 0.78), -3)
    )
    mileage = (
        float(ice_mileage_km_per_litre)
        if ice_mileage_km_per_litre is not None
        else (45.0 if is_two_wheeler else 16.0)
    )

    ice_fuel_annual = (annual_km / mileage) * fuel_price_inr_per_litre
    ice_fuel_total = ice_fuel_annual * ownership_years
    ice_maint_annual = ice_price * (ice_annual_maintenance_pct / 100.0)
    ice_maint_total = ice_maint_annual * ownership_years
    ice_insurance_total = compute_insurance_cost(ice_price, ownership_years, assumptions)
    ice_resale = compute_resale_value(
        ice_price,
        ownership_years,
        assumptions,
        resale_mode="auto",
        annual_resale_depreciation_pct=annual_resale_depreciation_pct,
    )
    ice_loan_interest = 0.0
    if payment_mode == "loan":
        ice_loan_interest = compute_loan_schedule(
            ice_price,
            assumptions,
            loan_down_payment_pct=loan_down_payment_pct,
            loan_interest_rate_pct=loan_interest_rate_pct,
            loan_tenure_years=loan_tenure_years,
        )["total_interest_inr"]

    ice_total_tco = (
        ice_price
        + ice_fuel_total
        + ice_maint_total
        + ice_insurance_total
        + ice_loan_interest
        - ice_resale
    )

    yearly_cumulative: list[dict] = []
    break_even_years: float | None = None
    prev_diff: float | None = None

    for yr in range(0, ownership_years + 1):
        ev_ins_y = compute_insurance_cost(model.price_inr, yr, assumptions)
        ice_ins_y = compute_insurance_cost(ice_price, yr, assumptions)
        ev_int_y = (
            _loan_interest_accrued_by_year(
                ev_effective_price,
                yr,
                assumptions,
                loan_down_payment_pct=loan_down_payment_pct,
                loan_interest_rate_pct=loan_interest_rate_pct,
                loan_tenure_years=loan_tenure_years,
            )
            if payment_mode == "loan"
            else 0.0
        )
        ice_int_y = (
            _loan_interest_accrued_by_year(
                ice_price,
                yr,
                assumptions,
                loan_down_payment_pct=loan_down_payment_pct,
                loan_interest_rate_pct=loan_interest_rate_pct,
                loan_tenure_years=loan_tenure_years,
            )
            if payment_mode == "loan"
            else 0.0
        )
        ev_outlay_y = ev_effective_price + (ev_running_annual + ev_maint_annual) * yr + ev_ins_y + ev_int_y
        ice_outlay_y = ice_price + (ice_fuel_annual + ice_maint_annual) * yr + ice_ins_y + ice_int_y

        if yr == 0:
            ev_resale_y = model.price_inr
            ice_resale_y = ice_price
        elif yr == ownership_years:
            ev_resale_y = compute_resale_value(
                model.price_inr,
                yr,
                assumptions,
                resale_mode=resale_mode,
                annual_resale_depreciation_pct=annual_resale_depreciation_pct,
                custom_resale_pct=custom_resale_pct,
                custom_resale_inr=custom_resale_inr,
            )
            ice_resale_y = ice_resale
        else:
            ev_resale_y = compute_resale_value(
                model.price_inr,
                yr,
                assumptions,
                resale_mode="auto",
                annual_resale_depreciation_pct=annual_resale_depreciation_pct,
            )
            ice_resale_y = compute_resale_value(
                ice_price,
                yr,
                assumptions,
                resale_mode="auto",
                annual_resale_depreciation_pct=annual_resale_depreciation_pct,
            )

        ev_net_y = ev_outlay_y - ev_resale_y
        ice_net_y = ice_outlay_y - ice_resale_y
        diff_y = ev_outlay_y - ice_outlay_y  # >0 means EV cumulative outlay is still higher

        if yr == 0 and diff_y <= 0:
            break_even_years = 0.0
        elif yr > 0 and break_even_years is None and prev_diff is not None and prev_diff > 0 and diff_y <= 0:
            frac = prev_diff / (prev_diff - diff_y)
            break_even_years = round((yr - 1) + frac, 2)
        prev_diff = diff_y

        yearly_cumulative.append(
            {
                "year": yr,
                "ev_cumulative_tco_inr": round(ev_net_y, 2),
                "ice_cumulative_tco_inr": round(ice_net_y, 2),
                "ev_cumulative_outlay_inr": round(ev_outlay_y, 2),
                "ice_cumulative_outlay_inr": round(ice_outlay_y, 2),
            }
        )

    total_km = annual_km * ownership_years
    break_even_km = round(break_even_years * annual_km, 0) if break_even_years is not None else None

    return {
        "ice_price_inr": round(ice_price, 2),
        "ice_price_is_assumed": ice_price_is_assumed,
        "ice_mileage_km_per_litre": round(mileage, 2),
        "fuel_price_inr_per_litre": round(fuel_price_inr_per_litre, 2),
        "ice_fuel_cost_annual_inr": round(ice_fuel_annual, 2),
        "ice_fuel_cost_total_inr": round(ice_fuel_total, 2),
        "ice_maintenance_total_inr": round(ice_maint_total, 2),
        "ice_insurance_total_inr": round(ice_insurance_total, 2),
        "ice_loan_interest_inr": round(ice_loan_interest, 2),
        "ice_resale_value_inr": round(ice_resale, 2),
        "ice_total_cost_of_ownership_inr": round(ice_total_tco, 2),
        "net_savings_with_ev_inr": round(ice_total_tco - ev_total_tco, 2),
        "ev_cost_per_km_inr": round(ev_total_tco / total_km, 2) if total_km else 0.0,
        "ice_cost_per_km_inr": round(ice_total_tco / total_km, 2) if total_km else 0.0,
        "break_even_years": break_even_years,
        "break_even_km": break_even_km,
        "yearly_cumulative": yearly_cumulative,
    }


def calculate_tco(
    model: EVModel,
    annual_km: float,
    state: str,
    payment_mode: str,
    ownership_years: int,
    assumptions: dict | None = None,
    *,
    home_tariff_inr_per_kwh: float | None = None,
    public_tariff_inr_per_kwh: float = 18.0,
    home_charging_share_pct: float = 100.0,
    loan_down_payment_pct: float | None = None,
    loan_interest_rate_pct: float | None = None,
    loan_tenure_years: int | None = None,
    resale_mode: str = "auto",
    annual_resale_depreciation_pct: float | None = None,
    custom_resale_pct: float | None = None,
    custom_resale_inr: float | None = None,
    include_ice_comparison: bool = False,
    ice_vehicle_price_inr: float | None = None,
    ice_mileage_km_per_litre: float | None = None,
    fuel_price_inr_per_litre: float = 105.0,
    ice_annual_maintenance_pct: float = 2.5,
    include_sensitivity: bool = False,
) -> dict:
    """Top-level orchestrating function — still pure, just composes the pieces above."""
    if assumptions is None:
        assumptions = load_assumptions()

    central_subsidy, state_subsidy = compute_subsidy(model, state, assumptions)
    effective_price = compute_effective_price(model.price_inr, central_subsidy, state_subsidy)

    home_tariff = (
        home_tariff_inr_per_kwh
        if home_tariff_inr_per_kwh is not None
        else assumptions["electricity_price_inr_per_kwh"]
    )
    home_share = max(0.0, min(100.0, home_charging_share_pct)) / 100.0
    effective_tariff = home_share * home_tariff + (1.0 - home_share) * public_tariff_inr_per_kwh

    running_annual, running_total = compute_running_cost(
        model,
        annual_km,
        ownership_years,
        assumptions,
        home_tariff_inr_per_kwh=home_tariff,
        public_tariff_inr_per_kwh=public_tariff_inr_per_kwh,
        home_charging_share_pct=home_charging_share_pct,
    )
    _, home_only_total = compute_running_cost(
        model,
        annual_km,
        ownership_years,
        assumptions,
        home_tariff_inr_per_kwh=home_tariff,
        public_tariff_inr_per_kwh=public_tariff_inr_per_kwh,
        home_charging_share_pct=100.0,
    )
    _, public_only_total = compute_running_cost(
        model,
        annual_km,
        ownership_years,
        assumptions,
        home_tariff_inr_per_kwh=home_tariff,
        public_tariff_inr_per_kwh=public_tariff_inr_per_kwh,
        home_charging_share_pct=0.0,
    )
    home_running_total = home_only_total * home_share
    public_running_total = public_only_total * (1.0 - home_share)

    maint_annual, maint_total = compute_maintenance_cost(model.price_inr, ownership_years, assumptions)
    insurance_total = compute_insurance_cost(model.price_inr, ownership_years, assumptions)
    resale_value = compute_resale_value(
        model.price_inr,
        ownership_years,
        assumptions,
        resale_mode=resale_mode,
        annual_resale_depreciation_pct=annual_resale_depreciation_pct,
        custom_resale_pct=custom_resale_pct,
        custom_resale_inr=custom_resale_inr,
    )

    loan_breakdown = None
    loan_interest_component = 0.0
    if payment_mode == "loan":
        loan_breakdown = compute_loan_schedule(
            effective_price,
            assumptions,
            loan_down_payment_pct=loan_down_payment_pct,
            loan_interest_rate_pct=loan_interest_rate_pct,
            loan_tenure_years=loan_tenure_years,
        )
        loan_interest_component = loan_breakdown["total_interest_inr"]

    total_cost = (
        effective_price
        + running_total
        + maint_total
        + insurance_total
        + loan_interest_component
        - resale_value
    )
    total_km = annual_km * ownership_years
    cost_per_km = total_cost / total_km if total_km > 0 else 0.0
    monthly_cost = total_cost / (ownership_years * 12) if ownership_years > 0 else 0.0

    ice_comparison = None
    if include_ice_comparison:
        ice_comparison = _compute_ice_comparison(
            model=model,
            ev_effective_price=effective_price,
            ev_running_annual=running_annual,
            ev_maint_annual=maint_annual,
            ev_total_tco=total_cost,
            annual_km=annual_km,
            ownership_years=ownership_years,
            payment_mode=payment_mode,
            assumptions=assumptions,
            loan_down_payment_pct=loan_down_payment_pct,
            loan_interest_rate_pct=loan_interest_rate_pct,
            loan_tenure_years=loan_tenure_years,
            resale_mode=resale_mode,
            annual_resale_depreciation_pct=annual_resale_depreciation_pct,
            custom_resale_pct=custom_resale_pct,
            custom_resale_inr=custom_resale_inr,
            ice_vehicle_price_inr=ice_vehicle_price_inr,
            ice_mileage_km_per_litre=ice_mileage_km_per_litre,
            fuel_price_inr_per_litre=fuel_price_inr_per_litre,
            ice_annual_maintenance_pct=ice_annual_maintenance_pct,
        )

    sensitivity = None
    if include_sensitivity:
        km_points = []
        for mult, label in ((0.5, "0.5x km"), (0.75, "0.75x km"), (1.0, "Base"), (1.25, "1.25x km"), (1.5, "1.5x km")):
            km_val = round(annual_km * mult, 0)
            _, run_tot_m = compute_running_cost(
                model,
                km_val,
                ownership_years,
                assumptions,
                home_tariff_inr_per_kwh=home_tariff,
                public_tariff_inr_per_kwh=public_tariff_inr_per_kwh,
                home_charging_share_pct=home_charging_share_pct,
            )
            ev_tco_m = effective_price + run_tot_m + maint_total + insurance_total + loan_interest_component - resale_value
            ice_tco_m = None
            if ice_comparison is not None:
                ice_fuel_m = (km_val / ice_comparison["ice_mileage_km_per_litre"]) * fuel_price_inr_per_litre * ownership_years
                ice_tco_m = round(
                    ice_comparison["ice_price_inr"]
                    + ice_fuel_m
                    + ice_comparison["ice_maintenance_total_inr"]
                    + ice_comparison["ice_insurance_total_inr"]
                    + ice_comparison["ice_loan_interest_inr"]
                    - ice_comparison["ice_resale_value_inr"],
                    2,
                )
            km_points.append(
                {
                    "label": label,
                    "annual_km": km_val,
                    "ev_tco_inr": round(ev_tco_m, 2),
                    "ice_tco_inr": ice_tco_m,
                    "ev_cost_per_km_inr": round(ev_tco_m / (km_val * ownership_years), 2) if km_val else 0.0,
                }
            )
        tariff_points = []
        for tariff_val in (5.0, 8.0, 12.0, 16.0, 20.0):
            _, run_tot_t = compute_running_cost(
                model,
                annual_km,
                ownership_years,
                assumptions,
                home_tariff_inr_per_kwh=tariff_val,
                public_tariff_inr_per_kwh=tariff_val,
                home_charging_share_pct=100.0,
            )
            ev_tco_t = effective_price + run_tot_t + maint_total + insurance_total + loan_interest_component - resale_value
            tariff_points.append(
                {
                    "tariff_inr_per_kwh": tariff_val,
                    "ev_tco_inr": round(ev_tco_t, 2),
                    "ev_running_total_inr": round(run_tot_t, 2),
                    "ev_cost_per_km_inr": round(ev_tco_t / total_km, 2) if total_km else 0.0,
                }
            )
        sensitivity = {"by_annual_km": km_points, "by_tariff": tariff_points}

    result = {
        "model_id": model.id,
        "base_price_inr": model.price_inr,
        "central_subsidy_inr": round(central_subsidy, 2),
        "state_subsidy_inr": round(state_subsidy, 2),
        "total_subsidy_inr": round(central_subsidy + state_subsidy, 2),
        "effective_purchase_price_inr": round(effective_price, 2),
        "running_cost_annual_inr": round(running_annual, 2),
        "running_cost_total_inr": round(running_total, 2),
        "home_charging_cost_total_inr": round(home_running_total, 2),
        "public_charging_cost_total_inr": round(public_running_total, 2),
        "effective_tariff_inr_per_kwh": round(effective_tariff, 2),
        "maintenance_cost_annual_inr": round(maint_annual, 2),
        "maintenance_cost_total_inr": round(maint_total, 2),
        "insurance_cost_total_inr": round(insurance_total, 2),
        "loan": loan_breakdown,
        "resale_value_inr": round(resale_value, 2),
        "total_cost_of_ownership_inr": round(total_cost, 2),
        "cost_per_km_inr": round(cost_per_km, 2),
        "monthly_cost_inr": round(monthly_cost, 2),
        "ownership_years": ownership_years,
        "assumptions_used": assumptions,
        "ice_comparison": ice_comparison,
        "sensitivity": sensitivity,
    }
    log_event(
        "ml", "tco_calculated", model_id=model.id, ownership_years=ownership_years,
        input_feature_hash=hashlib.sha256(
            f"{model.id}|{annual_km}|{state}|{payment_mode}|{ownership_years}|{home_charging_share_pct}".encode()
        ).hexdigest()[:16],
        total_cost_inr=result["total_cost_of_ownership_inr"], model_version="tco-v2",
    )
    return result
