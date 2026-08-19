"use client";

import { useQuery } from "@tanstack/react-query";
import { useApiClient } from "@/hooks/useApiClient";
import { loadSession } from "@/lib/auth/session";
import { StatusBanner } from "@/components/StatusBanner";
import { ApiUnavailable } from "@/components/ui/ApiUnavailable";
import { EmptyState } from "@/components/ui/EmptyState";
import { Skeleton } from "@/components/ui/Skeleton";
import { Badge } from "@/components/ui/Badge";

export default function PoliciesPage() {
  const api = useApiClient();
  const orgId = loadSession().orgId;

  const packs = useQuery({
    queryKey: ["policy-packs", orgId],
    queryFn: () => api.listPolicyPacks(orgId!),
    enabled: !!orgId,
    retry: false,
  });

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div>
        <h1 className="text-xl font-semibold">Policies</h1>
        <p className="mt-1 text-sm text-ink-muted">
          PolicyPack configuration. Enforcement remains PolicyEngine on the
          server.
        </p>
      </div>
      {!orgId && (
        <StatusBanner variant="info">Set organization ID in Settings.</StatusBanner>
      )}
      {orgId && packs.isLoading && <Skeleton className="h-32 w-full" />}
      {orgId && packs.isError && <ApiUnavailable resource="Policy packs" />}
      {orgId && packs.isSuccess && packs.data!.length === 0 && (
        <EmptyState title="No policy packs" />
      )}
      {orgId &&
        packs.isSuccess &&
        packs.data!.map((p) => (
          <div
            key={p.id}
            className="rounded border border-surface-border bg-surface-raised p-4"
          >
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="font-medium">{p.name || p.id}</h2>
              <Badge status={String(p.mode || "—")}>{String(p.mode || "—")}</Badge>
            </div>
            <p className="mt-1 font-mono text-xs text-ink-muted">{p.id}</p>
            {p.version && (
              <p className="mt-2 text-sm text-ink-muted">Version {String(p.version)}</p>
            )}
          </div>
        ))}
    </div>
  );
}
