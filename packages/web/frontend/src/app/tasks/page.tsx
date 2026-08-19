"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useApiClient } from "@/hooks/useApiClient";
import { loadSession } from "@/lib/auth/session";
import { ApiError } from "@/lib/api/client";
import { StatusBanner } from "@/components/StatusBanner";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { Skeleton } from "@/components/ui/Skeleton";
import { SectionHeader } from "@/components/ui/SectionHeader";
import { TaskCreateForm } from "@/components/tasks/TaskCreateForm";

export default function TasksPage() {
  const api = useApiClient();
  const session = loadSession();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [showCreate, setShowCreate] = useState(false);

  const tasks = useQuery({
    queryKey: ["tasks"],
    queryFn: () => api.listTasks(),
    retry: false,
  });

  const filtered = useMemo(() => {
    let list = Array.isArray(tasks.data) ? tasks.data : [];
    if (session.projectId) {
      list = list.filter((t) => t.project_id === session.projectId);
    }
    if (status) {
      list = list.filter(
        (t) => String(t.status || "").toLowerCase() === status
      );
    }
    if (q.trim()) {
      const s = q.trim().toLowerCase();
      list = list.filter(
        (t) =>
          t.id.toLowerCase().includes(s) ||
          String(t.goal || "").toLowerCase().includes(s)
      );
    }
    return list;
  }, [tasks.data, q, status, session.projectId]);

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <SectionHeader
        title="Tasks"
        description={
          session.projectId
            ? `Active project ${session.projectId}`
            : "All tasks (select a project to scope the list)"
        }
        action={
          <div className="flex gap-2">
            <Button onClick={() => tasks.refetch()}>Refresh</Button>
            <Button variant="primary" onClick={() => setShowCreate((v) => !v)}>
              {showCreate ? "Hide form" : "Create task"}
            </Button>
          </div>
        }
      />

      {showCreate && (
        <TaskCreateForm onCreated={() => tasks.refetch()} />
      )}

      <div className="flex flex-wrap gap-2">
        <input
          placeholder="Search id or goal…"
          className="min-w-[12rem] flex-1 rounded border border-surface-border bg-surface px-3 py-1.5 text-sm text-ink"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          aria-label="Search tasks"
        />
        <select
          className="rounded border border-surface-border bg-surface px-2 py-1.5 text-sm text-ink"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          aria-label="Filter by status"
        >
          <option value="">All statuses</option>
          {[
            "pending",
            "running",
            "paused",
            "completed",
            "failed",
            "cancelled",
            "recovery_required",
            "unknown_after_crash",
          ].map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </div>

      {tasks.isLoading && <Skeleton className="h-40 w-full" />}
      {tasks.isError && (
        <StatusBanner variant="err">
          {(() => {
            const err = tasks.error as ApiError | Error;
            if (err instanceof ApiError && err.status === 401)
              return "Authentication failed. Check Settings → Developer token.";
            if (err instanceof ApiError && err.status === 403)
              return "Access denied to task list.";
            return "Task data unavailable. Check Control API connection.";
          })()}
        </StatusBanner>
      )}
      {tasks.isSuccess && filtered.length === 0 && (
        <EmptyState
          title="No tasks yet"
          description={
            session.projectId
              ? "This project has no matching tasks. Create one above."
              : "No tasks match filters, or none exist yet."
          }
        />
      )}

      {filtered.length > 0 && (
        <>
          <ul className="space-y-2 md:hidden">
            {filtered.map((t) => (
              <li
                key={t.id}
                className="rounded border border-surface-border bg-surface-raised p-3"
              >
                <div className="flex justify-between gap-2">
                  <Link
                    href={`/tasks/${t.id}`}
                    className="font-mono text-xs text-accent"
                  >
                    {t.id}
                  </Link>
                  <Badge status={String(t.status)}>
                    {String(t.status || "—")}
                  </Badge>
                </div>
                <p className="mt-1 line-clamp-2 text-sm text-ink">
                  {String(t.goal || "—")}
                </p>
              </li>
            ))}
          </ul>
          <div className="hidden overflow-x-auto rounded border border-surface-border md:block">
            <table className="w-full min-w-[40rem] text-left text-sm">
              <thead className="bg-surface-raised text-ink-subtle">
                <tr>
                  <th className="px-3 py-2 font-medium">ID</th>
                  <th className="px-3 py-2 font-medium">Goal</th>
                  <th className="px-3 py-2 font-medium">Project</th>
                  <th className="px-3 py-2 font-medium">Status</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((t) => (
                  <tr
                    key={t.id}
                    className="border-t border-surface-border/60 hover:bg-surface-overlay/40"
                  >
                    <td className="px-3 py-2 font-mono text-xs">
                      <Link
                        href={`/tasks/${t.id}`}
                        className="text-accent hover:underline"
                      >
                        {t.id}
                      </Link>
                    </td>
                    <td className="max-w-xs truncate px-3 py-2">
                      {String(t.goal || "—")}
                    </td>
                    <td className="px-3 py-2 font-mono text-xs text-ink-muted">
                      {String(t.project_id || "—")}
                    </td>
                    <td className="px-3 py-2">
                      <Badge status={String(t.status)}>
                        {String(t.status || "—")}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
