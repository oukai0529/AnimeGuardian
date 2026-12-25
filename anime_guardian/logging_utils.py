"""Structured logging with rotating file handler and in-memory ring buffer for Web UI."""

from __future__ import annotations

import collections
import logging
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Optional

_MAX_BUFFER = 300


class RingBufferHandler(logging.Handler):
    def __init__(self, maxlen: int = _MAX_BUFFER) -> None:
        super().__init__()
        self._buf: collections.deque[dict[str, Any]] = collections.deque(maxlen=maxlen)
        self._lock = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        entry = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        with self._lock:
            self._buf.append(entry)

    def get_entries(self, level: str = "ALL", limit: int = 150) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._buf)
        level_upper = (level or "ALL").upper()
        if level_upper != "ALL":
            items = [e for e in items if e["level"] == level_upper]
        return items[-limit:]

    def get_recent_errors(self, limit: int = 5) -> list[dict[str, Any]]:
        with self._lock:
            items = [e for e in self._buf if e["level"] in ("ERROR", "CRITICAL")]
        return items[-limit:]

    def clear(self) -> None:
        with self._lock:
            self._buf.clear()


_ring_handler: Optional[RingBufferHandler] = None
_configured = False


def setup_logging(log_file: Optional[Path] = None, level: int = logging.INFO) -> logging.Logger:
    global _ring_handler, _configured
    root_logger = logging.getLogger("anime_guardian")
    root_logger.setLevel(level)

    if _ring_handler is None:
        _ring_handler = RingBufferHandler()
        _ring_handler.setLevel(level)
        root_logger.addHandler(_ring_handler)

    if not _configured:
        fmt = logging.Formatter("[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s", "%Y-%m-%d %H:%M:%S")
        stream = logging.StreamHandler()
        stream.setFormatter(fmt)
        stream.setLevel(level)
        root_logger.addHandler(stream)
        _configured = True

    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        resolved = str(log_file.resolve())
        already = any(
            isinstance(h, RotatingFileHandler) and getattr(h, "baseFilename", "") == resolved
            for h in root_logger.handlers
        )
        if not already:
            fmt = logging.Formatter(
                "[%(asctime)s] [%(levelname)s] [%(name)s] %(message)s", "%Y-%m-%d %H:%M:%S"
            )
            fh = RotatingFileHandler(
                resolved, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
            )
            fh.setFormatter(fmt)
            fh.setLevel(level)
            root_logger.addHandler(fh)

    return root_logger


def get_ring_handler() -> RingBufferHandler:
    if _ring_handler is None:
        setup_logging()
    assert _ring_handler is not None
    return _ring_handler
