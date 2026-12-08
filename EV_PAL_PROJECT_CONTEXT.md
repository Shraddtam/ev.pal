# EV Pal — Complete Project Context & Technical Reference (for Report Writing & AI Handoff)

> **Purpose of this document**: A complete, self-contained technical specification of the **EV Pal** project (`D:\4Y\EDI7\ev-pal-mvp\ev-pal`) covering architecture, design principles, exact tech stack versions, all 21 database tables, all API endpoints, mathematical/ML/RAG/Agentic AI formulations, security controls, frontend pages, datasets, and verified test/build results. Any AI assistant reading this file has full context to draft academic report chapters (Introduction, Literature Survey, SRS, System Design, Implementation, Results, Testing, Conclusion).

---

## 1. Project Overview & Core Design Principle

- **Project Name**: **EV Pal** — *Integrated EV Decision-Support & Ownership Platform for the Indian EV Market*
- **Target Users**:
  1. **Buyer Mode**: Prospective EV buyers in India comparing 4-wheelers and 2-wheelers, calculating Total Cost of Ownership (TCO) vs. petrol/diesel ICE vehicles, estimating real-world driving range, checking subsidy eligibility, finding public chargers, and ranking EVs by custom priorities.
  2. **Owner Mode**: Existing EV owners managing their personal vehicle garage (**My Vehicle**), tracking battery State-of-Health (SOH), logging diagnostic problems with photos/logs, exporting reports (photo-embedded PDF, TXT, MD, JSON, HTML), and dispatching service requests directly to service centers.
- **Core Architectural Invariant ("Computed, Not Hallucinated")**:
  - All quantitative figures — prices, subsidies, TCO, loan EMIs, break-even years, real-world range, battery SOH %, MCDM rankings, and Haversine charger distances — are **always computed by deterministic Python formulas or a trained scikit-learn ML model**, never invented by an LLM.
  - **Google Gemini** (`google-genai`) is restricted strictly to:
    1. Grounded contextual explanations (`/chat/explain`) over already-computed calculator JSON outputs.
    2. Grounded policy Q&A synthesis (`/policy/ask` when `synthesize=true`) citing only retrieved Markdown passages.
    3. Grounded service-request drafting (`/my-vehicle/issues/{id}/draft-message`) over logged vehicle/issue facts.
    4. Bounded multi-step **Agentic AI** tool calling (`/agent/query`) over 11 deterministic/ML backend tools.

---

## 2. Exact Technology Stack & Versions

### Backend (`backend/requirements.txt`)
- **Language**: Python 3.12–3.14 (CPython)
- **Web Framework**: `fastapi==0.141.1`, `uvicorn[standard]==0.53.0`
- **Validation & Env**: `pydantic==2.13.5`, `python-multipart==0.0.32`, `python-dotenv>=1.2.2`
- **ORM & Migrations**: `SQLAlchemy==2.0.46`, `alembic==1.18.4`
- **Databases**:
  - **SQLite 3** (default local dev: `ev_pal.db` with `PRAGMA foreign_keys=ON`, `journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=5000`).
  - **PostgreSQL 16** (production/multi-user option via `docker-compose.yml` image `postgres:16-alpine`, `pool_size=10`, `max_overflow=20`).
- **Machine Learning & Data**: `scikit-learn==1.9.1`, `pandas==3.0.6`, `numpy==2.5.3`, `joblib==1.6.0`, `PyYAML==6.0.3`
- **LLM SDK**: `google-genai>=1.0.0` (default model: `gemini-3.5-flash-lite`, fallback: `gemini-3.6-flash`)
- **Testing**: `pytest==9.1.1`

### Frontend (`frontend/package.json`)
- **Framework**: `react@^19.2.8`, `react-dom@^19.2.8`
- **Bundler**: `vite@^8.3.0`, `@vitejs/plugin-react@^6.1.1` (proxying `/api/*` → `http://127.0.0.1:8000` in `vite.config.js`)
- **Mapping**: `leaflet@^1.9.4` + native Google Maps JS API (`window.google.maps`) when `GOOGLE_MAPS_API_KEY` is configured
- **Linter**: `oxlint@^1.81.0`

---

## 3. Complete Repository Structure

```text
ev-pal/
├── .env.example                       # Environment variable template (Gemini, Maps, SMTP, Postgres, JWT/Security)
├── docker-compose.yml                 # PostgreSQL 16 Alpine service for production/multi-user deployment
├── backend/
│   ├── alembic/versions/
│   │   ├── 20261207_0001_initial.py
│   │   ├── 20261208_0002_owner_vehicles_and_issues.py
│   │   └── 20261208_0003_auth_security_and_schema_hardening.py
│   ├── app/
│   │   ├── main.py                    # FastAPI app, lifespan seeding, CORS allowlist, rate limiter, OWASP headers, /health, /ready, /metrics
│   │   ├── config.py                  # Settings dataclass, env loading, data paths, JWT dev secret loader
│   │   ├── security.py                # scrypt hashing, password policy, HS256 JWT, SlidingWindowRateLimiter, upload magic-byte sniffer, SSRF guard
│   │   ├── auth_deps.py               # Bearer JWT + active DB session verification, HttpOnly refresh cookie helpers, optional auth
│   │   ├── errors.py                  # Typed AppError hierarchy (LLMNotConfiguredError, LLMUnavailableError, etc.)
│   │   ├── observability.py           # Structured JSON/console logging across app/access/ml/llm/audit/error + X-Request-ID contextvar
│   │   ├── metrics.py                 # In-memory latency & request counters exposed at GET /metrics
│   │   ├── db/
│   │   │   ├── models.py              # 21 SQLAlchemy 2.0 ORM tables (3NF normalized)
│   │   │   ├── database.py            # Engine/session factory, SQLite WAL+FK PRAGMAs, Postgres pooling, schema bootstrap
│   │   │   ├── repositories.py        # VehicleRepository, TcoAssumptionRepository, PolicyRepository, SohModelRepository, LLMCallRepository, SavedScenarioRepository
│   │   │   └── seed.py                # Idempotent seeding of demo vehicles, TCO assumptions, policy chunks, chargers, SOH model metadata
│   │   ├── models/                    # Pydantic v2 schemas (auth, ev_model, tco, range, soh, policy, recommend, charger, scenario, owner_vehicle, agent, chat)
│   │   ├── routes/                    # FastAPI routers (auth, ev_models, tco, range, soh, policy, recommend, chargers, scenarios, owner_vehicle, agent, chat)
│   │   └── services/
│   │       ├── auth_service.py        # Signup, login, lockout, refresh token rotation, reuse detection, sessions, security_events, claim_local_data
│   │       ├── ev_catalog.py          # DB-backed EV catalog query + filtering + category counts
│   │       ├── ev_documents.py        # Official OEM spec, brochure, manual, and policy portal links (33 brands)
│   │       ├── tco_calculator.py      # Deterministic TCO, subsidies, EMI, declining insurance, resale, ICE break-even, sensitivity
│   │       ├── range_estimator.py     # Deterministic 8-factor physics-proxy real-world range estimator
│   │       ├── soh_estimator.py       # Loads ml/soh_model.joblib; predicts SOH % with out-of-range warnings
│   │       ├── recommend.py           # MCDM min-max normalized weighted-sum EV recommender
│   │       ├── policy_eligibility.py  # Rule-based central/state EV subsidy eligibility evaluator
│   │       ├── policy_rag.py          # Heading-aware Markdown chunker + dual Word/Char TF-IDF + RRF + optional Gemini cited synthesis
│   │       ├── chargers_service.py    # Google Places (New) + OpenChargeMap + 3-mirror OSM Overpass + 5-min TTL cache + Haversine + Nominatim geocode
│   │       ├── owner_garage.py        # User-scoped OwnerVehicle & VehicleIssue CRUD, health snapshots, validated file attachments
│   │       ├── issue_exporter.py      # Pure-Python PDF 1.4 generator (embeds JPEG/PNG photos!) + TXT, MD, JSON, printable HTML exporters
│   │       ├── issue_dispatcher.py    # Grounded AI service message drafter + 5-channel dispatch (smtp_email, gmail_web, mailto, whatsapp, webhook)
│   │       ├── agent_tools.py         # 11 deterministic/ML tools callable by the Agentic AI orchestrator
│   │       ├── agent_orchestrator.py  # Bounded multi-step Gemini function-calling loop (max_steps=5)
│   │       └── llm_client.py          # Provider-neutral Gemini client with retries, fallback model, and llm_calls DB telemetry
│   ├── scripts/
│   │   └── ingest_official_vehicles.py # Validated official India EV ingestion CLI with field-level provenance, staleness & duplicate checks
│   └── tests/                         # 12 pytest modules (88 passing tests total)
├── data/
│   ├── official_vehicles_india.json   # 68 verified India-market EVs (38 4-wheelers, 30 2-wheelers) across 33 OEMs
│   ├── ev_models.json                 # Legacy 5-vehicle MVP seed catalog (1 demo record hyundai-kona-electric retained)
│   ├── tco_assumptions.json           # State subsidies, electricity tariffs, loan/insurance/depreciation defaults
│   ├── chargers_india.json            # Local illustrative fallback stations across Indian cities
│   └── policy_corpus/                 # 7 Markdown policy documents with YAML frontmatter
├── ml/
│   ├── generate_synthetic_data.py     # Generates 2,000-row synthetic EV battery degradation dataset
│   ├── soh_training_data.csv          # 2,000-row training dataset
│   ├── train_soh_model.py             # Trains ColumnTransformer + RandomForestRegressor pipeline
│   └── soh_model.joblib               # Serialized trained SOH model
├── docs/
│   └── database-schema.md             # Full 21-table ER diagram, domain dictionary & security summary
└── frontend/src/
    ├── App.jsx                        # Auth gate (starts on Sign-in page) + sticky Buyer/Owner top nav + drawer wiring
    ├── App.css & index.css            # Unified light/dark design system
    ├── api/client.js                  # Fetch wrapper with in-memory JWT + automatic HttpOnly cookie refresh retry
    ├── components/
    │   ├── AuthDrawer.jsx             # Account & Profile / Password & Active Devices drawer
    │   ├── AgentDrawer.jsx            # Global ✦ Ask AI multi-step Agent drawer with tool traces & inline dispatch/PDF links
    │   └── DemoKit.jsx                # ConfidenceBadge, Field, FormActions, Copilot, SavedScenariosDrawer, ToastViewport
    └── pages/
        ├── AuthPage.jsx               # Clean full-screen Sign-in / Sign-up landing page
        ├── EvModelsPage.jsx           # Separated 4-Wheelers (39) | 2-Wheelers (30) | All (69) explorer
        ├── MyVehiclePage.jsx          # Owner garage, health snapshot, photo-attached issue logger, 5 exports, 5 dispatch channels
        ├── TcoPage.jsx                # TCO & ICE break-even chart + sensitivity bars (4W/2W grouped picker)
        ├── RangePage.jsx              # Real-world range estimator (4W/2W grouped picker + custom mode)
        ├── SohPage.jsx                # ML Battery SOH estimator
        ├── RecommendPage.jsx          # MCDM recommender with live priority sliders
        ├── ChargersPage.jsx           # Interactive Google Maps / Leaflet charging map + GPS/geocode search
        └── PolicyPage.jsx             # Structured eligibility checker + Hybrid RAG Q&A + Markdown document viewer
```

---

## 4. Database Schema (21 Normalized 3NF Tables)

EV Pal uses a **relational SQL schema** (SQLite WAL locally, PostgreSQL 16 in production) organized into 5 domains:

1. **EV Catalog & Provenance (6 tables)**:
   - `manufacturers` (`id`, `name`, `country`, `website`)
   - `vehicle_models` (`id`, `manufacturer_id` FK, `name`, `vehicle_type` [`car`/`two_wheeler`/`three_wheeler`], `segment`, `body_type`, `launch_year`, `status` [`on_sale`/`upcoming`/`discontinued`])
   - `variants` (`id`, `model_id` FK, `name`, `price_ex_showroom_inr`, `price_source_id` FK, `price_date`, `seats`, `colors` JSON, `is_active`)
   - `variant_specs` (`variant_id` PK/FK, `battery_gross_kwh`, `battery_usable_kwh`, `chemistry`, `voltage_v`, `claimed_range_km`, `range_standard`, `motor_power_kw`, `torque_nm`, `top_speed_kmph`, `drivetrain`, `ac_charge_kw`, `dc_charge_kw`, `charge_time_10_80_min`, `charge_time_full_ac_h`, `battery_warranty_years`, `battery_warranty_km`, `vehicle_warranty_years`, `swappable_battery`, `v2l`, `safety_rating_stars`, `safety_rating_body`, `boot_l`, `ground_clearance_mm`, `weight_kg`)
   - `sources` (`id`, `url` unique, `source_type` [`official`/`regulator`/`third_party`/`demo`], `title`, `publisher`, `fetched_at`, `checksum`)
   - `field_provenance` (`id`, `variant_id` FK, `field_name`, `source_id` FK, `verified`, `last_checked`)
2. **Policy, Charging & Reference Data (5 tables)**:
   - `state_policies`, `policy_documents`, `policy_chunks`, `chargers`, `tco_assumptions`
3. **Identity, Sessions & Security Audit (3 tables)**:
   - `users` (`id`, `email` unique, `email_hash`, `full_name`, `phone`, `city`, `password_hash` [`scrypt`], `role` [`user`/`admin`], `is_active`, `email_verified`, `failed_login_attempts`, `locked_until`, `last_login_at`, `created_at`, `updated_at`)
   - `user_sessions` (`id` UUID PK, `user_id` FK, `refresh_token_hash` unique SHA-256, `user_agent`, `ip_address`, `created_at`, `last_used_at`, `expires_at`, `revoked_at`)
   - `security_events` (`id`, `user_id` FK, `event_type`, `ip_address`, `user_agent`, `request_id`, `details_json`, `created_at`)
4. **Personal Workspace & Owner Garage (6 tables)**:
   - `saved_scenarios` (`id`, `user_id` FK, `tab`, `inputs_json`, `outputs_json`, `model_version`, `created_at`)
   - `owner_vehicles` (`id`, `user_id` FK, `catalog_model_id`, `nickname`, `make`, `model`, `variant_name`, `vehicle_type`, `registration_number`, `vin`, `color`, `purchase_date`, `purchase_price_inr`, `odometer_km`, `battery_kwh`, `claimed_range_km`, `fast_charge_pct`, `climate_zone`, `warranty_expiry_date`, `insurance_provider`, `insurance_policy_no`, `insurance_expiry_date`, `service_center_name`, `service_center_email`, `service_center_phone`, `service_center_address`, `notes`)
   - `vehicle_maintenance_logs` (`id`, `vehicle_id` FK, `service_date`, `odometer_km`, `service_type`, `provider_name`, `cost_inr`, `notes`, `next_due_date`, `next_due_km`)
   - `vehicle_issues` (`id`, `vehicle_id` FK, `title`, `category`, `severity`, `status`, `occurred_at`, `odometer_km`, `symptoms`, `warning_lights`, `environment_notes`, `resolution_notes`)
   - `vehicle_issue_attachments` (`id`, `issue_id` FK, `original_filename`, `stored_path`, `content_type`, `size_bytes`, `caption`)
   - `vehicle_issue_dispatches` (`id`, `issue_id` FK, `channel`, `recipient_name`, `recipient_contact`, `subject`, `message_body`, `status`, `delivery_detail`)
5. **ML & Operations Telemetry (4 tables)**:
   - `soh_models`, `llm_calls`, `ingestion_runs`, `audit_log`

---

## 5. Dataset Inventory

### India EV Catalog (`data/official_vehicles_india.json` + DB)
- **68 verified official India-market EVs** + **1 retained demo seed** (`hyundai-kona-electric`) = **69 total active models** across **33 OEMs**.
- **38 Verified 4-Wheelers (39 total with demo seed)** from ₹7.90 Lakh (MG Comet EV) to ₹2.05 Crore (BMW i7):
  - Tata (`Tiago.ev`, `Punch.ev`, `Tigor.ev`, `Nexon.ev`, `Curvv.ev`, `Harrier.ev`), MG (`Comet EV`, `Windsor EV`, `ZS EV`, `Cyberster`), Mahindra (`XUV400`, `BE 6`, `XEV 9e`), Hyundai (`Creta Electric`, `IONIQ 5`), Maruti Suzuki (`e Vitara`), Kia (`Carens Clavis EV`, `EV6`, `EV9`), Citroen (`eC3`), BYD (`Atto 3`, `eMAX 7`, `Seal`, `Sealion 7`), VinFast (`VF 6`, `VF 7`), Volvo (`EX30`, `EX40`), BMW (`iX1 LWB`, `i4`, `i7`), Mini (`Countryman Electric`), Mercedes-Benz (`EQA`, `EQB`, `EQS 580`), Audi (`Q8 e-tron`), Porsche (`Taycan`), Tesla (`Model Y`).
- **30 Verified 2-Wheelers** from ₹74,990 (Kinetic Green E-Luna) to ₹3.99 Lakh (Ultraviolette F77 Mach 2):
  - Scooters & Mopeds: TVS (`iQube`, `iQube ST`, `TVS X`), Ather (`Rizta`, `450X`, `450 Apex`), Bajaj (`Chetak Series 30`, `Chetak Series 35`), Ola Electric (`S1 X`, `S1 Pro`, `S1 Pro+`), Hero Vida (`Vida V2 Plus`, `Vida VX2`), Honda (`Activa e:`, `QC1`), Suzuki (`e-Access`), River (`Indie`), Simple Energy (`Simple One`), Ampere (`Nexus`, `Magnus Neo`), BGauss (`RUV 350`), Ultraviolette (`Tesseract`), Kinetic Green (`E-Luna`).
  - Motorcycles: Ola (`Roadster X`), Revolt (`RV400`, `RV1+`), Oben (`Rorr`), Matter (`Aera 5000+`), Raptee HV (`T30`), Ultraviolette (`F77 Mach 2`).

### Policy Corpus (`data/policy_corpus/`, 7 Markdown files)
- `fame_ii_overview.md`, `fame_ii_subsidy_structure.md`, `ev_registration_road_tax.md`, `public_charging_norms.md`, `state_policy_delhi.md`, `state_policy_karnataka.md`, `state_policy_maharashtra.md`.

### SOH Training Data (`ml/soh_training_data.csv`)
- 2,000 synthetic rows across `age_months` `[0, 96]`, `mileage_km` `[0, 200000]`, `fast_charge_pct` `[0, 100]`, `climate_zone` `{hot, temperate, cold}`.

---

## 6. REST API Endpoints Summary

- **Meta**: `GET /health`, `GET /ready`, `GET /metrics`
- **Auth (`/auth`)**: `POST /signup`, `POST /login`, `POST /refresh`, `POST /logout`, `POST /logout-all`, `GET /me`, `PATCH /me`, `POST /change-password`, `GET /sessions`, `DELETE /sessions/{id}`, `GET /security-events`, `POST /claim-local-data`
- **Catalog (`/ev-models`)**: `GET /`, `GET /filters` (supports `?vehicle_type=car|two_wheeler` & returns live `counts`), `GET /meta`, `GET /{model_id}`
- **Calculators & ML**: `POST /tco/calculate`, `POST /range/estimate`, `POST /soh/estimate`, `POST /recommend/`
- **Policy & RAG (`/policy`)**: `POST /ask` (hybrid RRF + optional Gemini synthesis), `POST /eligibility`, `GET /documents`, `GET /documents/{filename}`
- **Chargers (`/chargers`)**: `GET /cities`, `GET /config`, `GET /geocode`, `GET /nearby`
- **Scenarios (`/scenarios`)**: `GET /`, `POST /`, `DELETE /{id}` (user-scoped when signed in)
- **Owner Garage (`/my-vehicle`, Auth Required)**: `GET /config`, `GET/POST /vehicles`, `PATCH/DELETE /vehicles/{id}`, `GET/POST /vehicles/{id}/issues`, `PATCH/DELETE /issues/{id}`, `POST /issues/{id}/attachments`, `GET /attachments/{id}`, `GET /issues/{id}/export?format=pdf|txt|md|json|html`, `POST /issues/{id}/draft-message`, `POST /issues/{id}/dispatch`
- **Agentic AI & Copilot**: `GET /agent/tools`, `POST /agent/query` (11 tools: `search_ev_catalog`, `calculate_tco`, `estimate_range`, `estimate_battery_soh`, `check_policy_eligibility`, `search_policy_docs`, `find_nearby_chargers`, `rank_recommendations`, `list_my_vehicles`, `list_my_vehicle_issues`, `dispatch_vehicle_issue`), `POST /chat/explain`

---

## 7. Security Architecture Summary

1. **Password Hashing & Policy**: Salted `hashlib.scrypt` (`N=16384, r=8, p=1, dkLen=32`), constant-time `hmac.compare_digest`, dummy-hash timing-attack protection on unknown emails, minimum 8 chars + upper/lower/digit + common password rejection.
2. **Token & Session Lifecycle**: Short-lived HS256 JWT access tokens (`30` min) stored only in JS memory (`frontend/src/api/client.js`, never `localStorage`), paired with `HttpOnly`, `SameSite=Lax` rotating refresh cookies (`14` days) stored in `user_sessions` as SHA-256 hashes. Replaying a rotated refresh token triggers reuse detection and revokes all user sessions.
3. **Brute-Force & Rate Limiting**: Account lockout after `5` failed logins for `15` minutes (HTTP `423`); per-IP sliding-window rate limiter (`25/min` auth, `35/min` LLM, `300/min` general API → HTTP `429` + `Retry-After`).
4. **Authorization (IDOR Prevention)**: Every `/my-vehicle/*`, `/scenarios/*`, and personal Agent tool filters strictly by `auth.user_id`.
5. **Upload & Webhook Hardening**: Magic-byte binary signature checks (`.png`, `.jpg/.jpeg`, `.gif`, `.webp`, `.pdf`, null-byte-free `.txt/.csv/.log`), 10 MB / 8-file limits, path-traversal confinement to `data/owner_uploads/`, and outbound webhook SSRF protection blocking `localhost`, `127.0.0.0/8`, RFC 1918 private ranges, and `169.254.169.254`.
6. **HTTP Headers & CORS**: Strict `CORS_ORIGINS` allowlist + `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Content-Security-Policy`, and `Cache-Control: no-store` on `/auth/*`.

---

- **4-Way / 11-Tool+ Extensions**:
  - **RAG Upgrades** (`policy_rag.py` + `data/manuals_corpus/*.md` + `test_rag_eval.py`): 3-way Hybrid RRF combining Word (1,2)-gram TF-IDF + Char (3,5)-gram TF-IDF + Dense Semantic Vectors (`gemini-embedding-001` when configured, TruncatedSVD LSA offline), optional LLM Re-ranking (top-10 → top-3), multi-collection support (`policy`, `manuals`, `all`), and an automated golden Recall@3 / MRR evaluation suite.
  - **Agentic AI Upgrades** (`agent_orchestrator.py`, `agent_tools.py`, `fault_diagnosis.py`, `AgentDrawer.jsx`):
    - **12 deterministic tools** (added `search_owner_manuals`).
    - **Persistent Multi-Turn Memory**: `agent_conversations` and `agent_messages` DB tables per `user_id` (`GET/DELETE /agent/conversations`).
    - **Human-in-the-Loop (HITL) Confirmation Gate**: `dispatch_vehicle_issue` defaults to `confirmed=false` returning a draft preview card with an inline **Confirm & Send** button (`POST /agent/confirm-dispatch`).
    - **Multimodal Vision Diagnosis**: `POST /agent/diagnose-image` extracts dashboard/charger fault clues via Gemini Vision and grounds them through deterministic fault rules + Manuals RAG.
    - **Multi-Agent Routing & Grounding Critic**: Routes queries across `buyer_advisor`, `diagnostics_service`, and `policy_charging` specialists and cross-checks numeric figures against tool outputs (`grounding_report`).
  - **ML SOH Upgrades** (`soh_estimator.py`, `SohPage.jsx`): 90% tree-ensemble prediction confidence intervals (`[p5, p95]`), Remaining Useful Life (RUL) to 80% SOH, local feature impact breakdown (`GET /soh/explain`), and OBD-II / BMS CSV log ingestion (`POST /soh/import-csv`).
  - **Product Upgrades**: Side-by-side 2–3 EV Comparison Matrix (`POST /ev-models/compare` in `EvModelsPage.jsx`), EV Trip & Route Charger Planner (`POST /range/trip-plan` in `RangePage.jsx` using OSRM + corridor chargers), and OCPI connector status (`AVAILABLE`, `OUTOFSERVICE`, `UNKNOWN`) + tariff notes on chargers.

- **Database Tables (23 Normalized 3NF Tables)**: Added `agent_conversations` and `agent_messages` to the 21 existing tables.

- **Verified Test & Build Status (as of 2026-12-08)**:
  - **Backend (`pytest backend/tests`)**: **92 passed, 0 failed** across 14 test files (including `test_rag_eval.py` and `test_advanced_features.py`).
  - **Frontend**: `npm --prefix frontend run lint` (**0 warnings, 0 errors**) and `npm --prefix frontend run build` passed cleanly.
