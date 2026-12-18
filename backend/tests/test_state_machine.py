from datetime import datetime, timedelta, timezone

import pytest

from app.modules.cases.state_machine import (
    CASE_STATES,
    compute_case_timers,
    compute_sla_due_at,
    validate_transition,
)


def test_allowed_and_disallowed_transitions() -> None:
    validate_transition("admitted", "preauth_preparing")
    validate_transition("discharge_preparing", "discharge_submitted")
    validate_transition("query_open", "discharge_preparing")

    with pytest.raises(ValueError, match="not allowed"):
        validate_transition("admitted", "discharged")

    with pytest.raises(ValueError, match="already in status"):
        validate_transition("admitted", "admitted")

    with pytest.raises(ValueError, match="Unknown case status"):
        validate_transition("admitted", "nonexistent_state")

    assert len(CASE_STATES) == 11


def test_compute_sla_due_at_from_synthetic_rules() -> None:
    base = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)
    rules = {"sla_minutes_by_status": {"preauth_submitted": 60, "discharge_submitted": 180}}

    due = compute_sla_due_at("preauth_submitted", base, rules)
    assert due == base + timedelta(minutes=60)
    assert compute_sla_due_at("admitted", base, rules) is None


def test_compute_case_timers_handles_naive_and_overdue() -> None:
    now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
    stage_changed = datetime(2026, 12, 18, 10, 30)  # naive UTC from DB
    discharge_ordered = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)
    sla_due = datetime(2026, 12, 18, 11, 30, tzinfo=timezone.utc)

    timers = compute_case_timers(stage_changed, discharge_ordered, sla_due, now)
    assert timers.elapsed_in_stage_seconds == 5400
    assert timers.elapsed_since_discharge_order_seconds == 7200
    assert timers.sla_remaining_seconds == -1800
    assert timers.is_sla_overdue is True
