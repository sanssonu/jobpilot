"""Structured JSON logs on **stderr**. With the stdio MCP transport, stdout carries the protocol,
so anything printed there would corrupt it."""

import json
import logging
import sys
from datetime import UTC, datetime

_REDACT = ("password", "secret", "token", "api_key", "authorization", "cookie")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for k, v in getattr(record, "ctx", {}).items():
            entry[k] = "[redacted]" if any(s in k.lower() for s in _REDACT) else v
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
