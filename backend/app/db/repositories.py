"""Repository layer. Services use these objects instead of issuing raw SQL."""

from __future__ import annotations

import json
from datetime import date
from pathlib import PureWindowsPath

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from app.db.models import (
    FieldProvenance,
    LLMCall,
    Manufacturer,
    PolicyChunk,
    PolicyDocument,
    SavedScenario,
    ScenarioTab,
    SohModel,
    Source,
    TcoAssumption,
    Variant,
    VariantSpec,
    VehicleModel,
    VehicleStatus,
    VehicleType,
)
from app.models.ev_model import CatalogFilterOptions, EVModel, VehicleDocuments
from app.services.ev_documents import get_vehicle_documents


class VehicleRepository:
    def __init__(self, session: Session):
        self.session = session

    def _provenance_summary(self) -> dict[str, tuple[str, bool, str | None, str | None]]:
        rows = self.session.execute(
            select(FieldProvenance.variant_id, Source.source_type, FieldProvenance.verified, Source.url, Source.title)
            .join(Source, FieldProvenance.source_id == Source.id)
        ).all()
        summary: dict[str, list[tuple[str, bool, str | None, str | None]]] = {}
        for variant_id, source_type, verified, src_url, src_title in rows:
            summary.setdefault(variant_id, []).append(
                (source_type.value if hasattr(source_type, "value") else str(source_type), bool(verified), src_url, src_title)
            )
        resolved: dict[str, tuple[str, bool, str | None, str | None]] = {}
        for variant_id, items in summary.items():
            all_verified = bool(items) and all(v for _, v, _, _ in items)
            has_official = any(st == "official" for st, _, _, _ in items)
            has_demo = any(st == "demo" for st, _, _, _ in items)
            source_type = "official" if has_official and not has_demo else ("demo" if has_demo else items[0][0])
            resolved[variant_id] = (source_type, all_verified, items[0][2], items[0][3])
        return resolved

    def list_ev_models(
        self,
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
        statement = (
            select(VehicleModel)
            .join(VehicleModel.manufacturer)
            .options(joinedload(VehicleModel.manufacturer), joinedload(VehicleModel.variants).joinedload(Variant.specs))
            .order_by(VehicleModel.id)
        )
        if vehicle_type and vehicle_type.lower() != "all":
            try:
                vt_enum = VehicleType(vehicle_type)
                statement = statement.where(VehicleModel.vehicle_type == vt_enum)
            except ValueError:
                return []
        if manufacturer and manufacturer.lower() != "all":
            statement = statement.where(Manufacturer.name.ilike(manufacturer))
        if body_type and body_type.lower() != "all":
            statement = statement.where(VehicleModel.body_type == body_type)
        if status and status.lower() != "all":
            try:
                st_enum = VehicleStatus(status)
                statement = statement.where(VehicleModel.status == st_enum)
            except ValueError:
                return []
        if search:
            term = f"%{search.strip()}%"
            statement = statement.where(
                or_(
                    VehicleModel.name.ilike(term),
                    Manufacturer.name.ilike(term),
                    VehicleModel.body_type.ilike(term),
                )
            )

        models = self.session.scalars(statement).unique().all()
        provenance = self._provenance_summary()
        mapped_items: list[EVModel] = []
        for model in models:
            mapped = self._map(model, provenance=provenance, require_computational=require_computational)
            if mapped is None:
                continue
            if min_price is not None and (mapped.price_inr is None or mapped.price_inr < min_price):
                continue
            if max_price is not None and (mapped.price_inr is None or mapped.price_inr > max_price):
                continue
            if min_seats is not None and (mapped.seats is None or mapped.seats < min_seats):
                continue
            if min_speed is not None and (mapped.top_speed_kmph is None or mapped.top_speed_kmph < min_speed):
                continue
            mapped_items.append(mapped)

        if sort == "price_desc":
            mapped_items.sort(key=lambda m: (m.price_inr is None, -(m.price_inr or 0.0)))
        elif sort == "price" or sort == "price_asc":
            mapped_items.sort(key=lambda m: (m.price_inr is None, m.price_inr or 0.0))
        elif sort == "range" or sort == "range_desc":
            mapped_items.sort(key=lambda m: (m.range_km is None, -(m.range_km or 0.0)))
        elif sort == "speed" or sort == "speed_desc":
            mapped_items.sort(key=lambda m: (m.top_speed_kmph is None, -(m.top_speed_kmph or 0.0)))
        elif sort == "battery" or sort == "battery_desc":
            mapped_items.sort(key=lambda m: (m.battery_kwh is None, -(m.battery_kwh or 0.0)))
        return mapped_items

    def get_filter_options(self, *, vehicle_type: str | None = None) -> CatalogFilterOptions:
        all_items = self.list_ev_models()
        counts: dict[str, int] = {"all": len(all_items), "car": 0, "two_wheeler": 0}
        for m in all_items:
            counts[m.vehicle_type] = counts.get(m.vehicle_type, 0) + 1

        if vehicle_type and vehicle_type.lower() != "all":
            items = [m for m in all_items if m.vehicle_type == vehicle_type]
        else:
            items = all_items

        prices = [m.price_inr for m in items if m.price_inr is not None]
        speeds = [m.top_speed_kmph for m in items if m.top_speed_kmph is not None]
        return CatalogFilterOptions(
            vehicle_types=sorted({m.vehicle_type for m in all_items if m.vehicle_type}),
            manufacturers=sorted({m.make for m in items if m.make}),
            body_types=sorted({m.body_type for m in items if m.body_type and m.body_type != "Not published"}),
            statuses=sorted({m.status for m in items if m.status}),
            seats=sorted({m.seats for m in items if m.seats is not None}),
            price_min_inr=min(prices) if prices else None,
            price_max_inr=max(prices) if prices else None,
            top_speed_max_kmph=max(speeds) if speeds else None,
            counts=counts,
        )

    def get_ev_model(self, model_id: str) -> EVModel | None:
        statement = (
            select(VehicleModel)
            .where(VehicleModel.id == model_id)
            .options(joinedload(VehicleModel.manufacturer), joinedload(VehicleModel.variants).joinedload(Variant.specs))
        )
        model = self.session.scalar(statement)
        if not model:
            return None
        return self._map(model, provenance=self._provenance_summary(), require_computational=False)

    @staticmethod
    def _map(
        model: VehicleModel,
        *,
        provenance: dict[str, tuple[str, bool, str | None, str | None]] | None = None,
        require_computational: bool = False,
    ) -> EVModel | None:
        variant = next((item for item in model.variants if item.is_active), None)
        if variant is None:
            return None
        specs = variant.specs
        if require_computational:
            if specs is None:
                return None
            required = (variant.price_ex_showroom_inr, specs.battery_gross_kwh, specs.claimed_range_km)
            if any(value is None for value in required):
                return None
        source_type, verified, src_url, src_title = (provenance or {}).get(variant.id, ("demo", False, None, None))
        charging_kw = None
        if specs is not None:
            charging_kw = specs.dc_charge_kw if specs.dc_charge_kw is not None else specs.ac_charge_kw
        docs = get_vehicle_documents(
            model_id=model.id,
            make=model.manufacturer.name,
            verified=verified,
            source_url=src_url,
            source_title=src_title,
        )
        return EVModel(
            id=model.id,
            make=model.manufacturer.name,
            model=model.name,
            body_type=model.body_type or model.segment or "Not published",
            vehicle_type=model.vehicle_type.value if hasattr(model.vehicle_type, "value") else str(model.vehicle_type),
            segment=model.segment,
            status=model.status.value if hasattr(model.status, "value") else str(model.status),
            launch_year=model.launch_year,
            variant_id=variant.id,
            variant_name=variant.name,
            price_inr=variant.price_ex_showroom_inr,
            battery_kwh=specs.battery_gross_kwh if specs else None,
            battery_usable_kwh=specs.battery_usable_kwh if specs else None,
            chemistry=specs.chemistry if specs else None,
            range_km=specs.claimed_range_km if specs else None,
            range_standard=specs.range_standard if specs else None,
            charging_speed_kw=charging_kw,
            ac_charge_kw=specs.ac_charge_kw if specs else None,
            dc_charge_kw=specs.dc_charge_kw if specs else None,
            fast_charge_10_80_min=specs.charge_time_10_80_min if specs else None,
            charge_time_full_ac_h=specs.charge_time_full_ac_h if specs else None,
            motor_power_kw=specs.motor_power_kw if specs else None,
            torque_nm=specs.torque_nm if specs else None,
            top_speed_kmph=specs.top_speed_kmph if specs else None,
            seats=variant.seats,
            warranty_years=specs.battery_warranty_years if specs else None,
            warranty_km=specs.battery_warranty_km if specs else None,
            safety_rating_stars=specs.safety_rating_stars if specs else None,
            ground_clearance_mm=specs.ground_clearance_mm if specs else None,
            weight_kg=specs.weight_kg if specs else None,
            source_type=source_type,
            verified=verified,
            documents=VehicleDocuments(**docs),
        )


class TcoAssumptionRepository:
    def __init__(self, session: Session):
        self.session = session

    def get_assumptions(self) -> dict:
        rows = self.session.scalars(select(TcoAssumption).where(TcoAssumption.state.is_(None))).all()
        result: dict = {}
        for row in rows:
            try:
                result[row.key] = json.loads(row.value)
            except (TypeError, json.JSONDecodeError):
                result[row.key] = row.value
        return result


class PolicyRepository:
    def __init__(self, session: Session):
        self.session = session

    def chunks(self) -> list[dict]:
        rows = self.session.execute(
            select(PolicyChunk, PolicyDocument).join(PolicyDocument).order_by(PolicyChunk.id)
        ).all()
        return [
            {
                "text": chunk.chunk_text,
                "source_document": document.title,
                "source_filename": PureWindowsPath(document.file_path).name,
                "last_verified": document.doc_date.isoformat() if document.doc_date else "unknown",
                "disclaimer": "Illustrative/demo policy data unless explicitly verified.",
            }
            for chunk, document in rows
        ]


class SohModelRepository:
    def __init__(self, session: Session):
        self.session = session

    def latest_version(self) -> str | None:
        row = self.session.scalar(select(SohModel).order_by(SohModel.created_at.desc()))
        return row.version if row else None


class LLMCallRepository:
    def __init__(self, session: Session):
        self.session = session

    def record(
        self,
        *,
        request_id: str,
        provider: str,
        model: str,
        purpose: str,
        tab: str | None,
        status: str,
        latency_ms: float | None,
        input_tokens: int | None,
        output_tokens: int | None,
    ) -> None:
        self.session.add(LLMCall(
            request_id=request_id,
            provider=provider,
            model=model,
            purpose=purpose,
            tab=tab,
            status=status,
            latency_ms=latency_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        ))
        self.session.commit()


class SavedScenarioRepository:
    def __init__(self, session: Session):
        self.session = session

    def create(
        self,
        *,
        tab: str,
        name: str,
        inputs: dict,
        outputs: dict,
        model_version: str | None = None,
        user_id: int | None = None,
    ) -> dict:
        stored_inputs = {"_scenario_name": name, **inputs}
        row = SavedScenario(
            user_id=user_id,
            tab=ScenarioTab(tab),
            inputs_json=stored_inputs,
            outputs_json=outputs,
            model_version=model_version,
        )
        self.session.add(row)
        self.session.commit()
        self.session.refresh(row)
        return self._to_dict(row)

    def list_scenarios(
        self,
        *,
        tab: str | None = None,
        limit: int = 25,
        user_id: int | None = None,
    ) -> list[dict]:
        stmt = select(SavedScenario).order_by(SavedScenario.created_at.desc(), SavedScenario.id.desc()).limit(limit)
        if user_id is not None:
            stmt = stmt.where(SavedScenario.user_id == user_id)
        else:
            stmt = stmt.where(SavedScenario.user_id.is_(None))
        if tab:
            stmt = stmt.where(SavedScenario.tab == ScenarioTab(tab))
        rows = self.session.scalars(stmt).all()
        return [self._to_dict(r) for r in rows]

    def delete(self, scenario_id: int, *, user_id: int | None = None) -> bool:
        row = self.session.get(SavedScenario, scenario_id)
        if row is None:
            return False
        if user_id is not None and row.user_id != user_id:
            return False
        if user_id is None and row.user_id is not None:
            return False
        self.session.delete(row)
        self.session.commit()
        return True

    @staticmethod
    def _to_dict(row: SavedScenario) -> dict:
        raw_inputs = dict(row.inputs_json or {})
        name = raw_inputs.pop("_scenario_name", f"{row.tab.value.upper()} scenario #{row.id}")
        return {
            "id": row.id,
            "tab": row.tab.value if hasattr(row.tab, "value") else str(row.tab),
            "name": name,
            "inputs": raw_inputs,
            "outputs": row.outputs_json or {},
            "model_version": row.model_version,
            "created_at": row.created_at,
        }
