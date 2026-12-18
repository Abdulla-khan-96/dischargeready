from datetime import timedelta
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import utc_now
from app.core.storage import StorageBackend
from app.models.entities import AuditEvent, Case, Document, ExtractedField, Job, User
from app.modules.extraction.providers import ExtractionError, ExtractionProvider
from app.schemas.tracker import UpdateExtractedFieldIn

logger = logging.getLogger("dischargeready.extraction")

JOB_TYPE_EXTRACT_DOCUMENT = "extract_document"


def enqueue_document_extraction(
    db: Session,
    case: Case,
    document: Document,
    *,
    force_new: bool = False,
) -> Job:
    """Enqueue an idempotent extraction job for an uploaded document."""
    base_key = f"extract:{document.id}:{document.sha256}"
    if not force_new:
        existing = db.scalar(select(Job).where(Job.idempotency_key == base_key))
        if existing is not None:
            return existing
        key = base_key
    else:
        existing_retry = db.scalar(select(Job).where(Job.idempotency_key == base_key))
        if existing_retry is not None and existing_retry.status in {"pending", "running"}:
            return existing_retry
        key = f"{base_key}:r{int(utc_now().timestamp() * 1000)}"

    document.extraction_status = "pending"
    document.extraction_error = None

    job = Job(
        hospital_id=case.hospital_id,
        job_type=JOB_TYPE_EXTRACT_DOCUMENT,
        payload_json={
            "case_id": case.id,
            "document_id": document.id,
        },
        status="pending",
        attempts=0,
        run_after=utc_now(),
        idempotency_key=key,
        last_error=None,
    )
    db.add(job)
    db.flush()
    return job


def _normalize_for_conflict(value: str) -> str:
    return " ".join(value.strip().lower().split())


def mark_conflicting_fields(
    db: Session,
    case_id: str,
    confidence_threshold: float,
) -> None:
    """Flag low-confidence and cross-document conflicting unreviewed fields for review."""
    fields = list(
        db.scalars(select(ExtractedField).where(ExtractedField.case_id == case_id)).all()
    )
    by_name: dict[str, set[str]] = {}
    for field in fields:
        by_name.setdefault(field.field_name, set()).add(_normalize_for_conflict(field.value))

    for field in fields:
        if field.status in {"confirmed", "corrected"}:
            continue
        has_conflict = len(by_name.get(field.field_name, set())) > 1
        if field.confidence < confidence_threshold or has_conflict:
            field.status = "needs_review"
        else:
            field.status = "extracted"
    db.flush()


def process_extraction_job(
    db: Session,
    *,
    storage: StorageBackend,
    provider: ExtractionProvider,
    job: Job,
    settings: Settings,
) -> None:
    """Run one claimed extract_document job with idempotent persistence and retry backoff."""
    document_id = str(job.payload_json.get("document_id", ""))
    case_id = str(job.payload_json.get("case_id", ""))
    document = db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.case_id == case_id,
            Document.hospital_id == job.hospital_id,
        )
    )
    if document is None:
        job.status = "failed"
        job.last_error = "Target document not found."
        db.commit()
        return

    document.extraction_status = "processing"
    document.extraction_error = None
    db.commit()

    try:
        raw_bytes = storage.get_object(document.storage_key)
        result = provider.extract(
            data=raw_bytes,
            content_type=document.content_type,
            doc_type=document.doc_type,
            filename=document.filename,
        )
    except Exception as exc:
        safe_message = (
            str(exc)[:300]
            if isinstance(exc, ExtractionError)
            else f"Extraction error ({type(exc).__name__})."
        )
        job.last_error = safe_message
        if job.attempts >= settings.job_max_attempts:
            job.status = "failed"
            document.extraction_status = "failed"
            document.extraction_error = safe_message
        else:
            backoff_seconds = min(300, 10 * (2 ** max(0, job.attempts - 1)))
            job.status = "pending"
            job.run_after = utc_now() + timedelta(seconds=backoff_seconds)
            document.extraction_status = "pending"
            document.extraction_error = f"Retrying after error: {safe_message}"
        db.commit()
        logger.warning(
            "Extraction job %s attempt %d failed (%s).",
            job.id,
            job.attempts,
            type(exc).__name__,
        )
        return

    # Replace only unreviewed rows for this document so manual staff work is preserved.
    existing_rows = list(
        db.scalars(
            select(ExtractedField).where(
                ExtractedField.document_id == document.id,
                ExtractedField.case_id == case_id,
            )
        ).all()
    )
    reviewed_keys = {
        row.field_name for row in existing_rows if row.status in {"confirmed", "corrected"}
    }
    for row in existing_rows:
        if row.status not in {"confirmed", "corrected"}:
            db.delete(row)
    db.flush()

    now = utc_now()
    for candidate in result.fields:
        if candidate.field_name in reviewed_keys:
            continue
        initial_status = (
            "needs_review"
            if candidate.confidence < settings.extraction_confidence_threshold
            else "extracted"
        )
        db.add(
            ExtractedField(
                hospital_id=document.hospital_id,
                case_id=document.case_id,
                document_id=document.id,
                field_name=candidate.field_name,
                value=candidate.value,
                page_number=candidate.page_number,
                evidence_text=candidate.evidence_text,
                confidence=candidate.confidence,
                status=initial_status,
            )
        )

    db.flush()
    mark_conflicting_fields(db, case_id, settings.extraction_confidence_threshold)

    document.extraction_status = "completed"
    document.extraction_error = None
    document.extracted_at = now
    job.status = "completed"
    job.last_error = None
    db.commit()
    logger.info(
        "Extraction job %s completed via %s (%d fields).",
        job.id,
        result.provider_name,
        len(result.fields),
    )


def apply_staff_field_update(
    db: Session,
    *,
    case: Case,
    field_id: str,
    payload: UpdateExtractedFieldIn,
    confidence_threshold: float,
) -> ExtractedField:
    """Confirm or correct an extracted field and record an immutable audit event."""
    actor = db.scalar(
        select(User).where(User.id == payload.actor_id, User.hospital_id == case.hospital_id)
    )
    if actor is None:
        raise ValueError("Invalid actor_id for hospital")

    field = db.scalar(
        select(ExtractedField).where(
            ExtractedField.id == field_id,
            ExtractedField.case_id == case.id,
            ExtractedField.hospital_id == case.hospital_id,
        )
    )
    if field is None:
        raise LookupError("Extracted field not found")

    previous_value = field.value
    next_value = payload.value.strip()
    if not next_value:
        raise ValueError("Field value cannot be empty.")

    now = utc_now()
    if next_value != previous_value:
        if field.original_value is None:
            field.original_value = previous_value
        field.value = next_value
        field.status = "corrected"
        action = "extracted_field.corrected"
    else:
        field.status = "confirmed"
        action = "extracted_field.confirmed"

    field.reviewed_by = actor.id
    field.reviewed_at = now
    db.flush()

    mark_conflicting_fields(db, case.id, confidence_threshold)

    db.add(
        AuditEvent(
            hospital_id=case.hospital_id,
            actor_id=actor.id,
            action=action,
            entity_type="extracted_field",
            entity_id=field.id,
            metadata_json={
                "case_id": case.id,
                "document_id": field.document_id,
                "field_name": field.field_name,
                "previous_value": previous_value,
                "new_value": field.value,
                "note": payload.note.strip(),
            },
            occurred_at=now,
        )
    )
    db.commit()
    db.refresh(field)
    return field
