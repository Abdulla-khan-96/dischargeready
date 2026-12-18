import hashlib
from pathlib import PurePosixPath
import re

from sqlalchemy.orm import Session

from app.core.database import utc_now
from app.core.storage import StorageBackend
from app.models.entities import Case, Document, new_uuid
from app.modules.rules.service import evaluate_case_checklist

ALLOWED_CONTENT_TYPES: dict[str, str] = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
}

ALLOWED_DOC_TYPES: tuple[str, ...] = (
    "admission_note",
    "preauth_form",
    "policy_id_card",
    "discharge_summary",
    "final_itemized_bill",
    "pharmacy_bill",
    "implant_invoice",
    "other",
)

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(raw_filename: str | None) -> str:
    """Strip path traversal segments and unsafe characters from uploaded filenames."""
    if not raw_filename:
        return "document"
    normalized = raw_filename.replace("\\", "/")
    basename = PurePosixPath(normalized).name
    cleaned = _SAFE_NAME_RE.sub("_", basename).strip("._")
    return cleaned[:120] if cleaned else "document"


def store_case_document(
    db: Session,
    storage: StorageBackend,
    case: Case,
    doc_type: str,
    raw_filename: str | None,
    content_type: str | None,
    data: bytes,
    uploaded_by: str,
    max_upload_bytes: int,
) -> Document:
    """Validate, hash, upload to object storage, record Document, and re-run checklist."""
    if doc_type not in ALLOWED_DOC_TYPES:
        raise ValueError(f"Unsupported doc_type: {doc_type}")
    if not content_type or content_type not in ALLOWED_CONTENT_TYPES:
        raise ValueError(
            "Unsupported content_type. Allowed: PDF, PNG, JPEG, WEBP."
        )
    if len(data) == 0:
        raise ValueError("Uploaded file is empty.")
    if len(data) > max_upload_bytes:
        raise ValueError(f"File exceeds maximum size of {max_upload_bytes} bytes.")

    safe_filename = sanitize_filename(raw_filename)
    doc_id = new_uuid()
    storage_key = f"{case.hospital_id}/{case.id}/{doc_id}-{safe_filename}"
    digest = hashlib.sha256(data).hexdigest()

    storage.put_object(key=storage_key, data=data, content_type=content_type)

    document = Document(
        id=doc_id,
        hospital_id=case.hospital_id,
        case_id=case.id,
        doc_type=doc_type,
        filename=safe_filename,
        content_type=content_type,
        size_bytes=len(data),
        storage_key=storage_key,
        sha256=digest,
        uploaded_by=uploaded_by,
        uploaded_at=utc_now(),
        extraction_status="pending",
    )
    db.add(document)
    db.flush()
    evaluate_case_checklist(db, case.id)
    return document
