"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useApiClient } from "@/hooks/useApiClient";
import { ApiError, type ApprovalItem } from "@/lib/api/client";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";
import { StatusBanner } from "@/components/StatusBanner";
import { EmptyState } from "@/components/ui/EmptyState";

export function ApprovalPanel({ taskId }: { taskId: string }) {
  const api = useApiClient();
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState<{
    id: string;
    decision: "approve" | "deny";
  } | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionOk, setActionOk] = useState<string | null>(null);

  const approvals = useQuery({
    queryKey: ["approvals", taskId],
    queryFn: () => api.listApprovals(taskId),
    enabled: !!taskId,
    retry: false,
  });

  const resolve = useMutation({
    mutationFn: ({
      approvalId,
      decision,
    }: {
      approvalId: string;
      decision: "approve" | "deny";
    }) => api.resolveApproval(taskId, approvalId, decision),
    onSuccess: (_data, vars) => {
      setActionOk(
        vars.decision === "approve" ? "Approval granted." : "Approval denied."
      );
      setActionError(null);
      setConfirm(null);
      qc.invalidateQueries({ queryKey: ["approvals", taskId] });
      qc.invalidateQueries({ queryKey: ["task", taskId] });
    },
    onError: (err) => {
      setActionOk(null);
      if (err instanceof ApiError) {
        if (err.status === 401)
          setActionError("Authentication required. Check your session token.");
        else if (err.status === 403)
          setActionError("Access denied. You cannot resolve this approval.");
        else if (err.status === 404)
          setActionError(
            "Approval not found. It may already have been processed."
          );
        else if (err.status === 409)
          setActionError(
            "Approval state changed. Refresh and try again."
          );
        else setActionError(err.message || "Unable to resolve approval.");
      } else {
        setActionError("Unable to resolve approval. Check Control API.");
      }
    },
  });

  if (approvals.isLoading) {
    return (
      <div className="space-y-2">
        <h2 className="text-sm font-medium text-ink">Approvals</h2>
        <Skeleton className="h-20 w-full" />
      </div>
    );
  }

  if (approvals.isError) {
    const err = approvals.error as ApiError | Error;
    const status = err instanceof ApiError ? err.status : 0;
    let msg = "Approvals unavailable. The Control API could not provide data.";
    if (status === 401) msg = "Authentication required to view approvals.";
    else if (status === 403)
      msg = "Access denied. You do not have permission to view approvals.";
    else if (status === 404) msg = "Task or approvals resource not found.";
    return (
      <div className="space-y-2">
        <h2 className="text-sm font-medium text-ink">Approvals</h2>
        <StatusBanner variant="err">{msg}</StatusBanner>
      </div>
    );
  }

  const list = Array.isArray(approvals.data) ? approvals.data : [];

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-medium text-ink">Approvals</h2>
        <Button
          variant="ghost"
          onClick={() => approvals.refetch()}
          disabled={approvals.isFetching}
        >
          Refresh
        </Button>
      </div>

      {list.length === 0 && (
        <EmptyState
          title="No pending approvals"
          description="This task currently has no approval requests from the Control API."
        />
      )}

      {list.length > 0 && (
        <StatusBanner variant="warn">
          Pending approval — this task has {list.length} open request
          {list.length === 1 ? "" : "s"}. Review before continuing.
        </StatusBanner>
      )}

      {actionError && <StatusBanner variant="err">{actionError}</StatusBanner>}
      {actionOk && <StatusBanner variant="ok">{actionOk}</StatusBanner>}

      <ul className="space-y-3">
        {list.map((a: ApprovalItem) => (
          <li
            key={a.approval_id}
            className="rounded border border-surface-border bg-surface-raised p-3"
          >
            <div className="flex flex-wrap items-center gap-2">
              <Badge status="pending">pending</Badge>
              <span className="font-mono text-xs text-ink">{a.tool_name}</span>
            </div>
            <dl className="mt-2 grid gap-1 text-xs text-ink-muted sm:grid-cols-2">
              <div>
                <dt className="text-ink-subtle">Approval ID</dt>
                <dd className="break-all font-mono">{a.approval_id}</dd>
              </div>
              <div>
                <dt className="text-ink-subtle">Tool call ID</dt>
                <dd className="break-all font-mono">{a.tool_call_id}</dd>
              </div>
            </dl>
            {a.reason ? (
              <p className="mt-2 text-sm text-ink whitespace-pre-wrap">
                {a.reason}
              </p>
            ) : null}

            {confirm?.id === a.approval_id ? (
              <div className="mt-3 space-y-2 rounded border border-surface-border bg-surface p-3" role="group" aria-label="Confirm approval decision">
                <p className="text-sm text-ink">
                  {confirm.decision === "approve"
                    ? "Approve this request?"
                    : "Reject this request?"}
                </p>
                <div className="flex flex-wrap gap-2">
                  <Button
                    variant={confirm.decision === "approve" ? "primary" : "danger"}
                    disabled={resolve.isPending}
                    onClick={() =>
                      resolve.mutate({
                        approvalId: a.approval_id,
                        decision: confirm.decision,
                      })
                    }
                  >
                    {resolve.isPending
                      ? "Submitting…"
                      : confirm.decision === "approve"
                        ? "Confirm approve"
                        : "Confirm reject"}
                  </Button>
                  <Button
                    variant="ghost"
                    disabled={resolve.isPending}
                    onClick={() => setConfirm(null)}
                  >
                    Cancel
                  </Button>
                </div>
              </div>
            ) : (
              <div className="mt-3 flex flex-wrap gap-2 [&>button]:min-h-[40px] [&>button]:flex-1 sm:[&>button]:flex-none">
                <Button
                  variant="primary"
                  aria-label={`Approve request for tool ${a.tool_name}`}
                  onClick={() =>
                    setConfirm({ id: a.approval_id, decision: "approve" })
                  }
                >
                  Approve
                </Button>
                <Button
                  variant="danger"
                  aria-label={`Reject request for tool ${a.tool_name}`}
                  onClick={() =>
                    setConfirm({ id: a.approval_id, decision: "deny" })
                  }
                >
                  Reject
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
