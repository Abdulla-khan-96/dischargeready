from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
import logging

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.logging import SensitiveDataMaskFilter
from app.core.storage import S3StorageBackend, StorageBackend
from app.core.telemetry import tracer
from app.models.entities import Document, Hospital, RuleSet, User
from app.modules.audit.service import list_audit_events, record_audit_event
from app.modules.auth.service import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.modules.cases.service import (
    create_case,
    get_case_detail_or_none,
    list_cases_for_hospital,
    serialize_case_detail,
    serialize_extracted_field,
    serialize_submission,
    update_case,
    update_checklist_item,
)
from app.modules.connectors.service import get_connector
from app.modules.documents.service import store_case_document
from app.modules.drafting.providers import DraftingProvider, build_drafting_provider
from app.modules.drafting.service import (
    create_insurer_query,
    create_submission_draft,
    draft_insurer_query_reply,
    update_or_send_query_reply,
    update_or_send_submission,
)
from app.modules.extraction.service import (
    apply_staff_field_update,
    enqueue_document_extraction,
)
from app.modules.reports.service import compute_delay_report
from app.modules.rules.service import (
    evaluate_case_checklist,
    evaluate_extracted_field_findings,
)
from app.schemas.tracker import (
    AuditEventOut,
    CaseChecksOut,
    CaseDetailOut,
    CaseSummaryOut,
    ChecklistItemOut,
    CreateCaseIn,
    CreateDraftIn,
    CreateHospitalIn,
    CreateQueryIn,
    CreateRuleSetIn,
    DelayReportOut,
    DemoAccountOut,
    DocumentOut,
    DocumentUrlOut,
    ExtractedFieldOut,
    HospitalOut,
    InsurerQueryOut,
    LoginIn,
    RuleFindingOut,
    RuleSetOut,
    SubmissionOut,
    TokenOut,
    UpdateCaseIn,
    UpdateChecklistItemIn,
    UpdateExtractedFieldIn,
    UpdateQueryIn,
    UpdateSubmissionIn,
    UserOut,
)
from app.seeds.synthetic_data import SYNTHETIC_RULES_JSON

logger = logging.getLogger("dischargeready.api")
if not any(isinstance(f, SensitiveDataMaskFilter) for f in logger.filters):
    logger.addFilter(SensitiveDataMaskFilter())


def get_storage() -> StorageBackend:
    """Provide the configured S3-compatible storage backend."""
    return S3StorageBackend(get_settings())


def get_drafting_provider() -> DraftingProvider:
    """Provide the configured drafting provider (mock or Gemini)."""
    return build_drafting_provider(get_settings())


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    if get_storage not in _app.dependency_overrides:
        try:
            get_storage().ensure_ready()
        except Exception as exc:
            logger.warning("Storage readiness check deferred/failed (%s).", type(exc).__name__)
    yield


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    app = FastAPI(
        title="DischargeReady API",
        version="1.0.0",
        description="Synthetic cashless pre-authorisation & discharge assistant (Milestones 1-6).",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        allow_private_network=True,
    )

    def get_current_user(
        authorization: str | None = Header(default=None),
        db: Session = Depends(get_db),
    ) -> User:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
            )
        token = authorization[7:].strip()
        try:
            payload = decode_access_token(token, secret=cfg.auth_secret)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=str(exc),
            ) from exc

        user = db.scalar(
            select(User).where(
                User.id == payload.sub,
                User.hospital_id == payload.hospital_id,
                User.is_active.is_(True),
            )
        )
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User account not active",
            )
        return user

    def require_roles(*allowed_roles: str) -> Callable[[User], User]:
        def _checker(user: User = Depends(get_current_user)) -> User:
            if user.role not in allowed_roles:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Insufficient permissions for this action",
                )
            return user

        return _checker

    # --- Health & Authentication ---

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/auth/demo-accounts", response_model=list[DemoAccountOut])
    def list_demo_accounts(db: Session = Depends(get_db)) -> list[DemoAccountOut]:
        if not cfg.allow_demo_login:
            return []
        rows = db.execute(
            select(User, Hospital)
            .join(Hospital, User.hospital_id == Hospital.id)
            .where(User.is_active.is_(True))
            .order_by(Hospital.code, User.role, User.name)
        ).all()
        return [
            DemoAccountOut(
                email=user.email,
                name=user.name,
                role=user.role,
                hospital_code=hosp.code,
            )
            for user, hosp in rows
        ]

    @app.post("/auth/login", response_model=TokenOut)
    def login(payload: LoginIn, db: Session = Depends(get_db)) -> TokenOut:
        email = payload.email.strip().lower()
        user = db.scalar(select(User).where(User.email == email, User.is_active.is_(True)))
        if user is None or not verify_password(payload.password, user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
            )
        token = create_access_token(
            user,
            secret=cfg.auth_secret,
            ttl_seconds=cfg.auth_token_ttl_seconds,
        )
        record_audit_event(
            db,
            hospital_id=user.hospital_id,
            actor_id=user.id,
            action="auth.login",
            entity_type="user",
            entity_id=user.id,
            metadata={"role": user.role},
        )
        db.commit()
        return TokenOut(
            access_token=token,
            expires_in_seconds=cfg.auth_token_ttl_seconds,
            user=UserOut.model_validate(user),
        )

    @app.get("/auth/me", response_model=UserOut)
    def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
        return UserOut.model_validate(current_user)

    @app.get("/users", response_model=list[UserOut])
    def list_users(
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> list[UserOut]:
        users = list(
            db.scalars(
                select(User)
                .where(User.hospital_id == current_user.hospital_id, User.is_active.is_(True))
                .order_by(User.name)
            ).all()
        )
        return [UserOut.model_validate(u) for u in users]

    # --- Cases & Tracker ---

    @app.get("/cases", response_model=list[CaseSummaryOut])
    def list_cases(
        status_filter: str | None = Query(default=None, alias="status"),
        owner_id: str | None = Query(default=None),
        missing_only: bool = Query(default=False),
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> list[CaseSummaryOut]:
        with tracer.start_as_current_span("cases.list"):
            return list_cases_for_hospital(
                db=db,
                hospital_id=current_user.hospital_id,
                status=status_filter,
                owner_id=owner_id,
                missing_only=missing_only,
            )

    @app.post("/cases", response_model=CaseDetailOut, status_code=status.HTTP_201_CREATED)
    def post_case(
        payload: CreateCaseIn,
        current_user: User = Depends(require_roles("desk_executive", "supervisor", "admin")),
        db: Session = Depends(get_db),
    ) -> CaseDetailOut:
        # Enforce authenticated actor identity server-side.
        scoped_payload = payload.model_copy(update={"actor_id": current_user.id})
        try:
            case = create_case(db, scoped_payload, hospital_id=current_user.hospital_id)
            record_audit_event(
                db,
                hospital_id=current_user.hospital_id,
                actor_id=current_user.id,
                action="case.created",
                entity_type="case",
                entity_id=case.id,
                metadata={"case_number": case.case_number, "rule_set_version": case.rule_set.version},
            )
            db.commit()
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return serialize_case_detail(
            case, confidence_threshold=cfg.extraction_confidence_threshold
        )

    @app.get("/cases/{case_id}", response_model=CaseDetailOut)
    def get_case(
        case_id: str,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> CaseDetailOut:
        with tracer.start_as_current_span("cases.detail"):
            case = get_case_detail_or_none(db, case_id, hospital_id=current_user.hospital_id)
            if case is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
            return serialize_case_detail(
                case, confidence_threshold=cfg.extraction_confidence_threshold
            )

    @app.patch("/cases/{case_id}", response_model=CaseDetailOut)
    def patch_case(
        case_id: str,
        payload: UpdateCaseIn,
        current_user: User = Depends(require_roles("desk_executive", "supervisor", "admin")),
        db: Session = Depends(get_db),
    ) -> CaseDetailOut:
        case = get_case_detail_or_none(db, case_id, hospital_id=current_user.hospital_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        scoped_payload = payload.model_copy(update={"actor_id": current_user.id})
        try:
            updated = update_case(db, case, scoped_payload)
            record_audit_event(
                db,
                hospital_id=current_user.hospital_id,
                actor_id=current_user.id,
                action="case.updated",
                entity_type="case",
                entity_id=updated.id,
                metadata={"status": updated.status, "owner_id": updated.owner_id},
            )
            db.commit()
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return serialize_case_detail(
            updated, confidence_threshold=cfg.extraction_confidence_threshold
        )

    # --- Documents & Extraction ---

    @app.post(
        "/cases/{case_id}/documents",
        response_model=DocumentOut,
        status_code=status.HTTP_201_CREATED,
    )
    async def upload_document(
        case_id: str,
        doc_type: str = Form(...),
        uploaded_by: str = Form(default=""),
        file: UploadFile = File(...),
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
        storage: StorageBackend = Depends(get_storage),
    ) -> DocumentOut:
        del uploaded_by  # Always trust authenticated user, never client-supplied actor ID.
        case = get_case_detail_or_none(db, case_id, hospital_id=current_user.hospital_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")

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
                uploaded_by=current_user.id,
                max_upload_bytes=cfg.max_upload_bytes,
            )
            enqueue_document_extraction(db, case, document)
            record_audit_event(
                db,
                hospital_id=current_user.hospital_id,
                actor_id=current_user.id,
                action="document.uploaded",
                entity_type="document",
                entity_id=document.id,
                metadata={"case_id": case.id, "doc_type": document.doc_type},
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
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
        storage: StorageBackend = Depends(get_storage),
    ) -> DocumentUrlOut:
        doc = db.scalar(
            select(Document).where(
                Document.id == doc_id,
                Document.case_id == case_id,
                Document.hospital_id == current_user.hospital_id,
            )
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
        current_user: User = Depends(require_roles("desk_executive", "supervisor", "admin")),
        db: Session = Depends(get_db),
    ) -> DocumentOut:
        case = get_case_detail_or_none(db, case_id, hospital_id=current_user.hospital_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        doc = db.scalar(
            select(Document).where(
                Document.id == doc_id,
                Document.case_id == case.id,
                Document.hospital_id == current_user.hospital_id,
            )
        )
        if doc is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
        enqueue_document_extraction(db, case, doc, force_new=True)
        db.commit()
        db.refresh(doc)
        return DocumentOut.model_validate(doc)

    @app.post("/cases/{case_id}/checks", response_model=CaseChecksOut)
    def run_case_checks(
        case_id: str,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> CaseChecksOut:
        case = get_case_detail_or_none(db, case_id, hospital_id=current_user.hospital_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        with tracer.start_as_current_span("rules.check"):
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

    @app.patch(
        "/cases/{case_id}/checklist-items/{item_id}",
        response_model=ChecklistItemOut,
    )
    def patch_checklist_item(
        case_id: str,
        item_id: str,
        payload: UpdateChecklistItemIn,
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> ChecklistItemOut:
        case = get_case_detail_or_none(db, case_id, hospital_id=current_user.hospital_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        scoped_payload = payload.model_copy(update={"actor_id": current_user.id})
        try:
            item = update_checklist_item(db, case, item_id, scoped_payload)
        except LookupError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return ChecklistItemOut.model_validate(item)

    @app.patch("/cases/{case_id}/fields/{field_id}", response_model=ExtractedFieldOut)
    def patch_extracted_field(
        case_id: str,
        field_id: str,
        payload: UpdateExtractedFieldIn,
        current_user: User = Depends(require_roles("desk_executive", "supervisor", "admin")),
        db: Session = Depends(get_db),
    ) -> ExtractedFieldOut:
        case = get_case_detail_or_none(db, case_id, hospital_id=current_user.hospital_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        scoped_payload = payload.model_copy(update={"actor_id": current_user.id})
        try:
            updated_field = apply_staff_field_update(
                db,
                case=case,
                field_id=field_id,
                payload=scoped_payload,
                confidence_threshold=cfg.extraction_confidence_threshold,
            )
        except LookupError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return serialize_extracted_field(updated_field)

    # --- Milestone 3: Drafting, Submissions & Insurer Queries ---

    @app.post(
        "/cases/{case_id}/drafts",
        response_model=SubmissionOut,
        status_code=status.HTTP_201_CREATED,
    )
    def post_submission_draft(
        case_id: str,
        payload: CreateDraftIn,
        current_user: User = Depends(require_roles("desk_executive", "supervisor", "admin")),
        db: Session = Depends(get_db),
        provider: DraftingProvider = Depends(get_drafting_provider),
    ) -> SubmissionOut:
        case = get_case_detail_or_none(db, case_id, hospital_id=current_user.hospital_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        submission = create_submission_draft(
            db,
            case=case,
            actor=current_user,
            submission_type=payload.submission_type,
            provider=provider,
            confidence_threshold=cfg.extraction_confidence_threshold,
        )
        return serialize_submission(submission)

    @app.post(
        "/cases/{case_id}/submissions",
        response_model=SubmissionOut,
        status_code=status.HTTP_201_CREATED,
    )
    def post_submission(
        case_id: str,
        payload: CreateDraftIn,
        current_user: User = Depends(require_roles("desk_executive", "supervisor", "admin")),
        db: Session = Depends(get_db),
        provider: DraftingProvider = Depends(get_drafting_provider),
    ) -> SubmissionOut:
        # Always starts as a draft; explicit PATCH approval is required before sending.
        case = get_case_detail_or_none(db, case_id, hospital_id=current_user.hospital_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        submission = create_submission_draft(
            db,
            case=case,
            actor=current_user,
            submission_type=payload.submission_type,
            provider=provider,
            confidence_threshold=cfg.extraction_confidence_threshold,
        )
        return serialize_submission(submission)

    @app.patch("/cases/{case_id}/submissions/{submission_id}", response_model=SubmissionOut)
    def patch_submission(
        case_id: str,
        submission_id: str,
        payload: UpdateSubmissionIn,
        current_user: User = Depends(require_roles("desk_executive", "supervisor", "admin")),
        db: Session = Depends(get_db),
    ) -> SubmissionOut:
        case = get_case_detail_or_none(db, case_id, hospital_id=current_user.hospital_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        try:
            submission = update_or_send_submission(
                db,
                case=case,
                submission_id=submission_id,
                actor=current_user,
                draft_text=payload.draft_text,
                approve=payload.approve,
                mark_sent=payload.mark_sent,
            )
        except LookupError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return serialize_submission(submission)

    @app.post(
        "/cases/{case_id}/queries",
        response_model=InsurerQueryOut,
        status_code=status.HTTP_201_CREATED,
    )
    def post_insurer_query(
        case_id: str,
        payload: CreateQueryIn,
        current_user: User = Depends(require_roles("desk_executive", "supervisor", "admin")),
        db: Session = Depends(get_db),
    ) -> InsurerQueryOut:
        case = get_case_detail_or_none(db, case_id, hospital_id=current_user.hospital_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        try:
            query = create_insurer_query(db, case=case, actor=current_user, query_text=payload.query_text)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return InsurerQueryOut.model_validate(query)

    @app.post(
        "/cases/{case_id}/queries/{query_id}/draft",
        response_model=InsurerQueryOut,
    )
    def post_query_draft(
        case_id: str,
        query_id: str,
        current_user: User = Depends(require_roles("desk_executive", "supervisor", "admin")),
        db: Session = Depends(get_db),
        provider: DraftingProvider = Depends(get_drafting_provider),
    ) -> InsurerQueryOut:
        case = get_case_detail_or_none(db, case_id, hospital_id=current_user.hospital_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        try:
            query = draft_insurer_query_reply(
                db,
                case=case,
                query_id=query_id,
                actor=current_user,
                provider=provider,
                confidence_threshold=cfg.extraction_confidence_threshold,
            )
        except LookupError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return InsurerQueryOut.model_validate(query)

    @app.patch("/cases/{case_id}/queries/{query_id}", response_model=InsurerQueryOut)
    def patch_insurer_query(
        case_id: str,
        query_id: str,
        payload: UpdateQueryIn,
        current_user: User = Depends(require_roles("desk_executive", "supervisor", "admin")),
        db: Session = Depends(get_db),
    ) -> InsurerQueryOut:
        case = get_case_detail_or_none(db, case_id, hospital_id=current_user.hospital_id)
        if case is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")
        try:
            query = update_or_send_query_reply(
                db,
                case=case,
                query_id=query_id,
                actor=current_user,
                draft_reply=payload.draft_reply,
                approve=payload.approve,
                mark_sent=payload.mark_sent,
            )
        except LookupError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        return InsurerQueryOut.model_validate(query)

    # --- Milestone 4: Audit Log (append-only) ---

    @app.get("/audit-events", response_model=list[AuditEventOut])
    def get_audit_events(
        limit: int = Query(default=100, ge=1, le=500),
        action_prefix: str | None = Query(default=None),
        current_user: User = Depends(require_roles("supervisor", "admin")),
        db: Session = Depends(get_db),
    ) -> list[AuditEventOut]:
        events = list_audit_events(
            db,
            hospital_id=current_user.hospital_id,
            limit=limit,
            action_prefix=action_prefix,
        )
        return [AuditEventOut.model_validate(e) for e in events]

    # --- Milestone 5: Rule Versions & Multi-Hospital Onboarding ---

    @app.get("/rule-sets", response_model=list[RuleSetOut])
    def list_rule_sets(
        current_user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> list[RuleSetOut]:
        rules = list(
            db.scalars(
                select(RuleSet)
                .where(RuleSet.hospital_id == current_user.hospital_id)
                .order_by(RuleSet.created_at.desc())
            ).all()
        )
        return [RuleSetOut.model_validate(r) for r in rules]

    @app.post("/rule-sets", response_model=RuleSetOut, status_code=status.HTTP_201_CREATED)
    def create_rule_set(
        payload: CreateRuleSetIn,
        current_user: User = Depends(require_roles("admin")),
        db: Session = Depends(get_db),
    ) -> RuleSetOut:
        try:
            get_connector(payload.connector_key)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        rule_set = RuleSet(
            hospital_id=current_user.hospital_id,
            insurer_name=payload.insurer_name.strip(),
            procedure_code=payload.procedure_code.strip(),
            procedure_name=payload.procedure_name.strip(),
            version=payload.version.strip(),
            connector_key=payload.connector_key.strip(),
            is_synthetic=payload.is_synthetic,
            is_active=True,
            rules_json=payload.rules_json,
        )
        db.add(rule_set)
        db.flush()
        record_audit_event(
            db,
            hospital_id=current_user.hospital_id,
            actor_id=current_user.id,
            action="rule_set.created",
            entity_type="rule_set",
            entity_id=rule_set.id,
            metadata={"version": rule_set.version, "connector_key": rule_set.connector_key},
        )
        db.commit()
        db.refresh(rule_set)
        return RuleSetOut.model_validate(rule_set)

    @app.get("/admin/hospitals", response_model=list[HospitalOut])
    def list_hospitals(
        current_user: User = Depends(require_roles("admin")),
        db: Session = Depends(get_db),
    ) -> list[HospitalOut]:
        del current_user
        hospitals = list(db.scalars(select(Hospital).order_by(Hospital.created_at.asc())).all())
        return [HospitalOut.model_validate(h) for h in hospitals]

    @app.post("/admin/hospitals", response_model=HospitalOut, status_code=status.HTTP_201_CREATED)
    def create_hospital(
        payload: CreateHospitalIn,
        current_user: User = Depends(require_roles("admin")),
        db: Session = Depends(get_db),
    ) -> HospitalOut:
        try:
            get_connector(payload.connector_key)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

        code = payload.code.strip().upper()
        if db.scalar(select(Hospital).where(Hospital.code == code)) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Hospital code already exists",
            )
        email = payload.admin_email.strip().lower()
        if db.scalar(select(User).where(User.email == email)) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Admin email already exists",
            )

        hospital = Hospital(
            name=payload.name.strip(),
            code=code,
            config_json={"synthetic": True, "connector_key": payload.connector_key},
        )
        db.add(hospital)
        db.flush()

        new_admin = User(
            hospital_id=hospital.id,
            name=payload.admin_name.strip(),
            email=email,
            role="admin",
            password_hash=hash_password(payload.admin_password),
        )
        db.add(new_admin)
        db.add(
            RuleSet(
                hospital_id=hospital.id,
                insurer_name=payload.insurer_name.strip(),
                procedure_code="SYN-CAT-01",
                procedure_name="Cataract Surgery (Phaco + IOL)",
                version="v1-synthetic",
                is_synthetic=True,
                is_active=True,
                connector_key=payload.connector_key.strip(),
                rules_json=SYNTHETIC_RULES_JSON,
            )
        )
        record_audit_event(
            db,
            hospital_id=current_user.hospital_id,
            actor_id=current_user.id,
            action="hospital.onboarded",
            entity_type="hospital",
            entity_id=hospital.id,
            metadata={"hospital_code": hospital.code},
        )
        db.commit()
        db.refresh(hospital)
        return HospitalOut.model_validate(hospital)

    # --- Milestone 6: Delay Insights Report ---

    @app.get("/reports/delays", response_model=DelayReportOut)
    def get_delay_report(
        current_user: User = Depends(require_roles("supervisor", "admin")),
        db: Session = Depends(get_db),
    ) -> DelayReportOut:
        with tracer.start_as_current_span("reports.delays"):
            report = compute_delay_report(db, hospital_id=current_user.hospital_id)
        return DelayReportOut(**report)

    return app


app = create_app()
