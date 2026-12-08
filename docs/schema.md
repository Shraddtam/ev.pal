# EV Pal database schema

The schema is implemented in `backend/app/db/models.py`, migrated with
Alembic, and supports SQLite for development or PostgreSQL via
`DATABASE_URL`. Existing seed content is imported with `source_type=demo`
and `verified=false`; official ingestion is intentionally a later task.

```mermaid
erDiagram
  MANUFACTURERS ||--o{ VEHICLE_MODELS : produces
  VEHICLE_MODELS ||--o{ VARIANTS : has
  VARIANTS ||--|| VARIANT_SPECS : describes
  SOURCES ||--o{ VARIANTS : price_source
  VARIANTS ||--o{ FIELD_PROVENANCE : traces
  SOURCES ||--o{ FIELD_PROVENANCE : supports
  SOURCES ||--o{ STATE_POLICIES : supports
  SOURCES ||--o{ POLICY_DOCUMENTS : supports
  POLICY_DOCUMENTS ||--o{ POLICY_CHUNKS : contains
  SOURCES ||--o{ CHARGERS : supports
  SOURCES ||--o{ TCO_ASSUMPTIONS : supports
  USERS ||--o{ SAVED_SCENARIOS : saves
  LLM_CALLS }o--|| USERS : "optional future actor"
  SOURCES ||--o{ AUDIT_LOG : supports
  INGESTION_RUNS ||--o{ AUDIT_LOG : "records changes"
```

## Core traceability

- `sources` records source URL, type, publisher, fetch time, and checksum.
- `field_provenance` connects each variant field to a source, verification
  status, and last-check date.
- `variants.price_source_id` independently traces the displayed price.
- `audit_log` records data changes without storing user secrets.
- `llm_calls` stores only operational metadata—never a prompt or response.

## Commands

```powershell
cd backend
venv\Scripts\Activate.ps1
alembic upgrade head
python scripts\seed_db.py
```

For PostgreSQL, provide a SQLAlchemy 2.0 `DATABASE_URL` before running the
same commands. The application startup also creates/seeds the local SQLite
database for first-run development convenience; deployments should use the
Alembic command explicitly.
