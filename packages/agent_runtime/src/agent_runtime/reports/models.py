"""Finding / Evidence / Report models (Phase 4.12). Generic, not cyber-hardcoded."""

from __future__ import annotations

import enum
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Optional


class FindingStatus(str, enum.Enum):
    OPEN = "open"
    CONFIRMED = "confirmed"
    RESOLVED = "resolved"
    REJECTED = "rejected"
    INFORMATIONAL = "informational"


class Severity(str, enum.Enum):
    INFORMATIONAL = "informational"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Confidence(str, enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


@dataclass
class Evidence:
    finding_id: str
    type: str = "observation"
    content: Any = None
    id: str = field(default_factory=lambda: _id("ev"))
    source: str = ""
    tool_name: Optional[str] = None
    tool_call_id: Optional[str] = None
    observation_ref: Optional[str] = None
    timestamp: float = field(default_factory=time.time)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Evidence":
        return cls(
            id=str(data.get("id") or _id("ev")),
            finding_id=str(data["finding_id"]),
            type=str(data.get("type") or "observation"),
            content=data.get("content"),
            source=str(data.get("source") or ""),
            tool_name=data.get("tool_name"),
            tool_call_id=data.get("tool_call_id"),
            observation_ref=data.get("observation_ref"),
            timestamp=float(data.get("timestamp") or time.time()),
            metadata=dict(data.get("metadata") or {}),
        )


@dataclass
class Finding:
    task_id: str
    title: str
    id: str = field(default_factory=lambda: _id("find"))
    description: str = ""
    severity: Optional[str] = None
    category: Optional[str] = None
    status: str = FindingStatus.OPEN.value
    confidence: Optional[str] = None
    evidence: list[Evidence] = field(default_factory=list)
    tool_refs: list[str] = field(default_factory=list)
    observation_refs: list[str] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    metadata: dict[str, Any] = field(default_factory=dict)

    def touch(self) -> None:
        self.updated_at = time.time()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["evidence"] = [e.to_dict() if isinstance(e, Evidence) else e for e in self.evidence]
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Finding":
        ev = [Evidence.from_dict(e) if isinstance(e, dict) else e for e in (data.get("evidence") or [])]
        return cls(
            id=str(data.get("id") or _id("find")),
            task_id=str(data["task_id"]),
            title=str(data.get("title") or ""),
            description=str(data.get("description") or ""),
            severity=data.get("severity"),
            category=data.get("category"),
            status=str(data.get("status") or FindingStatus.OPEN.value),
            confidence=data.get("confidence"),
            evidence=ev,
            tool_refs=list(data.get("tool_refs") or []),
            observation_refs=list(data.get("observation_refs") or []),
            created_at=float(data.get("created_at") or time.time()),
            updated_at=float(data.get("updated_at") or time.time()),
            metadata=dict(data.get("metadata") or {}),
        )


@dataclass
class Report:
    task_id: str
    title: str
    id: str = field(default_factory=lambda: _id("rpt"))
    status: str = "completed"
    summary: str = ""
    findings: list[Finding] = field(default_factory=list)
    timeline: list[dict[str, Any]] = field(default_factory=list)
    statistics: dict[str, Any] = field(default_factory=dict)
    scope: dict[str, Any] = field(default_factory=dict)
    policy_id: Optional[str] = None
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_id": self.id,
            "task_id": self.task_id,
            "title": self.title,
            "status": self.status,
            "summary": self.summary,
            "findings": [f.to_dict() for f in self.findings],
            "timeline": list(self.timeline),
            "statistics": dict(self.statistics),
            "scope": dict(self.scope),
            "policy_id": self.policy_id,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "metadata": dict(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Report":
        findings = [
            Finding.from_dict(f) if isinstance(f, dict) else f
            for f in (data.get("findings") or [])
        ]
        return cls(
            id=str(data.get("report_id") or data.get("id") or _id("rpt")),
            task_id=str(data["task_id"]),
            title=str(data.get("title") or ""),
            status=str(data.get("status") or "completed"),
            summary=str(data.get("summary") or ""),
            findings=findings,
            timeline=list(data.get("timeline") or []),
            statistics=dict(data.get("statistics") or {}),
            scope=dict(data.get("scope") or {}),
            policy_id=data.get("policy_id"),
            started_at=data.get("started_at"),
            finished_at=data.get("finished_at"),
            metadata=dict(data.get("metadata") or {}),
        )
