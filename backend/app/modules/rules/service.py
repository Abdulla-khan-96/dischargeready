from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import utc_now
from app.models.entities import Case, ChecklistItem, Document, ExtractedField, RuleSet

CHECKLIST_STATUSES: tuple[str, ...] = ("missing", "satisfied", "waived")

DEFAULT_EXTRACTION_RULES: dict[str, Any] = {
    "confidence_threshold": 0.80,
    "patient_match_fields": {
        "patient_name": "full_name",
        "dob": "dob",
        "insurer_member_id": "insurer_member_id",
    },
    "date_order_rules": [
        ["admission_date", "surgery_date"],
        ["surgery_date", "discharge_date"],
    ],
    "bill_total_rule": {
        "components": ["subtotal_amount", "pharmacy_amount", "implant_amount"],
        "total_field": "final_bill_total",
        "tolerance": "0.01",
    },
    "limits": {
        "final_bill_total_max": "45000.00",
        "compare_against_preauth": True,
    },
}


@dataclass(frozen=True)
class RuleFinding:
    """Deterministic validation or review flag computed by ordinary code."""

    finding_code: str
    severity: str
    category: str
    field_name: str
    message: str
    field_ids: list[str]
    document_ids: list[str]
    is_synthetic_rule: bool


def create_checklist_for_case(db: Session, case: Case, rule_set: RuleSet) -> list[ChecklistItem]:
    """Instantiate checklist items for a case from its versioned rule set."""
    raw_items: Any = rule_set.rules_json.get("checklist", [])
    created: list[ChecklistItem] = []
    if not isinstance(raw_items, list):
        return created

    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        item = ChecklistItem(
            hospital_id=case.hospital_id,
            case_id=case.id,
            item_key=str(entry["item_key"]),
            label=str(entry["label"]),
            required_doc_type=(
                str(entry["required_doc_type"]) if entry.get("required_doc_type") else None
            ),
            stage=str(entry.get("stage", "discharge")),
            status="missing",
            assigned_role=str(entry.get("assigned_role", "desk_executive")),
        )
        db.add(item)
        created.append(item)
    return created


def evaluate_case_checklist(db: Session, case_id: str) -> list[ChecklistItem]:
    """Deterministically mark document-backed checklist items satisfied when uploaded."""
    doc_types = set(
        db.scalars(select(Document.doc_type).where(Document.case_id == case_id)).all()
    )
    items = list(
        db.scalars(
            select(ChecklistItem)
            .where(ChecklistItem.case_id == case_id)
            .order_by(ChecklistItem.stage, ChecklistItem.label)
        ).all()
    )
    now = utc_now()
    for item in items:
        if item.status == "waived":
            continue
        if item.required_doc_type is not None:
            if item.required_doc_type in doc_types and item.status != "satisfied":
                item.status = "satisfied"
                item.completed_at = now
            elif item.required_doc_type not in doc_types and item.status == "satisfied":
                item.status = "missing"
                item.completed_at = None
                item.completed_by = None
    db.flush()
    return items


def _normalize_text(value: str) -> str:
    return " ".join(value.strip().lower().split())


def _parse_iso_date(value: str) -> date | None:
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _parse_decimal(value: str) -> Decimal | None:
    cleaned = value.strip().replace(",", "").replace("₹", "")
    for prefix in ("INR", "Rs.", "Rs"):
        if cleaned.upper().startswith(prefix.upper()):
            cleaned = cleaned[len(prefix) :].strip()
    try:
        parsed = Decimal(cleaned)
    except InvalidOperation:
        return None
    if not parsed.is_finite():
        return None
    return parsed


def _pick_effective_field(rows: list[ExtractedField]) -> ExtractedField:
    """Prefer staff-reviewed rows, then highest confidence, then most recent."""
    priority = {"corrected": 3, "confirmed": 2, "extracted": 1, "needs_review": 0}
    return max(
        rows,
        key=lambda r: (priority.get(r.status, 0), r.confidence, r.updated_at),
    )


def evaluate_extracted_field_findings(
    case: Case,
    extracted_fields: list[ExtractedField],
    *,
    confidence_threshold_override: float | None = None,
) -> list[RuleFinding]:
    """Run deterministic mismatch, conflict, date-order, bill-total, and limit checks."""
    rules_json = case.rule_set.rules_json if case.rule_set else {}
    is_synthetic = bool(case.rule_set.is_synthetic) if case.rule_set else True

    threshold_raw = (
        confidence_threshold_override
        if confidence_threshold_override is not None
        else rules_json.get("confidence_threshold", DEFAULT_EXTRACTION_RULES["confidence_threshold"])
    )
    threshold = float(threshold_raw)
    findings: list[RuleFinding] = []

    by_name: dict[str, list[ExtractedField]] = {}
    for field in extracted_fields:
        by_name.setdefault(field.field_name, []).append(field)

    # 1. Low-confidence flags (cleared once staff confirms or corrects)
    for field in extracted_fields:
        if field.status not in {"confirmed", "corrected"} and field.confidence < threshold:
            findings.append(
                RuleFinding(
                    finding_code="low_confidence",
                    severity="warning",
                    category="low_confidence",
                    field_name=field.field_name,
                    message=(
                        f"{field.field_name} has low extraction confidence "
                        f"({int(round(field.confidence * 100))}% < {int(round(threshold * 100))}%). "
                        "Please verify against the source page."
                    ),
                    field_ids=[field.id],
                    document_ids=[field.document_id],
                    is_synthetic_rule=is_synthetic,
                )
            )

    # 2. Cross-document conflict detection
    for field_name, rows in sorted(by_name.items()):
        distinct = {_normalize_text(r.value) for r in rows}
        if len(distinct) > 1:
            unique_values = ", ".join(sorted({r.value.strip() for r in rows}))
            findings.append(
                RuleFinding(
                    finding_code="cross_doc_conflict",
                    severity="error",
                    category="conflict",
                    field_name=field_name,
                    message=(
                        f"Conflicting values extracted for {field_name} across documents: "
                        f"{unique_values}."
                    ),
                    field_ids=[r.id for r in rows],
                    document_ids=sorted({r.document_id for r in rows}),
                    is_synthetic_rule=is_synthetic,
                )
            )

    # 3. Patient-record match checks
    patient_match_cfg = rules_json.get(
        "patient_match_fields", DEFAULT_EXTRACTION_RULES["patient_match_fields"]
    )
    if isinstance(patient_match_cfg, dict) and case.patient is not None:
        for field_name, patient_attr in patient_match_cfg.items():
            rows = by_name.get(str(field_name), [])
            expected_raw = getattr(case.patient, str(patient_attr), "")
            if not expected_raw:
                continue
            expected_norm = _normalize_text(str(expected_raw))
            for row in rows:
                actual_norm = _normalize_text(row.value)
                # Allow benign "(Synthetic)" suffix mismatch only when exact base matches? No: strict match!
                if actual_norm != expected_norm:
                    findings.append(
                        RuleFinding(
                            finding_code="patient_record_mismatch",
                            severity="error",
                            category="mismatch",
                            field_name=str(field_name),
                            message=(
                                f"{field_name} mismatch: document shows '{row.value}', "
                                f"case record has '{expected_raw}'."
                            ),
                            field_ids=[row.id],
                            document_ids=[row.document_id],
                            is_synthetic_rule=is_synthetic,
                        )
                    )

    # 4. Date order checks
    date_order_rules = rules_json.get(
        "date_order_rules", DEFAULT_EXTRACTION_RULES["date_order_rules"]
    )
    parsed_dates: dict[str, tuple[date, ExtractedField]] = {}
    for date_field in ("admission_date", "surgery_date", "discharge_date"):
        rows = by_name.get(date_field)
        if not rows:
            continue
        effective = _pick_effective_field(rows)
        parsed = _parse_iso_date(effective.value)
        if parsed is None:
            findings.append(
                RuleFinding(
                    finding_code="invalid_date_format",
                    severity="error",
                    category="invalid_format",
                    field_name=date_field,
                    message=(
                        f"{date_field} value '{effective.value}' is not a valid YYYY-MM-DD date."
                    ),
                    field_ids=[effective.id],
                    document_ids=[effective.document_id],
                    is_synthetic_rule=is_synthetic,
                )
            )
        else:
            parsed_dates[date_field] = (parsed, effective)

    if isinstance(date_order_rules, list):
        for pair in date_order_rules:
            if not isinstance(pair, list) or len(pair) != 2:
                continue
            earlier_name, later_name = str(pair[0]), str(pair[1])
            if earlier_name in parsed_dates and later_name in parsed_dates:
                earlier_dt, earlier_row = parsed_dates[earlier_name]
                later_dt, later_row = parsed_dates[later_name]
                if earlier_dt > later_dt:
                    findings.append(
                        RuleFinding(
                            finding_code="date_order_violation",
                            severity="error",
                            category="date_order",
                            field_name=later_name,
                            message=(
                                f"Date order error: {earlier_name} ({earlier_dt.isoformat()}) "
                                f"is after {later_name} ({later_dt.isoformat()})."
                            ),
                            field_ids=[earlier_row.id, later_row.id],
                            document_ids=sorted({earlier_row.document_id, later_row.document_id}),
                            is_synthetic_rule=is_synthetic,
                        )
                    )

    # 5. Bill total arithmetic check using Decimal
    amount_fields = (
        "preauth_approved_amount",
        "subtotal_amount",
        "pharmacy_amount",
        "implant_amount",
        "final_bill_total",
    )
    parsed_amounts: dict[str, tuple[Decimal, ExtractedField]] = {}
    for amt_field in amount_fields:
        rows = by_name.get(amt_field)
        if not rows:
            continue
        effective = _pick_effective_field(rows)
        parsed_amt = _parse_decimal(effective.value)
        if parsed_amt is None:
            findings.append(
                RuleFinding(
                    finding_code="invalid_amount_format",
                    severity="error",
                    category="invalid_format",
                    field_name=amt_field,
                    message=f"{amt_field} value '{effective.value}' is not a valid numeric amount.",
                    field_ids=[effective.id],
                    document_ids=[effective.document_id],
                    is_synthetic_rule=is_synthetic,
                )
            )
        else:
            parsed_amounts[amt_field] = (parsed_amt, effective)

    bill_rule = rules_json.get("bill_total_rule", DEFAULT_EXTRACTION_RULES["bill_total_rule"])
    if isinstance(bill_rule, dict):
        components = [str(c) for c in bill_rule.get("components", [])]
        total_field = str(bill_rule.get("total_field", "final_bill_total"))
        tolerance = _parse_decimal(str(bill_rule.get("tolerance", "0.01"))) or Decimal("0.01")
        present_components = [c for c in components if c in parsed_amounts]
        if total_field in parsed_amounts and present_components:
            expected_sum = sum(
                (parsed_amounts[c][0] for c in present_components),
                start=Decimal("0.00"),
            )
            actual_total, total_row = parsed_amounts[total_field]
            diff = abs(expected_sum - actual_total)
            if diff > tolerance:
                breakdown = " + ".join(
                    f"{c}={parsed_amounts[c][0]:.2f}" for c in present_components
                )
                findings.append(
                    RuleFinding(
                        finding_code="bill_total_mismatch",
                        severity="error",
                        category="bill_total",
                        field_name=total_field,
                        message=(
                            f"Bill total mismatch: {breakdown} sums to {expected_sum:.2f}, "
                            f"but {total_field} is {actual_total:.2f} (diff {diff:.2f})."
                        ),
                        field_ids=[parsed_amounts[c][1].id for c in present_components]
                        + [total_row.id],
                        document_ids=sorted(
                            {parsed_amounts[c][1].document_id for c in present_components}
                            | {total_row.document_id}
                        ),
                        is_synthetic_rule=is_synthetic,
                    )
                )

    # 6. Synthetic limit checks
    limits_rule = rules_json.get("limits", DEFAULT_EXTRACTION_RULES["limits"])
    if isinstance(limits_rule, dict) and "final_bill_total" in parsed_amounts:
        final_total, final_row = parsed_amounts["final_bill_total"]
        max_raw = limits_rule.get("final_bill_total_max")
        if max_raw is not None:
            max_limit = _parse_decimal(str(max_raw))
            if max_limit is not None and final_total > max_limit:
                findings.append(
                    RuleFinding(
                        finding_code="synthetic_limit_exceeded",
                        severity="warning",
                        category="limit",
                        field_name="final_bill_total",
                        message=(
                            f"Final bill total ({final_total:.2f}) exceeds synthetic sample "
                            f"package ceiling ({max_limit:.2f}) by {(final_total - max_limit):.2f}."
                        ),
                        field_ids=[final_row.id],
                        document_ids=[final_row.document_id],
                        is_synthetic_rule=is_synthetic,
                    )
                )
        if bool(limits_rule.get("compare_against_preauth", True)) and (
            "preauth_approved_amount" in parsed_amounts
        ):
            approved_amt, approved_row = parsed_amounts["preauth_approved_amount"]
            if final_total > approved_amt:
                findings.append(
                    RuleFinding(
                        finding_code="exceeds_preauth_approved",
                        severity="warning",
                        category="limit",
                        field_name="final_bill_total",
                        message=(
                            f"Final bill total ({final_total:.2f}) exceeds approved pre-auth "
                            f"amount ({approved_amt:.2f}) by {(final_total - approved_amt):.2f}."
                        ),
                        field_ids=[final_row.id, approved_row.id],
                        document_ids=sorted({final_row.document_id, approved_row.document_id}),
                        is_synthetic_rule=is_synthetic,
                    )
                )

    return findings
