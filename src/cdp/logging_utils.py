"""Structured JSON logging.

Every pipeline stage emits single-line JSON so CloudWatch Logs Insights (AWS)
or plain grep/jq (local) can filter by event. Extra context is passed as
keyword attributes on the logger call, e.g.:

    log.info("ingestion.completed", extra={"event": "ingestion.completed",
                                           "rows_valid": 250})
"""
from __future__ import annotations

import json
import logging
import sys

_CONTEXT_ATTRS = (
    "event", "profile", "dataset", "source_date", "rows_total", "rows_valid",
    "rows_quarantined", "duration_ms", "error", "run_id",
)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%SZ"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for attr in _CONTEXT_ATTRS:
            value = getattr(record, attr, None)
            if value is not None:
                payload[attr] = value
        if record.exc_info:
            payload["error"] = self.formatException(record.exc_info)
        return json.dumps(payload, sort_keys=True)


def get_logger(name: str = "cdp") -> logging.Logger:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger
