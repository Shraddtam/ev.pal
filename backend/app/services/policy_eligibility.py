"""
Deterministic rule-based EV subsidy & policy eligibility checker.

Evaluates structured user inputs against the illustrative rules stored in
`tco_assumptions` and the local policy corpus metadata. Never invents or
hallucinates policy terms; every decision is itemized with a reason and
source reference.
"""

from __future__ import annotations

from app.services import tco_calculator

_STATE_POLICY_DOCS = {
    "Delhi": "state_policy_delhi.md",
    "Karnataka": "state_policy_karnataka.md",
    "Maharashtra": "state_policy_maharashtra.md",
}


def check_eligibility(
    *,
    state: str,
    vehicle_type: str,
    body_type: str,
    buyer_category: str,
    ex_showroom_price_inr: float,
    battery_kwh: float,
    has_old_vehicle_to_scrap: bool = False,
    assumptions: dict | None = None,
) -> dict:
    if assumptions is None:
        assumptions = tco_calculator.load_assumptions()

    central_cfg = assumptions["central_subsidy"]
    allowed_bodies = [b.lower() for b in central_cfg.get("applies_to_body_types", [])]

    rules: list[dict] = []

    # 1. Central illustrative FAME-II-style rule
    central_subsidy = 0.0
    eligible_central = False
    if body_type.lower() in allowed_bodies:
        raw_central = battery_kwh * central_cfg["per_kwh_inr"]
        central_subsidy = float(min(raw_central, central_cfg["max_subsidy_inr"]))
        eligible_central = central_subsidy > 0
        rules.append(
            {
                "rule_name": f"Central subsidy ({central_cfg.get('scheme', 'FAME-II illustrative')})",
                "status": "eligible",
                "amount_inr": round(central_subsidy, 2),
                "reason": (
                    f"Body type '{body_type}' matches the demo central-subsidy scope "
                    f"({', '.join(central_cfg['applies_to_body_types'])}); calculated at "
                    f"₹{central_cfg['per_kwh_inr']:,.0f}/kWh × {battery_kwh} kWh, capped at "
                    f"₹{central_cfg['max_subsidy_inr']:,.0f}."
                ),
                "source_reference": "tco_assumptions.json / fame_ii_subsidy_structure.md",
            }
        )
    else:
        rules.append(
            {
                "rule_name": f"Central subsidy ({central_cfg.get('scheme', 'FAME-II illustrative')})",
                "status": "ineligible",
                "amount_inr": 0.0,
                "reason": (
                    f"Demo central-subsidy rule only covers {', '.join(central_cfg['applies_to_body_types'])}; "
                    f"'{vehicle_type} / {body_type}' receives ₹0 under this illustrative rule."
                ),
                "source_reference": "tco_assumptions.json / fame_ii_subsidy_structure.md",
            }
        )

    # 2. State purchase incentive rule
    state_subsidies = assumptions.get("state_subsidies_inr", {})
    raw_state_amt = float(state_subsidies.get(state, state_subsidies.get("Other", 0.0)))
    eligible_state = raw_state_amt > 0
    state_doc = _STATE_POLICY_DOCS.get(state, "ev_registration_road_tax.md")
    if eligible_state:
        rules.append(
            {
                "rule_name": f"{state} state purchase incentive (demo)",
                "status": "eligible",
                "amount_inr": round(raw_state_amt, 2),
                "reason": f"{state} carries an illustrative flat state top-up of ₹{raw_state_amt:,.0f} in the demo dataset.",
                "source_reference": f"tco_assumptions.json / {state_doc}",
            }
        )
    else:
        rules.append(
            {
                "rule_name": f"{state} state purchase incentive (demo)",
                "status": "ineligible",
                "amount_inr": 0.0,
                "reason": (
                    f"{state} is modeled with ₹0 direct state purchase subsidy in the demo dataset "
                    "(confirm current state EV policy notification before purchasing)."
                ),
                "source_reference": f"tco_assumptions.json / {state_doc}",
            }
        )

    # 3. Buyer category advisory
    if buyer_category in ("commercial", "fleet"):
        rules.append(
            {
                "rule_name": "Commercial / fleet buyer classification",
                "status": "advisory",
                "amount_inr": None,
                "reason": (
                    "Commercial and fleet registrations historically had distinct incentive caps and "
                    "segment eligibility under central & state EV schemes; verify current commercial-segment notifications."
                ),
                "source_reference": "fame_ii_overview.md",
            }
        )
    else:
        rules.append(
            {
                "rule_name": "Private / individual buyer classification",
                "status": "advisory",
                "amount_inr": None,
                "reason": (
                    "Individual private registrations are evaluated under the simplified demo rule above; "
                    "note that central 4W private incentives were historically restricted or phased out."
                ),
                "source_reference": "fame_ii_subsidy_structure.md",
            }
        )

    # 4. Road tax & registration advisory
    if state in ("Delhi", "Maharashtra"):
        rules.append(
            {
                "rule_name": f"{state} road tax & registration treatment",
                "status": "advisory",
                "amount_inr": None,
                "reason": (
                    f"The {state} illustrative policy summary notes EV road-tax and registration-fee waivers/reductions, "
                    "which are not included in the rupee subsidy total above. Confirm current RTO notification."
                ),
                "source_reference": f"{state_doc} / ev_registration_road_tax.md",
            }
        )
    else:
        rules.append(
            {
                "rule_name": f"{state} road tax & registration treatment",
                "status": "advisory",
                "amount_inr": None,
                "reason": (
                    "State EV road-tax and registration exemptions vary by state and periodic revision; "
                    "check your state's Regional Transport Office (RTO) schedule."
                ),
                "source_reference": "ev_registration_road_tax.md",
            }
        )

    # 5. Scrappage advisory
    if has_old_vehicle_to_scrap:
        scrappage_note = (
            "Delhi's illustrative EV policy summary references a scrappage incentive for retiring old polluting vehicles."
            if state == "Delhi"
            else "Check whether your state's current EV policy or central vehicle scrappage policy offers an additional rebate."
        )
        rules.append(
            {
                "rule_name": "Old vehicle scrappage incentive",
                "status": "advisory",
                "amount_inr": None,
                "reason": scrappage_note,
                "source_reference": state_doc,
            }
        )

    total_subsidy = min(central_subsidy + raw_state_amt, ex_showroom_price_inr)
    effective_price = max(0.0, ex_showroom_price_inr - total_subsidy)

    return {
        "state": state,
        "vehicle_type": vehicle_type,
        "body_type": body_type,
        "buyer_category": buyer_category,
        "eligible_central": eligible_central,
        "central_subsidy_inr": round(central_subsidy, 2),
        "eligible_state": eligible_state,
        "state_subsidy_inr": round(raw_state_amt, 2),
        "total_estimated_subsidy_inr": round(total_subsidy, 2),
        "effective_price_after_subsidy_inr": round(effective_price, 2),
        "rules_evaluated": rules,
        "is_illustrative": True,
        "disclaimer": (
            "Illustrative rule-based check using EV Pal demo policy assumptions — NOT an official "
            "government eligibility determination. Verify with official transport department notifications and your dealer."
        ),
    }
