# SSE (Phase 5.2)

`GET /agent/v1/tasks/{task_id}/events` on the **Control API only**.

Streams persisted audit events from a sequence cursor / `Last-Event-ID`, then live tail + keepalives. Terminal when task reaches a terminal status.

Does not execute tools. Independent of `src/uab`.
