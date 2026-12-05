"""Keeps API keys out of logs (PLAN.md §7.5).

Visitor keys (BYOK) are never logged on purpose; this is the safety net for an accident, such as
an exception message or a library's debug line that echoes a header. The filter sits on the
handlers and redacts the rendered message and traceback, whatever logger they came from.
"""

import logging
import re

# Anthropic (sk-ant-…), OpenAI-style (sk-…, sk-proj-…), Google API keys (AIza…), and the
# header that carries a visitor key.
KEY_PATTERNS = re.compile(
    r"sk-ant-[A-Za-z0-9_\-]{8,}"
    r"|sk-(?:proj-)?[A-Za-z0-9_\-]{20,}"
    r"|AIza[0-9A-Za-z_\-]{30,}"
    r"|(?i:x-provider-key[\"']?\s*[:=]\s*[\"']?)[^\s\"',}]+"
)
REDACTED = "[redacted]"
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def redact(text: str) -> str:
    return KEY_PATTERNS.sub(REDACTED, text)


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        clean = redact(message)
        if clean != message:
            record.msg, record.args = clean, None
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        return True


def install(level: int = logging.INFO) -> None:
    """Root logging, with the filter on every handler of the root and uvicorn loggers."""
    logging.basicConfig(level=level, format=LOG_FORMAT)
    names = ("", "uvicorn", "uvicorn.error", "uvicorn.access")
    for logger in (logging.getLogger(n) for n in names):
        for handler in logger.handlers:
            if not any(isinstance(f, RedactFilter) for f in handler.filters):
                handler.addFilter(RedactFilter())
