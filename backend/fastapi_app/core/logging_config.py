"""Structured request logging middleware for FastAPI without leaking secrets or PII."""

from datetime import datetime, timezone
import json
import logging
import os
import time
import uuid

from fastapi import Request

LOGGER_NAME = "crowdshield.fastapi"


class JsonLogFormatter(logging.Formatter):
    """Formats log records as single-line JSON for cloud log aggregators when LOG_FORMAT=json."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        return json.dumps(payload)


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure the FastAPI application logger cleanly (supports LOG_FORMAT=json or text)."""
    logger = logging.getLogger(LOGGER_NAME)
    log_format = (os.getenv("LOG_FORMAT") or "text").strip().lower()
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter: logging.Formatter = (
            JsonLogFormatter()
            if log_format == "json"
            else logging.Formatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    logger.setLevel(level)
    logger.propagate = False
    return logger


async def request_logging_middleware(request: Request, call_next):
    """Attach correlation X-Request-ID, defensive security headers, and log safe request metadata."""
    logger = logging.getLogger(LOGGER_NAME)
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    request.state.request_id = request_id
    started = time.perf_counter()

    response = await call_next(request)

    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    logger.info(
        "request_id=%s method=%s path=%s status=%s duration_ms=%s",
        request_id,
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
    )
    response.headers["X-Request-ID"] = request_id
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.url.path.startswith("/api/v2/auth") or request.url.path.startswith("/api/v2/admin"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response
