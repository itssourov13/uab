"""CheckpointStore — atomic JSON files under a directory (Phase 4.11)."""

from __future__ import annotations

import json
import os
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from agent_runtime.checkpoint.model import Checkpoint
from agent_runtime.memory.redact import redact_value


class CheckpointStore(ABC):
    @abstractmethod
    def save(self, checkpoint: Checkpoint) -> Checkpoint:
        ...

    @abstractmethod
    def load(self, task_id: str, checkpoint_id: Optional[str] = None) -> Optional[Checkpoint]:
        ...

    @abstractmethod
    def list_task_ids(self) -> list[str]:
        ...

    @abstractmethod
    def list_checkpoints(self, task_id: str) -> list[str]:
        ...

    @abstractmethod
    def delete(self, task_id: str, checkpoint_id: Optional[str] = None) -> bool:
        ...


class FileCheckpointStore(CheckpointStore):
    """One directory per task; latest.json + id-named files. Atomic replace via tmp+rename."""

    def __init__(self, root: str | Path, *, redact: bool = True):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._redact = redact

    def _task_dir(self, task_id: str) -> Path:
        # sanitize path segment
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in task_id)[:128]
        d = self.root / safe
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _atomic_write(self, path: Path, data: dict) -> None:
        if self._redact:
            data = redact_value(data)
        tmp = path.with_suffix(path.suffix + ".tmp")
        text = json.dumps(data, ensure_ascii=False, indent=None, sort_keys=True)
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)

    def save(self, checkpoint: Checkpoint) -> Checkpoint:
        with self._lock:
            d = self._task_dir(checkpoint.task_id)
            payload = checkpoint.to_dict()
            self._atomic_write(d / f"{checkpoint.checkpoint_id}.json", payload)
            self._atomic_write(d / "latest.json", payload)
            return checkpoint

    def load(self, task_id: str, checkpoint_id: Optional[str] = None) -> Optional[Checkpoint]:
        with self._lock:
            d = self._task_dir(task_id)
            path = d / (f"{checkpoint_id}.json" if checkpoint_id else "latest.json")
            if not path.is_file():
                return None
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
            except (json.JSONDecodeError, OSError) as exc:
                raise ValueError(f"corrupt checkpoint: {exc}") from exc
            return Checkpoint.from_dict(data)

    def list_task_ids(self) -> list[str]:
        with self._lock:
            if not self.root.exists():
                return []
            return sorted(p.name for p in self.root.iterdir() if p.is_dir())

    def list_checkpoints(self, task_id: str) -> list[str]:
        with self._lock:
            d = self._task_dir(task_id)
            ids = []
            for p in d.glob("ckpt_*.json"):
                ids.append(p.stem)
            return sorted(ids)

    def delete(self, task_id: str, checkpoint_id: Optional[str] = None) -> bool:
        with self._lock:
            d = self._task_dir(task_id)
            if checkpoint_id:
                path = d / f"{checkpoint_id}.json"
                if path.is_file():
                    path.unlink()
                    return True
                return False
            # delete all
            removed = False
            for p in d.glob("*.json"):
                p.unlink()
                removed = True
            return removed


class InMemoryCheckpointStore(CheckpointStore):
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._data: dict[str, dict[str, Checkpoint]] = {}
        self._latest: dict[str, str] = {}

    def save(self, checkpoint: Checkpoint) -> Checkpoint:
        with self._lock:
            bucket = self._data.setdefault(checkpoint.task_id, {})
            # store a validated copy via JSON round-trip
            cp = Checkpoint.from_dict(checkpoint.to_dict())
            bucket[cp.checkpoint_id] = cp
            self._latest[checkpoint.task_id] = cp.checkpoint_id
            return cp

    def load(self, task_id: str, checkpoint_id: Optional[str] = None) -> Optional[Checkpoint]:
        with self._lock:
            bucket = self._data.get(task_id) or {}
            cid = checkpoint_id or self._latest.get(task_id)
            if not cid:
                return None
            cp = bucket.get(cid)
            return Checkpoint.from_dict(cp.to_dict()) if cp else None

    def list_task_ids(self) -> list[str]:
        with self._lock:
            return sorted(self._data.keys())

    def list_checkpoints(self, task_id: str) -> list[str]:
        with self._lock:
            return sorted((self._data.get(task_id) or {}).keys())

    def delete(self, task_id: str, checkpoint_id: Optional[str] = None) -> bool:
        with self._lock:
            if checkpoint_id:
                bucket = self._data.get(task_id) or {}
                return bucket.pop(checkpoint_id, None) is not None
            return self._data.pop(task_id, None) is not None
