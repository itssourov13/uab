"use client";

import { useQuery } from "@tanstack/react-query";
import { useApiClient } from "@/hooks/useApiClient";
import { loadSession } from "@/lib/auth/session";
import { StatusBanner } from "@/components/StatusBanner";
import { ApiUnavailable } from "@/components/ui/ApiUnavailable";
import { EmptyState } from "@/components/ui/EmptyState";
import { Skeleton } from "@/components/ui/Skeleton";
import { Badge } from "@/components/ui/Badge";

export default function ToolsPage() {
  const api = useApiClient();
  const session = loadSession();
  const orgId = session.orgId;

  const packs = useQuery({
    queryKey: ["tool-packs", orgId],
    queryFn: () => api.listToolPacks(orgId!),
    enabled: !!orgId,
    retry: false,
  });

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Tools</h1>
        <p className="mt-1 text-sm text-ink-muted">
          Tool packs and enabled tools (read-only via Control API). The browser
          never executes tools.
        </p>
      </div>

      {!orgId && (
        <StatusBanner variant="info">
          Set an organization ID in Settings to load org-scoped tool packs.
        </StatusBanner>
      )}

      {orgId && packs.isLoading && <Skeleton className="h-32 w-full" />}
      {orgId && packs.isError && <ApiUnavailable resource="Tool packs" />}
      {orgId && packs.isSuccess && packs.data!.length === 0 && (
        <EmptyState title="No tool packs" description="None returned for this org." />
      )}
      {orgId && packs.isSuccess && packs.data!.length > 0 && (
        <div className="space-y-4">
          {packs.data!.map((p) => (
            <div
              key={p.id}
              className="rounded border border-surface-border bg-surface-raised p-4"
            >
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="font-medium text-ink">{p.name || p.id}</h2>
                <Badge status={String(p.status || "active")}>
                  {String(p.status || "active")}
                </Badge>
                {p.version && (
                  <span className="text-xs text-ink-subtle">v{String(p.version)}</span>
                )}
              </div>
              <p className="mt-1 font-mono text-xs text-ink-muted">{p.id}</p>
              <ul className="mt-3 flex flex-wrap gap-1.5">
                {(p.enabled_tools || []).map((t) => (
                  <li
                    key={t}
                    className="rounded bg-surface-overlay px-2 py-0.5 font-mono text-xs text-ink"
                  >
                    {t}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
