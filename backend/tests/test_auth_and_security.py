from dataclasses import replace
import struct
import zlib

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

from app.db.database import _configure_sqlite_connection
from app.db.models import Base, OwnerVehicle, SavedScenario, User, UserSession
from app.db.repositories import SavedScenarioRepository
from app.security import (
    SlidingWindowRateLimiter,
    TokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    validate_outbound_webhook_url,
    validate_password_strength,
    validate_upload_magic_bytes,
    verify_password,
)
from app.services import auth_service, issue_dispatcher, owner_garage
from app.services.auth_service import AuthError


def _tiny_png() -> bytes:
    def chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\xff\x00\x00")
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


@pytest.fixture()
def isolated_auth_db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'auth_security.db'}", future=True)
    event.listen(engine, "connect", _configure_sqlite_connection)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    return engine, factory, tmp_path / "uploads"


def test_scrypt_password_hashing_and_policy():
    h1 = hash_password("StrongPass99")
    h2 = hash_password("StrongPass99")
    assert h1.startswith("scrypt$16384$8$1$")
    assert h1 != h2  # unique random salt per hash
    assert verify_password("StrongPass99", h1) is True
    assert verify_password("WrongPass99", h1) is False

    for bad in ["short1A", "alllowercase1", "ALLUPPERCASE1", "NoDigitsHere", "Password123"]:
        with pytest.raises(ValueError):
            validate_password_strength(bad)


def test_jwt_create_verify_and_tamper_rejection():
    token, expires_in = create_access_token(
        user_id=42,
        email="driver@evpal.in",
        role="user",
        session_id="sess-123",
        expires_minutes=15,
        secret_key="super-secret-signing-key-for-testing-only",
    )
    assert expires_in == 900
    claims = decode_access_token(token, secret_key="super-secret-signing-key-for-testing-only")
    assert claims["sub"] == "42"
    assert claims["sid"] == "sess-123"
    assert claims["role"] == "user"

    # Wrong signing key rejected
    with pytest.raises(TokenError):
        decode_access_token(token, secret_key="different-key")

    # Tampered payload rejected
    header, payload, sig = token.split(".")
    with pytest.raises(TokenError):
        decode_access_token(f"{header}.{payload[:-2]}AA.{sig}", secret_key="super-secret-signing-key-for-testing-only")

    # Expired token rejected
    expired, _ = create_access_token(
        user_id=42,
        email="driver@evpal.in",
        role="user",
        session_id="sess-123",
        expires_minutes=-1,
        secret_key="super-secret-signing-key-for-testing-only",
    )
    with pytest.raises(TokenError):
        decode_access_token(expired, secret_key="super-secret-signing-key-for-testing-only")


def test_signup_login_lockout_refresh_rotation_reuse_and_password_change(isolated_auth_db, monkeypatch):
    _engine, factory, _uploads = isolated_auth_db
    monkeypatch.setattr(
        auth_service,
        "settings",
        replace(auth_service.settings, max_failed_login_attempts=3, account_lockout_minutes=10),
    )
    session = factory()
    try:
        # 1. Signup
        signup_res, refresh_1 = auth_service.signup_user(
            session,
            email="Asha@Example.COM",
            password="SecureEVPassword1",
            full_name="Asha Rao",
            city="Pune",
            ip_address="127.0.0.1",
            user_agent="pytest-agent",
        )
        assert signup_res["user"]["email"] == "asha@example.com"
        assert signup_res["access_token"].count(".") == 2

        # Duplicate email rejected with 409
        with pytest.raises(AuthError) as dup_exc:
            auth_service.signup_user(
                session,
                email="asha@example.com",
                password="SecureEVPassword2",
                full_name="Duplicate",
            )
        assert dup_exc.value.status_code == 409

        # 2. Failed logins trigger account lockout on 3rd failure
        for attempt in range(2):
            with pytest.raises(AuthError) as fail_exc:
                auth_service.login_user(session, email="asha@example.com", password="WrongPassword1")
            assert fail_exc.value.status_code == 401

        with pytest.raises(AuthError) as lock_exc:
            auth_service.login_user(session, email="asha@example.com", password="WrongPassword1")
        assert lock_exc.value.status_code == 423

        # Even valid password blocked while locked
        with pytest.raises(AuthError) as still_locked:
            auth_service.login_user(session, email="asha@example.com", password="SecureEVPassword1")
        assert still_locked.value.status_code == 423

        # Unlock manually to test refresh rotation & reuse detection
        user = session.get(User, signup_res["user"]["id"])
        user.locked_until = None
        user.failed_login_attempts = 0
        session.commit()

        # 3. Refresh rotates token
        refreshed, refresh_2 = auth_service.refresh_session(
            session,
            raw_refresh_token=refresh_1,
            ip_address="127.0.0.1",
        )
        assert refresh_2 != refresh_1
        assert refreshed["session_id"] != signup_res["session_id"]

        # 4. Replaying old refresh_1 triggers reuse detection and revokes ALL sessions (including refresh_2)
        with pytest.raises(AuthError) as reuse_exc:
            auth_service.refresh_session(session, raw_refresh_token=refresh_1)
        assert reuse_exc.value.error_code == "TOKEN_REUSE_DETECTED"

        with pytest.raises(AuthError):
            auth_service.refresh_session(session, raw_refresh_token=refresh_2)

        # 5. Fresh login + second login + password change revokes other session
        login_a, _ = auth_service.login_user(session, email="asha@example.com", password="SecureEVPassword1")
        login_b, _ = auth_service.login_user(session, email="asha@example.com", password="SecureEVPassword1")
        revoked_count = auth_service.change_password(
            session,
            user=user,
            current_password="SecureEVPassword1",
            new_password="BrandNewPassword9",
            current_session_id=login_b["session_id"],
        )
        assert revoked_count >= 1
        assert session.get(UserSession, login_a["session_id"]).revoked_at is not None
        assert session.get(UserSession, login_b["session_id"]).revoked_at is None

        # Security audit log captured lifecycle events
        events = auth_service.list_security_events(session, user_id=user.id, limit=50)
        event_types = {e["event_type"] for e in events}
        assert {"signup", "login_failed", "account_locked", "token_refreshed", "refresh_token_reuse_detected", "password_changed"} <= event_types
    finally:
        session.close()


def test_multitenant_idor_isolation_and_claim_local_data(isolated_auth_db):
    engine, factory, uploads_dir = isolated_auth_db
    # Confirm SQLite foreign keys PRAGMA is enforced on connections
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1

    session = factory()
    try:
        # Legacy guest vehicle & scenario before login
        legacy_v = owner_garage.create_vehicle(
            session,
            {"make": "Tata", "model": "Tiago.ev", "vehicle_type": "car", "odometer_km": 5000},
            user_id=None,
        )
        repo = SavedScenarioRepository(session)
        legacy_s = repo.create(tab="tco", name="Guest TCO", inputs={"x": 1}, outputs={"y": 2}, user_id=None)

        user_a, _ = auth_service.signup_user(session, email="alice@evpal.in", password="AlicePassword1", full_name="Alice")
        user_b, _ = auth_service.signup_user(session, email="bob@evpal.in", password="BobPassword1", full_name="Bob")
        uid_a = user_a["user"]["id"]
        uid_b = user_b["user"]["id"]

        # Alice claims legacy local data
        claimed = auth_service.claim_unowned_local_data(session, user_id=uid_a)
        assert claimed == {"claimed_vehicles": 1, "claimed_scenarios": 1}

        # Alice sees her vehicle & scenario; Bob sees NONE of Alice's data (IDOR protection)
        assert len(owner_garage.list_vehicles(session, user_id=uid_a)) == 1
        assert owner_garage.list_vehicles(session, user_id=uid_b) == []
        assert owner_garage.update_vehicle(session, legacy_v["id"], {"odometer_km": 9999}, user_id=uid_b) is None
        assert owner_garage.delete_vehicle(session, legacy_v["id"], user_id=uid_b) is False

        iss = owner_garage.create_issue(
            session,
            legacy_v["id"],
            {"title": "AC noise", "category": "hvac_thermal", "severity": "low", "symptoms": "Rattling fan"},
            user_id=uid_a,
        )
        assert owner_garage.get_issue_row(session, iss["id"], user_id=uid_b) is None
        with pytest.raises(LookupError):
            issue_dispatcher.dispatch_issue_report(
                session,
                issue_id=iss["id"],
                channel="mailto",
                recipient_contact="svc@example.com",
                use_ai_draft_if_empty=False,
                user_id=uid_b,
            )

        att = owner_garage.add_attachment(
            session,
            issue_id=iss["id"],
            original_filename="valid.png",
            content_type="image/png",
            raw_bytes=_tiny_png(),
            uploads_root=uploads_dir,
            user_id=uid_a,
        )
        assert owner_garage.get_attachment_row(session, att["id"], user_id=uid_a) is not None
        assert owner_garage.get_attachment_row(session, att["id"], user_id=uid_b) is None

        # SavedScenario isolation
        assert len(repo.list_scenarios(user_id=uid_a)) == 1
        assert repo.list_scenarios(user_id=uid_b) == []
        assert repo.delete(legacy_s["id"], user_id=uid_b) is False
        assert repo.delete(legacy_s["id"], user_id=uid_a) is True
    finally:
        session.close()


def test_upload_magic_bytes_ssrf_guard_and_rate_limiter():
    # Magic bytes: valid PNG passes, disguised HTML/EXE fails
    validate_upload_magic_bytes(".png", _tiny_png())
    with pytest.raises(ValueError):
        validate_upload_magic_bytes(".png", b"<html><script>alert(1)</script></html>")
    with pytest.raises(ValueError):
        validate_upload_magic_bytes(".pdf", b"MZ\x90\x00fake-exe-renamed-to-pdf")
    with pytest.raises(ValueError):
        validate_upload_magic_bytes(".txt", b"normal\x00binary")

    # SSRF guard blocks loopback, metadata, RFC1918
    for blocked in [
        "http://127.0.0.1:8000/secret",
        "http://localhost/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal",
        "http://192.168.1.1/router",
        "ftp://example.com/file",
    ]:
        with pytest.raises(ValueError):
            validate_outbound_webhook_url(blocked, allow_private=False)

    # Public HTTPS webhook passes
    assert validate_outbound_webhook_url("https://hooks.example.com/ev-service", allow_private=False).startswith("https://")

    # Rate limiter enforces window
    limiter = SlidingWindowRateLimiter()
    assert limiter.check("auth:1.2.3.4", limit=2, window_seconds=60) == (True, 0)
    assert limiter.check("auth:1.2.3.4", limit=2, window_seconds=60) == (True, 0)
    allowed, retry_after = limiter.check("auth:1.2.3.4", limit=2, window_seconds=60)
    assert allowed is False
    assert retry_after >= 1
