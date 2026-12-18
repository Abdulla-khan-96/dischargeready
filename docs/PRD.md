# Product requirements (PRD)

## Problem

Discharge can stall while the hospital gathers documents and answers insurer queries.
This is a hypothesis to confirm with insurance desk staff at any target hospital.

IRDAI's May 2024 health insurance circular gives insurers 1 hour to decide a cashless
request and 3 hours for discharge authorisation after receiving the hospital's request.
This product targets the preparation and follow-up around those steps. Check the
circular itself before quoting it.

## Users

| Role | Needs |
| --- | --- |
| Insurance desk executive | Prepare, check and submit cases |
| Desk supervisor | See stuck cases and assign owners |
| Ward, pharmacy and billing staff | Complete their pending items |
| Admin | Manage hospitals, users and insurer rules |

## Goals

Targets to test against a timed manual baseline:

- Cut preparation time from discharge order to complete submission by 50%.
- Detect at least 90% of planted missing or mismatched items.
- Keep false alarms below 10% of flags.
- Trace every extracted value to a document and page.

## Requirements by milestone

| Milestone | Scope | Accepted when |
| --- | --- | --- |
| 1. Tracker | Cases, uploads, checklists, status board, timers | Every case shows status, owner and missing items |
| 2. Extraction | Document reading, mismatch checks, staff correction | Each value links to its source |
| 3. Drafting | Submission pack and query reply drafts | Staff edit and approve before marking as sent |
| 4. Trust | Roles, audit log, evaluation set, monitoring | Metrics are reported from a repeatable run |
| 5. Scale | Multiple hospitals, rule versions, connectors | A second hospital is added by configuration and isolated |
| 6. Insights | Delay causes and time per stage | Supervisor sees where time is lost |

## Scope of version one

One synthetic insurer, one procedure (cataract surgery) and typed or clearly scanned
English documents.

## Out of scope

Medical decisions, predicting or deciding claim approval, automatic submission, live
insurer or hospital system integration, and payments.
