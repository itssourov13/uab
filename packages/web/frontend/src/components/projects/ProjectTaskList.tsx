"use client";

import Link from "next/link";
import type { TaskSummary } from "@/lib/api/client";
import { Badge } from "@/components/ui/Badge";
import { EmptyState } from "@/components/ui/EmptyState";

export function ProjectTaskList({
  tasks,
  limit,
}: {
  tasks: TaskSummary[];
  limit?: number;
}) {
  const list = limit ? tasks.slice(0, limit) : tasks;

  if (list.length === 0) {
    return (
      <EmptyState
        title="No tasks yet"
        description="This project has no tasks in the current Control API list. Create tasks from the Tasks workspace (W3)."
      />
    );
  }

  return (
    <>
      {/* Mobile cards */}
      <ul className="space-y-2 md:hidden">
        {list.map((t) => (
          <li
            key={t.id}
            className="rounded border border-surface-border bg-surface-raised p-3"
          >
            <div className="flex items-start justify-between gap-2">
              <Link
                href={`/tasks/${t.id}`}
                className="font-mono text-xs text-accent hover:underline"
              >
                {t.id}
              </Link>
              <Badge status={String(t.status)}>{String(t.status || "—")}</Badge>
            </div>
            <p className="mt-1 line-clamp-2 text-sm text-ink">
              {String(t.goal || "—")}
            </p>
          </li>
        ))}
      </ul>

      <div className="hidden overflow-x-auto rounded border border-surface-border md:block">
        <table className="w-full text-left text-sm">
          <thead className="bg-surface-raised text-ink-subtle">
            <tr>
              <th className="px-3 py-2 font-medium">Task</th>
              <th className="px-3 py-2 font-medium">Goal</th>
              <th className="px-3 py-2 font-medium">Status</th>
            </tr>
          </thead>
          <tbody>
            {list.map((t) => (
              <tr key={t.id} className="border-t border-surface-border/60">
                <td className="px-3 py-2 font-mono text-xs">
                  <Link
                    href={`/tasks/${t.id}`}
                    className="text-accent hover:underline"
                  >
                    {t.id}
                  </Link>
                </td>
                <td className="max-w-md truncate px-3 py-2 text-ink">
                  {String(t.goal || "—")}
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
  );
}
