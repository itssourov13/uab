"""IsolationProfile — configuration boundary only (Phase 5.3)."""

from __future__ import annotations

import enum
from dataclasses import dataclass
from typing import Optional


class IsolationMode(str, enum.Enum):
    IN_PROCESS = "in_process"
    SUBPROCESS = "subprocess"
    CONTAINER = "container"
    REMOTE = "remote"


@dataclass(frozen=True)
class IsolationProfile:
    mode: IsolationMode = IsolationMode.IN_PROCESS
    # Future: image, network, mounts — unused in 5.3
    label: Optional[str] = None

    @classmethod
    def default(cls) -> "IsolationProfile":
        return cls(mode=IsolationMode.IN_PROCESS)
