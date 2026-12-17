# DealBrief AI — Data Model & Persistence Contract

This document defines the structured data schemas, SQLite database tables, indexes, migration strategy, public service interfaces, and post-MVP PostgreSQL migration path owned by the Backend/Data Engineering layer for **DealBrief AI**.

SQLite is the **system of record** for deals, meetings, approved fact snapshots, and commitments. Hindsight serves as downstream semantic/temporal memory and never replaces this database; meetings and commitments always persist locally even if Hindsight is unavailable.

---

## 1. Core Principles

1. **System of Record Integrity**: All writes execute inside explicit SQLite transactions with `PRAGMA foreign_keys = ON`.
2. **Confirmed vs. Unconfirmed Separation**:
   - LLM-generated extractions are always saved in `meetings.extracted_json`.
   - `meetings.approved_json` remains `NULL` and `meetings.approval_status` remains `'pending'` until an explicit approval is recorded (`approved=True` or `approve_meeting(...)`).
   - Commitments and stakeholders extracted from unapproved meetings carry `is_confirmed = 0`.
   - Downstream read helpers (`list_confirmed_facts`, `get_confirmed_deal_facts`, `list_open_commitments(..., confirmed_only=True)`) never expose unapproved facts as confirmed.
   - `Fact.status` (`confirmed`, `inferred`, `unconfirmed`, `contradicted`, `unknown`) never silently upgrades uncertain facts to confirmed without explicit human approval.
3. **Immutable / Auditable Approvals**: Every approval or rejection appends a snapshot record to `approval_audit_log` while preserving the original `extracted_json` and `raw_transcript`.
4. **Resilient Memory Sync**: `meetings.memory_sync_status` tracks `'pending' | 'synced' | 'failed'` independently of local persistence.
5. **Zero Secrets & Minimal Synthetic PII**: API keys and provider credentials are never stored in SQLite. Synthetic demo data uses fictional names and roles only.

---

## 2. Pydantic Schemas (`models/schemas.py`)

### Enums
- `DealStage`: `lead`, `discovery`, `proposal`, `negotiation`, `won`, `lost`
- `ApprovalStatus`: `pending`, `approved`, `rejected`
- `MemorySyncStatus`: `pending`, `synced`, `failed`
- `FactStatus`: `confirmed`, `inferred`, `unconfirmed`, `contradicted`, `unknown`
- `CommitmentStatus`: `open`, `completed`, `done`, `cancelled`, `unknown`
- `StakeholderSentiment`: `positive`, `neutral`, `skeptical`, `blocker`, `unknown`

### Domain Models
- `DealCreate` / `DealUpdate` / `Deal`
  - `id: str` (UUID4 string or caller-provided deterministic ID)
  - `company_name: str`
  - `deal_name: str`
  - `stage: DealStage`
  - `owner_name: str | None`
  - `estimated_value: float | None` (`>= 0`)
  - `currency: str | None` (3-letter ISO 4217 uppercase code, e.g. `USD`, `EUR`)
  - `hindsight_bank_id: str` (internal field, auto-assigned `deal-<id>` if omitted)
  - `created_at: datetime`, `updated_at: datetime` (UTC)
- `Participant` / `Stakeholder`: `name`, `role`, optional organization/company, sentiment, notes, status, evidence
- `Fact`: `text`, `evidence`, `status` (`confirmed | inferred | unknown`), `confidence`, `category`
- `ExtractedFact`: `category`, `summary`, `evidence_quote`, `status`, `confidence`
- `ExtractedCommitment`: `description` (alias `action`), `owner` / `owner_name`, `due_date` (`date | str | None`), `status`, `evidence_quote` (alias `evidence`)
- `MeetingExtraction`: supports both `INTEGRATION_CONTRACTS.md` fields (`participants`, `customer_needs`, `pain_points`, `requirements`, `objections`, `competitors`, `pricing_discussion`, `decisions`, `commitments`, `follow_up_actions`, `unknowns`) and Master Prompt 05 fields (`needs`, `concerns`, `facts`, `stakeholders`, `attendees`, `next_steps`, `recommended_stage`)
- `ApprovedFactSnapshot`: `snapshot_version`, `approved_at`, `approved_by`, `extraction`, `confirmed_facts`
- `Meeting` (alias `MeetingRecord`): `id`, `deal_id`, `meeting_date`, `title`, `attendees`, `raw_transcript`, `extracted_json`, `approved_json`, `approval_status`, `memory_sync_status` (property `memory_status`), `memory_sync_error`, `created_at`, `updated_at`
- `Commitment`: `id`, `deal_id`, `meeting_id`, `description` (`action`), `owner`, `due_date`, `status`, `evidence_quote` (`evidence`), `is_confirmed`, `created_at`, `updated_at`
- `MeetingBrief` & `BriefingRecord` (P1)

---

## 3. SQLite Schema & Indexes (`database/db.py`)

### Entity Relationships

```
deals (1) ──< (N) meetings (1) ──< (N) commitments
  │                  │
  │                  ├──< (N) approval_audit_log
  │                  └──< (N) stakeholders (P1)
  └──< (N) briefing_history (P1)
```

### Tables
1. `schema_migrations`: `version PK`, `name`, `applied_at`
2. `deals`: `id PK`, `company_name`, `deal_name`, `stage` (`CHECK`), `owner_name`, `estimated_value` (`CHECK >= 0`), `currency`, `hindsight_bank_id UNIQUE`, `created_at`, `updated_at`
3. `meetings`: `id PK`, `deal_id FK -> deals(id) ON DELETE CASCADE`, `meeting_date`, `title`, `attendees_json`, `raw_transcript`, `extracted_json`, `approved_json`, `approval_status` (`CHECK`), `memory_sync_status` (`CHECK`), `memory_sync_error`, `created_at`, `updated_at`
4. `commitments`: `id PK`, `deal_id FK -> deals(id) ON DELETE CASCADE`, `meeting_id FK -> meetings(id) ON DELETE CASCADE`, `description`, `owner`, `due_date`, `status` (`CHECK`), `evidence_quote`, `is_confirmed`, `created_at`, `updated_at`
5. `approval_audit_log`: `id PK`, `deal_id FK`, `meeting_id FK`, `action`, `approved_by`, `snapshot_json`, `created_at`
6. `stakeholders` (P1): `id PK`, `deal_id FK`, `meeting_id FK`, `name`, `role`, `sentiment` (`CHECK`), `notes`, `is_confirmed`, `created_at`, `updated_at`
7. `briefing_history` (P1): `id PK`, `deal_id FK`, `briefing_markdown`, `source_meeting_ids_json`, `confirmed_only`, `generated_at`

### Indexes
- `idx_deals_stage` on `deals(stage)`
- `idx_meetings_deal_id` on `meetings(deal_id)`
- `idx_meetings_meeting_date` on `meetings(meeting_date)`
- `idx_meetings_deal_date` on `meetings(deal_id, meeting_date)`
- `idx_meetings_approval_status` on `meetings(approval_status)`
- `idx_meetings_memory_sync_status` on `meetings(memory_sync_status)`
- `idx_commitments_deal_id` on `commitments(deal_id)`
- `idx_commitments_meeting_id` on `commitments(meeting_id)`
- `idx_commitments_status` on `commitments(status)`
- `idx_commitments_deal_status` on `commitments(deal_id, status)`
- `idx_approval_audit_meeting_id` on `approval_audit_log(meeting_id)`
- `idx_stakeholders_deal_id` on `stakeholders(deal_id)`
- `idx_stakeholders_meeting_id` on `stakeholders(meeting_id)`
- `idx_briefing_history_deal_id` on `briefing_history(deal_id)`
- `idx_briefing_history_generated_at` on `briefing_history(generated_at)`

---

## 4. Migration & Initialization Strategy

- `init_db(db_path=None)` resolves `DEALBRIEF_DB_PATH` (default: `data/dealbrief.db`), ensures parent directories exist, opens a transactional connection with `PRAGMA foreign_keys = ON`, and creates `schema_migrations`.
- Migrations in `MIGRATIONS` (`001_initial_core_schema`, `002_p1_stakeholders_and_briefing_history`) run inside a transaction only if their integer version is absent from `schema_migrations`.
- Re-running `init_db()` is completely idempotent and safe in startup hooks.
- When the original UI schema is detected, its tables are preserved as `legacy_*` tables and deals, meetings, commitments, and briefings are copied into the normalized schema once. Free-form legacy due dates remain text, and old positional UI service calls continue through adapters in `services/deals.py`.
- The shared `FactStatus` also accepts `unconfirmed` and `contradicted` from the OpenRouter adapter; neither status is promoted to `confirmed` during persistence.

---

## 5. Public Service Interface (`services/deals.py`)

### Core MVP Functions
- `create_deal(payload: DealCreate | dict) -> Deal`
- `list_deals() -> list[Deal]`
- `get_deal(deal_id: str) -> Deal | None`
- `save_meeting(deal_id: str, transcript: str, extraction: MeetingExtraction | dict, approved: bool = False, ...) -> Meeting`
- `save_approved_meeting(deal_id: str, meeting_id: str, transcript: str, approved_extraction: MeetingExtraction | dict, ...) -> Meeting`
- `list_meetings(deal_id: str) -> list[Meeting]` (alias `get_meetings`)
- `list_open_commitments(deal_id: str, *, confirmed_only: bool = False) -> list[Commitment]` (alias `get_pending_commitments`)

### Coordinated Helpers (Extraction, Sync, Approval, P1)
- `update_deal`, `get_meeting`, `approve_meeting`, `reject_meeting`
- `update_memory_sync_status`, `list_commitments`, `update_commitment_status`
- `list_confirmed_facts`, `get_confirmed_deal_facts`
- `list_stakeholders`, `save_briefing`, `list_briefings`

---

## 6. Synthetic Seed Data (`data/sample_meetings.json` & `database/seed.py`)

- Contains **5 fictional companies** × **3 meetings each** (**15 meetings total**) with fixed January–February 2026 UTC timestamps:
  1. `deal-northstar` — Northstar Logistics (`proposal`)
  2. `deal-beacon` — Beacon Health Systems (`negotiation`)
  3. `deal-copperleaf` — Copperleaf Manufacturing (`discovery`)
  4. `deal-solstice` — Solstice Energy Grid (`proposal`)
  5. `deal-harborline` — Harborline Retail Group (`won`)
- Run `python -m database.seed` or call `seed_sample_data()` to populate idempotently.

---

## 7. Future PostgreSQL Migration Path (Post-MVP)

During the 5-hour hackathon MVP, SQLite is intentionally retained for zero-setup transactional persistence. When moving to multi-user production:

1. **Driver & Connection Pool**: Replace `sqlite3` connection management in `database/db.py` with `psycopg` (v3) or SQLAlchemy 2.x + connection pooling driven by `DATABASE_URL`. Keep `services/deals.py` public signatures and Pydantic models unchanged.
2. **Type Mapping**:
   - `TEXT` ISO-8601 timestamps → `TIMESTAMPTZ`
   - `TEXT` JSON columns (`extracted_json`, `approved_json`, `attendees_json`, `snapshot_json`) → `JSONB` with GIN indexes where queried
   - `INTEGER` booleans (`is_confirmed`, `confirmed_only`) → `BOOLEAN`
   - `REAL` (`estimated_value`) → `NUMERIC(14, 2)`
   - `TEXT` UUIDs → `UUID`
3. **Migrations Tooling**: Adopt **Alembic** initialized from the existing `001` and `002` DDL definitions; replace `schema_migrations` manual tracking with `alembic_version`.
4. **Multi-Tenancy & Auth**: Add `organization_id` / `tenant_id` foreign keys and PostgreSQL Row-Level Security (RLS) policies on `deals`, `meetings`, `commitments`, and `briefing_history`.
5. **Data Export/Import**: Export existing SQLite rows via Pydantic models (`Deal`, `Meeting`, `Commitment`, `BriefingRecord`) and bulk-insert into PostgreSQL inside a single transaction, preserving `id`, `created_at`, `updated_at`, and `approval_audit_log`.
