import logging
import re

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._-]+", re.IGNORECASE)
_ID_RE = re.compile(r"\b(SYN-(?:MRN|POL)-[A-Za-z0-9-]+)\b", re.IGNORECASE)


def mask_sensitive_text(text: str) -> str:
    """Mask emails, bearer tokens, and synthetic patient/policy IDs in log strings."""
    masked = _BEARER_RE.sub(r"\1[REDACTED]", text)
    masked = _EMAIL_RE.sub("[EMAIL]", masked)
    masked = _ID_RE.sub("[MASKED_ID]", masked)
    return masked


class SensitiveDataMaskFilter(logging.Filter):
    """Logging filter that scrubs sensitive identifiers before records are emitted."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
            record.msg = mask_sensitive_text(rendered)
            record.args = ()
        except Exception:
            pass
        return True
