from collections import Counter, defaultdict
from datetime import datetime, timezone
from statistics import median
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.database import utc_now
from app.models.entities import Case, ExtractedField, InsurerQuery
from app.modules.rules.service import evaluate_extracted_field_findings

TERMINAL_STATUSES: frozenset[str] = frozenset({"discharged", "denied"})


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_delay_report(db: Session, *, hospital_id: str) -> dict[str, Any]:
    """Compute stage durations, delay causes, and owner workload for one hospital."""
    now = utc_now()
    cases = list(
        db.scalars(
            select(Case)
            .where(Case.hospital_id == hospital_id)
            .options(
                selectinload(Case.owner),
                selectinload(Case.patient),
                selectinload(Case.rule_set),
                selectinload(Case.checklist_items),
                selectinload(Case.extracted_fields).selectinload(ExtractedField.document),
                selectinload(Case.status_events),
                selectinload(Case.insurer_queries),
            )
        ).all()
    )

    stage_minutes: dict[str, list[float]] = defaultdict(list)
    missing_item_counter: Counter[str] = Counter()
    finding_category_counter: Counter[str] = Counter()
    owner_open: Counter[str] = Counter()
    owner_overdue: Counter[str] = Counter()
    owner_names: dict[str, str] = {}

    open_cases = 0
    overdue_cases = 0
    open_queries = 0
    discharge_prep_minutes: list[float] = []

    for case in cases:
        is_open = case.status not in TERMINAL_STATUSES
        if is_open:
            open_cases += 1
            owner_key = case.owner.id if case.owner else "unassigned"
            owner_names[owner_key] = case.owner.name if case.owner else "Unassigned"
            owner_open[owner_key] += 1
            if case.sla_due_at is not None and now > _ensure_utc(case.sla_due_at):
                overdue_cases += 1
                owner_overdue[owner_key] += 1

        # Stage duration breakdown from ordered status_events
        ordered_events = sorted(case.status_events, key=lambda ev: _ensure_utc(ev.changed_at))
        for idx, ev in enumerate(ordered_events):
            start_dt = _ensure_utc(ev.changed_at)
            if idx + 1 < len(ordered_events):
                end_dt = _ensure_utc(ordered_events[idx + 1].changed_at)
            elif is_open:
                end_dt = now
            else:
                continue
            delta_min = max(0.0, (end_dt - start_dt).total_seconds() / 60.0)
            stage_minutes[ev.to_status].append(delta_min)

        # Discharge order elapsed time
        if case.discharge_ordered_at is not None:
            d_start = _ensure_utc(case.discharge_ordered_at)
            submitted_ev = next(
                (
                    ev
                    for ev in ordered_events
                    if ev.to_status in {"discharge_submitted", "authorised", "discharged"}
                    and _ensure_utc(ev.changed_at) >= d_start
                ),
                None,
            )
            d_end = _ensure_utc(submitted_ev.changed_at) if submitted_ev else now
            discharge_prep_minutes.append(max(0.0, (d_end - d_start).total_seconds() / 60.0))

        # Delay causes: missing items
        for item in case.checklist_items:
            if item.status == "missing" and is_open:
                missing_item_counter[item.label] += 1

        # Delay causes: open insurer queries
        for qry in case.insurer_queries:
            if isinstance(qry, InsurerQuery) and qry.replied_at is None:
                open_queries += 1

        # Delay causes: active rule findings
        if is_open:
            findings = evaluate_extracted_field_findings(case, case.extracted_fields)
            for finding in findings:
                finding_category_counter[finding.category] += 1

    stage_durations = [
        {
            "stage": stage,
            "sample_count": len(vals),
            "avg_minutes": round(sum(vals) / len(vals), 1),
            "median_minutes": round(float(median(vals)), 1),
        }
        for stage, vals in sorted(
            stage_minutes.items(),
            key=lambda kv: sum(kv[1]) / len(kv[1]),
            reverse=True,
        )
    ]

    delay_causes: list[dict[str, Any]] = []
    for label, count in missing_item_counter.most_common(6):
        delay_causes.append({"cause_type": "missing_item", "label": label, "count": count})
    for category, count in finding_category_counter.most_common(5):
        delay_causes.append(
            {
                "cause_type": "rule_finding",
                "label": f"Flag: {category.replace('_', ' ')}",
                "count": count,
            }
        )
    if open_queries > 0:
        delay_causes.append(
            {
                "cause_type": "insurer_query",
                "label": "Open unanswered insurer queries",
                "count": open_queries,
            }
        )
    if overdue_cases > 0:
        delay_causes.append(
            {
                "cause_type": "sla_overdue",
                "label": "Cases past synthetic SLA target",
                "count": overdue_cases,
            }
        )
    delay_causes.sort(key=lambda d: int(d["count"]), reverse=True)

    owner_workload = [
        {
            "owner_id": owner_key,
            "owner_name": owner_names[owner_key],
            "open_cases": count,
            "overdue_cases": owner_overdue.get(owner_key, 0),
        }
        for owner_key, count in owner_open.most_common()
    ]

    avg_discharge_min = (
        round(sum(discharge_prep_minutes) / len(discharge_prep_minutes), 1)
        if discharge_prep_minutes
        else None
    )

    return {
        "generated_at": now,
        "total_cases": len(cases),
        "open_cases": open_cases,
        "overdue_cases": overdue_cases,
        "open_queries": open_queries,
        "avg_discharge_to_submission_minutes": avg_discharge_min,
        "stage_durations": stage_durations,
        "delay_causes": delay_causes,
        "owner_workload": owner_workload,
    }
