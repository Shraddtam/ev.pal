from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile

from app.auth_deps import AuthContext, get_current_auth, get_optional_auth
from app.db.database import get_session_factory
from app.models.agent import (
    AgentConversationDetailOut,
    AgentConversationSummaryOut,
    AgentQueryRequest,
    AgentQueryResponse,
    ConfirmDispatchRequest,
)
from app.security import validate_upload_magic_bytes
from app.services import agent_orchestrator, fault_diagnosis, issue_dispatcher
from app.services.agent_tools import TOOL_DEFINITIONS

router = APIRouter()


@router.get("/tools")
def list_agent_tools():
    """Return the deterministic tools available to the EV Pal Agent."""
    return {"tools": [{"name": t["name"], "description": t["description"]} for t in TOOL_DEFINITIONS]}


@router.post("/query", response_model=AgentQueryResponse)
def query_agent(
    req: AgentQueryRequest,
    auth: Annotated[AuthContext | None, Depends(get_optional_auth)] = None,
):
    """Run multi-step agentic planning with routing, memory, HITL gate, and grounding critic."""
    return agent_orchestrator.run_agent_query(
        req.question,
        context=req.context,
        max_steps=req.max_steps,
        user_id=auth.user_id if auth else None,
        require_auth_for_owner=True,
        conversation_id=req.conversation_id,
    )


@router.post("/confirm-dispatch")
def confirm_agent_dispatch(
    req: ConfirmDispatchRequest,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
):
    """Human-in-the-Loop confirmation endpoint to execute a previewed issue dispatch."""
    session = get_session_factory()()
    try:
        return issue_dispatcher.dispatch_issue_report(
            session,
            issue_id=req.issue_id,
            channel=req.channel,
            recipient_contact=req.recipient_contact,
            recipient_name=req.recipient_name,
            subject=req.subject,
            message_body=req.message_body,
            custom_note=req.custom_note,
            use_ai_draft_if_empty=False,
            user_id=auth.user_id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        session.close()


@router.post("/diagnose-image")
async def diagnose_image(
    file: UploadFile = File(...),
    note: str = Form(default=""),
):
    """Analyze a dashboard warning light or charger screen photo using Vision + deterministic fault rules + Manuals RAG."""
    raw_bytes = await file.read()
    if not raw_bytes or len(raw_bytes) > 10 * 1024 * 1024:
        raise HTTPException(status_code=422, detail="Image must be non-empty and under 10 MB.")
    name = (file.filename or "photo.jpg").lower()
    ext = "." + name.rsplit(".", 1)[-1] if "." in name else ".jpg"
    if ext not in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
        raise HTTPException(status_code=422, detail="Upload a valid image (.jpg, .jpeg, .png, .webp, .gif).")
    try:
        validate_upload_magic_bytes(ext, raw_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return fault_diagnosis.diagnose_vehicle_image(
        image_bytes=raw_bytes,
        mime_type=file.content_type or "image/jpeg",
        user_note=note,
    )


@router.get("/conversations", response_model=list[AgentConversationSummaryOut])
def list_agent_conversations(auth: Annotated[AuthContext, Depends(get_current_auth)]):
    session = get_session_factory()()
    try:
        return agent_orchestrator.list_conversations(session, user_id=auth.user_id)
    finally:
        session.close()


@router.get("/conversations/{conversation_id}", response_model=AgentConversationDetailOut)
def get_agent_conversation(
    conversation_id: str,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
):
    session = get_session_factory()()
    try:
        detail = agent_orchestrator.get_conversation_detail(
            session,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        )
        if detail is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return detail
    finally:
        session.close()


@router.delete("/conversations/{conversation_id}")
def delete_agent_conversation(
    conversation_id: str,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
):
    session = get_session_factory()()
    try:
        if not agent_orchestrator.delete_conversation(
            session,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        ):
            raise HTTPException(status_code=404, detail="Conversation not found")
        return {"deleted": True, "id": conversation_id}
    finally:
        session.close()
