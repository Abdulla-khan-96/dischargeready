from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.storage import S3StorageBackend, StorageBackend
from app.models.entities import Document, User
from app.modules.cases.service import (
    create_case,
    get_case_detail_or_none,
    list_cases_for_hospital,
    serialize_case_detail,
    serialize_extracted_field,
    update_case,
    update_checklist_item,
)
from app.modules.documents.service import store_case_document
from app.modules.extraction.service import (
    apply_staff_field_update,
    enqueue_document_extraction,
)
from app.modules.rules.service import (
    evaluate_case_checklist,
    evaluate_extracted_field_findings,
)
from app.schemas.tracker import (
    CaseChecksOut,
    CaseDetailOut,
    CaseSummaryOut,
    ChecklistItemOut,
    CreateCaseIn,
    DocumentOut,
    DocumentUrlOut,
    ExtractedFieldOut,
    RuleFindingOut,
    UpdateCaseIn,
    UpdateChecklistItemIn,
    UpdateExtractedFieldIn,
    UserOut,
)

logger = logging.getLogger("dischargeready.api")


def get_storage() -> StorageBackend:
    """Provide the configured S3-compatible storage backend."""
    return S3StorageBackend(get_settings())


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    if get_storage not in _app.dependency_overrides:
        try:
            get_storage().ensure_ready()
        except Exception as exc:
            logger.warning("Storage readiness check deferred/failed at startup: %s", exc)
    yield


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    app = FastAPI(
        title="DischargeReady API",
        version="0.2.0",
        description="Synthetic cashless pre-authorisation & discharge assistant (Milestone 2).",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/users", response_model=list[UserOut])
    def list_users(db: Session = Depends(get_db)) -> list[UserOut]:
        users = list(db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.name)).all())
        return [UserOut.model_validate(u) for u in users]

    @app.get("/cases", response_model=list[CaseSummaryOut])
    def list_cases(
        status_filter: str | None = Query(default=None, alias="status"),
        owner_id: str | None = Query(default=None),
        missing_only: bool = Query(default=False),
        db: Session = Depends(get_db),
    ) -> list[CaseSummaryOut]:
        return list_cases_for_hospital(
            db=db, status=status_filter, owner_id=owner_id, missing_only=missing_only
        )

    @app.post("/cases", response_model=CaseDetailOut, status_code=status.HTTP_201_CREATED)
    def post_case(payload: CreateCaseIn, db: Session = Depends(get_db)) -> CaseDetailOut:
        try:
            case = create_case(db, payload)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return serialize_case_detail(case)

    @app.get("/cases/{case_id}", response_model=CaseDetailOut)
    def get_case(case_id: str, db: Session = Depends(get_db)) -> CaseDetailOut:
        case = get_case_detail_or_none(db, case_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        return serialize_case_detail(
            case, confidence_threshold=cfg.extraction_confidence_threshold
        )

    @app.patch("/cases/{case_id}", response_model=CaseDetailOut)
    def patch_case(
        case_id: str, payload: UpdateCaseIn, db: Session = Depends(get_db)
    ) -> CaseDetailOut:
        case = get_case_detail_or_none(db, case_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        try:
            updated = update_case(db, case, payload)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return serialize_case_detail(
            updated, confidence_threshold=cfg.extraction_confidence_threshold
        )

    @app.post(
        "/cases/{case_id}/documents",
        response_model=DocumentOut,
        status_code=status.HTTP_201_CREATED,
    )
    async def upload_document(
        case_id: str,
        doc_type: str = Form(...),
        uploaded_by: str = Form(...),
        file: UploadFile = File(...),
        db: Session = Depends(get_db),
        storage: StorageBackend = Depends(get_storage),
    ) -> DocumentOut:
        case = get_case_detail_or_none(db, case_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")

        uploader = db.scalar(
            select(User).where(User.id == uploaded_by, User.hospital_id == case.hospital_id)
        )
        if uploader is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid uploaded_by user"
            )

        data = await file.read()
        try:
            document = store_case_document(
                db=db,
                storage=storage,
                case=case,
                doc_type=doc_type,
                raw_filename=file.filename,
                content_type=file.content_type,
                data=data,
                uploaded_by=uploader.id,
                max_upload_bytes=cfg.max_upload_bytes,
            )
            enqueue_document_extraction(db, case, document)
            db.commit()
            db.refresh(document)
        except ValueError as exc:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        return DocumentOut.model_validate(document)

    @app.get("/cases/{case_id}/documents/{doc_id}/url", response_model=DocumentUrlOut)
    def get_document_url(
        case_id: str,
        doc_id: str,
        db: Session = Depends(get_db),
        storage: StorageBackend = Depends(get_storage),
    ) -> DocumentUrlOut:
        doc = db.scalar(
            select(Document).where(Document.id == doc_id, Document.case_id == case_id)
        )
        if doc is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
        url = storage.get_presigned_url(
            key=doc.storage_key,
            filename=doc.filename,
            expires_in=cfg.s3_url_expiry_seconds,
        )
        return DocumentUrlOut(
            document_id=doc.id,
            url=url,
            expires_in_seconds=cfg.s3_url_expiry_seconds,
        )

    @app.post(
        "/cases/{case_id}/documents/{doc_id}/extract",
        response_model=DocumentOut,
        status_code=status.HTTP_202_ACCEPTED,
    )
    def request_document_extraction(
        case_id: str,
        doc_id: str,
        db: Session = Depends(get_db),
    ) -> DocumentOut:
        case = get_case_detail_or_none(db, case_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        doc = db.scalar(
            select(Document).where(
                Document.id == doc_id,
                Document.case_id == case.id,
                Document.hospital_id == case.hospital_id,
            )
        )
        if doc is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
        enqueue_document_extraction(db, case, doc, force_new=True)
        db.commit()
        db.refresh(doc)
        return DocumentOut.model_validate(doc)

    @app.post("/cases/{case_id}/checks", response_model=CaseChecksOut)
    def run_case_checks(case_id: str, db: Session = Depends(get_db)) -> CaseChecksOut:
        case = get_case_detail_or_none(db, case_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        items = evaluate_case_checklist(db, case.id)
        findings = evaluate_extracted_field_findings(
            case,
            case.extracted_fields,
            confidence_threshold_override=cfg.extraction_confidence_threshold,
        )
        db.commit()
        return CaseChecksOut(
            checklist_items=[ChecklistItemOut.model_validate(item) for item in items],
            findings=[
                RuleFindingOut(
                    finding_code=f.finding_code,
                    severity=f.severity,
                    category=f.category,
                    field_name=f.field_name,
                    message=f.message,
                    field_ids=f.field_ids,
                    document_ids=f.document_ids,
                    is_synthetic_rule=f.is_synthetic_rule,
                )
                for f in findings
            ],
        )

    @app.patch("/cases/{case_id}/fields/{field_id}", response_model=ExtractedFieldOut)
    def patch_extracted_field(
        case_id: str,
        field_id: str,
        payload: UpdateExtractedFieldIn,
        db: Session = Depends(get_db),
    ) -> ExtractedFieldOut:
        case = get_case_detail_or_none(db, case_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        try:
            updated_field = apply_staff_field_update(
                db,
                case=case,
                field_id=field_id,
                payload=payload,
                confidence_threshold=cfg.extraction_confidence_threshold,
            )
        except LookupError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return serialize_extracted_field(updated_field)

    @app.patch(
        "/cases/{case_id}/checklist-items/{item_id}",
        response_model=ChecklistItemOut,
    )
    def patch_checklist_item(
        case_id: str,
        item_id: str,
        payload: UpdateChecklistItemIn,
        db: Session = Depends(get_db),
    ) -> ChecklistItemOut:
        case = get_case_detail_or_none(db, case_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        try:
            item = update_checklist_item(db, case, item_id, payload)
        except LookupError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return ChecklistItemOut.model_validate(item)

    return app


app = create_app()
