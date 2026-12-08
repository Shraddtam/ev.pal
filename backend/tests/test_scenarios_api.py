import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.models.scenario import ScenarioCreateRequest
from app.routes import scenarios


def test_scenarios_crud_against_db(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'scenarios_test.db'}", future=True)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    monkeypatch.setattr(scenarios, "get_session_factory", lambda: factory)

    created = scenarios.create_scenario(
        ScenarioCreateRequest(
            tab="tco",
            name="Nexon.ev Delhi 5yr",
            inputs={"model_id": "tata-nexon-ev", "annual_km": 12000},
            outputs={"total_cost_of_ownership_inr": 1200000},
            model_version="tco-v2",
        )
    )
    assert created["id"] > 0
    assert created["tab"] == "tco"
    assert created["name"] == "Nexon.ev Delhi 5yr"

    items = scenarios.list_scenarios(tab="tco", limit=10)
    assert len(items) == 1
    assert items[0]["inputs"]["model_id"] == "tata-nexon-ev"

    deleted = scenarios.delete_scenario(created["id"])
    assert deleted == {"deleted": True, "id": created["id"]}
    assert scenarios.list_scenarios(tab="tco", limit=10) == []

    with pytest.raises(HTTPException) as exc:
        scenarios.delete_scenario(created["id"])
    assert exc.value.status_code == 404
