"""
AI-assisted drafting & multi-channel dispatch of Vehicle Issue reports.

Supports:
- `smtp_email`: Direct backend SMTP email sending with PDF report + uploaded
  photos/files attached (falls back cleanly to `mailto` + `gmail_web` links if
  SMTP credentials are not configured in `.env`).
- `mailto`: Ready-to-open `mailto:` URI for the user's default mail client.
- `gmail_web`: Ready-to-open Gmail compose link.
- `whatsapp`: Ready-to-open `https://wa.me/...` link for service advisor phone/WhatsApp.
- `webhook`: Direct JSON + base64-PDF HTTP POST to a dealership/CRM/service webhook URL.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import re
import smtplib
from email.message import EmailMessage
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import OwnerVehicle, VehicleIssue, VehicleIssueDispatch
from app.observability import log_event
from app.security import validate_outbound_webhook_url
from app.services import issue_exporter, owner_garage


def _deterministic_draft(
    vehicle: OwnerVehicle,
    issue: VehicleIssue,
    *,
    recipient_name: str | None = None,
    custom_note: str | None = None,
) -> tuple[str, str]:
    reg = f" ({vehicle.registration_number})" if vehicle.registration_number else ""
    subject = f"[Service Request] {vehicle.make} {vehicle.model}{reg} — {issue.title} [{issue.severity.upper()}]"
    greeting = f"Hello {recipient_name}," if recipient_name else (
        f"Hello {vehicle.service_center_name} Service Team," if vehicle.service_center_name else "Hello Service Team,"
    )
    lines = [
        greeting,
        "",
        f"I am reporting a {issue.severity}-severity {issue.category.replace('_', ' ')} issue on my {vehicle.make} {vehicle.model}{reg} and requesting an inspection/service appointment.",
        "",
        "Vehicle Details:",
        f"- Make & Model: {vehicle.make} {vehicle.model}" + (f" ({vehicle.variant_name})" if vehicle.variant_name else ""),
        f"- Registration / VIN: {vehicle.registration_number or 'N/A'} / {vehicle.vin or 'N/A'}",
        f"- Current Odometer: {vehicle.odometer_km:,.0f} km",
        f"- Warranty Expiry: {vehicle.warranty_expiry_date.isoformat() if vehicle.warranty_expiry_date else 'N/A'}",
        "",
        f"Issue Summary (#{issue.id} — {issue.title}):",
        f"- Occurred On: {issue.occurred_at.isoformat() if issue.occurred_at else 'Recent'} at {f'{issue.odometer_km:,.0f} km' if issue.odometer_km is not None else f'{vehicle.odometer_km:,.0f} km'}",
        f"- Dashboard Warning Lights: {issue.warning_lights or 'None reported'}",
        f"- Symptoms: {issue.symptoms.strip()}",
    ]
    if issue.environment_notes:
        lines.append(f"- Context / Conditions: {issue.environment_notes.strip()}")
    if issue.attachments:
        names = ", ".join(a.original_filename for a in issue.attachments)
        lines.append(f"- Attached Evidence ({len(issue.attachments)} file(s)): {names}")
    if custom_note:
        lines.extend(["", f"Additional Owner Note: {custom_note.strip()}"])
    lines.extend(["", "Please let me know the earliest available diagnostic slot.", "", "Regards,", "EV Owner (via EV Pal)"])
    return subject, "\n".join(lines)


def draft_service_message(
    vehicle: OwnerVehicle,
    issue: VehicleIssue,
    *,
    recipient_name: str | None = None,
    custom_note: str | None = None,
    use_ai: bool = True,
) -> dict[str, str]:
    subject, fallback_body = _deterministic_draft(
        vehicle, issue, recipient_name=recipient_name, custom_note=custom_note
    )
    if not use_ai or not settings.gemini_configured:
        return {"subject": subject, "body": fallback_body, "generated_by": "deterministic_template"}

    try:
        from app.services.llm_client import get_llm_client

        grounded = {
            "recipient_name": recipient_name or vehicle.service_center_name or "Service Team",
            "custom_note": custom_note,
            "vehicle": {
                "make": vehicle.make,
                "model": vehicle.model,
                "variant": vehicle.variant_name,
                "registration_number": vehicle.registration_number,
                "vin": vehicle.vin,
                "odometer_km": vehicle.odometer_km,
                "warranty_expiry_date": vehicle.warranty_expiry_date.isoformat() if vehicle.warranty_expiry_date else None,
            },
            "issue": {
                "id": issue.id,
                "title": issue.title,
                "category": issue.category,
                "severity": issue.severity,
                "occurred_at": issue.occurred_at.isoformat() if issue.occurred_at else None,
                "odometer_km": issue.odometer_km,
                "symptoms": issue.symptoms,
                "warning_lights": issue.warning_lights,
                "environment_notes": issue.environment_notes,
                "attachment_filenames": [a.original_filename for a in issue.attachments],
            },
        }
        system = (
            "You are EV Pal's service-communication assistant. Draft a clear, polite, professional "
            "service-center diagnostic request email body using ONLY the supplied vehicle and issue "
            "facts. Do not invent any facts, fault codes, or measurements not in the JSON. Return "
            "plain email body text only (no Subject: header)."
        )
        prompt = f"Draft a concise service request message from these grounded facts:\n{json.dumps(grounded, ensure_ascii=False)}"
        ai_body = get_llm_client().generate(prompt, system, purpose="service_issue_draft", tab="my_vehicle")
        if ai_body and str(ai_body).strip():
            return {"subject": subject, "body": str(ai_body).strip(), "generated_by": "gemini"}
    except Exception:
        pass
    return {"subject": subject, "body": fallback_body, "generated_by": "deterministic_template"}


def _build_mailto_and_gmail(email_to: str, subject: str, body: str) -> tuple[str, str]:
    mailto = f"mailto:{quote(email_to)}?subject={quote(subject)}&body={quote(body)}"
    gmail = f"https://mail.google.com/mail/?view=cm&fs=1&to={quote(email_to)}&su={quote(subject)}&body={quote(body)}"
    return mailto, gmail


def _normalize_whatsapp_phone(phone: str) -> str:
    digits = re.sub(r"\D+", "", phone or "")
    if len(digits) == 10:
        return f"91{digits}"
    return digits


def _send_via_smtp(
    *,
    to_email: str,
    subject: str,
    body: str,
    vehicle: OwnerVehicle,
    issue: VehicleIssue,
) -> None:
    msg = EmailMessage()
    sender = settings.smtp_from or settings.smtp_user or "noreply@evpal.local"
    msg["From"] = sender
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)

    pdf_bytes = issue_exporter.export_as_pdf(vehicle, issue)
    msg.add_attachment(
        pdf_bytes,
        maintype="application",
        subtype="pdf",
        filename=f"ev_pal_issue_{issue.id}_report.pdf",
    )

    for att in issue.attachments:
        p = Path(att.stored_path)
        if not p.is_file():
            continue
        ctype = att.content_type or mimetypes.guess_type(att.original_filename)[0] or "application/octet-stream"
        maintype, _, subtype = ctype.partition("/")
        msg.add_attachment(
            p.read_bytes(),
            maintype=maintype or "application",
            subtype=subtype or "octet-stream",
            filename=att.original_filename,
        )

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=12) as server:
        if settings.smtp_use_tls:
            server.starttls()
        if settings.smtp_user and settings.smtp_password:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)


def dispatch_issue_report(
    session: Session,
    *,
    issue_id: int,
    channel: str,
    recipient_contact: str,
    recipient_name: str | None = None,
    subject: str | None = None,
    message_body: str | None = None,
    custom_note: str | None = None,
    use_ai_draft_if_empty: bool = True,
    user_id: int | None = None,
) -> dict[str, Any]:
    issue = owner_garage.get_issue_row(session, issue_id, user_id=user_id)
    if issue is None or issue.vehicle is None:
        raise LookupError(f"Issue '{issue_id}' not found")
    vehicle = issue.vehicle

    if not subject or not message_body:
        draft = draft_service_message(
            vehicle,
            issue,
            recipient_name=recipient_name,
            custom_note=custom_note,
            use_ai=use_ai_draft_if_empty,
        )
        subject = subject or draft["subject"]
        message_body = message_body or draft["body"]

    action_url: str | None = None
    secondary_url: str | None = None
    smtp_sent = False
    status = "prepared"
    instructions = ""

    if channel == "smtp_email":
        mailto_url, gmail_url = _build_mailto_and_gmail(recipient_contact, subject, message_body)
        if settings.smtp_configured:
            try:
                _send_via_smtp(
                    to_email=recipient_contact,
                    subject=subject,
                    body=message_body,
                    vehicle=vehicle,
                    issue=issue,
                )
                smtp_sent = True
                status = "sent_smtp"
                instructions = (
                    f"Email sent directly via SMTP to {recipient_contact} with PDF report and "
                    f"{len(issue.attachments)} attachment(s)."
                )
            except Exception as exc:
                status = "smtp_failed_fallback"
                action_url = mailto_url
                secondary_url = gmail_url
                instructions = (
                    f"Direct SMTP failed ({exc}). Use the Email App or Gmail Web button below "
                    "and attach the downloaded PDF report."
                )
        else:
            status = "prepared_mailto_fallback"
            action_url = mailto_url
            secondary_url = gmail_url
            instructions = (
                "SMTP is not configured in .env; prepared 1-click Email App and Gmail Web compose links. "
                "Download the PDF report to attach photos directly, or configure SMTP_HOST in .env for direct backend mailing."
            )

    elif channel == "mailto":
        mailto_url, gmail_url = _build_mailto_and_gmail(recipient_contact, subject, message_body)
        action_url = mailto_url
        secondary_url = gmail_url
        instructions = "Prepared for your default Email client (and Gmail Web). Attach the exported PDF if sharing photos."

    elif channel == "gmail_web":
        mailto_url, gmail_url = _build_mailto_and_gmail(recipient_contact, subject, message_body)
        action_url = gmail_url
        secondary_url = mailto_url
        instructions = "Prepared Gmail Web compose link with pre-filled service request."

    elif channel == "whatsapp":
        digits = _normalize_whatsapp_phone(recipient_contact)
        if len(digits) < 8:
            raise ValueError("Provide a valid phone/WhatsApp number (at least 8–10 digits).")
        wa_text = f"*{subject}*\n\n{message_body}"
        action_url = f"https://wa.me/{digits}?text={quote(wa_text)}"
        instructions = "Prepared WhatsApp Web / App message link for the selected service contact."

    elif channel == "webhook":
        safe_url = validate_outbound_webhook_url(recipient_contact)
        pdf_b64 = base64.b64encode(issue_exporter.export_as_pdf(vehicle, issue)).decode("ascii")
        payload = {
            "subject": subject,
            "message_body": message_body,
            "report": json.loads(issue_exporter.export_as_json(vehicle, issue)),
            "pdf_report_base64": pdf_b64,
        }
        try:
            resp = requests.post(safe_url, json=payload, timeout=10)
            resp.raise_for_status()
            status = "sent_webhook"
            instructions = f"Dispatched JSON + PDF bundle to webhook (HTTP {resp.status_code})."
        except Exception as exc:
            status = "webhook_failed"
            instructions = f"Webhook POST failed: {exc}"
    else:
        raise ValueError(f"Unsupported dispatch channel '{channel}'")

    record = VehicleIssueDispatch(
        issue_id=issue.id,
        channel=channel,
        recipient_name=recipient_name,
        recipient_contact=recipient_contact,
        subject=subject,
        message_body=message_body,
        status=status,
        delivery_detail=instructions[:500],
    )
    session.add(record)
    if issue.status == "open" and status in {"sent_smtp", "sent_webhook", "prepared", "prepared_mailto_fallback"}:
        issue.status = "reported"
    session.commit()
    session.refresh(record)

    log_event(
        "audit",
        "vehicle_issue_dispatched",
        issue_id=issue.id,
        vehicle_id=vehicle.id,
        dispatch_channel=channel,
        status=status,
        smtp_sent=smtp_sent,
    )

    return {
        "dispatch": owner_garage._serialize_dispatch(record),
        "subject": subject,
        "message_body": message_body,
        "action_url": action_url,
        "secondary_url": secondary_url,
        "smtp_sent": smtp_sent,
        "instructions": instructions,
        "extra": {"smtp_configured": settings.smtp_configured},
    }
