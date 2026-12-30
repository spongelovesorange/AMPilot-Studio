from __future__ import annotations

import json
import logging
import os
import sys
import traceback
import warnings
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any


REQUEST_ID = ContextVar("request_id", default="-")
REQUEST_METHOD = ContextVar("request_method", default="-")
REQUEST_PATH = ContextVar("request_path", default="-")


_RESERVED_LOG_RECORD_FIELDS = set(
    logging.LogRecord(
        name="",
        level=0,
        pathname="",
        lineno=0,
        msg="",
        args=(),
        exc_info=None,
    ).__dict__.keys()
)


def _ascii_safe(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value.encode("ascii", "backslashreplace").decode("ascii")
    if isinstance(value, dict):
        return {str(_ascii_safe(k)): _ascii_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_ascii_safe(item) for item in value]
    return str(value).encode("ascii", "backslashreplace").decode("ascii")


class JsonLogFormatter(logging.Formatter):
    """Single-line ASCII JSON formatter for production console logs."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat().replace("+00:00", "Z"),
            "level": record.levelname,
            "logger": record.name,
            "event": getattr(record, "event", "log.message"),
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", REQUEST_ID.get()),
            "method": getattr(record, "method", REQUEST_METHOD.get()),
            "path": getattr(record, "path", REQUEST_PATH.get()),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno,
        }

        for key, value in record.__dict__.items():
            if key in _RESERVED_LOG_RECORD_FIELDS or key in payload or key.startswith("_"):
                continue
            if key in {"message", "asctime", "color_message"}:
                continue
            payload[key] = value

        if record.exc_info:
            payload["exception"] = "".join(traceback.format_exception(*record.exc_info)).strip()

        return json.dumps(_ascii_safe(payload), ensure_ascii=True, separators=(",", ":"))


def configure_logging(level: str | None = None) -> None:
    level_name = (level or os.getenv("AEGIS_LOG_LEVEL", "INFO")).upper()
    numeric_level = getattr(logging, level_name, logging.INFO)
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonLogFormatter())

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(numeric_level)
    logging.captureWarnings(True)
    warnings.simplefilter("default")
    warnings.filterwarnings("ignore", message=r"urllib3 v2 only supports OpenSSL.*")
    # Four filters used to sit here, one for each way this project still spoke pydantic v1:
    # class-based Config, @validator, @root_validator, update_forward_refs. None of them is
    # in the source any more, and the filters went with them -- a silenced deprecation is a
    # migration nobody is going to notice is overdue, and v1's API is removed in pydantic v3.
    warnings.filterwarnings("ignore", message=r"websockets\.legacy is deprecated.*", category=DeprecationWarning)
    warnings.filterwarnings("ignore", message=r"websockets\.server\.WebSocketServerProtocol is deprecated.*", category=DeprecationWarning)

    for logger_name in ("uvicorn", "uvicorn.error", "uvicorn.access", "fastapi", "py.warnings"):
        logger = logging.getLogger(logger_name)
        logger.handlers = []
        logger.propagate = True
        logger.setLevel(numeric_level)

    logging.getLogger("uvicorn.access").disabled = True
    for noisy_logger_name in ("httpx", "httpcore"):
        logging.getLogger(noisy_logger_name).setLevel(logging.WARNING)


def bind_request_context(request_id: str, method: str, path: str):
    return (
        REQUEST_ID.set(request_id or "-"),
        REQUEST_METHOD.set(method or "-"),
        REQUEST_PATH.set(path or "-"),
    )


def reset_request_context(tokens) -> None:
    request_id_token, method_token, path_token = tokens
    REQUEST_PATH.reset(path_token)
    REQUEST_METHOD.reset(method_token)
    REQUEST_ID.reset(request_id_token)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
