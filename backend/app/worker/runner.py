import logging
import signal
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_session_local, utc_now
from app.core.storage import S3StorageBackend, StorageBackend
from app.models.entities import Job
from app.modules.extraction.providers import ExtractionProvider, build_extraction_provider
from app.modules.extraction.service import JOB_TYPE_EXTRACT_DOCUMENT, process_extraction_job

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [worker] %(message)s")
logger = logging.getLogger("dischargeready.worker")

_STOP = False


def _handle_stop(_signum: int, _frame: object) -> None:
    global _STOP
    _STOP = True


def claim_next_job(db: Session) -> Job | None:
    """Atomically claim one due pending job (SKIP LOCKED on Postgres, standard on SQLite)."""
    now = utc_now()
    stmt = (
        select(Job)
        .where(Job.status == "pending", Job.run_after <= now)
        .order_by(Job.run_after.asc(), Job.created_at.asc())
        .limit(1)
    )
    dialect_name = db.bind.dialect.name if db.bind is not None else ""
    if dialect_name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)

    job = db.scalar(stmt)
    if job is None:
        return None

    job.status = "running"
    job.attempts = job.attempts + 1
    db.commit()
    db.refresh(job)
    return job


def run_one_job(
    db: Session,
    *,
    storage: StorageBackend,
    provider: ExtractionProvider,
    settings: Settings,
) -> bool:
    """Claim and process at most one due job. Returns True if a job was executed."""
    job = claim_next_job(db)
    if job is None:
        return False

    if job.job_type == JOB_TYPE_EXTRACT_DOCUMENT:
        process_extraction_job(
            db,
            storage=storage,
            provider=provider,
            job=job,
            settings=settings,
        )
        return True

    job.status = "failed"
    job.last_error = f"Unsupported job_type: {job.job_type}"
    db.commit()
    logger.warning("Failed unknown job %s with type %s.", job.id, job.job_type)
    return True


def poll_once() -> int:
    """Process all currently due pending jobs and return how many were executed."""
    settings = get_settings()
    storage = S3StorageBackend(settings)
    provider = build_extraction_provider(settings)
    session_factory = get_session_local()
    processed = 0
    with session_factory() as db:
        while not _STOP and run_one_job(db, storage=storage, provider=provider, settings=settings):
            processed += 1
    return processed


def main() -> None:
    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)
    settings = get_settings()
    logger.info(
        "DischargeReady worker started (provider=%s, model=%s).",
        settings.ai_provider,
        settings.ai_model,
    )
    while not _STOP:
        try:
            count = poll_once()
            if count > 0:
                logger.info("Processed %d job(s).", count)
        except Exception as exc:
            logger.warning("Worker poll cycle failed (%s).", type(exc).__name__)
        time.sleep(2)
    logger.info("DischargeReady worker stopped.")


if __name__ == "__main__":
    main()
