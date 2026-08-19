"""Durable append-only audit store."""

from __future__ import annotations

import json
import sqlite3
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from agent_runtime.audit.events import AuditEvent
from agent_runtime.memory.redact import redact_value


class AuditStore(ABC):
    @abstractmethod
    def append(self, task_id: str, event_type: str, **metadata) -> AuditEvent:
        ...

    @abstractmethod
    def list(
        self,
        task_id: str,
        *,
        after_sequence: int = 0,
        limit: int = 1000,
    ) -> list[AuditEvent]:
        ...

    @abstractmethod
    def next_sequence(self, task_id: str) -> int:
        ...


class InMemoryAuditStore(AuditStore):
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._events: dict[str, list[AuditEvent]] = {}

    def next_sequence(self, task_id: str) -> int:
        with self._lock:
            return len(self._events.get(task_id) or []) + 1

    def append(self, task_id: str, event_type: str, **metadata) -> AuditEvent:
        with self._lock:
            seq = len(self._events.get(task_id) or []) + 1
            ev = AuditEvent(
                task_id=task_id,
                type=event_type,
                sequence=seq,
                metadata=redact_value(dict(metadata)),
            )
            self._events.setdefault(task_id, []).append(ev)
            return ev

    def list(
        self,
        task_id: str,
        *,
        after_sequence: int = 0,
        limit: int = 1000,
    ) -> list[AuditEvent]:
        with self._lock:
            items = self._events.get(task_id) or []
            out = [e for e in items if e.sequence > after_sequence]
            return out[:limit]


class SqliteAuditStore(AuditStore):
    def __init__(self, path: str | Path):
        self.path = str(path)
        self._lock = threading.RLock()
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_events (
                    task_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    payload TEXT NOT NULL,
                    PRIMARY KEY (task_id, sequence)
                )
                """
            )
            conn.commit()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def next_sequence(self, task_id: str) -> int:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT MAX(sequence) FROM audit_events WHERE task_id = ?",
                    (task_id,),
                ).fetchone()
            return int(row[0] or 0) + 1

    def append(self, task_id: str, event_type: str, **metadata) -> AuditEvent:
        with self._lock:
            seq = self.next_sequence(task_id)
            ev = AuditEvent(
                task_id=task_id,
                type=event_type,
                sequence=seq,
                metadata=redact_value(dict(metadata)),
            )
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO audit_events (task_id, sequence, payload) VALUES (?, ?, ?)",
                    (task_id, seq, json.dumps(ev.to_dict())),
                )
                conn.commit()
            return ev

    def list(
        self,
        task_id: str,
        *,
        after_sequence: int = 0,
        limit: int = 1000,
    ) -> list[AuditEvent]:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT payload FROM audit_events
                    WHERE task_id = ? AND sequence > ?
                    ORDER BY sequence ASC
                    LIMIT ?
                    """,
                    (task_id, after_sequence, limit),
                ).fetchall()
            return [AuditEvent.from_dict(json.loads(r[0])) for r in rows]
