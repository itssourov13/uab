"""Report renderers — JSON and Markdown (Phase 4.12)."""

from __future__ import annotations

import json
from typing import Protocol

from agent_runtime.reports.models import Report


class ReportRenderer(Protocol):
    def render(self, report: Report) -> str:
        ...


class JsonReportRenderer:
    def render(self, report: Report) -> str:
        return json.dumps(report.to_dict(), ensure_ascii=False, indent=2, sort_keys=True)


class MarkdownReportRenderer:
    def render(self, report: Report) -> str:
        lines = [
            f"# {report.title}",
            "",
            f"**Task:** `{report.task_id}`  ",
            f"**Status:** {report.status}  ",
            f"**Policy:** {report.policy_id or 'n/a'}  ",
            "",
            "## Summary",
            "",
            report.summary or "_(no summary)_",
            "",
            "## Statistics",
            "",
        ]
        for k, v in (report.statistics or {}).items():
            lines.append(f"- **{k}:** {v}")
        if report.scope:
            lines.extend(["", "## Scope", "", "```json", json.dumps(report.scope, indent=2), "```"])
        lines.extend(["", "## Findings", ""])
        if not report.findings:
            lines.append("_(none)_")
        for i, f in enumerate(report.findings, 1):
            lines.append(f"### {i}. {f.title}")
            lines.append("")
            if f.severity:
                lines.append(f"- Severity: {f.severity}")
            if f.confidence:
                lines.append(f"- Confidence: {f.confidence}")
            lines.append(f"- Status: {f.status}")
            if f.category:
                lines.append(f"- Category: {f.category}")
            if f.description:
                lines.extend(["", f.description, ""])
            if f.evidence:
                lines.append("Evidence:")
                for ev in f.evidence:
                    ref = ev.observation_ref or ev.tool_call_id or ""
                    lines.append(f"- [{ev.type}] {ref} {str(ev.content)[:200]}")
            lines.append("")
        lines.extend(["", "## Timeline", ""])
        if not report.timeline:
            lines.append("_(empty)_")
        else:
            for ev in report.timeline[:200]:
                name = ev.get("event") or ev.get("name") or "event"
                lines.append(f"- `{name}` { {k: v for k, v in ev.items() if k not in ('event', 'name')} }")
        lines.append("")
        return "\n".join(lines)
