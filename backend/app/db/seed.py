"""Idempotent import of the existing clearly-labelled demo seed data.

This does not change the meaning of the seed data: it remains source_type
``demo`` and verified=False until a later, official-source ingestion run.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timezone

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import CHARGERS_PATH, EV_MODELS_PATH, POLICY_CORPUS_DIR, SOH_TRAINING_DATA_PATH, TCO_ASSUMPTIONS_PATH
from app.db.models import AuditLog, Charger, FieldProvenance, Manufacturer, PolicyChunk, PolicyDocument, SohModel, Source, SourceType, TcoAssumption, Variant, VariantSpec, VehicleModel, VehicleStatus, VehicleType
from app.observability import log_event

DEMO_VEHICLE_SOURCE = "demo://ev-pal/seed-vehicle-catalog"
DEMO_TCO_SOURCE = "demo://ev-pal/tco-assumptions"
DEMO_CHARGER_SOURCE = "demo://ev-pal/seed-chargers"


def _checksum(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _source(session: Session, *, url: str, title: str, checksum: str | None = None) -> Source:
    source = session.scalar(select(Source).where(Source.url == url))
    if source is None:
        source = Source(url=url, source_type=SourceType.DEMO, title=title, publisher="EV Pal MVP", checksum=checksum)
        session.add(source)
        session.flush()
    return source


def _date_or_none(value: object) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        return None


def _paragraphs(body: str) -> list[str]:
    return [part.strip() for part in body.split("\n\n") if len(part.strip()) > 40]


def seed_database(session: Session) -> None:
    """Upsert only existing demo assets with explicit demo provenance."""
    _seed_vehicle_catalog(session)
    _seed_tco_assumptions(session)
    _seed_policy_corpus(session)
    _seed_soh_metadata(session)
    _seed_chargers(session)
    session.commit()


def _seed_vehicle_catalog(session: Session) -> None:
    raw_bytes = EV_MODELS_PATH.read_bytes()
    raw = json.loads(raw_bytes)
    source = _source(session, url=DEMO_VEHICLE_SOURCE, title="Existing EV Pal illustrative seed catalog", checksum=_checksum(raw_bytes))
    published = _date_or_none(raw.get("last_updated"))
    field_names = ("price_ex_showroom_inr", "battery_gross_kwh", "claimed_range_km", "dc_charge_kw", "charge_time_10_80_min", "battery_warranty_years", "battery_warranty_km")
    for seed in raw["models"]:
        maker = session.scalar(select(Manufacturer).where(Manufacturer.name == seed["make"]))
        if maker is None:
            maker = Manufacturer(name=seed["make"], country=None, website=None)
            session.add(maker)
            session.flush()
        model = session.get(VehicleModel, seed["id"])
        if model is None:
            model = VehicleModel(id=seed["id"], manufacturer_id=maker.id, name=seed["model"], vehicle_type=VehicleType.CAR,
                                 segment=seed["body_type"], body_type=seed["body_type"], launch_year=None, status=VehicleStatus.ON_SALE)
            session.add(model)
        variant_id = f"{seed['id']}-seed"
        variant = session.get(Variant, variant_id)
        if variant is None:
            variant = Variant(id=variant_id, model_id=seed["id"], name="Illustrative seed variant", price_ex_showroom_inr=seed["price_inr"],
                              price_source_id=source.id, price_date=published, seats=None, colors=None, is_active=True)
            session.add(variant)
        if session.get(VariantSpec, variant_id) is None:
            session.add(VariantSpec(variant_id=variant_id, battery_gross_kwh=seed["battery_kwh"], battery_usable_kwh=None,
                                    chemistry=None, voltage_v=None, claimed_range_km=seed["range_km"], range_standard=None,
                                    motor_power_kw=None, torque_nm=None, top_speed_kmph=None, drivetrain=None, ac_charge_kw=None,
                                    dc_charge_kw=seed["charging_speed_kw"], charge_time_10_80_min=seed["fast_charge_10_80_min"],
                                    charge_time_full_ac_h=None, battery_warranty_years=seed["warranty_years"], battery_warranty_km=seed["warranty_km"],
                                    vehicle_warranty_years=None, swappable_battery=None, v2l=None, safety_rating_stars=None,
                                    safety_rating_body=None, boot_l=None, ground_clearance_mm=None, weight_kg=None))
        for name in field_names:
            exists = session.scalar(select(FieldProvenance.id).where(FieldProvenance.variant_id == variant_id, FieldProvenance.field_name == name, FieldProvenance.source_id == source.id))
            if not exists:
                session.add(FieldProvenance(variant_id=variant_id, field_name=name, source_id=source.id, verified=False, last_checked=published or date.today()))
    log_event("audit", "seed_vehicle_catalog", rows=len(raw["models"]), source_url=DEMO_VEHICLE_SOURCE, verified=False, actor="seed")


def _seed_tco_assumptions(session: Session) -> None:
    raw_bytes = TCO_ASSUMPTIONS_PATH.read_bytes()
    values = json.loads(raw_bytes)
    source = _source(session, url=DEMO_TCO_SOURCE, title="Existing EV Pal illustrative TCO assumptions", checksum=_checksum(raw_bytes))
    for key, value in values.items():
        if key.startswith("_"):
            continue
        row = session.scalar(select(TcoAssumption).where(TcoAssumption.state.is_(None), TcoAssumption.key == key))
        encoded = json.dumps(value)
        if row is None:
            session.add(TcoAssumption(state=None, key=key, value=encoded, unit=None, source_id=source.id, verified=False))
        else:
            row.value, row.source_id, row.verified = encoded, source.id, False


def _seed_policy_corpus(session: Session) -> None:
    for path in sorted(POLICY_CORPUS_DIR.glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        match = re.match(r"^---\n(.*?)\n---\n(.*)$", raw, re.DOTALL)
        frontmatter, body = (yaml.safe_load(match.group(1)) or {}, match.group(2)) if match else ({}, raw)
        source = _source(session, url=f"demo://ev-pal/policy/{path.name}", title=frontmatter.get("title", path.stem), checksum=_checksum(raw.encode()))
        document = session.scalar(select(PolicyDocument).where(PolicyDocument.file_path == str(path)))
        if document is None:
            document = PolicyDocument(title=frontmatter.get("title", path.stem), state=None, doc_date=_date_or_none(frontmatter.get("last_verified")), source_id=source.id, file_path=str(path))
            session.add(document)
            session.flush()
            for chunk in _paragraphs(body):
                session.add(PolicyChunk(document_id=document.id, chunk_text=chunk, page=None, section=None))


def _seed_soh_metadata(session: Session) -> None:
    version = "synthetic-rf-v1"
    if session.scalar(select(SohModel).where(SohModel.version == version)) is None:
        session.add(SohModel(
            version=version,
            trained_on="Synthetic EV Pal training data; not a real fleet dataset",
            feature_schema_hash=_checksum(b"age_months,mileage_km,fast_charge_pct,climate_zone"),
            metrics_json={"artifact": str(SOH_TRAINING_DATA_PATH.name), "illustrative": True},
        ))


def _seed_chargers(session: Session) -> None:
    if not CHARGERS_PATH.exists():
        return
    if session.scalar(select(Charger.id).limit(1)) is not None:
        return
    raw_bytes = CHARGERS_PATH.read_bytes()
    payload = json.loads(raw_bytes)
    source = _source(session, url=DEMO_CHARGER_SOURCE, title="Illustrative Indian EV charging stations seed", checksum=_checksum(raw_bytes))
    for item in payload.get("chargers", []):
        session.add(
            Charger(
                name=item["name"],
                operator=item.get("operator"),
                city=item.get("city"),
                state=item.get("state"),
                lat=item.get("lat"),
                lon=item.get("lon"),
                connector_type=item.get("connector_type"),
                power_kw=item.get("power_kw"),
                price_per_kwh=item.get("price_per_kwh"),
                source_id=source.id,
                verified=False,
            )
        )
