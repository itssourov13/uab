"use client";

import { useQuery } from "@tanstack/react-query";
import { useApiClient } from "@/hooks/useApiClient";
import { loadSession } from "@/lib/auth/session";
import { StatusBanner } from "@/components/StatusBanner";
import { ApiUnavailable } from "@/components/ui/ApiUnavailable";
import { EmptyState } from "@/components/ui/EmptyState";
import { Skeleton } from "@/components/ui/Skeleton";

export default function EngagementsPage() {
  const api = useApiClient();
  const projectId = loadSession().projectId;

  const list = useQuery({
    queryKey: ["engagements", projectId],
    queryFn: () => api.listEngagements(projectId!),
    enabled: !!projectId,
    retry: false,
  });

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Engagements</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Scope boundaries (assets / exclusions). Not a scanner — configuration
          only.
        </p>
      </div>
      {!projectId && (
        <StatusBanner variant="info">
          Select a project context (Projects → Set context) or set Project ID in
          Settings.
        </StatusBanner>
      )}
      {projectId && list.isLoading && <Skeleton className="h-32 w-full" />}
      {projectId && list.isError && <ApiUnavailable resource="Engagements" />}
      {projectId && list.isSuccess && list.data!.length === 0 && (
        <EmptyState title="No engagements" />
      )}
      {projectId &&
        list.isSuccess &&
        list.data!.map((e) => (
          <div
            key={e.id}
            className="rounded border border-surface-border bg-surface-raised p-4"
          >
            <h2 className="font-medium text-ink">{e.name || e.id}</h2>
            <p className="font-mono text-xs text-ink-muted">{e.id}</p>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <div>
                <h3 className="text-xs font-medium uppercase text-status-ok">
                  In scope
                </h3>
                <pre className="mt-1 overflow-auto text-xs text-ink-muted">
                  {JSON.stringify(e.assets || {}, null, 2)}
                </pre>
              </div>
              <div>
                <h3 className="text-xs font-medium uppercase text-status-err">
                  Excluded
                </h3>
                <pre className="mt-1 overflow-auto text-xs text-ink-muted">
                  {JSON.stringify(e.exclusions || {}, null, 2)}
                </pre>
              </div>
            </div>
          </div>
        ))}
    </div>
  );
}
