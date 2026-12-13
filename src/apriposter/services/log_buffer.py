from __future__ import annotations

import logging
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from apriposter.security import sanitize_secrets


@dataclass(slots=True)
class LogEntry:
    timestamp: str
    level: str
    logger_name: str
    message: str


class RingBufferLogHandler(logging.Handler):
    """In-memory ring-buffer logging handler with secret redaction for the /logs Web UI."""

    def __init__(self, maxlen: int = 250) -> None:
        super().__init__()
        self._entries: deque[LogEntry] = deque(maxlen=maxlen)
        self._secrets: list[str] = []

    def set_secrets(self, secrets: Iterable[str]) -> None:
        self._secrets = [s.strip() for s in secrets if s and s.strip()]

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record) if self.formatter else record.getMessage()
        except Exception:
            msg = str(record.msg)
        msg = sanitize_secrets(msg, self._secrets)
        ts = datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
        self._entries.append(
            LogEntry(
                timestamp=ts,
                level=record.levelname,
                logger_name=record.name,
                message=msg,
            )
        )

    def get_entries(self, level: str = "ALL", limit: int = 100) -> list[LogEntry]:
        entries = list(reversed(self._entries))
        lvl = (level or "ALL").upper()
        if lvl != "ALL":
            entries = [e for e in entries if e.level == lvl]
        return entries[:limit]


app_log_buffer = RingBufferLogHandler(maxlen=250)
