# Reporting & Findings (Phase 4.12)

**Package:** `packages/agent_runtime` — not the gateway. Does not execute tools.

```text
Task + TaskRunResult + Findings
        ↓
   ReportBuilder
        ↓
     Report → JSON / Markdown
```

## Models

- **Finding** — generic title/description/severity/status/evidence  
- **Evidence** — content or observation_ref (prefer refs for large outputs)  
- **Report** — summary, findings, timeline, statistics, scope  

Cybersecurity and non-cyber workflows use the same models (metadata only).

## Security

Reports are outputs only — not an authorization path. Redaction applied on build/persist.

## Persistence

`InMemoryReportStore`, `FileReportStore` (atomic writes), isolated by `task_id`.
