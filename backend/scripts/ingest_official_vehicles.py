"""Official-source EV vehicle ingestion script (Step C).

Validates curated India-market car and two-wheeler specifications sourced from
official manufacturer pages/brochures, checks for stale dates and duplicates,
tracks field-level provenance and audit logs, records an ``IngestionRun`` row,
writes a JSON run report, and performs automated + manual spot checks.

Unknown or unpublished official fields remain ``NULL`` in SQLite/PostgreSQL.
Demo seed models that have not been replaced retain ``source_type=demo`` and
``verified=false``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import DATA_DIR, settings
from app.db.database import get_session_factory, init_database
from app.db.models import (
    AuditLog,
    FieldProvenance,
    IngestionRun,
    Manufacturer,
    Source,
    SourceType,
    Variant,
    VariantSpec,
    VehicleModel,
    VehicleStatus,
    VehicleType,
)
from app.db.repositories import VehicleRepository
from app.observability import configure_logging, log_event

DEFAULT_INPUT_PATH = DATA_DIR / "official_vehicles_india.json"

_SPEC_FIELDS = (
    "battery_gross_kwh",
    "battery_usable_kwh",
    "chemistry",
    "voltage_v",
    "claimed_range_km",
    "range_standard",
    "motor_power_kw",
    "torque_nm",
    "top_speed_kmph",
    "drivetrain",
    "ac_charge_kw",
    "dc_charge_kw",
    "charge_time_10_80_min",
    "charge_time_full_ac_h",
    "battery_warranty_years",
    "battery_warranty_km",
    "vehicle_warranty_years",
    "swappable_battery",
    "v2l",
    "safety_rating_stars",
    "safety_rating_body",
    "boot_l",
    "ground_clearance_mm",
    "weight_kg",
)


class OfficialSourceRecord(BaseModel):
    url: str = Field(min_length=10)
    source_type: Literal["official", "regulator"] = "official"
    title: str = Field(min_length=3)
    publisher: str = Field(min_length=2)
    last_checked: date

    @model_validator(mode="after")
    def _validate_url(self) -> "OfficialSourceRecord":
        if not self.url.startswith("https://"):
            raise ValueError("Official source URL must use https://")
        return self


class OfficialSpecsRecord(BaseModel):
    battery_gross_kwh: float | None = Field(default=None, gt=0, le=300)
    battery_usable_kwh: float | None = Field(default=None, gt=0, le=300)
    chemistry: str | None = None
    voltage_v: float | None = Field(default=None, gt=0, le=1500)
    claimed_range_km: float | None = Field(default=None, gt=0, le=2000)
    range_standard: str | None = None
    motor_power_kw: float | None = Field(default=None, ge=0, le=1500)
    torque_nm: float | None = Field(default=None, ge=0, le=5000)
    top_speed_kmph: float | None = Field(default=None, gt=0, le=450)
    drivetrain: str | None = None
    ac_charge_kw: float | None = Field(default=None, gt=0, le=100)
    dc_charge_kw: float | None = Field(default=None, gt=0, le=500)
    charge_time_10_80_min: float | None = Field(default=None, gt=0, le=600)
    charge_time_full_ac_h: float | None = Field(default=None, gt=0, le=48)
    battery_warranty_years: float | None = Field(default=None, gt=0, le=20)
    battery_warranty_km: float | None = Field(default=None, gt=0, le=1_000_000)
    vehicle_warranty_years: float | None = Field(default=None, gt=0, le=20)
    swappable_battery: bool | None = None
    v2l: bool | None = None
    safety_rating_stars: float | None = Field(default=None, ge=0, le=5)
    safety_rating_body: str | None = None
    boot_l: float | None = Field(default=None, ge=0, le=3000)
    ground_clearance_mm: float | None = Field(default=None, gt=0, le=500)
    weight_kg: float | None = Field(default=None, gt=0, le=5000)

    @model_validator(mode="after")
    def _validate_battery(self) -> "OfficialSpecsRecord":
        if (
            self.battery_usable_kwh is not None
            and self.battery_gross_kwh is not None
            and self.battery_usable_kwh > self.battery_gross_kwh
        ):
            raise ValueError("battery_usable_kwh cannot exceed battery_gross_kwh")
        return self


class OfficialVehicleRecord(BaseModel):
    model_id: str = Field(min_length=2, max_length=120)
    make: str = Field(min_length=1, max_length=120)
    manufacturer_country: str | None = None
    manufacturer_website: str | None = None
    model_name: str = Field(min_length=1, max_length=160)
    vehicle_type: Literal["car", "two_wheeler", "three_wheeler"]
    segment: str | None = None
    body_type: str | None = None
    launch_year: int | None = Field(default=None, ge=1900, le=2030)
    status: Literal["on_sale", "upcoming", "discontinued"] = "on_sale"
    variant_id: str = Field(min_length=2, max_length=160)
    variant_name: str = Field(min_length=1, max_length=160)
    replaces_seed_variant_id: str | None = None
    price_ex_showroom_inr: float | None = Field(default=None, ge=0)
    price_date: date | None = None
    seats: int | None = Field(default=None, gt=0, le=12)
    specs: OfficialSpecsRecord
    source: OfficialSourceRecord

    @model_validator(mode="after")
    def _validate_vehicle_physics(self) -> "OfficialVehicleRecord":
        kwh = self.specs.battery_gross_kwh
        if kwh is not None:
            if self.vehicle_type == "two_wheeler" and kwh > 15.0:
                raise ValueError(f"Two-wheeler battery_gross_kwh ({kwh}) exceeds realistic 15 kWh bound")
            if self.vehicle_type == "car" and kwh < 10.0:
                raise ValueError(f"Car battery_gross_kwh ({kwh}) is below realistic 10 kWh bound")
        return self


def _is_duplicate_variant(session: Session, existing: Variant | None, record: OfficialVehicleRecord) -> bool:
    if existing is None or not existing.is_active:
        return False
    if (
        existing.name != record.variant_name
        or existing.price_ex_showroom_inr != record.price_ex_showroom_inr
        or existing.price_date != record.price_date
        or existing.seats != record.seats
    ):
        return False
    src = session.get(Source, existing.price_source_id) if existing.price_source_id else None
    if src is None or src.url != record.source.url:
        return False
    spec_row = session.get(VariantSpec, existing.id)
    if spec_row is None:
        return False
    incoming_specs = record.specs.model_dump()
    return all(getattr(spec_row, field_name) == incoming_specs[field_name] for field_name in _SPEC_FIELDS)


def _check_staleness(record: OfficialVehicleRecord, *, max_age_days: int, today: date) -> list[str]:
    warnings: list[str] = []
    checked_age = (today - record.source.last_checked).days
    if checked_age > max_age_days:
        warnings.append(f"source.last_checked is {checked_age} days old (> {max_age_days} days)")
    if record.price_date is not None:
        price_age = (today - record.price_date).days
        if price_age > max_age_days:
            warnings.append(f"price_date is {price_age} days old (> {max_age_days} days)")
    return warnings


def _record_audit(
    session: Session,
    *,
    entity: str,
    entity_id: str,
    field: str,
    old_value: Any,
    new_value: Any,
    source_id: int | None,
    request_id: str,
) -> None:
    if old_value == new_value:
        return
    session.add(
        AuditLog(
            entity=entity,
            entity_id=entity_id,
            field=field,
            old_value=None if old_value is None else str(old_value),
            new_value=None if new_value is None else str(new_value),
            source_id=source_id,
            actor="official_ingestion",
            request_id=request_id,
        )
    )


def _upsert_source(session: Session, src: OfficialSourceRecord, checksum: str) -> Source:
    row = session.scalar(select(Source).where(Source.url == src.url))
    src_type = SourceType(src.source_type)
    if row is None:
        row = Source(
            url=src.url,
            source_type=src_type,
            title=src.title,
            publisher=src.publisher,
            checksum=checksum,
        )
        session.add(row)
        session.flush()
    else:
        row.source_type = src_type
        row.title = src.title
        row.publisher = src.publisher
        row.fetched_at = datetime.now(timezone.utc)
        row.checksum = checksum
    return row


def ingest_file(
    session: Session,
    input_path: Path = DEFAULT_INPUT_PATH,
    *,
    max_age_days: int = 180,
    reject_stale: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Validate and ingest official vehicle records into the database."""
    run_id_tag = f"ingest-{uuid.uuid4().hex[:12]}"
    started_at = datetime.now(timezone.utc)
    today = date.today()

    raw_doc = json.loads(input_path.read_text(encoding="utf-8"))
    raw_rows = raw_doc.get("vehicles", [])

    report: dict[str, Any] = {
        "run_tag": run_id_tag,
        "input_file": str(input_path),
        "started_at": started_at.isoformat(),
        "dry_run": dry_run,
        "rows_read": len(raw_rows),
        "rows_accepted": 0,
        "rows_rejected": 0,
        "rows_duplicate": 0,
        "stale_warnings": [],
        "errors": [],
        "accepted_variants": [],
    }

    for idx, raw in enumerate(raw_rows):
        label = raw.get("variant_id") or f"row[{idx}]"
        try:
            record = OfficialVehicleRecord.model_validate(raw)
        except Exception as exc:
            report["rows_rejected"] += 1
            report["errors"].append({"variant_id": label, "reason": str(exc)})
            continue

        stale_msgs = _check_staleness(record, max_age_days=max_age_days, today=today)
        if stale_msgs:
            report["stale_warnings"].append({"variant_id": record.variant_id, "warnings": stale_msgs})
            if reject_stale:
                report["rows_rejected"] += 1
                report["errors"].append({"variant_id": record.variant_id, "reason": "; ".join(stale_msgs)})
                continue

        checksum = hashlib.sha256(json.dumps(raw, sort_keys=True, default=str).encode("utf-8")).hexdigest()
        existing_variant = session.get(Variant, record.variant_id)
        if _is_duplicate_variant(session, existing_variant, record):
            report["rows_duplicate"] += 1
            continue

        if dry_run:
            report["rows_accepted"] += 1
            report["accepted_variants"].append(record.variant_id)
            continue

        source = _upsert_source(session, record.source, checksum)

        maker = session.scalar(select(Manufacturer).where(Manufacturer.name == record.make))
        if maker is None:
            maker = Manufacturer(
                name=record.make,
                country=record.manufacturer_country,
                website=record.manufacturer_website,
            )
            session.add(maker)
            session.flush()
        else:
            if record.manufacturer_country and not maker.country:
                maker.country = record.manufacturer_country
            if record.manufacturer_website and not maker.website:
                maker.website = record.manufacturer_website

        model = session.get(VehicleModel, record.model_id)
        vt_enum = VehicleType(record.vehicle_type)
        st_enum = VehicleStatus(record.status)
        if model is None:
            model = VehicleModel(
                id=record.model_id,
                manufacturer_id=maker.id,
                name=record.model_name,
                vehicle_type=vt_enum,
                segment=record.segment,
                body_type=record.body_type,
                launch_year=record.launch_year,
                status=st_enum,
            )
            session.add(model)
            session.flush()
            _record_audit(
                session,
                entity="vehicle_model",
                entity_id=record.model_id,
                field="created",
                old_value=None,
                new_value=record.model_name,
                source_id=source.id,
                request_id=run_id_tag,
            )
        else:
            _record_audit(
                session,
                entity="vehicle_model",
                entity_id=record.model_id,
                field="name",
                old_value=model.name,
                new_value=record.model_name,
                source_id=source.id,
                request_id=run_id_tag,
            )
            model.manufacturer_id = maker.id
            model.name = record.model_name
            model.vehicle_type = vt_enum
            model.segment = record.segment
            model.body_type = record.body_type
            model.launch_year = record.launch_year
            model.status = st_enum

        if record.replaces_seed_variant_id:
            seed_var = session.get(Variant, record.replaces_seed_variant_id)
            if seed_var is not None and seed_var.is_active:
                seed_var.is_active = False
                _record_audit(
                    session,
                    entity="variant",
                    entity_id=seed_var.id,
                    field="is_active",
                    old_value=True,
                    new_value=False,
                    source_id=source.id,
                    request_id=run_id_tag,
                )

        if existing_variant is None:
            variant = Variant(
                id=record.variant_id,
                model_id=record.model_id,
                name=record.variant_name,
                price_ex_showroom_inr=record.price_ex_showroom_inr,
                price_source_id=source.id,
                price_date=record.price_date,
                seats=record.seats,
                colors=None,
                is_active=True,
            )
            session.add(variant)
            session.flush()
            _record_audit(
                session,
                entity="variant",
                entity_id=record.variant_id,
                field="price_ex_showroom_inr",
                old_value=None,
                new_value=record.price_ex_showroom_inr,
                source_id=source.id,
                request_id=run_id_tag,
            )
        else:
            _record_audit(
                session,
                entity="variant",
                entity_id=record.variant_id,
                field="price_ex_showroom_inr",
                old_value=existing_variant.price_ex_showroom_inr,
                new_value=record.price_ex_showroom_inr,
                source_id=source.id,
                request_id=run_id_tag,
            )
            existing_variant.name = record.variant_name
            existing_variant.price_ex_showroom_inr = record.price_ex_showroom_inr
            existing_variant.price_source_id = source.id
            existing_variant.price_date = record.price_date
            existing_variant.seats = record.seats
            existing_variant.is_active = True

        spec_row = session.get(VariantSpec, record.variant_id)
        spec_data = record.specs.model_dump()
        if spec_row is None:
            spec_row = VariantSpec(variant_id=record.variant_id, **spec_data)
            session.add(spec_row)
        else:
            for field_name, val in spec_data.items():
                old_val = getattr(spec_row, field_name)
                if old_val != val:
                    _record_audit(
                        session,
                        entity="variant_spec",
                        entity_id=record.variant_id,
                        field=field_name,
                        old_value=old_val,
                        new_value=val,
                        source_id=source.id,
                        request_id=run_id_tag,
                    )
                    setattr(spec_row, field_name, val)

        # Record FieldProvenance (verified=True) ONLY for non-null verified fields.
        verified_fields: list[str] = []
        if record.price_ex_showroom_inr is not None:
            verified_fields.append("price_ex_showroom_inr")
        if record.seats is not None:
            verified_fields.append("seats")
        for field_name in _SPEC_FIELDS:
            if spec_data.get(field_name) is not None:
                verified_fields.append(field_name)

        for field_name in verified_fields:
            prov = session.scalar(
                select(FieldProvenance).where(
                    FieldProvenance.variant_id == record.variant_id,
                    FieldProvenance.field_name == field_name,
                    FieldProvenance.source_id == source.id,
                )
            )
            if prov is None:
                session.add(
                    FieldProvenance(
                        variant_id=record.variant_id,
                        field_name=field_name,
                        source_id=source.id,
                        verified=True,
                        last_checked=record.source.last_checked,
                    )
                )
            else:
                prov.verified = True
                prov.last_checked = record.source.last_checked

        report["rows_accepted"] += 1
        report["accepted_variants"].append(record.variant_id)

    finished_at = datetime.now(timezone.utc)
    report["finished_at"] = finished_at.isoformat()

    if not dry_run:
        run_row = IngestionRun(
            started_at=started_at,
            finished_at=finished_at,
            source_summary=f"{input_path.name} ({report['rows_accepted']} accepted, {report['rows_duplicate']} duplicate)",
            rows_read=report["rows_read"],
            rows_accepted=report["rows_accepted"],
            rows_rejected=report["rows_rejected"],
            rows_duplicate=report["rows_duplicate"],
            error_summary=json.dumps(report["errors"]) if report["errors"] else None,
        )
        session.add(run_row)
        session.commit()
        report["ingestion_run_id"] = run_row.id

    log_event(
        "ingestion",
        "official_vehicle_ingestion_complete",
        run_tag=run_id_tag,
        rows_read=report["rows_read"],
        rows_accepted=report["rows_accepted"],
        rows_rejected=report["rows_rejected"],
        rows_duplicate=report["rows_duplicate"],
        dry_run=dry_run,
    )
    return report


def run_spot_checks(session: Session) -> dict[str, Any]:
    """Perform manual-style spot checks over the live DB catalog."""
    repo = VehicleRepository(session)
    all_models = repo.list_ev_models()
    cars = [m for m in all_models if m.vehicle_type == "car"]
    two_wheelers = [m for m in all_models if m.vehicle_type == "two_wheeler"]
    verified_models = [m for m in all_models if m.verified]
    demo_models = [m for m in all_models if not m.verified]

    checks = []
    # Check 1: Verified cars & two-wheelers exist and unpublished fields stayed None.
    sample_ids = ["tata-nexon-ev", "hyundai-creta-electric", "tvs-iqube", "ather-450x", "hyundai-kona-electric"]
    for mid in sample_ids:
        item = repo.get_ev_model(mid)
        if item is None:
            checks.append({"model_id": mid, "status": "missing"})
            continue
        checks.append(
            {
                "model_id": item.id,
                "make_model": f"{item.make} {item.model}",
                "vehicle_type": item.vehicle_type,
                "variant": item.variant_name,
                "price_inr": item.price_inr,
                "battery_kwh": item.battery_kwh,
                "range_km": item.range_km,
                "chemistry": item.chemistry or "Not published",
                "source_type": item.source_type,
                "verified": item.verified,
            }
        )

    return {
        "total_active_models": len(all_models),
        "cars_count": len(cars),
        "two_wheelers_count": len(two_wheelers),
        "verified_count": len(verified_models),
        "demo_retained_count": len(demo_models),
        "spot_samples": checks,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest verified official India-market EV specs.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT_PATH, help="Path to official vehicles JSON.")
    parser.add_argument("--max-age-days", type=int, default=180, help="Stale-data warning threshold in days.")
    parser.add_argument("--reject-stale", action="store_true", help="Reject records older than --max-age-days.")
    parser.add_argument("--dry-run", action="store_true", help="Validate without modifying the database.")
    args = parser.parse_args()

    configure_logging(settings)
    init_database()
    session = get_session_factory()()
    try:
        report = ingest_file(
            session,
            args.input,
            max_age_days=args.max_age_days,
            reject_stale=args.reject_stale,
            dry_run=args.dry_run,
        )
        spot = run_spot_checks(session)
    finally:
        session.close()

    settings.log_dir.mkdir(parents=True, exist_ok=True)
    report_payload = {"report": report, "spot_checks": spot}
    (settings.log_dir / "ingestion_report_latest.json").write_text(
        json.dumps(report_payload, indent=2, default=str),
        encoding="utf-8",
    )
    print(json.dumps(report_payload, indent=2, default=str))


if __name__ == "__main__":
    main()
