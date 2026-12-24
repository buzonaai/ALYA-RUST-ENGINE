"""
alya_log.py - Alya's log file, with secrets removed before anything is written.

Log file: %APPDATA%\\Alya\\alya.log (rotates at 512 KB, keeps 3 old files).
Keys, tokens, passwords, card-like numbers and ID-like numbers are replaced with [redacted].
"""
from __future__ import annotations

import logging
import logging.handlers
import re
from pathlib import Path

from alya_memory import data_dir

LOGGER_NAME = "alya"

_RULES = [
    (re.compile(r"\b(?:gsk|sk|ghp|xox[bp])[-_][A-Za-z0-9_\-]{8,}"), "[redacted]"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{10,}"), "[redacted]"),
    (re.compile(r"(?i)\b(api[_ -]?key|token|password|passwd|secret)\b(\s*[:=]\s*)\S+"), r"\1\2[redacted]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[redacted]"),
    (re.compile(r"\b\d(?:[ -]?\d){12,18}\b"), "[redacted]"),
]


def redact(text) -> str:
    out = str(text)
    for pattern, replacement in _RULES:
        out = pattern.sub(replacement, out)
    return out


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = None
        return True


def setup_logging(log_dir=None, console: bool = True) -> logging.Logger:
    """Create the Alya log file handler once. Safe to call more than once."""
    logger = logging.getLogger(LOGGER_NAME)
    if getattr(logger, "_alya_ready", False):
        return logger
    logger.setLevel(logging.INFO)
    folder = Path(log_dir) if log_dir else data_dir()
    file_handler = logging.handlers.RotatingFileHandler(
        folder / "alya.log", maxBytes=512 * 1024, backupCount=3, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    file_handler.addFilter(RedactFilter())
    logger.addHandler(file_handler)
    if console:
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(logging.Formatter("%(message)s"))
        console_handler.addFilter(RedactFilter())
        logger.addHandler(console_handler)
    logger.propagate = False
    logger._alya_ready = True  # type: ignore[attr-defined]
    return logger


def log_line(*parts) -> None:
    """Drop-in replacement for print() in Alya's code: writes one redacted line to the log."""
    logging.getLogger(LOGGER_NAME).info(" ".join(str(p) for p in parts))
