import logging
import signal
import time

from sqlalchemy import select

from app.core.database import get_session_local
from app.models.entities import Job

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [worker] %(message)s")
logger = logging.getLogger("dischargeready.worker")

_STOP = False


def _handle_stop(_signum: int, _frame: object) -> None:
    global _STOP
    _STOP = True


def poll_once() -> int:
    """Inspect pending jobs (Milestone 1 worker skeleton; extraction jobs added in M2)."""
    session_factory = get_session_local()
    with session_factory() as db:
        pending = list(db.scalars(select(Job).where(Job.status == "pending").limit(10)).all())
        return len(pending)


def main() -> None:
    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)
    logger.info("DischargeReady worker started (Milestone 1 job-table poller).")
    while not _STOP:
        try:
            count = poll_once()
            if count > 0:
                logger.info("Observed %d pending jobs.", count)
        except Exception as exc:
            logger.warning("Worker poll cycle failed: %s", exc)
        time.sleep(5)
    logger.info("DischargeReady worker stopped.")


if __name__ == "__main__":
    main()
