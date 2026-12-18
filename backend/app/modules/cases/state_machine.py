from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

CASE_STATES: tuple[str, ...] = (
    "admitted",
    "preauth_preparing",
    "preauth_submitted",
    "preauth_decided",
    "discharge_ordered",
    "discharge_preparing",
    "discharge_submitted",
    "query_open",
    "authorised",
    "denied",
    "discharged",
)

ALLOWED_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "admitted": ("preauth_preparing", "discharge_ordered"),
    "preauth_preparing": ("preauth_submitted", "discharge_ordered"),
    "preauth_submitted": ("preauth_decided", "query_open", "denied"),
    "preauth_decided": ("discharge_ordered", "denied"),
    "discharge_ordered": ("discharge_preparing",),
    "discharge_preparing": ("discharge_submitted",),
    "discharge_submitted": ("query_open", "authorised", "denied"),
    "query_open": ("preauth_submitted", "discharge_preparing", "discharge_submitted"),
    "authorised": ("discharged",),
    "denied": ("preauth_preparing", "discharge_preparing", "discharged"),
    "discharged": (),
}


@dataclass(frozen=True)
class CaseTimers:
    """Deterministic elapsed and SLA timers computed in plain code."""

    elapsed_in_stage_seconds: int
    elapsed_since_discharge_order_seconds: int | None
    sla_remaining_seconds: int | None
    is_sla_overdue: bool


def ensure_utc(dt: datetime) -> datetime:
    """Normalize naive datetimes (e.g., SQLite test rows) to UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def validate_transition(from_status: str, to_status: str) -> None:
    """Raise ValueError if `to_status` is unknown or disallowed from `from_status`."""
    if to_status not in CASE_STATES:
        raise ValueError(f"Unknown case status: {to_status}")
    if from_status == to_status:
        raise ValueError(f"Case is already in status '{to_status}'")
    allowed = ALLOWED_TRANSITIONS.get(from_status, ())
    if to_status not in allowed:
        raise ValueError(f"Transition from '{from_status}' to '{to_status}' is not allowed")


def compute_sla_due_at(
    status: str, changed_at: datetime, rules_json: dict[str, Any]
) -> datetime | None:
    """Compute synthetic SLA deadline from rule configuration, if configured for `status`."""
    raw_slas = rules_json.get("sla_minutes_by_status", {})
    if not isinstance(raw_slas, dict):
        return None
    minutes = raw_slas.get(status)
    if isinstance(minutes, (int, float)) and minutes > 0:
        return ensure_utc(changed_at) + timedelta(minutes=float(minutes))
    return None


def compute_case_timers(
    status_changed_at: datetime,
    discharge_ordered_at: datetime | None,
    sla_due_at: datetime | None,
    now: datetime,
) -> CaseTimers:
    """Compute stage elapsed, discharge-prep elapsed, and SLA countdown timers."""
    now_utc = ensure_utc(now)
    stage_seconds = max(0, int((now_utc - ensure_utc(status_changed_at)).total_seconds()))

    discharge_seconds: int | None = None
    if discharge_ordered_at is not None:
        discharge_seconds = max(0, int((now_utc - ensure_utc(discharge_ordered_at)).total_seconds()))

    sla_remaining: int | None = None
    is_overdue = False
    if sla_due_at is not None:
        sla_remaining = int((ensure_utc(sla_due_at) - now_utc).total_seconds())
        is_overdue = sla_remaining < 0

    return CaseTimers(
        elapsed_in_stage_seconds=stage_seconds,
        elapsed_since_discharge_order_seconds=discharge_seconds,
        sla_remaining_seconds=sla_remaining,
        is_sla_overdue=is_overdue,
    )
