"""
Owner vehicle garage & problem/issue log service.

Persists user-owned EVs, maintenance/problem entries, and uploaded photo/file
attachments in SQLite/PostgreSQL + `data/owner_uploads/`, computing
deterministic battery SOH and real-world range health snapshots automatically.
"""

from __future__ import annotations

import re
import uuid
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.config import OWNER_UPLOADS_DIR
from app.db.models import (
    OwnerVehicle,
    VehicleIssue,
    VehicleIssueAttachment,
    VehicleIssueDispatch,
    VehicleType,
)
from app.security import validate_upload_magic_bytes
from app.services import ev_catalog, range_estimator, soh_estimator
from app.services.ev_documents import get_vehicle_documents

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".pdf", ".txt", ".csv", ".log"}
MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024  # 10 MB per attachment
MAX_ATTACHMENTS_PER_ISSUE = 8
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _compute_age_months(purchase_date: date | None) -> float:
    if purchase_date is None:
        return 12.0
    days = max(0, (date.today() - purchase_date).days)
    return round(days / 30.4375, 1)


def _serialize_attachment(att: VehicleIssueAttachment) -> dict[str, Any]:
    return {
        "id": att.id,
        "issue_id": att.issue_id,
        "original_filename": att.original_filename,
        "content_type": att.content_type,
        "size_bytes": att.size_bytes,
        "caption": att.caption,
        "url": f"/my-vehicle/attachments/{att.id}",
        "is_image": att.content_type.startswith("image/"),
        "created_at": att.created_at,
    }


def _serialize_dispatch(d: VehicleIssueDispatch) -> dict[str, Any]:
    return {
        "id": d.id,
        "issue_id": d.issue_id,
        "channel": d.channel,
        "recipient_name": d.recipient_name,
        "recipient_contact": d.recipient_contact,
        "subject": d.subject,
        "status": d.status,
        "delivery_detail": d.delivery_detail,
        "created_at": d.created_at,
    }


def serialize_issue(issue: VehicleIssue) -> dict[str, Any]:
    attachments = sorted(issue.attachments, key=lambda a: a.id)
    dispatches = sorted(issue.dispatches, key=lambda d: d.id, reverse=True)
    return {
        "id": issue.id,
        "vehicle_id": issue.vehicle_id,
        "title": issue.title,
        "category": issue.category,
        "severity": issue.severity,
        "status": issue.status,
        "occurred_at": issue.occurred_at,
        "odometer_km": issue.odometer_km,
        "symptoms": issue.symptoms,
        "warning_lights": issue.warning_lights,
        "environment_notes": issue.environment_notes,
        "resolution_notes": issue.resolution_notes,
        "attachments": [_serialize_attachment(a) for a in attachments],
        "dispatches": [_serialize_dispatch(d) for d in dispatches],
        "created_at": issue.created_at,
        "updated_at": issue.updated_at,
    }


def serialize_vehicle(vehicle: OwnerVehicle) -> dict[str, Any]:
    vtype = vehicle.vehicle_type.value if hasattr(vehicle.vehicle_type, "value") else str(vehicle.vehicle_type)
    age_months = _compute_age_months(vehicle.purchase_date)

    est_soh: float | None = None
    try:
        est_soh = round(
            soh_estimator.predict_soh(
                age_months=min(age_months, 240.0),
                mileage_km=vehicle.odometer_km,
                fast_charge_pct=vehicle.fast_charge_pct,
                climate_zone=vehicle.climate_zone if vehicle.climate_zone in {"hot", "temperate", "cold"} else "temperate",
            ),
            2,
        )
    except Exception:
        est_soh = None

    est_range: float | None = None
    if vehicle.battery_kwh and vehicle.claimed_range_km:
        rng = range_estimator.estimate_range(
            battery_kwh=vehicle.battery_kwh,
            claimed_range_km=vehicle.claimed_range_km,
            vehicle_type=vtype,
            model_id=vehicle.catalog_model_id,
            soh_pct=est_soh or 100.0,
        )
        est_range = rng["full_charge_real_world_km"]

    catalog_match = ev_catalog.get_ev_model(vehicle.catalog_model_id) if vehicle.catalog_model_id else None
    if catalog_match is not None:
        docs = catalog_match.documents.model_dump()
    else:
        docs = get_vehicle_documents(
            model_id=vehicle.catalog_model_id or "",
            make=vehicle.make,
            verified=True,
            source_title=f"{vehicle.make} {vehicle.model}",
        )

    open_issues = sum(1 for iss in (vehicle.issues or []) if iss.status != "resolved")

    return {
        "id": vehicle.id,
        "catalog_model_id": vehicle.catalog_model_id,
        "nickname": vehicle.nickname,
        "make": vehicle.make,
        "model": vehicle.model,
        "variant_name": vehicle.variant_name,
        "vehicle_type": vtype,
        "registration_number": vehicle.registration_number,
        "vin": vehicle.vin,
        "color": vehicle.color,
        "purchase_date": vehicle.purchase_date,
        "purchase_price_inr": vehicle.purchase_price_inr,
        "odometer_km": vehicle.odometer_km,
        "battery_kwh": vehicle.battery_kwh,
        "claimed_range_km": vehicle.claimed_range_km,
        "fast_charge_pct": vehicle.fast_charge_pct,
        "climate_zone": vehicle.climate_zone,
        "warranty_expiry_date": vehicle.warranty_expiry_date,
        "insurance_provider": vehicle.insurance_provider,
        "insurance_policy_no": vehicle.insurance_policy_no,
        "insurance_expiry_date": vehicle.insurance_expiry_date,
        "service_center_name": vehicle.service_center_name,
        "service_center_email": vehicle.service_center_email,
        "service_center_phone": vehicle.service_center_phone,
        "service_center_address": vehicle.service_center_address,
        "notes": vehicle.notes,
        "documents": docs,
        "health_snapshot": {
            "age_months": age_months,
            "estimated_soh_pct": est_soh,
            "estimated_real_range_km": est_range,
            "open_issues_count": open_issues,
        },
        "created_at": vehicle.created_at,
    }


def list_vehicles(session: Session, *, user_id: int | None = None) -> list[dict[str, Any]]:
    stmt = (
        select(OwnerVehicle)
        .options(joinedload(OwnerVehicle.issues))
        .order_by(OwnerVehicle.created_at.desc(), OwnerVehicle.id.desc())
    )
    if user_id is not None:
        stmt = stmt.where(OwnerVehicle.user_id == user_id)
    rows = session.scalars(stmt).unique().all()
    return [serialize_vehicle(r) for r in rows]


def get_vehicle_row(session: Session, vehicle_id: int, *, user_id: int | None = None) -> OwnerVehicle | None:
    stmt = (
        select(OwnerVehicle)
        .where(OwnerVehicle.id == vehicle_id)
        .options(joinedload(OwnerVehicle.issues))
    )
    if user_id is not None:
        stmt = stmt.where(OwnerVehicle.user_id == user_id)
    return session.scalar(stmt)


def create_vehicle(session: Session, data: dict[str, Any], *, user_id: int | None = None) -> dict[str, Any]:
    payload = dict(data)
    if user_id is not None:
        payload["user_id"] = user_id
    cat_id = payload.get("catalog_model_id")
    if cat_id:
        cat = ev_catalog.get_ev_model(cat_id)
        if cat is not None:
            if not payload.get("battery_kwh") and cat.battery_kwh:
                payload["battery_kwh"] = cat.battery_kwh
            if not payload.get("claimed_range_km") and cat.range_km:
                payload["claimed_range_km"] = cat.range_km
            if not payload.get("variant_name") and cat.variant_name:
                payload["variant_name"] = cat.variant_name

    payload["vehicle_type"] = VehicleType(payload.get("vehicle_type", "car"))
    row = OwnerVehicle(**payload)
    session.add(row)
    session.commit()
    session.refresh(row)
    return serialize_vehicle(row)


def update_vehicle(
    session: Session,
    vehicle_id: int,
    updates: dict[str, Any],
    *,
    user_id: int | None = None,
) -> dict[str, Any] | None:
    row = get_vehicle_row(session, vehicle_id, user_id=user_id)
    if row is None:
        return None
    for key, val in updates.items():
        if key == "user_id":
            continue
        if key == "vehicle_type" and val is not None:
            val = VehicleType(val)
        setattr(row, key, val)
    session.commit()
    session.refresh(row)
    return serialize_vehicle(row)


def delete_vehicle(session: Session, vehicle_id: int, *, user_id: int | None = None) -> bool:
    row = get_vehicle_row(session, vehicle_id, user_id=user_id)
    if row is None:
        return False
    # Clean up stored files for any issues under this vehicle.
    for iss in list(row.issues or []):
        _cleanup_issue_files(session, iss.id)
    session.delete(row)
    session.commit()
    return True


def list_issues(
    session: Session,
    vehicle_id: int | None = None,
    *,
    user_id: int | None = None,
) -> list[dict[str, Any]]:
    stmt = (
        select(VehicleIssue)
        .options(joinedload(VehicleIssue.attachments), joinedload(VehicleIssue.dispatches))
        .order_by(VehicleIssue.created_at.desc(), VehicleIssue.id.desc())
    )
    if user_id is not None:
        stmt = stmt.join(OwnerVehicle, VehicleIssue.vehicle_id == OwnerVehicle.id).where(OwnerVehicle.user_id == user_id)
    if vehicle_id is not None:
        stmt = stmt.where(VehicleIssue.vehicle_id == vehicle_id)
    rows = session.scalars(stmt).unique().all()
    return [serialize_issue(r) for r in rows]


def get_issue_row(session: Session, issue_id: int, *, user_id: int | None = None) -> VehicleIssue | None:
    stmt = (
        select(VehicleIssue)
        .where(VehicleIssue.id == issue_id)
        .options(
            joinedload(VehicleIssue.vehicle),
            joinedload(VehicleIssue.attachments),
            joinedload(VehicleIssue.dispatches),
        )
    )
    if user_id is not None:
        stmt = stmt.join(OwnerVehicle, VehicleIssue.vehicle_id == OwnerVehicle.id).where(OwnerVehicle.user_id == user_id)
    return session.scalar(stmt)


def create_issue(
    session: Session,
    vehicle_id: int,
    data: dict[str, Any],
    *,
    user_id: int | None = None,
) -> dict[str, Any] | None:
    vehicle = get_vehicle_row(session, vehicle_id, user_id=user_id)
    if vehicle is None:
        return None
    payload = dict(data)
    if payload.get("occurred_at") is None:
        payload["occurred_at"] = date.today()
    if payload.get("odometer_km") is None:
        payload["odometer_km"] = vehicle.odometer_km
    issue = VehicleIssue(vehicle_id=vehicle_id, **payload)
    session.add(issue)
    if payload.get("odometer_km") and payload["odometer_km"] > vehicle.odometer_km:
        vehicle.odometer_km = float(payload["odometer_km"])
    session.commit()
    reloaded = get_issue_row(session, issue.id, user_id=user_id)
    return serialize_issue(reloaded)


def update_issue(
    session: Session,
    issue_id: int,
    updates: dict[str, Any],
    *,
    user_id: int | None = None,
) -> dict[str, Any] | None:
    row = get_issue_row(session, issue_id, user_id=user_id)
    if row is None:
        return None
    for k, v in updates.items():
        setattr(row, k, v)
    session.commit()
    reloaded = get_issue_row(session, issue_id, user_id=user_id)
    return serialize_issue(reloaded)


def _cleanup_issue_files(session: Session, issue_id: int) -> None:
    atts = session.scalars(select(VehicleIssueAttachment).where(VehicleIssueAttachment.issue_id == issue_id)).all()
    for att in atts:
        p = Path(att.stored_path)
        if p.is_file():
            try:
                p.unlink()
            except OSError:
                pass
    issue_dir = OWNER_UPLOADS_DIR / f"issue_{issue_id}"
    if issue_dir.is_dir():
        try:
            issue_dir.rmdir()
        except OSError:
            pass


def delete_issue(session: Session, issue_id: int, *, user_id: int | None = None) -> bool:
    row = get_issue_row(session, issue_id, user_id=user_id)
    if row is None:
        return False
    _cleanup_issue_files(session, issue_id)
    session.delete(row)
    session.commit()
    return True


def add_attachment(
    session: Session,
    *,
    issue_id: int,
    original_filename: str,
    content_type: str,
    raw_bytes: bytes,
    caption: str | None = None,
    uploads_root: Path = OWNER_UPLOADS_DIR,
    user_id: int | None = None,
) -> dict[str, Any]:
    issue = get_issue_row(session, issue_id, user_id=user_id)
    if issue is None:
        raise LookupError(f"Issue '{issue_id}' not found")
    if len(issue.attachments) >= MAX_ATTACHMENTS_PER_ISSUE:
        raise ValueError(f"Maximum {MAX_ATTACHMENTS_PER_ISSUE} attachments allowed per issue.")
    if not raw_bytes:
        raise ValueError("Uploaded file is empty.")
    if len(raw_bytes) > MAX_ATTACHMENT_BYTES:
        raise ValueError("Uploaded file exceeds the 10 MB size limit.")

    clean_orig = Path(original_filename or "attachment").name
    ext = Path(clean_orig).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(f"Unsupported file extension '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}")
    validate_upload_magic_bytes(ext, raw_bytes)

    safe_stem = _SAFE_NAME_RE.sub("_", Path(clean_orig).stem)[:60] or "file"
    stored_name = f"{uuid.uuid4().hex[:12]}_{safe_stem}{ext}"
    target_dir = (uploads_root / f"issue_{issue_id}").resolve()
    uploads_root_resolved = uploads_root.resolve()
    if uploads_root_resolved not in target_dir.parents and target_dir != uploads_root_resolved:
        raise ValueError("Invalid upload path.")
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = (target_dir / stored_name).resolve()
    if target_dir not in target_path.parents:
        raise ValueError("Invalid attachment filename.")
    target_path.write_bytes(raw_bytes)

    att = VehicleIssueAttachment(
        issue_id=issue_id,
        original_filename=clean_orig,
        stored_path=str(target_path),
        content_type=content_type or "application/octet-stream",
        size_bytes=len(raw_bytes),
        caption=caption,
    )
    session.add(att)
    session.commit()
    session.refresh(att)
    return _serialize_attachment(att)


def get_attachment_row(
    session: Session,
    attachment_id: int,
    *,
    user_id: int | None = None,
) -> VehicleIssueAttachment | None:
    if user_id is None:
        return session.get(VehicleIssueAttachment, attachment_id)
    return session.scalar(
        select(VehicleIssueAttachment)
        .join(VehicleIssue, VehicleIssueAttachment.issue_id == VehicleIssue.id)
        .join(OwnerVehicle, VehicleIssue.vehicle_id == OwnerVehicle.id)
        .where(VehicleIssueAttachment.id == attachment_id, OwnerVehicle.user_id == user_id)
    )
