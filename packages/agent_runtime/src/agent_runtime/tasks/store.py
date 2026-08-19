"""TaskStore + durable SQLite with leases and ledger (Phase 4.5 / 5.1)."""

from __future__ import annotations

import json
import sqlite3
import threading
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from agent_runtime.tasks.ledger import LedgerEntry, LedgerStatus
from agent_runtime.tasks.model import (
    TERMINAL_TASK_STATUSES,
    Task,
    TaskStatus,
    assert_transition_allowed,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TaskStore(ABC):
    @abstractmethod
    def create(self, task: Task) -> Task:
        ...

    @abstractmethod
    def get(self, task_id: str) -> Optional[Task]:
        ...

    @abstractmethod
    def update(self, task: Task) -> Task:
        ...

    @abstractmethod
    def transition(self, task_id: str, status: TaskStatus, **fields) -> Task:
        ...

    @abstractmethod
    def list(
        self,
        *,
        session_id: Optional[str] = None,
        status: Optional[TaskStatus] = None,
        project_id: Optional[str] = None,
        org_id: Optional[str] = None,
    ) -> list[Task]:
        ...

    @abstractmethod
    def delete(self, task_id: str) -> bool:
        ...

    def request_cancel(self, task_id: str) -> Task:
        task = self.get(task_id)
        if task is None:
            raise KeyError(task_id)
        task.cancel_requested = True
        if task.status in (
            TaskStatus.CREATED,
            TaskStatus.RUNNING,
            TaskStatus.PAUSED,
            TaskStatus.RECOVERY_REQUIRED,
            TaskStatus.RECOVERING,
        ):
            try:
                return self.transition(task_id, TaskStatus.CANCELLED, cancel_requested=True)
            except Exception:
                task.status = TaskStatus.CANCELLED
                return self.update(task)
        return self.update(task)

    # --- Phase 5.1 optional extensions (default no-ops / raise) ---

    def claim(self, task_id: str, worker_id: str, lease_seconds: float = 60.0) -> Task:
        raise NotImplementedError

    def renew_lease(self, task_id: str, worker_id: str, lease_seconds: float = 60.0) -> Task:
        raise NotImplementedError

    def release_lease(self, task_id: str, worker_id: str) -> Optional[Task]:
        raise NotImplementedError

    def recover_stale_leases(self, now: Optional[datetime] = None) -> list[Task]:
        return []

    def list_runnable(self) -> list[Task]:
        return [
            t
            for t in self.list()
            if t.status
            in (TaskStatus.CREATED, TaskStatus.RUNNING, TaskStatus.PAUSED, TaskStatus.RECOVERING)
            and not t.cancel_requested
        ]

    def list_recoverable(self) -> list[Task]:
        return [
            t
            for t in self.list()
            if t.status == TaskStatus.RECOVERY_REQUIRED or (
                t.status == TaskStatus.RUNNING and t.worker_id is not None
            )
        ]

    def ledger_append(self, entry: LedgerEntry) -> LedgerEntry:
        raise NotImplementedError

    def ledger_update(self, entry: LedgerEntry) -> LedgerEntry:
        raise NotImplementedError

    def ledger_get(self, task_id: str, tool_call_id: str) -> Optional[LedgerEntry]:
        return None

    def ledger_list(self, task_id: str) -> list[LedgerEntry]:
        return []

    def mark_started_unknown_after_crash(self, task_id: str) -> list[LedgerEntry]:
        return []


    def get_for_project(self, task_id: str, project_id: str) -> Optional[Task]:
        t = self.get(task_id)
        if t is None or t.project_id != project_id:
            return None
        return t


class InMemoryTaskStore(TaskStore):

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._tasks: dict[str, Task] = {}
        self._ledger: dict[str, dict[str, LedgerEntry]] = {}

    def create(self, task: Task) -> Task:
        with self._lock:
            if task.id in self._tasks:
                raise ValueError(f"Task already exists: {task.id}")
            task.touch()
            self._tasks[task.id] = task
            return task

    def get(self, task_id: str) -> Optional[Task]:
        with self._lock:
            t = self._tasks.get(task_id)
            return Task.from_dict(t.to_dict()) if t else None

    def update(self, task: Task) -> Task:
        with self._lock:
            if task.id not in self._tasks:
                raise KeyError(task.id)
            task.touch()
            self._tasks[task.id] = task
            return task

    def transition(self, task_id: str, status: TaskStatus, **fields) -> Task:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                raise KeyError(task_id)
            assert_transition_allowed(task, status)
            task.status = status
            for k, v in fields.items():
                if hasattr(task, k):
                    setattr(task, k, v)
            if status in TERMINAL_TASK_STATUSES and task.completed_at is None:
                task.completed_at = _utcnow()
            if status == TaskStatus.RUNNING and task.started_at is None:
                task.started_at = _utcnow()
            task.touch()
            return task

    def list(
        self,
        *,
        session_id: Optional[str] = None,
        status: Optional[TaskStatus] = None,
        project_id: Optional[str] = None,
        org_id: Optional[str] = None,
    ) -> list[Task]:
        with self._lock:
            out = []
            for t in self._tasks.values():
                if session_id is not None and t.session_id != session_id:
                    continue
                if status is not None and t.status != status:
                    continue
                if project_id is not None and t.project_id != project_id:
                    continue
                if org_id is not None and t.org_id != org_id:
                    continue
                out.append(Task.from_dict(t.to_dict()))
            return out

    def delete(self, task_id: str) -> bool:
        with self._lock:
            self._ledger.pop(task_id, None)
            return self._tasks.pop(task_id, None) is not None

    def claim(self, task_id: str, worker_id: str, lease_seconds: float = 60.0) -> Task:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                raise KeyError(task_id)
            now = _utcnow()
            if task.worker_id and task.lease_until and task.lease_until > now:
                if task.worker_id != worker_id:
                    raise ValueError("task_already_claimed")
            task.worker_id = worker_id
            task.lease_until = now + timedelta(seconds=lease_seconds)
            task.touch()
            return Task.from_dict(task.to_dict())

    def renew_lease(self, task_id: str, worker_id: str, lease_seconds: float = 60.0) -> Task:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                raise KeyError(task_id)
            if task.worker_id != worker_id:
                raise ValueError("lease_owner_mismatch")
            task.lease_until = _utcnow() + timedelta(seconds=lease_seconds)
            task.touch()
            return Task.from_dict(task.to_dict())

    def release_lease(self, task_id: str, worker_id: str) -> Optional[Task]:
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return None
            if task.worker_id and task.worker_id != worker_id:
                raise ValueError("lease_owner_mismatch")
            task.worker_id = None
            task.lease_until = None
            task.touch()
            return Task.from_dict(task.to_dict())

    def recover_stale_leases(self, now: Optional[datetime] = None) -> list[Task]:
        now = now or _utcnow()
        recovered = []
        with self._lock:
            for task in self._tasks.values():
                if task.status in TERMINAL_TASK_STATUSES:
                    continue
                if task.lease_until and task.lease_until < now and task.worker_id:
                    self._mark_unknown_locked(task.id)
                    task.worker_id = None
                    task.lease_until = None
                    if task.status == TaskStatus.RUNNING:
                        task.status = TaskStatus.RECOVERY_REQUIRED
                        task.recovery_reason = "stale_lease"
                    task.touch()
                    recovered.append(Task.from_dict(task.to_dict()))
        return recovered

    def _mark_unknown_locked(self, task_id: str) -> list[LedgerEntry]:
        changed = []
        bucket = self._ledger.get(task_id) or {}
        for e in bucket.values():
            if e.status == LedgerStatus.STARTED:
                e.status = LedgerStatus.UNKNOWN_AFTER_CRASH
                e.touch()
                changed.append(LedgerEntry.from_dict(e.to_dict()))
        return changed

    def mark_started_unknown_after_crash(self, task_id: str) -> list[LedgerEntry]:
        with self._lock:
            return self._mark_unknown_locked(task_id)

    def ledger_append(self, entry: LedgerEntry) -> LedgerEntry:
        with self._lock:
            bucket = self._ledger.setdefault(entry.task_id, {})
            bucket[entry.tool_call_id] = entry
            return entry

    def ledger_update(self, entry: LedgerEntry) -> LedgerEntry:
        with self._lock:
            bucket = self._ledger.setdefault(entry.task_id, {})
            entry.touch()
            bucket[entry.tool_call_id] = entry
            return entry

    def ledger_get(self, task_id: str, tool_call_id: str) -> Optional[LedgerEntry]:
        with self._lock:
            e = (self._ledger.get(task_id) or {}).get(tool_call_id)
            return LedgerEntry.from_dict(e.to_dict()) if e else None

    def ledger_list(self, task_id: str) -> list[LedgerEntry]:
        with self._lock:
            return [LedgerEntry.from_dict(e.to_dict()) for e in (self._ledger.get(task_id) or {}).values()]


class SqliteTaskStore(TaskStore):
    """SQLite durable store: tasks + leases + ledger. Checkpoint payloads remain files."""

    def __init__(self, path: str | Path):
        self.path = str(path)
        self._lock = threading.RLock()
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS ledger (
                    task_id TEXT NOT NULL,
                    tool_call_id TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    PRIMARY KEY (task_id, tool_call_id)
                );
                CREATE TABLE IF NOT EXISTS checkpoint_meta (
                    task_id TEXT PRIMARY KEY,
                    checkpoint_id TEXT NOT NULL,
                    path TEXT,
                    updated_at TEXT
                );
                """
            )
            conn.commit()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def create(self, task: Task) -> Task:
        with self._lock:
            task.touch()
            with self._connect() as conn:
                try:
                    conn.execute(
                        "INSERT INTO tasks (id, payload) VALUES (?, ?)",
                        (task.id, json.dumps(task.to_dict())),
                    )
                    conn.commit()
                except sqlite3.IntegrityError as exc:
                    raise ValueError(f"Task already exists: {task.id}") from exc
            return task

    def get(self, task_id: str) -> Optional[Task]:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT payload FROM tasks WHERE id = ?", (task_id,)
                ).fetchone()
            if not row:
                return None
            return Task.from_dict(json.loads(row[0]))

    def update(self, task: Task) -> Task:
        with self._lock:
            task.touch()
            with self._connect() as conn:
                cur = conn.execute(
                    "UPDATE tasks SET payload = ? WHERE id = ?",
                    (json.dumps(task.to_dict()), task.id),
                )
                conn.commit()
                if cur.rowcount == 0:
                    raise KeyError(task.id)
            return task

    def transition(self, task_id: str, status: TaskStatus, **fields) -> Task:
        with self._lock:
            task = self.get(task_id)
            if task is None:
                raise KeyError(task_id)
            assert_transition_allowed(task, status)
            task.status = status
            for k, v in fields.items():
                if hasattr(task, k):
                    setattr(task, k, v)
            if status in TERMINAL_TASK_STATUSES and task.completed_at is None:
                task.completed_at = _utcnow()
            if status == TaskStatus.RUNNING and task.started_at is None:
                task.started_at = _utcnow()
            return self.update(task)

    def list(
        self,
        *,
        session_id: Optional[str] = None,
        status: Optional[TaskStatus] = None,
        project_id: Optional[str] = None,
        org_id: Optional[str] = None,
    ) -> list[Task]:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute("SELECT payload FROM tasks").fetchall()
            out = []
            for (payload,) in rows:
                t = Task.from_dict(json.loads(payload))
                if session_id is not None and t.session_id != session_id:
                    continue
                if status is not None and t.status != status:
                    continue
                if project_id is not None and t.project_id != project_id:
                    continue
                if org_id is not None and t.org_id != org_id:
                    continue
                out.append(t)
            return out

    def delete(self, task_id: str) -> bool:
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
                conn.execute("DELETE FROM ledger WHERE task_id = ?", (task_id,))
                conn.execute("DELETE FROM checkpoint_meta WHERE task_id = ?", (task_id,))
                conn.commit()
                return cur.rowcount > 0

    def claim(self, task_id: str, worker_id: str, lease_seconds: float = 60.0) -> Task:
        with self._lock:
            task = self.get(task_id)
            if task is None:
                raise KeyError(task_id)
            now = _utcnow()
            if task.worker_id and task.lease_until and task.lease_until > now:
                if task.worker_id != worker_id:
                    raise ValueError("task_already_claimed")
            task.worker_id = worker_id
            task.lease_until = now + timedelta(seconds=lease_seconds)
            return self.update(task)

    def renew_lease(self, task_id: str, worker_id: str, lease_seconds: float = 60.0) -> Task:
        with self._lock:
            task = self.get(task_id)
            if task is None:
                raise KeyError(task_id)
            if task.worker_id != worker_id:
                raise ValueError("lease_owner_mismatch")
            task.lease_until = _utcnow() + timedelta(seconds=lease_seconds)
            return self.update(task)

    def release_lease(self, task_id: str, worker_id: str) -> Optional[Task]:
        with self._lock:
            task = self.get(task_id)
            if task is None:
                return None
            if task.worker_id and task.worker_id != worker_id:
                raise ValueError("lease_owner_mismatch")
            task.worker_id = None
            task.lease_until = None
            return self.update(task)

    def recover_stale_leases(self, now: Optional[datetime] = None) -> list[Task]:
        now = now or _utcnow()
        recovered = []
        for task in self.list():
            if task.status in TERMINAL_TASK_STATUSES:
                continue
            if task.lease_until and task.lease_until < now and task.worker_id:
                self.mark_started_unknown_after_crash(task.id)
                task = self.get(task.id)
                assert task is not None
                task.worker_id = None
                task.lease_until = None
                if task.status == TaskStatus.RUNNING:
                    task.status = TaskStatus.RECOVERY_REQUIRED
                    task.recovery_reason = "stale_lease"
                self.update(task)
                recovered.append(self.get(task.id))  # type: ignore
        return [t for t in recovered if t is not None]

    def mark_started_unknown_after_crash(self, task_id: str) -> list[LedgerEntry]:
        changed = []
        for e in self.ledger_list(task_id):
            if e.status == LedgerStatus.STARTED:
                e.status = LedgerStatus.UNKNOWN_AFTER_CRASH
                self.ledger_update(e)
                changed.append(e)
        return changed

    def ledger_append(self, entry: LedgerEntry) -> LedgerEntry:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO ledger (task_id, tool_call_id, payload) VALUES (?, ?, ?)",
                    (entry.task_id, entry.tool_call_id, json.dumps(entry.to_dict())),
                )
                conn.commit()
            return entry

    def ledger_update(self, entry: LedgerEntry) -> LedgerEntry:
        entry.touch()
        return self.ledger_append(entry)

    def ledger_get(self, task_id: str, tool_call_id: str) -> Optional[LedgerEntry]:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT payload FROM ledger WHERE task_id = ? AND tool_call_id = ?",
                    (task_id, tool_call_id),
                ).fetchone()
            if not row:
                return None
            return LedgerEntry.from_dict(json.loads(row[0]))

    def ledger_list(self, task_id: str) -> list[LedgerEntry]:
        with self._lock:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT payload FROM ledger WHERE task_id = ?", (task_id,)
                ).fetchall()
            return [LedgerEntry.from_dict(json.loads(r[0])) for r in rows]

    def set_checkpoint_meta(self, task_id: str, checkpoint_id: str, path: str = "") -> None:
        with self._lock:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO checkpoint_meta (task_id, checkpoint_id, path, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(task_id) DO UPDATE SET
                      checkpoint_id=excluded.checkpoint_id,
                      path=excluded.path,
                      updated_at=excluded.updated_at
                    """,
                    (task_id, checkpoint_id, path, _utcnow().isoformat()),
                )
                conn.commit()

    def get_checkpoint_meta(self, task_id: str) -> Optional[dict]:
        with self._lock:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT checkpoint_id, path, updated_at FROM checkpoint_meta WHERE task_id = ?",
                    (task_id,),
                ).fetchone()
            if not row:
                return None
            return {"checkpoint_id": row[0], "path": row[1], "updated_at": row[2]}
