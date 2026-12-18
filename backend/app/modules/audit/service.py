from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import utc_now
from app.models.entities import AuditEvent


def record_audit_event(
    db: Session,
    *,
    hospital_id: str,
    actor_id: str,
    action: str,
    entity_type: str,
    entity_id: str,
    metadata: dict[str, Any] | None = None,
) -> AuditEvent:
    """Append an immutable audit event (application exposes no edit/delete API)."""
    event = AuditEvent(
        hospital_id=hospital_id,
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        metadata_json=metadata or {},
        occurred_at=utc_now(),
    )
    db.add(event)
    db.flush()
    return event


def list_audit_events(
    db: Session,
    *,
    hospital_id: str,
    limit: int = 100,
    action_prefix: str | None = None,
) -> list[AuditEvent]:
    """Return recent audit events strictly scoped to one hospital."""
    stmt = (
        select(AuditEvent)
        .where(AuditEvent.hospital_id == hospital_id)
        .order_by(AuditEvent.occurred_at.desc())
        .limit(max(1, min(limit, 500)))
    )
    if action_prefix:
        stmt = stmt.where(AuditEvent.action.like(f"{action_prefix}%"))
    return list(db.scalars(stmt).all())
