from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth_deps import AuthContext, get_optional_auth
from app.db.database import get_session_factory
from app.db.repositories import SavedScenarioRepository
from app.models.scenario import ScenarioCreateRequest, ScenarioOut

router = APIRouter()


@router.get("/", response_model=list[ScenarioOut])
def list_scenarios(
    tab: Annotated[str | None, Query(description="Filter by tab: tco, soh, recommender, policy, range")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    auth: Annotated[AuthContext | None, Depends(get_optional_auth)] = None,
):
    session = get_session_factory()()
    try:
        return SavedScenarioRepository(session).list_scenarios(
            tab=tab,
            limit=limit,
            user_id=auth.user_id if auth else None,
        )
    finally:
        session.close()


@router.post("/", response_model=ScenarioOut, status_code=201)
def create_scenario(
    req: ScenarioCreateRequest,
    auth: Annotated[AuthContext | None, Depends(get_optional_auth)] = None,
):
    session = get_session_factory()()
    try:
        return SavedScenarioRepository(session).create(
            tab=req.tab,
            name=req.name,
            inputs=req.inputs,
            outputs=req.outputs,
            model_version=req.model_version,
            user_id=auth.user_id if auth else None,
        )
    finally:
        session.close()


@router.delete("/{scenario_id}")
def delete_scenario(
    scenario_id: int,
    auth: Annotated[AuthContext | None, Depends(get_optional_auth)] = None,
):
    session = get_session_factory()()
    try:
        deleted = SavedScenarioRepository(session).delete(
            scenario_id,
            user_id=auth.user_id if auth else None,
        )
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Scenario '{scenario_id}' not found")
        return {"deleted": True, "id": scenario_id}
    finally:
        session.close()
