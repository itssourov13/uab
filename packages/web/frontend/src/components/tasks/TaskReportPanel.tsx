"use client";

import { useQuery } from "@tanstack/react-query";
import { useApiClient } from "@/hooks/useApiClient";
import { ApiError } from "@/lib/api/client";
import { Skeleton } from "@/components/ui/Skeleton";
import { StatusBanner } from "@/components/StatusBanner";

export function TaskReportPanel({ taskId }: { taskId: string }) {
  const api = useApiClient();
  const report = useQuery({
    queryKey: ["report", taskId],
    queryFn: () => api.getReport(taskId),
    enabled: !!taskId,
    retry: false,
  });

  if (report.isLoading) return <Skeleton className="h-28 w-full" />;

  if (report.isError) {
    const err = report.error as ApiError | Error;
    const status = err instanceof ApiError ? err.status : 0;
    if (status === 404) {
      return (
        <p className="text-sm text-ink-muted">
          No report available for this task yet.
        </p>
      );
    }
    return (
      <StatusBanner variant="warn">
        Report unavailable. The Control API did not provide a report for this
        task.
      </StatusBanner>
    );
  }

  const data = report.data;
  const text =
    typeof data === "string" ? data : JSON.stringify(data, null, 2);

  return (
    <pre className="max-h-96 overflow-auto rounded border border-surface-border bg-surface-raised p-3 text-xs text-ink whitespace-pre-wrap break-words">
      {text}
    </pre>
  );
}
