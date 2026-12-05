"""Minimal structured JSON logging with request correlation.

Production notes: swap the handler for a vendor one (Loki/OTLP) if needed;
the record schema is deliberately dependency-free and stable.
"""

from __future__ import annotations

import json
import logging
import sys
import time
from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

_LEVELS = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": round(time.time(), 6),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        if record.exc_info and record.exc_info[0] is not None:
            payload["exc"] = self.formatException(record.exc_info)[-2000:]
        for key, value in getattr(record, "extra_fields", {}).items():
            payload[key] = value
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(_LEVELS.get(level.upper(), logging.INFO))
    # quiet down noisy third-party loggers
    for name in ("uvicorn.access", "httpx", "httpcore", "aiosqlite"):
        logging.getLogger(name).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


class _BoundLogger:
    """Logger with structured fields, obtained via ``bind()``."""

    def __init__(self, logger: logging.Logger, fields: dict):
        self._logger = logger
        self._fields = fields

    def bind(self, **fields) -> _BoundLogger:
        return _BoundLogger(self._logger, {**self._fields, **fields})

    def _emit(self, level: int, msg: str, exc_info=None) -> None:
        if self._logger.isEnabledFor(level):
            if exc_info is True:
                exc_info = sys.exc_info()
            record = self._logger.makeRecord(
                self._logger.name, level, __file__, 0, msg, (), exc_info
            )
            record.extra_fields = self._fields  # type: ignore[attr-defined]
            self._logger.handle(record)

    def debug(self, msg: str, **kw) -> None:
        self._emit(logging.DEBUG, msg)

    def info(self, msg: str, **kw) -> None:
        self._emit(logging.INFO, msg)

    def warning(self, msg: str, **kw) -> None:
        self._emit(logging.WARNING, msg)

    def error(self, msg: str, exc_info=None, **kw) -> None:
        self._emit(logging.ERROR, msg, exc_info=exc_info)


def bind_logger(name: str, **fields) -> _BoundLogger:
    return _BoundLogger(get_logger(name), fields)
