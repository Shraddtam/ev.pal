import json
from datetime import date, timedelta

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, FieldProvenance, IngestionRun, Variant
from app.db.repositories import VehicleRepository
from scripts.ingest_official_vehicles import DEFAULT_INPUT_PATH, ingest_file, run_spot_checks


def _temp_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'ingest_test.db'}", future=True)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)()


def test_official_ingestion_validates_deduplicates_and_sets_provenance(tmp_path):
    session = _temp_session(tmp_path)
    try:
        report1 = ingest_file(session, DEFAULT_INPUT_PATH)
        assert report1["rows_read"] == 68
        assert report1["rows_accepted"] == 68
        assert report1["rows_rejected"] == 0
        assert report1["rows_duplicate"] == 0

        # Second run must detect all 68 as duplicates.
        report2 = ingest_file(session, DEFAULT_INPUT_PATH)
        assert report2["rows_accepted"] == 0
        assert report2["rows_duplicate"] == 68

        # Spot check: verified cars and two-wheelers exist, NULL fields remain None.
        spot = run_spot_checks(session)
        assert spot["cars_count"] == 38
        assert spot["two_wheelers_count"] == 30
        assert spot["verified_count"] == 68

        repo = VehicleRepository(session)
        nexon = repo.get_ev_model("tata-nexon-ev")
        assert nexon is not None
        assert nexon.verified is True
        assert nexon.source_type == "official"
        assert nexon.chemistry is None

        prov_rows = session.scalars(
            select(FieldProvenance).where(FieldProvenance.variant_id == "tata-nexon-ev-empowered-45")
        ).all()
        assert len(prov_rows) > 0
        assert all(row.verified is True for row in prov_rows)
        assert session.scalars(select(IngestionRun)).all()
    finally:
        session.close()


def test_official_ingestion_rejects_invalid_and_stale_records(tmp_path):
    bad_file = tmp_path / "bad_vehicles.json"
    stale_date = (date.today() - timedelta(days=365)).isoformat()
    payload = {
        "vehicles": [
            {
                "model_id": "bad-scooter",
                "make": "BadMake",
                "model_name": "BadScooter",
                "vehicle_type": "two_wheeler",
                "variant_id": "bad-scooter-1",
                "variant_name": "Impossible 80 kWh",
                "price_ex_showroom_inr": 100000,
                "specs": {"battery_gross_kwh": 80.0, "claimed_range_km": 120.0},
                "source": {
                    "url": "https://example.com/scooter",
                    "source_type": "official",
                    "title": "Bad Scooter",
                    "publisher": "BadMake",
                    "last_checked": date.today().isoformat(),
                },
            },
            {
                "model_id": "stale-car",
                "make": "StaleMake",
                "model_name": "StaleCar",
                "vehicle_type": "car",
                "variant_id": "stale-car-1",
                "variant_name": "Old Price",
                "price_ex_showroom_inr": 1200000,
                "price_date": stale_date,
                "specs": {"battery_gross_kwh": 40.0, "claimed_range_km": 350.0},
                "source": {
                    "url": "https://example.com/car",
                    "source_type": "official",
                    "title": "Stale Car",
                    "publisher": "StaleMake",
                    "last_checked": stale_date,
                },
            },
        ]
    }
    bad_file.write_text(json.dumps(payload), encoding="utf-8")

    session = _temp_session(tmp_path)
    try:
        report = ingest_file(session, bad_file, max_age_days=180, reject_stale=True)
        assert report["rows_read"] == 2
        assert report["rows_accepted"] == 0
        assert report["rows_rejected"] == 2
        assert len(report["errors"]) == 2
        assert session.scalars(select(Variant)).all() == []
    finally:
        session.close()
