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
- `GET /users` (Milestone 1 staff roster for owner assignment and actor selection prior to Milestone 4 auth/RBAC)
- `POST /cases`, `GET /cases`, `GET /cases/{id}`, `PATCH /cases/{id}` (update owner and/or transition status with `actor_id` and optional note)
- `POST /cases/{id}/documents`, `GET /cases/{id}/documents/{doc_id}/url` (short-lived file link),
  `POST /cases/{id}/documents/{doc_id}/extract` (enqueue idempotent extraction retry/re-run)
- `POST /cases/{id}/checks` (re-evaluates checklist items and deterministic field/rule findings; returns `{checklist_items, findings}`), `PATCH /cases/{id}/checklist-items/{item_id}` (manual checklist completion)
- `PATCH /cases/{id}/fields/{field_id}` (staff confirm/correct an extracted value; preserves `original_value` and appends an `audit_events` row)
- `POST /cases/{id}/drafts`
- `POST /cases/{id}/submissions`
- `GET /reports/delays`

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
