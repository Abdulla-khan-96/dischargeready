# Technical requirements (TRD)

## Stack

| Layer | Choice |
| --- | --- |
| Frontend | React, TypeScript, Vite |
| API | Python, FastAPI, Pydantic |
| Database | PostgreSQL, SQLAlchemy, Alembic |
| Files | S3-compatible object storage |
| Jobs | Worker process with a Postgres job table |
| AI | Vision-capable LLM behind a provider interface; model set by environment variable |
| Ops | Docker Compose, GitHub Actions, OpenTelemetry, one cloud deployment |

## Architecture

A modular monolith plus a worker. Modules: cases, documents, extraction, rules, drafting,
auth, audit and connectors. Connectors sit behind one interface. A mock insurer comes
first; FHIR mapping for the National Health Claims Exchange is a later step to research
against its current specification.

## Data model

Main tables: hospitals, users, patients, cases, documents, extracted_fields, rule_sets,
checklist_items, submissions, insurer_queries, status_events, jobs, audit_events. Every
business table carries `hospital_id`.

Milestone 2 extraction tracking additions:
- `documents`: `extraction_status` (`pending`, `processing`, `completed`, `failed`),
  `extraction_error` (safe summary on failure), `extracted_at`.
- `extracted_fields`: `status` (`extracted`, `needs_review`, `confirmed`, `corrected`),
  `original_value` (pre-correction snapshot), `reviewed_at`.

Milestones 3–6 additions:
- `submissions`: `status` (`draft`, `approved`, `sent`), `draft_text`, `sources_json`,
  `approved_at`, `connector_key`, `external_ref` (simulated receipt from mock connector).
- `insurer_queries`: `status` (`open`, `drafted`, `approved`, `replied`), `draft_sources_json`,
  `approved_at`.
- `rule_sets`: `is_active`, `connector_key`.
- Note: `audit_events` is append-only (no update/delete API endpoints).

Case states: `admitted`, `preauth_preparing`, `preauth_submitted`, `preauth_decided`,
`discharge_ordered`, `discharge_preparing`, `discharge_submitted`, `query_open`, `authorised`,
`denied`, `discharged`. Store a timestamp and actor for every change.

## Rules and extraction

- Rules are versioned configuration: required documents, field matches, date order, bill
  totals and limits.
- Each submission records the rule version used.
- Extraction returns schema-validated values with document, page, evidence text and
  confidence.
- Low confidence or conflicting values go to staff review.
- A failed model call leaves the case usable for manual work.

## API

- `GET /health`
- `POST /auth/login`, `GET /auth/me` (HMAC-SHA256 signed token, `scrypt` hashed passwords)
- `GET /users` (hospital-scoped active staff roster)
- `POST /cases`, `GET /cases`, `GET /cases/{id}`, `PATCH /cases/{id}` (update owner and/or transition status)
- `POST /cases/{id}/documents`, `GET /cases/{id}/documents/{doc_id}/url` (short-lived file link),
  `POST /cases/{id}/documents/{doc_id}/extract` (enqueue idempotent extraction retry/re-run)
- `POST /cases/{id}/checks` (re-evaluates checklist items and deterministic field/rule findings; returns `{checklist_items, findings}`), `PATCH /cases/{id}/checklist-items/{item_id}` (manual checklist completion)
- `PATCH /cases/{id}/fields/{field_id}` (staff confirm/correct an extracted value; preserves `original_value` and appends an `audit_events` row)
- `POST /cases/{id}/drafts` (draft submission pack with source references and rule version)
- `POST /cases/{id}/submissions`, `PATCH /cases/{id}/submissions/{submission_id}` (edit, explicitly approve, and mark sent via mock connector)
- `POST /cases/{id}/queries`, `POST /cases/{id}/queries/{query_id}/draft`, `PATCH /cases/{id}/queries/{query_id}` (untrusted insurer query intake, source-linked reply draft, edit, approve, mark replied)
- `GET /audit-events` (append-only audit log for supervisor/admin, tenant-scoped)
- `GET /rule-sets`, `POST /rule-sets` (versioned rule sets per hospital; admin creates new versions)
- `GET /admin/hospitals`, `POST /admin/hospitals` (admin onboarding of additional isolated hospitals by config)
- `GET /reports/delays` (stage durations, delay causes, SLA breaches, owner workload; supervisor/admin)

## Security and privacy

Role-based access, hashed passwords, encryption in transit and at rest, short-lived file
links, masked logs and an audit trail the application cannot edit. Real data would need
consent, retention and deletion handling, and a legal review under the Digital Personal
Data Protection Act, 2023.

## Performance and reliability

Case pages load within 2 seconds at the 95th percentile. A 20-page document set is
processed within 2 minutes. Jobs are idempotent and retried with backoff. Load test with
500 open cases.

## Testing and evaluation

Unit tests for rules and state changes, integration tests for the API, one browser test of
the full flow, and tests for tenant isolation and prompt injection. Build at least 50 synthetic
cases with known errors. Report extraction accuracy, error detection, false alarms,
processing time and model cost per case.
