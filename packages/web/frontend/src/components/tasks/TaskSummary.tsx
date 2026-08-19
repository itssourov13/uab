"use client";

import type { TaskSummary as Task } from "@/lib/api/client";
import { Badge } from "@/components/ui/Badge";

function field(t: Task, ...keys: string[]): string | null {
  for (const k of keys) {
    const v = t[k];
    if (v !== undefined && v !== null && String(v).length > 0) return String(v);
  }
  return null;
}

export function TaskSummaryPanel({ task }: { task: Task }) {
  const rows: { label: string; value: string }[] = [
    { label: "Task ID", value: task.id },
    { label: "Project", value: field(task, "project_id") || "—" },
    { label: "Organization", value: field(task, "org_id") || "—" },
  ];
  const created = field(task, "created_at", "created");
  const updated = field(task, "updated_at", "updated");
  if (created) rows.push({ label: "Created", value: created });
  if (updated) rows.push({ label: "Updated", value: updated });

  const iterations = field(task, "iteration_count", "iterations");
  const tools = field(task, "tool_call_count", "tool_calls", "tools");
  const recovery = field(task, "recovery_state", "recovery_status", "status");

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Badge status={String(task.status)}>{String(task.status || "—")}</Badge>
      </div>
      <p className="text-sm text-ink whitespace-pre-wrap">
        {String(task.goal || "—")}
      </p>
      <dl className="grid gap-2 text-sm sm:grid-cols-2">
        {rows.map((r) => (
          <div key={r.label}>
            <dt className="text-xs text-ink-subtle">{r.label}</dt>
            <dd className="break-all font-mono text-xs text-ink-muted">{r.value}</dd>
          </div>
        ))}
      </dl>
      {(iterations || tools || field(task, "recovery_state", "recovery_status")) && (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          {iterations && (
            <div className="rounded border border-surface-border bg-surface-raised p-2">
              <p className="text-[10px] uppercase text-ink-subtle">Iterations</p>
              <p className="tabular-nums text-lg text-ink">{iterations}</p>
            </div>
          )}
          {tools && (
            <div className="rounded border border-surface-border bg-surface-raised p-2">
              <p className="text-[10px] uppercase text-ink-subtle">Tool calls</p>
              <p className="tabular-nums text-lg text-ink">{tools}</p>
            </div>
          )}
          {field(task, "recovery_state", "recovery_status") && (
            <div className="rounded border border-surface-border bg-surface-raised p-2">
              <p className="text-[10px] uppercase text-ink-subtle">Recovery</p>
              <p className="text-sm text-ink">
                {field(task, "recovery_state", "recovery_status")}
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
