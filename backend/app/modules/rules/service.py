from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import utc_now
from app.models.entities import Case, ChecklistItem, Document, RuleSet

CHECKLIST_STATUSES: tuple[str, ...] = ("missing", "satisfied", "waived")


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
