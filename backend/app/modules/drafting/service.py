from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import utc_now
from app.models.entities import AuditEvent, Case, InsurerQuery, Submission, User
from app.modules.connectors.service import get_connector
from app.modules.drafting.providers import DraftingProvider, DraftSourceRef
from app.modules.rules.service import evaluate_extracted_field_findings


def _build_sources(case: Case) -> list[DraftSourceRef]:
    sources: list[DraftSourceRef] = []
    for f in case.extracted_fields:
        sources.append(
            DraftSourceRef(
                field_id=f.id,
                field_name=f.field_name,
                value=f.value,
                document_id=f.document_id,
                document_filename=f.document.filename if f.document else "unknown",
                page_number=f.page_number,
                evidence_text=f.evidence_text,
            )
        )
    return sources


def create_submission_draft(
    db: Session,
    *,
    case: Case,
    actor: User,
    submission_type: str,
    provider: DraftingProvider,
    confidence_threshold: float,
) -> Submission:
    """Create a staff-editable submission draft (never auto-approved or auto-sent)."""
    sources = _build_sources(case)
    missing_labels = [item.label for item in case.checklist_items if item.status == "missing"]
    findings = evaluate_extracted_field_findings(
        case,
        case.extracted_fields,
        confidence_threshold_override=confidence_threshold,
    )
    findings_summary = [f.message for f in findings]

    draft = provider.draft_submission(
        case_number=case.case_number,
        procedure_name=case.procedure_name,
        insurer_name=case.insurer_name,
        submission_type=submission_type,
        rule_version=case.rule_set.version,
        sources=sources,
        missing_labels=missing_labels,
        findings_summary=findings_summary,
    )
    now = utc_now()
    submission = Submission(
        hospital_id=case.hospital_id,
        case_id=case.id,
        rule_set_id=case.rule_set_id,
        submission_type=submission_type,
        status="draft",
        draft_text=draft.draft_text,
        sources_json=[s.model_dump() for s in draft.sources],
        payload_json={
            "rule_set_version": case.rule_set.version,
            "missing_count": len(missing_labels),
            "findings_count": len(findings_summary),
            "document_ids": [d.id for d in case.documents],
        },
        connector_key=case.rule_set.connector_key,
    )
    db.add(submission)
    db.flush()
    db.add(
        AuditEvent(
            hospital_id=case.hospital_id,
            actor_id=actor.id,
            action="submission.drafted",
            entity_type="submission",
            entity_id=submission.id,
            metadata_json={
                "case_id": case.id,
                "submission_type": submission_type,
                "rule_set_id": case.rule_set_id,
                "rule_set_version": case.rule_set.version,
            },
            occurred_at=now,
        )
    )
    db.commit()
    db.refresh(submission)
    return submission


def update_or_send_submission(
    db: Session,
    *,
    case: Case,
    submission_id: str,
    actor: User,
    draft_text: str | None,
    approve: bool,
    mark_sent: bool,
) -> Submission:
    """Edit draft, explicitly record staff approval, and optionally mark sent via mock connector."""
    submission = db.scalar(
        select(Submission).where(
            Submission.id == submission_id,
            Submission.case_id == case.id,
            Submission.hospital_id == case.hospital_id,
        )
    )
    if submission is None:
        raise LookupError("Submission not found")
    if submission.sent_at is not None:
        raise ValueError("Sent submissions are immutable and cannot be modified.")

    now = utc_now()
    if draft_text is not None:
        cleaned = draft_text.strip()
        if not cleaned:
            raise ValueError("Submission draft text cannot be empty.")
        submission.draft_text = cleaned

    if mark_sent and not (approve or submission.approved_by):
        raise ValueError("Staff must explicitly approve the submission before marking it as sent.")

    action = "submission.edited"
    if approve and submission.approved_by is None:
        submission.approved_by = actor.id
        submission.approved_at = now
        submission.status = "approved"
        action = "submission.approved"

    if mark_sent:
        connector = get_connector(submission.connector_key)
        receipt = connector.send_submission(
            {
                "case_id": case.id,
                "case_number": case.case_number,
                "submission_type": submission.submission_type,
                "rule_set_id": submission.rule_set_id,
                "draft_text": submission.draft_text,
                "approved_by": submission.approved_by,
            }
        )
        submission.external_ref = receipt.external_ref
        submission.sent_at = now
        submission.status = "sent"
        action = "submission.sent"

    db.add(
        AuditEvent(
            hospital_id=case.hospital_id,
            actor_id=actor.id,
            action=action,
            entity_type="submission",
            entity_id=submission.id,
            metadata_json={
                "case_id": case.id,
                "status": submission.status,
                "rule_set_id": submission.rule_set_id,
                "external_ref": submission.external_ref,
            },
            occurred_at=now,
        )
    )
    db.commit()
    db.refresh(submission)
    return submission


def create_insurer_query(
    db: Session,
    *,
    case: Case,
    actor: User,
    query_text: str,
) -> InsurerQuery:
    """Record an incoming untrusted insurer query message."""
    cleaned = query_text.strip()
    if not cleaned:
        raise ValueError("Query text cannot be empty.")
    now = utc_now()
    query = InsurerQuery(
        hospital_id=case.hospital_id,
        case_id=case.id,
        query_text=cleaned,
        status="open",
        received_at=now,
    )
    db.add(query)
    db.flush()
    db.add(
        AuditEvent(
            hospital_id=case.hospital_id,
            actor_id=actor.id,
            action="insurer_query.received",
            entity_type="insurer_query",
            entity_id=query.id,
            metadata_json={"case_id": case.id},
            occurred_at=now,
        )
    )
    db.commit()
    db.refresh(query)
    return query


def draft_insurer_query_reply(
    db: Session,
    *,
    case: Case,
    query_id: str,
    actor: User,
    provider: DraftingProvider,
    confidence_threshold: float,
) -> InsurerQuery:
    """Generate a source-linked draft reply for staff review (never auto-sent)."""
    query = db.scalar(
        select(InsurerQuery).where(
            InsurerQuery.id == query_id,
            InsurerQuery.case_id == case.id,
            InsurerQuery.hospital_id == case.hospital_id,
        )
    )
    if query is None:
        raise LookupError("Insurer query not found")
    if query.replied_at is not None:
        raise ValueError("Query has already been replied to.")

    sources = _build_sources(case)
    findings = evaluate_extracted_field_findings(
        case,
        case.extracted_fields,
        confidence_threshold_override=confidence_threshold,
    )
    draft = provider.draft_query_reply(
        case_number=case.case_number,
        query_text=query.query_text,
        sources=sources,
        findings_summary=[f.message for f in findings],
    )
    query.draft_reply = draft.draft_text
    query.draft_sources_json = [s.model_dump() for s in draft.sources]
    query.status = "drafted"
    db.add(
        AuditEvent(
            hospital_id=case.hospital_id,
            actor_id=actor.id,
            action="insurer_query.drafted",
            entity_type="insurer_query",
            entity_id=query.id,
            metadata_json={"case_id": case.id},
            occurred_at=utc_now(),
        )
    )
    db.commit()
    db.refresh(query)
    return query


def update_or_send_query_reply(
    db: Session,
    *,
    case: Case,
    query_id: str,
    actor: User,
    draft_reply: str | None,
    approve: bool,
    mark_sent: bool,
) -> InsurerQuery:
    """Edit query reply, explicitly approve, and optionally mark replied via mock connector."""
    query = db.scalar(
        select(InsurerQuery).where(
            InsurerQuery.id == query_id,
            InsurerQuery.case_id == case.id,
            InsurerQuery.hospital_id == case.hospital_id,
        )
    )
    if query is None:
        raise LookupError("Insurer query not found")
    if query.replied_at is not None:
        raise ValueError("Sent query replies are immutable.")

    now = utc_now()
    if draft_reply is not None:
        cleaned = draft_reply.strip()
        if not cleaned:
            raise ValueError("Reply text cannot be empty.")
        query.draft_reply = cleaned
        if query.status == "open":
            query.status = "drafted"

    if mark_sent and not (query.draft_reply and query.draft_reply.strip()):
        raise ValueError("A drafted reply is required before marking as replied.")
    if mark_sent and not (approve or query.approved_by):
        raise ValueError("Staff must explicitly approve the reply before marking it as sent.")

    action = "insurer_query.edited"
    if approve and query.approved_by is None:
        query.approved_by = actor.id
        query.approved_at = now
        query.status = "approved"
        action = "insurer_query.approved"

    if mark_sent:
        connector = get_connector(case.rule_set.connector_key)
        receipt = connector.send_query_reply(
            {
                "case_id": case.id,
                "query_id": query.id,
                "reply_text": query.draft_reply,
                "approved_by": query.approved_by,
            }
        )
        query.replied_at = now
        query.status = "replied"
        action = "insurer_query.replied"
        meta = {"case_id": case.id, "external_ref": receipt.external_ref}
    else:
        meta = {"case_id": case.id, "status": query.status}

    db.add(
        AuditEvent(
            hospital_id=case.hospital_id,
            actor_id=actor.id,
            action=action,
            entity_type="insurer_query",
            entity_id=query.id,
            metadata_json=meta,
            occurred_at=now,
        )
    )
    db.commit()
    db.refresh(query)
    return query
