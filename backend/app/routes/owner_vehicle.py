from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response

from app.auth_deps import AuthContext, get_current_auth, get_current_auth_or_cookie
from app.config import settings
from app.db.database import get_session_factory
from app.models.owner_vehicle import (
    DispatchIssueRequest,
    DispatchIssueResponse,
    DraftIssueMessageRequest,
    DraftIssueMessageResponse,
    IssueAttachmentOut,
    OwnerVehicleCreate,
    OwnerVehicleOut,
    OwnerVehicleUpdate,
    VehicleIssueCreate,
    VehicleIssueOut,
    VehicleIssueUpdate,
)
from app.services import issue_dispatcher, issue_exporter, owner_garage

router = APIRouter()


@router.get("/config")
def my_vehicle_config():
    return {
        "smtp_configured": settings.smtp_configured,
        "gemini_configured": settings.gemini_configured,
        "auth_required": True,
        "export_formats": ["pdf", "txt", "md", "json", "html"],
        "dispatch_channels": ["smtp_email", "gmail_web", "mailto", "whatsapp", "webhook"],
    }


@router.get("/vehicles", response_model=list[OwnerVehicleOut])
def list_vehicles(auth: Annotated[AuthContext, Depends(get_current_auth)]):
    session = get_session_factory()()
    try:
        return owner_garage.list_vehicles(session, user_id=auth.user_id)
    finally:
        session.close()


@router.post("/vehicles", response_model=OwnerVehicleOut, status_code=201)
def create_vehicle(req: OwnerVehicleCreate, auth: Annotated[AuthContext, Depends(get_current_auth)]):
    session = get_session_factory()()
    try:
        return owner_garage.create_vehicle(session, req.model_dump(), user_id=auth.user_id)
    finally:
        session.close()


@router.patch("/vehicles/{vehicle_id}", response_model=OwnerVehicleOut)
def update_vehicle(
    vehicle_id: int,
    req: OwnerVehicleUpdate,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
):
    session = get_session_factory()()
    try:
        updated = owner_garage.update_vehicle(
            session,
            vehicle_id,
            req.model_dump(exclude_unset=True),
            user_id=auth.user_id,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Owner vehicle '{vehicle_id}' not found")
        return updated
    finally:
        session.close()


@router.delete("/vehicles/{vehicle_id}")
def delete_vehicle(vehicle_id: int, auth: Annotated[AuthContext, Depends(get_current_auth)]):
    session = get_session_factory()()
    try:
        if not owner_garage.delete_vehicle(session, vehicle_id, user_id=auth.user_id):
            raise HTTPException(status_code=404, detail=f"Owner vehicle '{vehicle_id}' not found")
        return {"deleted": True, "id": vehicle_id}
    finally:
        session.close()


@router.get("/vehicles/{vehicle_id}/issues", response_model=list[VehicleIssueOut])
def list_vehicle_issues(vehicle_id: int, auth: Annotated[AuthContext, Depends(get_current_auth)]):
    session = get_session_factory()()
    try:
        if owner_garage.get_vehicle_row(session, vehicle_id, user_id=auth.user_id) is None:
            raise HTTPException(status_code=404, detail=f"Owner vehicle '{vehicle_id}' not found")
        return owner_garage.list_issues(session, vehicle_id=vehicle_id, user_id=auth.user_id)
    finally:
        session.close()


@router.post("/vehicles/{vehicle_id}/issues", response_model=VehicleIssueOut, status_code=201)
def create_vehicle_issue(
    vehicle_id: int,
    req: VehicleIssueCreate,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
):
    session = get_session_factory()()
    try:
        created = owner_garage.create_issue(session, vehicle_id, req.model_dump(), user_id=auth.user_id)
        if created is None:
            raise HTTPException(status_code=404, detail=f"Owner vehicle '{vehicle_id}' not found")
        return created
    finally:
        session.close()


@router.patch("/issues/{issue_id}", response_model=VehicleIssueOut)
def update_issue(
    issue_id: int,
    req: VehicleIssueUpdate,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
):
    session = get_session_factory()()
    try:
        updated = owner_garage.update_issue(
            session,
            issue_id,
            req.model_dump(exclude_unset=True),
            user_id=auth.user_id,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Issue '{issue_id}' not found")
        return updated
    finally:
        session.close()


@router.delete("/issues/{issue_id}")
def delete_issue(issue_id: int, auth: Annotated[AuthContext, Depends(get_current_auth)]):
    session = get_session_factory()()
    try:
        if not owner_garage.delete_issue(session, issue_id, user_id=auth.user_id):
            raise HTTPException(status_code=404, detail=f"Issue '{issue_id}' not found")
        return {"deleted": True, "id": issue_id}
    finally:
        session.close()


@router.post("/issues/{issue_id}/attachments", response_model=IssueAttachmentOut, status_code=201)
async def upload_issue_attachment(
    issue_id: int,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    file: UploadFile = File(...),
    caption: str = Form(default=""),
):
    raw_bytes = await file.read()
    session = get_session_factory()()
    try:
        return owner_garage.add_attachment(
            session,
            issue_id=issue_id,
            original_filename=file.filename or "upload.bin",
            content_type=file.content_type or "application/octet-stream",
            raw_bytes=raw_bytes,
            caption=caption.strip() or None,
            user_id=auth.user_id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    finally:
        session.close()


@router.get("/attachments/{attachment_id}")
def download_attachment(
    attachment_id: int,
    auth: Annotated[AuthContext, Depends(get_current_auth_or_cookie)],
):
    session = get_session_factory()()
    try:
        att = owner_garage.get_attachment_row(session, attachment_id, user_id=auth.user_id)
        if att is None:
            raise HTTPException(status_code=404, detail=f"Attachment '{attachment_id}' not found")
        path = Path(att.stored_path).resolve()
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Stored attachment file is missing on disk")
        return FileResponse(
            path,
            media_type=att.content_type,
            filename=att.original_filename,
            headers={"X-Content-Type-Options": "nosniff"},
        )
    finally:
        session.close()


@router.get("/issues/{issue_id}/export")
def export_issue_report(
    issue_id: int,
    auth: Annotated[AuthContext, Depends(get_current_auth_or_cookie)],
    format: Annotated[Literal["pdf", "txt", "md", "json", "html"], Query()] = "pdf",
    inline: Annotated[bool, Query()] = False,
):
    session = get_session_factory()()
    try:
        issue = owner_garage.get_issue_row(session, issue_id, user_id=auth.user_id)
        if issue is None or issue.vehicle is None:
            raise HTTPException(status_code=404, detail=f"Issue '{issue_id}' not found")
        vehicle = issue.vehicle

        disp_type = "inline" if inline else "attachment"
        base_name = f"ev_pal_issue_{issue.id}"

        if format == "pdf":
            pdf_bytes = issue_exporter.export_as_pdf(vehicle, issue)
            return Response(
                content=pdf_bytes,
                media_type="application/pdf",
                headers={
                    "Content-Disposition": f'{disp_type}; filename="{base_name}.pdf"',
                    "X-Content-Type-Options": "nosniff",
                },
            )
        if format == "txt":
            return Response(
                content=issue_exporter.export_as_text(vehicle, issue),
                media_type="text/plain; charset=utf-8",
                headers={
                    "Content-Disposition": f'{disp_type}; filename="{base_name}.txt"',
                    "X-Content-Type-Options": "nosniff",
                },
            )
        if format == "md":
            return Response(
                content=issue_exporter.export_as_markdown(vehicle, issue),
                media_type="text/markdown; charset=utf-8",
                headers={
                    "Content-Disposition": f'{disp_type}; filename="{base_name}.md"',
                    "X-Content-Type-Options": "nosniff",
                },
            )
        if format == "json":
            return Response(
                content=issue_exporter.export_as_json(vehicle, issue),
                media_type="application/json; charset=utf-8",
                headers={
                    "Content-Disposition": f'{disp_type}; filename="{base_name}.json"',
                    "X-Content-Type-Options": "nosniff",
                },
            )
        # format == "html"
        return Response(
            content=issue_exporter.export_as_html(vehicle, issue),
            media_type="text/html; charset=utf-8",
            headers={
                "Content-Disposition": f'{disp_type}; filename="{base_name}.html"',
                "X-Content-Type-Options": "nosniff",
            },
        )
    finally:
        session.close()


@router.post("/issues/{issue_id}/draft-message", response_model=DraftIssueMessageResponse)
def draft_issue_message(
    issue_id: int,
    req: DraftIssueMessageRequest,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
):
    session = get_session_factory()()
    try:
        issue = owner_garage.get_issue_row(session, issue_id, user_id=auth.user_id)
        if issue is None or issue.vehicle is None:
            raise HTTPException(status_code=404, detail=f"Issue '{issue_id}' not found")
        return issue_dispatcher.draft_service_message(
            issue.vehicle,
            issue,
            recipient_name=req.recipient_name,
            custom_note=req.custom_note,
            use_ai=req.use_ai,
        )
    finally:
        session.close()


@router.post("/issues/{issue_id}/dispatch", response_model=DispatchIssueResponse)
def dispatch_issue(
    issue_id: int,
    req: DispatchIssueRequest,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
):
    session = get_session_factory()()
    try:
        return issue_dispatcher.dispatch_issue_report(
            session,
            issue_id=issue_id,
            channel=req.channel,
            recipient_contact=req.recipient_contact,
            recipient_name=req.recipient_name,
            subject=req.subject,
            message_body=req.message_body,
            custom_note=req.custom_note,
            use_ai_draft_if_empty=req.use_ai_draft_if_empty,
            user_id=auth.user_id,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    finally:
        session.close()
