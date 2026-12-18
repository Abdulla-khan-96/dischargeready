from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)


class DemoAccountOut(BaseModel):
    email: str
    name: str
    role: str
    hospital_code: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_seconds: int
    user: "UserOut"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    hospital_id: str
    name: str
    email: str
    role: str


class PatientOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    synthetic_mrn: str
    full_name: str
    dob: str
    insurer_member_id: str


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    case_id: str
    doc_type: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    uploaded_by: str
    uploaded_at: datetime
    extraction_status: str
    extraction_error: str | None = None
    extracted_at: datetime | None = None


class DocumentUrlOut(BaseModel):
    document_id: str
    url: str
    expires_in_seconds: int


class ChecklistItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    item_key: str
    label: str
    required_doc_type: str | None
    stage: str
    status: str
    assigned_role: str
    completed_by: str | None
    completed_at: datetime | None


class StatusEventOut(BaseModel):
    id: str
    from_status: str | None
    to_status: str
    actor_id: str
    actor_name: str
    note: str
    changed_at: datetime


class TimersOut(BaseModel):
    elapsed_in_stage_seconds: int
    elapsed_since_discharge_order_seconds: int | None
    sla_remaining_seconds: int | None
    is_sla_overdue: bool


class CaseSummaryOut(BaseModel):
    id: str
    hospital_id: str
    case_number: str
    procedure_name: str
    insurer_name: str
    status: str
    patient: PatientOut
    owner: UserOut | None
    admitted_at: datetime
    discharge_ordered_at: datetime | None
    status_changed_at: datetime
    sla_due_at: datetime | None
    timers: TimersOut
    missing_count: int
    missing_discharge_count: int
    missing_labels: list[str]
    allowed_next_statuses: list[str]


class ExtractedFieldOut(BaseModel):
    id: str
    document_id: str
    document_filename: str
    document_type: str
    field_name: str
    value: str
    original_value: str | None = None
    page_number: int
    evidence_text: str
    confidence: float
    status: str
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None


class RuleFindingOut(BaseModel):
    finding_code: str
    severity: str
    category: str
    field_name: str
    message: str
    field_ids: list[str]
    document_ids: list[str]
    is_synthetic_rule: bool


class CaseChecksOut(BaseModel):
    checklist_items: list[ChecklistItemOut]
    findings: list[RuleFindingOut]


class SubmissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    case_id: str
    rule_set_id: str
    rule_set_version: str
    submission_type: str
    status: str
    draft_text: str
    sources_json: list[dict[str, Any]] | None = None
    approved_by: str | None = None
    approved_at: datetime | None = None
    connector_key: str
    external_ref: str | None = None
    sent_at: datetime | None = None
    created_at: datetime


class InsurerQueryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    case_id: str
    query_text: str
    status: str
    received_at: datetime
    draft_reply: str | None = None
    draft_sources_json: list[dict[str, Any]] | None = None
    approved_by: str | None = None
    approved_at: datetime | None = None
    replied_at: datetime | None = None


class CaseDetailOut(CaseSummaryOut):
    rule_set_version: str
    is_synthetic_rule: bool
    documents: list[DocumentOut]
    checklist_items: list[ChecklistItemOut]
    extracted_fields: list[ExtractedFieldOut]
    findings: list[RuleFindingOut]
    submissions: list[SubmissionOut]
    insurer_queries: list[InsurerQueryOut]
    status_events: list[StatusEventOut]


class CreateCaseIn(BaseModel):
    patient_name: str = Field(min_length=2, max_length=200)
    synthetic_mrn: str = Field(min_length=2, max_length=64)
    dob: str = Field(min_length=4, max_length=20)
    insurer_member_id: str = Field(min_length=2, max_length=100)
    owner_id: str | None = None
    actor_id: str
    initial_status: Literal["admitted", "preauth_preparing", "discharge_ordered"] = "admitted"


class UpdateCaseIn(BaseModel):
    owner_id: str | None = None
    status: str | None = None
    actor_id: str
    note: str = Field(default="", max_length=500)


class UpdateChecklistItemIn(BaseModel):
    status: Literal["missing", "satisfied", "waived"]
    actor_id: str


class UpdateExtractedFieldIn(BaseModel):
    value: str = Field(min_length=1, max_length=500)
    actor_id: str
    note: str = Field(default="", max_length=500)


class CreateDraftIn(BaseModel):
    submission_type: Literal["preauth_request", "discharge_request"] = "discharge_request"


class UpdateSubmissionIn(BaseModel):
    draft_text: str | None = Field(default=None, max_length=6000)
    approve: bool = False
    mark_sent: bool = False


class CreateQueryIn(BaseModel):
    query_text: str = Field(min_length=2, max_length=3000)


class UpdateQueryIn(BaseModel):
    draft_reply: str | None = Field(default=None, max_length=6000)
    approve: bool = False
    mark_sent: bool = False


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    hospital_id: str
    actor_id: str
    action: str
    entity_type: str
    entity_id: str
    metadata_json: dict[str, Any]
    occurred_at: datetime


class RuleSetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    hospital_id: str
    insurer_name: str
    procedure_code: str
    procedure_name: str
    version: str
    is_synthetic: bool
    is_active: bool
    connector_key: str
    rules_json: dict[str, Any]
    created_at: datetime


class CreateRuleSetIn(BaseModel):
    insurer_name: str = Field(min_length=2, max_length=150)
    procedure_code: str = Field(min_length=2, max_length=64)
    procedure_name: str = Field(min_length=2, max_length=200)
    version: str = Field(min_length=1, max_length=32)
    connector_key: str = Field(default="mock_insurer_a", min_length=2, max_length=64)
    is_synthetic: bool = True
    rules_json: dict[str, Any]


class HospitalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    code: str
    config_json: dict[str, Any]
    created_at: datetime


class CreateHospitalIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    code: str = Field(min_length=2, max_length=64)
    admin_name: str = Field(min_length=2, max_length=150)
    admin_email: str = Field(min_length=3, max_length=200)
    admin_password: str = Field(min_length=8, max_length=200)
    insurer_name: str = Field(default="Synthetic Insurer A", min_length=2, max_length=150)
    connector_key: str = Field(default="mock_insurer_a", min_length=2, max_length=64)


class StageDurationOut(BaseModel):
    stage: str
    sample_count: int
    avg_minutes: float
    median_minutes: float


class DelayCauseOut(BaseModel):
    cause_type: str
    label: str
    count: int


class OwnerWorkloadOut(BaseModel):
    owner_id: str
    owner_name: str
    open_cases: int
    overdue_cases: int


class DelayReportOut(BaseModel):
    generated_at: datetime
    total_cases: int
    open_cases: int
    overdue_cases: int
    open_queries: int
    avg_discharge_to_submission_minutes: float | None
    stage_durations: list[StageDurationOut]
    delay_causes: list[DelayCauseOut]
    owner_workload: list[OwnerWorkloadOut]
