# EV Pal Database Architecture & Security Design

## 1. Database Choice: Relational SQL (PostgreSQL 16 + SQLite WAL Dev)

EV Pal uses a **normalized relational (3NF) SQL schema** via SQLAlchemy 2.0 + Alembic migrations rather than a document/NoSQL store:

| Criterion | Why Relational SQL Fits EV Pal |
| --- | --- |
| **Strict Referential Integrity** | Foreign keys with explicit `ON DELETE CASCADE` / `RESTRICT` / `SET NULL` enforce integrity across OEM provenance (`Manufacturer → VehicleModel → Variant → VariantSpec → FieldProvenance ← Source`), RAG chunks (`PolicyDocument → PolicyChunk`), and private owner data (`User → OwnerVehicle → VehicleIssue → VehicleIssueAttachment / VehicleIssueDispatch`). |
| **Multi-Tenant Isolation & Auth** | Transactional session revocation, refresh-token reuse detection (`user_sessions`), account lockout counters (`users`), and strict `user_id` ownership joins prevent IDOR leaks. |
| **Hybrid Flexibility** | Structured numeric specs stay strongly typed with `CHECK` constraints (`price >= 0`, `battery_kwh > 0`, `0 <= safety_stars <= 5`), while flexible calculator snapshots (`saved_scenarios.inputs_json`, `security_events.details_json`) use native `JSON` columns (`JSONB`-compatible in PostgreSQL). |
| **Zero-Friction Dev → Production Path** | **SQLite** (hardened with `PRAGMA foreign_keys=ON`, `journal_mode=WAL`, `busy_timeout=5000`) runs out of the box locally; **PostgreSQL 16** (`docker-compose.yml`) enables production pooling (`pool_size=10`, `max_overflow=20`) with a single `DATABASE_URL` switch. |

### Switching to PostgreSQL 16
```bash
docker compose up -d
# In .env:
# DATABASE_URL=postgresql+psycopg://evpal:evpal_dev_password@127.0.0.1:5432/evpal
cd backend
alembic upgrade head
```

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ user_sessions : "has active/revoked"
    users ||--o{ security_events : "audits"
    users ||--o{ owner_vehicles : "owns"
    users ||--o{ saved_scenarios : "saves"

    owner_vehicles ||--o{ vehicle_issues : "logs"
    owner_vehicles ||--o{ vehicle_maintenance_logs : "tracks service"
    vehicle_issues ||--o{ vehicle_issue_attachments : "attaches photos/files"
    vehicle_issues ||--o{ vehicle_issue_dispatches : "dispatches reports"

    manufacturers ||--o{ vehicle_models : "builds"
    vehicle_models ||--o{ variants : "offers"
    variants ||--|| variant_specs : "has specs"
    variants ||--o{ field_provenance : "verifies"
    sources ||--o{ field_provenance : "cites"
    sources ||--o{ state_policies : "cites"
    sources ||--o{ policy_documents : "cites"
    sources ||--o{ chargers : "cites"
    sources ||--o{ tco_assumptions : "cites"
    policy_documents ||--o{ policy_chunks : "splits into RAG chunks"
```

---

## 3. Domain Table Summary (21 Normalized Tables)

1. **Identity & Security Domain**
   - `users`: Normalized unique `email`, privacy-safe `email_hash`, `scrypt` `password_hash`, `role` (`user`/`admin`), `is_active`, `failed_login_attempts`, `locked_until`, `last_login_at`.
   - `user_sessions`: UUID session IDs (`sid`), SHA-256 `refresh_token_hash` (raw tokens never stored), `ip_address`, `user_agent`, `expires_at`, `revoked_at`.
   - `security_events`: Immutable audit log (`signup`, `login_success`, `login_failed`, `account_locked`, `token_refreshed`, `refresh_token_reuse_detected`, `password_changed`, `logout`, `logout_all`, `session_revoked`).
2. **Owner Garage & Personal Workspace Domain**
   - `owner_vehicles`: User-owned EV profiles (`user_id` FK), VIN, registration, odometer, battery/range, warranty, insurance, preferred service center.
   - `vehicle_maintenance_logs`: Scheduled/completed service history, costs, and next-due date/km reminders.
   - `vehicle_issues`: Diagnostic problem entries (`category`, `severity`, `status`, symptoms, warning lights).
   - `vehicle_issue_attachments`: Validated photos/logs stored under `data/owner_uploads/` with size & magic-byte checks.
   - `vehicle_issue_dispatches`: Delivery audit history (`smtp_email`, `gmail_web`, `mailto`, `whatsapp`, `webhook`).
   - `saved_scenarios`: User-scoped calculator snapshots across TCO, SOH, Range, Recommender, and Policy.
3. **Catalog, Provenance & Reference Domain**
   - `manufacturers`, `vehicle_models`, `variants`, `variant_specs`, `sources`, `field_provenance`, `state_policies`, `policy_documents`, `policy_chunks`, `chargers`, `tco_assumptions`.
4. **ML & Operations Domain**
   - `soh_models`, `llm_calls`, `ingestion_runs`, `audit_log`.

---

## 4. Security Controls Summary

- **Password Storage**: Salted `hashlib.scrypt` (`N=16384, r=8, p=1, dklen=32`), constant-time `hmac.compare_digest`, timing-safe dummy verification on unknown emails, and password complexity rules.
- **Session & Token Security**: Short-lived HS256 JWT access tokens kept strictly in JS memory (never `localStorage`) + rotating `HttpOnly`, `SameSite=Lax` refresh cookies + automatic reuse detection that revokes all user sessions if a rotated token is replayed.
- **Brute-Force & Rate Limiting**: Per-account lockout (5 failed logins → 15-minute lock, HTTP 423) + per-IP sliding-window rate limiter on `/auth/*`, `/agent/*`, `/chat/*`, and general API routes (HTTP 429 + `Retry-After`).
- **Tenant Isolation (IDOR Prevention)**: `/my-vehicle/*`, `/scenarios/*`, and personal AI Agent tools strictly filter by authenticated `user_id`.
- **Upload, Webhook & Header Hardening**: Magic-byte file validation (PNG/JPEG/GIF/WebP/PDF/text), path-traversal guards, outbound webhook SSRF blocking (loopback, RFC1918, cloud metadata), strict CORS allowlist, and OWASP HTTP security headers (`nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `CSP`, `Cache-Control: no-store` on `/auth/*`).
