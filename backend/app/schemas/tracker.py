from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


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


class CaseDetailOut(CaseSummaryOut):
    rule_set_version: str
    is_synthetic_rule: bool
    documents: list[DocumentOut]
    checklist_items: list[ChecklistItemOut]
    extracted_fields: list[ExtractedFieldOut]
    findings: list[RuleFindingOut]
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
