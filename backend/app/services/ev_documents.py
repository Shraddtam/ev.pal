"""Curated registry of verified OEM brochures, owner's manuals, and official policy portals."""

from __future__ import annotations

_OEM_DOCS: dict[str, dict[str, str | None]] = {
    "Tata": {
        "official_hub": "https://ev.tatamotors.com",
        "brochure_url": "https://ev.tatamotors.com/brochures",
        "manual_url": "https://ev.tatamotors.com/owners-manual",
    },
    "MG": {
        "official_hub": "https://www.mgmotor.co.in",
        "brochure_url": "https://www.mgmotor.co.in",
        "manual_url": "https://www.mgmotor.co.in/tools/owners-manual",
    },
    "Hyundai": {
        "official_hub": "https://www.hyundai.com/in/en",
        "brochure_url": "https://www.hyundai.com/in/en/buy-a-car/ebrochure",
        "manual_url": "https://www.hyundai.com/in/en/connect-to-service/owners-manual",
    },
    "Mahindra": {
        "official_hub": "https://www.mahindraelectricsuv.com",
        "brochure_url": "https://www.mahindraelectricsuv.com",
        "manual_url": "https://www.mahindraelectricsuv.com/important-documents.html",
    },
    "Maruti Suzuki": {
        "official_hub": "https://www.nexaexperience.com/e-vitara",
        "brochure_url": "https://www.nexaexperience.com/e-vitara",
        "manual_url": "https://www.marutisuzuki.com/service",
    },
    "Kia": {
        "official_hub": "https://www.kia.com/in",
        "brochure_url": "https://www.kia.com/in/buy/download-brochure.html",
        "manual_url": "https://www.kia.com/in/service/owners-manual.html",
    },
    "Citroen": {
        "official_hub": "https://www.citroen.in/ec3",
        "brochure_url": "https://www.citroen.in/ec3",
        "manual_url": "https://www.citroen.in/citroen-owners",
    },
    "BYD": {
        "official_hub": "https://bydautoindia.com",
        "brochure_url": "https://bydautoindia.com",
        "manual_url": "https://bydautoindia.com/service",
    },
    "VinFast": {
        "official_hub": "https://vinfastauto.in",
        "brochure_url": "https://vinfastauto.in",
        "manual_url": None,
    },
    "Volvo": {
        "official_hub": "https://www.volvocars.com/in",
        "brochure_url": "https://www.volvocars.com/in",
        "manual_url": "https://www.volvocars.com/in/support",
    },
    "BMW": {
        "official_hub": "https://www.bmw.in",
        "brochure_url": "https://www.bmw.in/en/all-models/bmw-i.html",
        "manual_url": "https://www.bmw.in/en/topics/owners/owners-manual.html",
    },
    "Mini": {
        "official_hub": "https://www.mini.in",
        "brochure_url": "https://www.mini.in/en_IN/home/range/all-electric-mini-countryman.html",
        "manual_url": "https://www.mini.in",
    },
    "Mercedes-Benz": {
        "official_hub": "https://www.mercedes-benz.co.in",
        "brochure_url": "https://www.mercedes-benz.co.in/passengercars/models.html",
        "manual_url": "https://www.mercedes-benz.co.in/passengercars/services/manuals.html",
    },
    "Audi": {
        "official_hub": "https://www.audi.in",
        "brochure_url": "https://www.audi.in/in/web/en/models/q8-e-tron/q8-e-tron.html",
        "manual_url": "https://www.audi.in/in/web/en/customer-area.html",
    },
    "Porsche": {
        "official_hub": "https://www.porsche.com/middle-east/_india_/",
        "brochure_url": "https://www.porsche.com/middle-east/_india_/models/taycan/",
        "manual_url": None,
    },
    "Tesla": {
        "official_hub": "https://www.tesla.com/en_in",
        "brochure_url": "https://www.tesla.com/en_in/modely",
        "manual_url": "https://www.tesla.com/ownersmanual",
    },
    "TVS": {
        "official_hub": "https://www.tvsmotor.com/electric-scooters/tvs-iqube",
        "brochure_url": "https://www.tvsmotor.com/electric-scooters/tvs-iqube",
        "manual_url": "https://www.tvsmotor.com/our-service/user-manual",
    },
    "Ather": {
        "official_hub": "https://www.atherenergy.com",
        "brochure_url": "https://www.atherenergy.com",
        "manual_url": "https://www.atherenergy.com/user-manuals",
    },
    "Bajaj": {
        "official_hub": "https://www.chetak.com",
        "brochure_url": "https://www.chetak.com",
        "manual_url": None,
    },
    "Ola Electric": {
        "official_hub": "https://www.olaelectric.com",
        "brochure_url": "https://www.olaelectric.com",
        "manual_url": "https://www.olaelectric.com/support",
    },
    "Hero Vida": {
        "official_hub": "https://www.vidaworld.com",
        "brochure_url": "https://www.vidaworld.com",
        "manual_url": "https://www.vidaworld.com/support.html",
    },
    "Honda": {
        "official_hub": "https://www.honda2wheelersindia.com",
        "brochure_url": "https://www.honda2wheelersindia.com",
        "manual_url": "https://www.honda2wheelersindia.com/services",
    },
    "Suzuki": {
        "official_hub": "https://www.suzukimotorcycle.co.in",
        "brochure_url": "https://www.suzukimotorcycle.co.in",
        "manual_url": "https://www.suzukimotorcycle.co.in/service",
    },
    "River": {
        "official_hub": "https://www.rideriver.com",
        "brochure_url": "https://www.rideriver.com/indie",
        "manual_url": None,
    },
    "Simple Energy": {
        "official_hub": "https://www.simpleenergy.in",
        "brochure_url": "https://www.simpleenergy.in/simple-one",
        "manual_url": None,
    },
    "Ampere": {
        "official_hub": "https://ampere.greaveselectricmobility.com",
        "brochure_url": "https://ampere.greaveselectricmobility.com",
        "manual_url": None,
    },
    "BGauss": {
        "official_hub": "https://www.bgauss.com",
        "brochure_url": "https://www.bgauss.com/ruv-350",
        "manual_url": None,
    },
    "Kinetic Green": {
        "official_hub": "https://www.kineticgreen.com",
        "brochure_url": "https://www.kineticgreen.com/e-luna",
        "manual_url": None,
    },
    "Ultraviolette": {
        "official_hub": "https://www.ultraviolette.com",
        "brochure_url": "https://www.ultraviolette.com/f77",
        "manual_url": None,
    },
    "Revolt": {
        "official_hub": "https://www.revoltmotors.com",
        "brochure_url": "https://www.revoltmotors.com",
        "manual_url": None,
    },
    "Oben": {
        "official_hub": "https://www.obenelectric.com",
        "brochure_url": "https://www.obenelectric.com/rorr",
        "manual_url": None,
    },
    "Matter": {
        "official_hub": "https://www.matter.in",
        "brochure_url": "https://www.matter.in/aera",
        "manual_url": None,
    },
    "Raptee HV": {
        "official_hub": "https://www.rapteehv.com",
        "brochure_url": "https://www.rapteehv.com/t30",
        "manual_url": None,
    },
}

_MODEL_SPECIFIC_DOCS: dict[str, dict[str, str | None]] = {
    "tata-nexon-ev": {"brochure_url": "https://ev.tatamotors.com/nexon/ev.html"},
    "tata-tiago-ev": {"brochure_url": "https://ev.tatamotors.com/tiago/ev.html"},
    "tata-curvv-ev": {"brochure_url": "https://ev.tatamotors.com/curvv/ev.html"},
    "tata-punch-ev": {"brochure_url": "https://ev.tatamotors.com/punch/ev.html"},
    "tata-tigor-ev": {"brochure_url": "https://ev.tatamotors.com/tigor/ev.html"},
    "tata-harrier-ev": {"brochure_url": "https://ev.tatamotors.com/harrier/ev.html"},
    "mg-zs-ev": {"brochure_url": "https://www.mgmotor.co.in/vehicles/mgzsev"},
    "mg-windsor-ev": {"brochure_url": "https://www.mgmotor.co.in/vehicles/mg-windsor-ev"},
    "mg-comet-ev": {"brochure_url": "https://www.mgmotor.co.in/vehicles/mgcomet"},
    "hyundai-creta-electric": {"brochure_url": "https://www.hyundai.com/in/en/find-a-car/creta-electric/specification"},
    "mahindra-xuv400": {"brochure_url": "https://auto.mahindra.com/suv/xuv400"},
    "mahindra-be-6": {"brochure_url": "https://www.mahindraelectricsuv.com/esuv/be-6"},
    "mahindra-xev-9e": {"brochure_url": "https://www.mahindraelectricsuv.com/esuv/xev-9e"},
    "ather-450x": {"brochure_url": "https://www.atherenergy.com/450X"},
    "ather-rizta": {"brochure_url": "https://www.atherenergy.com/rizta"},
}

OFFICIAL_POLICY_RESOURCES = [
    {
        "title": "NITI Aayog e-AMRIT (National EV Portal)",
        "category": "Central Portal",
        "url": "https://e-amrit.niti.gov.in",
        "description": "Central/state EV policies, calculators, and public charging information.",
    },
    {
        "title": "Ministry of Heavy Industries — PM E-DRIVE & FAME",
        "category": "Central Scheme",
        "url": "https://heavyindustries.gov.in",
        "description": "Demand incentive schemes and EV public charging infrastructure rollout.",
    },
    {
        "title": "PM E-DRIVE Official Scheme Portal",
        "category": "Central Scheme",
        "url": "https://pmedrive.heavyindustries.gov.in",
        "description": "Official PM E-DRIVE vehicle and charging incentive portal.",
    },
    {
        "title": "Ministry of Power — EV Charging Guidelines",
        "category": "Charging Norms",
        "url": "https://powermin.gov.in",
        "description": "National guidelines for public EV charging infrastructure, tariffs, and standards.",
    },
    {
        "title": "Delhi EV Portal (Switch Delhi)",
        "category": "State Policy",
        "url": "https://ev.delhi.gov.in",
        "description": "Delhi Transport Department EV incentives, road tax exemptions, and charging info.",
    },
    {
        "title": "Maharashtra Transport / MAHA Electrified",
        "category": "State Policy",
        "url": "https://transport.maharashtra.gov.in",
        "description": "Maharashtra EV policy, registration & road tax exemptions.",
    },
    {
        "title": "Karnataka BESCOM EV Portal",
        "category": "State Policy",
        "url": "https://evkarnataka.bescom.org",
        "description": "Karnataka EV charging infrastructure and state utility facilitation.",
    },
]


def get_vehicle_documents(
    *,
    model_id: str,
    make: str,
    verified: bool,
    source_url: str | None = None,
    source_title: str | None = None,
) -> dict[str, str | None]:
    """Return official spec/brochure/manual links when verified; otherwise keep unlinked."""
    if not verified:
        return {
            "official_page_url": None,
            "brochure_url": None,
            "manual_url": None,
            "source_title": source_title or "Illustrative demo seed record",
        }
    oem = _OEM_DOCS.get(make, {})
    model_override = _MODEL_SPECIFIC_DOCS.get(model_id, {})
    return {
        "official_page_url": source_url or oem.get("official_hub"),
        "brochure_url": model_override.get("brochure_url") or oem.get("brochure_url"),
        "manual_url": oem.get("manual_url"),
        "source_title": source_title,
    }
