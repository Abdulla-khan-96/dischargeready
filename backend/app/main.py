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
    update_case,
    update_checklist_item,
)
from app.modules.documents.service import store_case_document
from app.modules.rules.service import evaluate_case_checklist
from app.schemas.tracker import (
    CaseDetailOut,
    CaseSummaryOut,
    ChecklistItemOut,
    CreateCaseIn,
    DocumentOut,
    DocumentUrlOut,
    UpdateCaseIn,
    UpdateChecklistItemIn,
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
        version="0.1.0",
        description="Synthetic cashless pre-authorisation & discharge tracker (Milestone 1).",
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
        return serialize_case_detail(case)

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
        return serialize_case_detail(updated)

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

    @app.post("/cases/{case_id}/checks", response_model=list[ChecklistItemOut])
    def run_case_checks(case_id: str, db: Session = Depends(get_db)) -> list[ChecklistItemOut]:
        case = get_case_detail_or_none(db, case_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        items = evaluate_case_checklist(db, case.id)
        db.commit()
        return [ChecklistItemOut.model_validate(item) for item in items]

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
