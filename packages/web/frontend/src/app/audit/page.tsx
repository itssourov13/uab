"use client";

import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useApiClient } from "@/hooks/useApiClient";
import { loadSession } from "@/lib/auth/session";
import { StatusBanner } from "@/components/StatusBanner";
import { ApiUnavailable } from "@/components/ui/ApiUnavailable";
import { EmptyState } from "@/components/ui/EmptyState";
import { Skeleton } from "@/components/ui/Skeleton";
import { Badge } from "@/components/ui/Badge";

export default function AuditPage() {
  const api = useApiClient();
  const projectId = loadSession().projectId || undefined;
  const [q, setQ] = useState("");

  const audit = useQuery({
    queryKey: ["audit", projectId],
    queryFn: () => api.listAudit(projectId ? { project_id: projectId } : undefined),
    retry: false,
  });

  const rows = useMemo(() => {
    const list = Array.isArray(audit.data) ? audit.data : [];
    if (!q.trim()) return list;
    const s = q.toLowerCase();
    return list.filter((e) => JSON.stringify(e).toLowerCase().includes(s));
  }, [audit.data, q]);

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Audit</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Append-only security events. Deletion is not supported.
        </p>
      </div>
      <StatusBanner variant="info">
        Audit events are append-only. The Web UI cannot mutate history.
      </StatusBanner>
      <input
        className="w-full max-w-md rounded border border-surface-border bg-surface px-3 py-1.5 text-sm"
        placeholder="Filter…"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        aria-label="Filter audit events"
      />
      {audit.isLoading && <Skeleton className="h-40 w-full" />}
      {audit.isError && <ApiUnavailable resource="Audit events" />}
      {audit.isSuccess && rows.length === 0 && (
        <EmptyState title="No audit events" />
      )}
      {rows.length > 0 && (
        <div className="overflow-x-auto rounded border border-surface-border">
          <table className="w-full min-w-[36rem] text-left text-sm">
            <thead className="bg-surface-raised text-ink-subtle">
              <tr>
                <th className="px-3 py-2">Time</th>
                <th className="px-3 py-2">Actor</th>
                <th className="px-3 py-2">Action</th>
                <th className="px-3 py-2">Resource</th>
                <th className="px-3 py-2">Result</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((e, i) => (
                <tr key={String(e.id || i)} className="border-t border-surface-border/60">
                  <td className="px-3 py-2 font-mono text-xs text-ink-muted">
                    {String(e.timestamp || "—")}
                  </td>
                  <td className="px-3 py-2">{String(e.actor || "—")}</td>
                  <td className="px-3 py-2">{String(e.action || "—")}</td>
                  <td className="px-3 py-2 font-mono text-xs">
                    {String(e.resource || "—")}
                  </td>
                  <td className="px-3 py-2">
                    <Badge status={String(e.result || "")}>
                      {String(e.result || "—")}
                    </Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
