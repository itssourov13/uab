"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { useApiClient } from "@/hooks/useApiClient";
import { getControlApiUrl } from "@/lib/api/config";
import { StatusBanner } from "@/components/StatusBanner";
import { Badge } from "@/components/ui/Badge";
import { Skeleton } from "@/components/ui/Skeleton";
import { EmptyState } from "@/components/ui/EmptyState";
import { Button } from "@/components/ui/Button";
import { SectionHeader } from "@/components/ui/SectionHeader";

export default function OverviewPage() {
  const api = useApiClient();
  const health = useQuery({ queryKey: ["health"], queryFn: () => api.health(), retry: false });
  const tasks = useQuery({ queryKey: ["tasks"], queryFn: () => api.listTasks(), retry: false });
  const orgs = useQuery({ queryKey: ["orgs"], queryFn: () => api.listOrgs(), retry: false });

  const list = Array.isArray(tasks.data) ? tasks.data : [];
  const byStatus = (s: string) =>
    list.filter((t) => String(t.status || "").toLowerCase() === s).length;
  const active = list.filter((t) =>
    ["running", "paused", "pending", "queued"].includes(String(t.status || "").toLowerCase())
  );

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <SectionHeader
        title="Overview"
        description="Operations Console · Control API"
        action={
          <Button onClick={() => { health.refetch(); tasks.refetch(); orgs.refetch(); }}>
            Refresh
          </Button>
        }
      />

      {health.isLoading && <Skeleton className="h-10 w-full" />}
      {health.isError && (
        <StatusBanner variant="warn">
          Control API unreachable at {getControlApiUrl()}. Start the runtime control server.
        </StatusBanner>
      )}
      {health.isSuccess && (
        <StatusBanner variant="ok">Control API healthy</StatusBanner>
      )}

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 sm:gap-3">
        {[
          { label: "Active", value: active.length },
          { label: "Completed", value: byStatus("completed") },
          { label: "Failed", value: byStatus("failed") },
          {
            label: "Orgs",
            value: orgs.isSuccess ? (orgs.data?.length ?? 0) : "—",
          },
        ].map((c) => (
          <div
            key={c.label}
            className="rounded border border-surface-border bg-surface-raised p-2.5 sm:p-3"
          >
            <p className="text-xs uppercase tracking-wide text-ink-subtle">{c.label}</p>
            <p className="mt-1 text-xl font-semibold tabular-nums text-ink sm:text-2xl">{c.value}</p>
          </div>
        ))}
      </div>

      <section className="space-y-3">
        <h2 className="text-sm font-medium text-ink">Recent tasks</h2>
        {tasks.isLoading && <Skeleton className="h-24 w-full" />}
        {tasks.isError && (
          <StatusBanner variant="err">
            Failed to load tasks ({String((tasks.error as Error)?.message || "error")})
          </StatusBanner>
        )}
        {tasks.isSuccess && list.length === 0 && (
          <EmptyState title="No tasks" description="Create a task from the Tasks page." />
        )}
        {list.length > 0 && (
          <ul className="divide-y divide-surface-border rounded border border-surface-border bg-surface-raised">
            {list.slice(0, 12).map((t) => (
              <li key={t.id}>
                <Link
                  href={`/tasks/${t.id}`}
                  className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 hover:bg-surface-overlay"
                >
                  <span className="font-mono text-xs text-ink-muted">{t.id}</span>
                  <span className="max-w-md truncate text-sm text-ink">
                    {String(t.goal || "—")}
                  </span>
                  <Badge status={String(t.status)}>{String(t.status || "unknown")}</Badge>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
