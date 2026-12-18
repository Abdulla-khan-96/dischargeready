from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.database import utc_now
from app.models.entities import (
    Case,
    ChecklistItem,
    ExtractedField,
    InsurerQuery,
    Patient,
    RuleSet,
    StatusEvent,
    Submission,
    User,
)
from app.modules.cases.state_machine import (
    ALLOWED_TRANSITIONS,
    compute_case_timers,
    compute_sla_due_at,
    validate_transition,
)
from app.modules.rules.service import (
    create_checklist_for_case,
    evaluate_extracted_field_findings,
)
from app.schemas.tracker import (
    CaseDetailOut,
    CaseSummaryOut,
    ChecklistItemOut,
    CreateCaseIn,
    DocumentOut,
    ExtractedFieldOut,
    InsurerQueryOut,
    PatientOut,
    RuleFindingOut,
    StatusEventOut,
    SubmissionOut,
    TimersOut,
    UpdateCaseIn,
    UpdateChecklistItemIn,
    UserOut,
)


def _to_timers_out(case: Case) -> TimersOut:
    timers = compute_case_timers(
        status_changed_at=case.status_changed_at,
        discharge_ordered_at=case.discharge_ordered_at,
        sla_due_at=case.sla_due_at,
        now=utc_now(),
    )
    return TimersOut(
        elapsed_in_stage_seconds=timers.elapsed_in_stage_seconds,
        elapsed_since_discharge_order_seconds=timers.elapsed_since_discharge_order_seconds,
        sla_remaining_seconds=timers.sla_remaining_seconds,
        is_sla_overdue=timers.is_sla_overdue,
    )


def serialize_case_summary(case: Case) -> CaseSummaryOut:
    missing_items = [item for item in case.checklist_items if item.status == "missing"]
    missing_discharge = [item for item in missing_items if item.stage == "discharge"]
    return CaseSummaryOut(
        id=case.id,
        hospital_id=case.hospital_id,
        case_number=case.case_number,
        procedure_name=case.procedure_name,
        insurer_name=case.insurer_name,
        status=case.status,
        patient=PatientOut.model_validate(case.patient),
        owner=UserOut.model_validate(case.owner) if case.owner else None,
        admitted_at=case.admitted_at,
        discharge_ordered_at=case.discharge_ordered_at,
        status_changed_at=case.status_changed_at,
        sla_due_at=case.sla_due_at,
        timers=_to_timers_out(case),
        missing_count=len(missing_items),
        missing_discharge_count=len(missing_discharge),
        missing_labels=[item.label for item in missing_items],
        allowed_next_statuses=list(ALLOWED_TRANSITIONS.get(case.status, ())),
    )


def serialize_extracted_field(field: ExtractedField) -> ExtractedFieldOut:
    """Serialize an extracted field with source document metadata."""
    return ExtractedFieldOut(
        id=field.id,
        document_id=field.document_id,
        document_filename=field.document.filename if field.document else "unknown",
        document_type=field.document.doc_type if field.document else "unknown",
        field_name=field.field_name,
        value=field.value,
        original_value=field.original_value,
        page_number=field.page_number,
        evidence_text=field.evidence_text,
        confidence=field.confidence,
        status=field.status,
        reviewed_by=field.reviewed_by,
        reviewed_at=field.reviewed_at,
    )


def serialize_submission(sub: Submission) -> SubmissionOut:
    return SubmissionOut(
        id=sub.id,
        case_id=sub.case_id,
        rule_set_id=sub.rule_set_id,
        rule_set_version=sub.rule_set.version if sub.rule_set else "unknown",
        submission_type=sub.submission_type,
        status=sub.status,
        draft_text=sub.draft_text,
        sources_json=sub.sources_json,
        approved_by=sub.approved_by,
        approved_at=sub.approved_at,
        connector_key=sub.connector_key,
        external_ref=sub.external_ref,
        sent_at=sub.sent_at,
        created_at=sub.created_at,
    )


def serialize_case_detail(
    case: Case,
    *,
    confidence_threshold: float | None = None,
) -> CaseDetailOut:
    summary = serialize_case_summary(case)
    ordered_events = sorted(
        case.status_events,
        key=lambda ev: (ev.changed_at, 0 if ev.from_status is None else 1),
        reverse=True,
    )
    findings = evaluate_extracted_field_findings(
        case,
        case.extracted_fields,
        confidence_threshold_override=confidence_threshold,
    )
    return CaseDetailOut(
        **summary.model_dump(),
        rule_set_version=case.rule_set.version,
        is_synthetic_rule=case.rule_set.is_synthetic,
        documents=[DocumentOut.model_validate(doc) for doc in case.documents],
        checklist_items=[ChecklistItemOut.model_validate(item) for item in case.checklist_items],
        extracted_fields=[serialize_extracted_field(f) for f in case.extracted_fields],
        findings=[
            RuleFindingOut(
                finding_code=f.finding_code,
                severity=f.severity,
                category=f.category,
                field_name=f.field_name,
                message=f.message,
                field_ids=f.field_ids,
                document_ids=f.document_ids,
                is_synthetic_rule=f.is_synthetic_rule,
            )
            for f in findings
        ],
        submissions=[serialize_submission(s) for s in case.submissions],
        insurer_queries=[InsurerQueryOut.model_validate(q) for q in case.insurer_queries],
        status_events=[
            StatusEventOut(
                id=ev.id,
                from_status=ev.from_status,
                to_status=ev.to_status,
                actor_id=ev.actor_id,
                actor_name=ev.actor.name if ev.actor else "Unknown",
                note=ev.note,
                changed_at=ev.changed_at,
            )
            for ev in ordered_events
        ],
    )


def list_cases_for_hospital(
    db: Session,
    *,
    hospital_id: str,
    status: str | None = None,
    owner_id: str | None = None,
    missing_only: bool = False,
) -> list[CaseSummaryOut]:
    stmt = (
        select(Case)
        .where(Case.hospital_id == hospital_id)
        .options(
            selectinload(Case.patient),
            selectinload(Case.owner),
            selectinload(Case.checklist_items),
        )
        .order_by(Case.status_changed_at.asc())
    )
    if status:
        stmt = stmt.where(Case.status == status)
    if owner_id:
        stmt = stmt.where(Case.owner_id == owner_id)

    cases = list(db.scalars(stmt).all())
    summaries = [serialize_case_summary(c) for c in cases]
    if missing_only:
        summaries = [s for s in summaries if s.missing_count > 0]
    return summaries


def get_case_detail_or_none(
    db: Session,
    case_id: str,
    *,
    hospital_id: str | None = None,
) -> Case | None:
    stmt = (
        select(Case)
        .where(Case.id == case_id)
        .options(
            selectinload(Case.patient),
            selectinload(Case.owner),
            selectinload(Case.rule_set),
            selectinload(Case.documents),
            selectinload(Case.checklist_items),
            selectinload(Case.extracted_fields).selectinload(ExtractedField.document),
            selectinload(Case.submissions).selectinload(Submission.rule_set),
            selectinload(Case.insurer_queries),
            selectinload(Case.status_events).selectinload(StatusEvent.actor),
        )
    )
    if hospital_id is not None:
        stmt = stmt.where(Case.hospital_id == hospital_id)
    return db.scalar(stmt)


def create_case(db: Session, payload: CreateCaseIn, *, hospital_id: str) -> Case:
    actor = db.scalar(
        select(User).where(User.id == payload.actor_id, User.hospital_id == hospital_id)
    )
    if actor is None:
        raise ValueError("Invalid actor_id for hospital")

    if payload.owner_id is not None:
        owner = db.scalar(
            select(User).where(User.id == payload.owner_id, User.hospital_id == hospital_id)
        )
        if owner is None:
            raise ValueError("Invalid owner_id for hospital")

    rule_set = db.scalar(
        select(RuleSet)
        .where(RuleSet.hospital_id == hospital_id, RuleSet.is_active.is_(True))
        .order_by(RuleSet.created_at.desc())
        .limit(1)
    )
    if rule_set is None:
        raise ValueError("No rule set configured for hospital")

    now = utc_now()
    existing_count = len(db.scalars(select(Case.id)).all())
    case_number = f"CASE-SYN-{1001 + existing_count}"

    patient = Patient(
        hospital_id=hospital_id,
        synthetic_mrn=payload.synthetic_mrn.strip(),
        full_name=payload.patient_name.strip(),
        dob=payload.dob.strip(),
        insurer_member_id=payload.insurer_member_id.strip(),
    )
    db.add(patient)
    db.flush()

    discharge_ordered_at = now if payload.initial_status == "discharge_ordered" else None
    sla_due_at = compute_sla_due_at(payload.initial_status, now, rule_set.rules_json)

    case = Case(
        hospital_id=hospital_id,
        patient_id=patient.id,
        owner_id=payload.owner_id or actor.id,
        rule_set_id=rule_set.id,
        case_number=case_number,
        procedure_name=rule_set.procedure_name,
        insurer_name=rule_set.insurer_name,
        status=payload.initial_status,
        admitted_at=now,
        discharge_ordered_at=discharge_ordered_at,
        status_changed_at=now,
        sla_due_at=sla_due_at,
    )
    db.add(case)
    db.flush()

    create_checklist_for_case(db, case, rule_set)
    db.add(
        StatusEvent(
            hospital_id=hospital_id,
            case_id=case.id,
            from_status=None,
            to_status=payload.initial_status,
            actor_id=actor.id,
            note="Case created",
            changed_at=now,
        )
    )
    db.commit()

    loaded = get_case_detail_or_none(db, case.id, hospital_id=hospital_id)
    assert loaded is not None
    return loaded


def update_case(db: Session, case: Case, payload: UpdateCaseIn) -> Case:
    actor = db.scalar(
        select(User).where(User.id == payload.actor_id, User.hospital_id == case.hospital_id)
    )
    if actor is None:
        raise ValueError("Invalid actor_id for hospital")

    if payload.owner_id is not None and payload.owner_id != case.owner_id:
        owner = db.scalar(
            select(User).where(User.id == payload.owner_id, User.hospital_id == case.hospital_id)
        )
        if owner is None:
            raise ValueError("Invalid owner_id for hospital")
        case.owner_id = owner.id

    if payload.status is not None and payload.status != case.status:
        validate_transition(case.status, payload.status)
        now = utc_now()
        old_status = case.status
        case.status = payload.status
        case.status_changed_at = now
        if payload.status == "discharge_ordered" and case.discharge_ordered_at is None:
            case.discharge_ordered_at = now
        case.sla_due_at = compute_sla_due_at(
            payload.status, now, case.rule_set.rules_json
        )
        db.add(
            StatusEvent(
                hospital_id=case.hospital_id,
                case_id=case.id,
                from_status=old_status,
                to_status=payload.status,
                actor_id=actor.id,
                note=payload.note.strip(),
                changed_at=now,
            )
        )

    db.commit()
    db.expire_all()
    loaded = get_case_detail_or_none(db, case.id)
    assert loaded is not None
    return loaded


def update_checklist_item(
    db: Session, case: Case, item_id: str, payload: UpdateChecklistItemIn
) -> ChecklistItem:
    actor = db.scalar(
        select(User).where(User.id == payload.actor_id, User.hospital_id == case.hospital_id)
    )
    if actor is None:
        raise ValueError("Invalid actor_id for hospital")

    item = db.scalar(
        select(ChecklistItem).where(
            ChecklistItem.id == item_id, ChecklistItem.case_id == case.id
        )
    )
    if item is None:
        raise LookupError("Checklist item not found")

    item.status = payload.status
    if payload.status in {"satisfied", "waived"}:
        item.completed_by = actor.id
        item.completed_at = utc_now()
    else:
        item.completed_by = None
        item.completed_at = None

    db.commit()
    db.refresh(item)
    return item
