from dataclasses import replace
import json
import struct
import zlib

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base
from app.routes import owner_vehicle as owner_route
from app.services import agent_tools, issue_dispatcher, issue_exporter, owner_garage


def _make_tiny_png() -> bytes:
    """Construct a valid 2x2 8-bit RGB PNG in pure Python stdlib."""
    def chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
    # 2 rows, each prefixed with filter byte 0 + 2 RGB pixels
    raw_pixels = b"\x00\xff\x00\x00\x00\xff\x00" + b"\x00\x00\x00\xff\xff\xff\x00"
    idat = zlib.compress(raw_pixels)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


@pytest.fixture()
def isolated_garage_db(monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'garage.db'}", future=True)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    uploads_dir = tmp_path / "uploads"
    monkeypatch.setattr(owner_route, "get_session_factory", lambda: factory)
    monkeypatch.setattr(agent_tools, "get_session_factory", lambda: factory)
    monkeypatch.setattr(owner_garage, "OWNER_UPLOADS_DIR", uploads_dir)
    return factory, uploads_dir


def test_owner_vehicle_crud_and_health_snapshot(isolated_garage_db):
    factory, _uploads = isolated_garage_db
    session = factory()
    try:
        created = owner_garage.create_vehicle(
            session,
            {
                "catalog_model_id": "tata-nexon-ev",
                "nickname": "Daily Nexon",
                "make": "Tata",
                "model": "Nexon.ev",
                "vehicle_type": "car",
                "registration_number": "MH-14-EV-4021",
                "odometer_km": 18500,
                "fast_charge_pct": 25,
                "climate_zone": "hot",
                "service_center_name": "Tata EV Service Pune",
                "service_center_email": "service@tatapune.example.com",
                "service_center_phone": "9876543210",
            },
        )
        assert created["id"] > 0
        assert created["battery_kwh"] == 45.0
        assert created["health_snapshot"]["estimated_soh_pct"] is not None
        assert created["health_snapshot"]["estimated_real_range_km"] > 0
        assert created["documents"]["manual_url"] is not None

        updated = owner_garage.update_vehicle(session, created["id"], {"odometer_km": 21000})
        assert updated["odometer_km"] == 21000

        listed = owner_garage.list_vehicles(session)
        assert len(listed) == 1
    finally:
        session.close()


def test_issue_logging_photo_attachments_and_all_export_formats(isolated_garage_db):
    factory, uploads_dir = isolated_garage_db
    session = factory()
    try:
        v = owner_garage.create_vehicle(
            session,
            {
                "make": "Ather",
                "model": "450X",
                "vehicle_type": "two_wheeler",
                "registration_number": "KA-01-EV-9001",
                "odometer_km": 6200,
                "battery_kwh": 3.7,
                "claimed_range_km": 161,
            },
        )
        iss = owner_garage.create_issue(
            session,
            v["id"],
            {
                "title": "Fast charger disconnects after 10 minutes",
                "category": "charging",
                "severity": "high",
                "odometer_km": 6250,
                "symptoms": "Ather Grid session terminates with amber blinking LED.",
                "warning_lights": "Charging fault banner",
                "environment_notes": "36C afternoon outdoor grid point",
            },
        )
        assert iss["id"] > 0

        png_bytes = _make_tiny_png()
        att_img = owner_garage.add_attachment(
            session,
            issue_id=iss["id"],
            original_filename="cluster_photo.png",
            content_type="image/png",
            raw_bytes=png_bytes,
            caption="Dashboard fault photo",
            uploads_root=uploads_dir,
        )
        assert att_img["is_image"] is True

        att_log = owner_garage.add_attachment(
            session,
            issue_id=iss["id"],
            original_filename="charge_session.txt",
            content_type="text/plain",
            raw_bytes=b"Session aborted: pilot signal drop",
            uploads_root=uploads_dir,
        )
        assert att_log["is_image"] is False

        with pytest.raises(ValueError):
            owner_garage.add_attachment(
                session,
                issue_id=iss["id"],
                original_filename="malware.exe",
                content_type="application/octet-stream",
                raw_bytes=b"bad",
                uploads_root=uploads_dir,
            )

        issue_row = owner_garage.get_issue_row(session, iss["id"])
        assert len(issue_row.attachments) == 2

        # Verify all 5 export formats (PDF with embedded PNG, TXT, MD, JSON, HTML)
        pdf_bytes = issue_exporter.export_as_pdf(issue_row.vehicle, issue_row)
        assert pdf_bytes.startswith(b"%PDF-1.4")
        assert b"/Subtype /Image" in pdf_bytes
        assert pdf_bytes.strip().endswith(b"%%EOF")

        txt = issue_exporter.export_as_text(issue_row.vehicle, issue_row)
        assert "KA-01-EV-9001" in txt and "cluster_photo.png" in txt

        md = issue_exporter.export_as_markdown(issue_row.vehicle, issue_row)
        assert "# EV Pal" in md and "Fast charger disconnects" in md

        js = json.loads(issue_exporter.export_as_json(issue_row.vehicle, issue_row))
        assert js["issue"]["severity"] == "high"
        assert len(js["attachments"]) == 2

        html_doc = issue_exporter.export_as_html(issue_row.vehicle, issue_row)
        assert "data:image/png;base64," in html_doc

        # Cleanup on delete removes files from disk
        assert owner_garage.delete_issue(session, iss["id"]) is True
        assert list(uploads_dir.rglob("*")) == []
    finally:
        session.close()


def test_dispatch_channels_smtp_and_agent_tools(isolated_garage_db, monkeypatch):
    factory, uploads_dir = isolated_garage_db
    session = factory()
    try:
        v = owner_garage.create_vehicle(
            session,
            {
                "make": "Tata",
                "model": "Nexon.ev",
                "vehicle_type": "car",
                "registration_number": "DL-01-EV-1111",
                "odometer_km": 14000,
                "service_center_name": "Delhi EV Workshop",
                "service_center_email": "workshop@delhi-ev.example.com",
                "service_center_phone": "9988776655",
            },
        )
        iss = owner_garage.create_issue(
            session,
            v["id"],
            {
                "title": "Cabin AC blowing warm air during DC charge",
                "category": "hvac_thermal",
                "severity": "medium",
                "symptoms": "Compressor shuts off while fast charging above 40C.",
            },
        )
        owner_garage.add_attachment(
            session,
            issue_id=iss["id"],
            original_filename="screen.png",
            content_type="image/png",
            raw_bytes=_make_tiny_png(),
            uploads_root=uploads_dir,
        )

        # 1. WhatsApp channel normalizes 10-digit Indian phone to 91...
        wa = issue_dispatcher.dispatch_issue_report(
            session,
            issue_id=iss["id"],
            channel="whatsapp",
            recipient_contact="9988776655",
            use_ai_draft_if_empty=False,
        )
        assert wa["action_url"].startswith("https://wa.me/919988776655?text=")

        # 2. SMTP channel when configured sends email with PDF + PNG attachments
        sent_messages = []

        class FakeSMTP:
            def __init__(self, host, port, timeout=12):
                self.host = host
                self.port = port

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def starttls(self):
                return None

            def login(self, user, pwd):
                return None

            def send_message(self, msg):
                sent_messages.append(msg)

        monkeypatch.setattr(
            issue_dispatcher,
            "settings",
            replace(
                issue_dispatcher.settings,
                smtp_host="smtp.example.com",
                smtp_port=587,
                smtp_user="bot@example.com",
                smtp_password="secret",
                smtp_from="bot@example.com",
            ),
        )
        monkeypatch.setattr(issue_dispatcher.smtplib, "SMTP", FakeSMTP)

        smtp_res = issue_dispatcher.dispatch_issue_report(
            session,
            issue_id=iss["id"],
            channel="smtp_email",
            recipient_contact="workshop@delhi-ev.example.com",
            use_ai_draft_if_empty=False,
        )
        assert smtp_res["smtp_sent"] is True
        assert smtp_res["dispatch"]["status"] == "sent_smtp"
        assert len(sent_messages) == 1
        attachments = list(sent_messages[0].iter_attachments())
        assert len(attachments) == 2  # PDF report + screen.png

        # 3. Agentic AI tools can inspect vehicles, list issues, and dispatch using vehicle's default service contact
        v_out, v_trace = agent_tools.execute_tool("list_my_vehicles", {})
        assert v_trace["ok"] is True and v_out["count"] == 1

        i_out, i_trace = agent_tools.execute_tool("list_my_vehicle_issues", {"vehicle_id": v["id"]})
        assert i_trace["ok"] is True and i_out["count"] == 1

        # HITL preview first (confirmed defaults to False)
        preview_out, preview_trace = agent_tools.execute_tool(
            "dispatch_vehicle_issue",
            {"issue_id": iss["id"], "channel": "gmail_web", "custom_note": "Please confirm slot"},
        )
        assert preview_trace["ok"] is True
        assert preview_out["status"] == "awaiting_confirmation"
        assert preview_out["recipient_contact"] == "workshop@delhi-ev.example.com"

        # Confirmed dispatch executes immediately
        d_out, d_trace = agent_tools.execute_tool(
            "dispatch_vehicle_issue",
            {"issue_id": iss["id"], "channel": "gmail_web", "custom_note": "Please confirm slot", "confirmed": True},
        )
        assert d_trace["ok"] is True
        assert d_out["recipient_contact"] == "workshop@delhi-ev.example.com"
        assert "mail.google.com" in d_out["action_url"]
    finally:
        session.close()
