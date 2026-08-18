"""Application logging facade backed by the SQLite repository."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


LEVELS = frozenset({"DEBUG", "INFO", "WARN", "ERROR"})


def log_event(
    repository: Any,
    level: str,
    module: str,
    message: str,
    created_at: str | None = None,
) -> int:
    if level not in LEVELS:
        raise ValueError("level must be DEBUG, INFO, WARN, or ERROR")
    timestamp = created_at or datetime.now(timezone.utc).isoformat()
    return repository.create_log(timestamp, level, module, message)


def get_events(repository: Any, level: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    return repository.get_logs(level=level, limit=limit)
