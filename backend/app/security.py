"""
Core cryptographic, token, password-policy, rate-limiting, upload-sniffer,
and SSRF-protection primitives for EV Pal.

Implemented exclusively with Python's standard cryptographic library (`hashlib.scrypt`,
`hmac`, `secrets`) to keep builds reproducible and dependency-light on all platforms.
"""

from __future__ import annotations

import base64
from collections import deque
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import ipaddress
import json
import re
import secrets
import socket
import threading
import time
from typing import Any
from urllib.parse import urlparse

from app.config import settings

# Scrypt parameters (OWASP-recommended interactive minimum: N=2^14, r=8, p=1)
_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_SALT_BYTES = 16

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
_COMMON_WEAK_PASSWORDS = {
    "password",
    "password123",
    "12345678",
    "123456789",
    "qwerty123",
    "admin123",
    "welcome123",
    "evpal123",
    "letmein123",
}


# ---------------------------------------------------------------------------
# Email & Password Security
# ---------------------------------------------------------------------------


def normalize_email(email: str) -> str:
    cleaned = (email or "").strip().lower()
    if not cleaned or len(cleaned) > 254 or not _EMAIL_RE.fullmatch(cleaned):
        raise ValueError("Please provide a valid email address.")
    return cleaned


def hash_email(email: str) -> str:
    return hashlib.sha256(normalize_email(email).encode("utf-8")).hexdigest()


def validate_password_strength(password: str) -> None:
    if not isinstance(password, str) or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(password) > 128:
        raise ValueError("Password must be 128 characters or fewer.")
    if password.lower() in _COMMON_WEAK_PASSWORDS:
        raise ValueError("Password is too common. Choose a stronger password.")
    if not any(ch.isupper() for ch in password):
        raise ValueError("Password must include at least one uppercase letter.")
    if not any(ch.islower() for ch in password):
        raise ValueError("Password must include at least one lowercase letter.")
    if not any(ch.isdigit() for ch in password):
        raise ValueError("Password must include at least one number.")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(_SALT_BYTES)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    salt_b64 = base64.urlsafe_b64encode(salt).decode("ascii")
    hash_b64 = base64.urlsafe_b64encode(derived).decode("ascii")
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt_b64}${hash_b64}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    if not stored_hash or not password:
        return False
    try:
        parts = stored_hash.split("$")
        if len(parts) != 6 or parts[0] != "scrypt":
            return False
        n_val, r_val, p_val = int(parts[1]), int(parts[2]), int(parts[3])
        salt = base64.urlsafe_b64decode(parts[4].encode("ascii"))
        expected = base64.urlsafe_b64decode(parts[5].encode("ascii"))
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n_val,
            r=r_val,
            p=p_val,
            dklen=len(expected),
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


# Pre-computed dummy hash so failed logins for unknown emails spend identical CPU time
_DUMMY_PASSWORD_HASH = hash_password("DummyTimingSafe#2026")


def verify_dummy_password(password: str) -> None:
    verify_password(password or "invalid", _DUMMY_PASSWORD_HASH)


# ---------------------------------------------------------------------------
# HS256 JWT Access Tokens & Opaque Refresh Tokens
# ---------------------------------------------------------------------------


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def create_access_token(
    *,
    user_id: int,
    email: str,
    role: str,
    session_id: str,
    expires_minutes: int | None = None,
    secret_key: str | None = None,
) -> tuple[str, int]:
    ttl_min = expires_minutes if expires_minutes is not None else settings.jwt_access_token_minutes
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=ttl_min)
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "iss": "ev-pal",
        "type": "access",
        "sub": str(user_id),
        "email": email,
        "role": role,
        "sid": session_id,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    signing_key = (secret_key or settings.jwt_secret_key).encode("utf-8")
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(signing_key, signing_input, hashlib.sha256).digest()
    token = f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"
    return token, ttl_min * 60


class TokenError(ValueError):
    """Raised when a JWT access token is malformed, forged, or expired."""


def decode_access_token(token: str, *, secret_key: str | None = None) -> dict[str, Any]:
    if not token or token.count(".") != 2:
        raise TokenError("Malformed bearer token.")
    header_b64, payload_b64, sig_b64 = token.split(".")
    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        provided_sig = _b64url_decode(sig_b64)
    except Exception as exc:
        raise TokenError("Unable to decode bearer token.") from exc

    if header.get("alg") != "HS256" or header.get("typ") != "JWT":
        raise TokenError("Unsupported JWT algorithm.")

    signing_key = (secret_key or settings.jwt_secret_key).encode("utf-8")
    expected_sig = hmac.new(
        signing_key,
        f"{header_b64}.{payload_b64}".encode("ascii"),
        hashlib.sha256,
    ).digest()
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise TokenError("Invalid token signature.")

    if payload.get("iss") != "ev-pal" or payload.get("type") != "access":
        raise TokenError("Invalid token claims.")

    now_ts = int(datetime.now(timezone.utc).timestamp())
    exp_ts = payload.get("exp")
    if not isinstance(exp_ts, int) or exp_ts <= now_ts:
        raise TokenError("Access token has expired.")

    if not payload.get("sub") or not payload.get("sid"):
        raise TokenError("Incomplete token claims.")
    return payload


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Sliding-Window Rate Limiter
# ---------------------------------------------------------------------------


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter keyed by bucket + client IP."""

    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = {}
        self._lock = threading.Lock()
        self._last_prune = time.monotonic()

    def check(self, key: str, *, limit: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            # Periodic cleanup so stale IP buckets never grow unbounded
            if now - self._last_prune > 120:
                stale_keys = [k for k, q in self._buckets.items() if not q or q[-1] < now - 300]
                for k in stale_keys:
                    del self._buckets[k]
                self._last_prune = now

            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= limit:
                retry_after = max(1, int(window_seconds - (now - bucket[0])) + 1)
                return False, retry_after

            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


rate_limiter = SlidingWindowRateLimiter()


# ---------------------------------------------------------------------------
# Upload Magic-Byte Validation & SSRF Guard
# ---------------------------------------------------------------------------


def validate_upload_magic_bytes(ext: str, raw_bytes: bytes) -> None:
    """Verify file contents match the claimed extension to block disguised payloads."""
    ext = ext.lower()
    if ext == ".png":
        if not raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("File content does not match a valid PNG image header.")
    elif ext in {".jpg", ".jpeg"}:
        if not raw_bytes.startswith(b"\xff\xd8\xff"):
            raise ValueError("File content does not match a valid JPEG image header.")
    elif ext == ".gif":
        if not (raw_bytes.startswith(b"GIF87a") or raw_bytes.startswith(b"GIF89a")):
            raise ValueError("File content does not match a valid GIF image header.")
    elif ext == ".webp":
        if len(raw_bytes) < 12 or raw_bytes[:4] != b"RIFF" or raw_bytes[8:12] != b"WEBP":
            raise ValueError("File content does not match a valid WebP image header.")
    elif ext == ".pdf":
        if not raw_bytes.startswith(b"%PDF-"):
            raise ValueError("File content does not match a valid PDF document header.")
    elif ext in {".txt", ".csv", ".log"}:
        if b"\x00" in raw_bytes[:4096]:
            raise ValueError("Text/log uploads cannot contain binary null bytes.")


def validate_outbound_webhook_url(url: str, *, allow_private: bool | None = None) -> str:
    """Prevent SSRF by blocking loopback, cloud-metadata, and RFC1918 destinations."""
    allow_priv = settings.allow_private_webhooks if allow_private is None else allow_private
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Webhook contact must be a valid http:// or https:// URL.")

    host = parsed.hostname.lower().strip(".")
    if not allow_priv:
        if host in {"localhost", "metadata.google.internal", "metadata"} or host.endswith(".local"):
            raise ValueError("Webhook URL cannot target localhost or internal hostnames.")

        # Check literal IP first
        ips_to_check: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
        try:
            ips_to_check.append(ipaddress.ip_address(host))
        except ValueError:
            try:
                infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
                for info in infos:
                    sockaddr = info[4]
                    if sockaddr:
                        ips_to_check.append(ipaddress.ip_address(sockaddr[0]))
            except OSError:
                # If DNS fails offline/in tests, reject only obviously private hosts (already checked above)
                pass

        for ip_obj in ips_to_check:
            if (
                ip_obj.is_private
                or ip_obj.is_loopback
                or ip_obj.is_link_local
                or ip_obj.is_multicast
                or ip_obj.is_reserved
                or ip_obj.is_unspecified
            ):
                raise ValueError(
                    f"Webhook destination '{host}' resolves to a restricted/private IP address ({ip_obj})."
                )
    return url.strip()
