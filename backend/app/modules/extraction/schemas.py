from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ExtractionFieldName = Literal[
    "patient_name",
    "dob",
    "insurer_member_id",
    "admission_date",
    "surgery_date",
    "discharge_date",
    "procedure_name",
    "diagnosis",
    "preauth_approved_amount",
    "subtotal_amount",
    "pharmacy_amount",
    "implant_amount",
    "final_bill_total",
    "implant_serial_number",
]

ALLOWED_EXTRACTION_FIELDS: tuple[str, ...] = (
    "patient_name",
    "dob",
    "insurer_member_id",
    "admission_date",
    "surgery_date",
    "discharge_date",
    "procedure_name",
    "diagnosis",
    "preauth_approved_amount",
    "subtotal_amount",
    "pharmacy_amount",
    "implant_amount",
    "final_bill_total",
    "implant_serial_number",
)

FIELD_LABELS: dict[str, str] = {
    "patient_name": "Patient Name",
    "dob": "Date of Birth",
    "insurer_member_id": "Insurer Member ID",
    "admission_date": "Admission Date",
    "surgery_date": "Surgery Date",
    "discharge_date": "Discharge Date",
    "procedure_name": "Procedure",
    "diagnosis": "Diagnosis",
    "preauth_approved_amount": "Pre-Auth Approved Amount",
    "subtotal_amount": "Hospital Subtotal",
    "pharmacy_amount": "Pharmacy & Consumables",
    "implant_amount": "Implant / IOL Amount",
    "final_bill_total": "Final Bill Total",
    "implant_serial_number": "IOL Serial Number",
}


class ExtractionCandidate(BaseModel):
    """Schema-validated extracted value linked to a document page and quote."""

    model_config = ConfigDict(extra="forbid")

    field_name: ExtractionFieldName
    value: str = Field(min_length=1, max_length=500)
    page_number: int = Field(ge=1, le=500)
    evidence_text: str = Field(min_length=1, max_length=600)
    confidence: float = Field(ge=0.0, le=1.0)


class GeminiExtractionPayload(BaseModel):
    """Strict structured-output schema passed to the Gemini API."""

    model_config = ConfigDict(extra="forbid")

    fields: list[ExtractionCandidate] = Field(default_factory=list, max_length=60)


class ExtractionResult(BaseModel):
    """Normalized extraction result returned by any ExtractionProvider."""

    model_config = ConfigDict(extra="forbid")

    fields: list[ExtractionCandidate] = Field(default_factory=list)
    provider_name: str
    model_name: str
    page_count: int = Field(ge=1)


def _strip_control_chars(text: str) -> str:
    return "".join(ch for ch in text if ch == " " or ch == "\t" or ord(ch) >= 32).strip()


def sanitize_candidates(
    candidates: list[ExtractionCandidate],
    page_count: int,
) -> list[ExtractionCandidate]:
    """Enforce bounds, clean control characters, and drop out-of-range pages."""
    cleaned: list[ExtractionCandidate] = []
    seen: set[tuple[str, str, int]] = set()
    effective_pages = max(1, page_count)

    for candidate in candidates:
        value = _strip_control_chars(candidate.value)
        evidence = _strip_control_chars(candidate.evidence_text)
        if not value or not evidence:
            continue
        if candidate.page_number > effective_pages:
            continue
        dedupe_key = (candidate.field_name, value.lower(), candidate.page_number)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        cleaned.append(
            ExtractionCandidate(
                field_name=candidate.field_name,
                value=value[:500],
                page_number=candidate.page_number,
                evidence_text=evidence[:600],
                confidence=round(float(candidate.confidence), 4),
            )
        )
    return cleaned
