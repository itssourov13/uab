"use client";

import { StatusDot } from "@/components/ui/StatusDot";
import { Button } from "@/components/ui/Button";
import { StatusBanner } from "@/components/StatusBanner";
import {
  useControlApiStatus,
  type ConnectionState,
} from "@/hooks/useControlApiStatus";

function dotState(
  s: ConnectionState
): "ok" | "warn" | "err" | "unknown" {
  if (s === "connected") return "ok";
  if (s === "connecting") return "unknown";
  if (s === "auth_required" || s === "access_denied") return "warn";
  if (s === "disconnected" || s === "error") return "err";
  return "unknown";
}

export function ConnectionStatusPanel() {
  const status = useControlApiStatus();

  return (
    <div className="space-y-3 rounded border border-surface-border bg-surface-raised p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-medium text-ink">Control API</h3>
        <StatusDot state={dotState(status.state)} label={status.label} />
      </div>
      <p className="text-sm text-ink-muted">{status.detail}</p>
      <dl className="grid gap-2 text-xs sm:grid-cols-2">
        <div>
          <dt className="text-ink-subtle">Endpoint</dt>
          <dd className="break-all font-mono text-ink-muted">{status.endpoint}</dd>
        </div>
        <div>
          <dt className="text-ink-subtle">Last checked</dt>
          <dd className="font-mono text-ink-muted">
            {status.lastChecked || "—"}
          </dd>
        </div>
        {status.healthData && typeof status.healthData === "object" && (
          <div className="sm:col-span-2">
            <dt className="text-ink-subtle">Health payload</dt>
            <dd className="font-mono text-ink-muted">
              {JSON.stringify(status.healthData)}
            </dd>
          </div>
        )}
      </dl>
      <Button
        variant="secondary"
        onClick={() => status.check()}
        disabled={status.isLoading}
      >
        {status.isLoading ? "Checking…" : "Check connection"}
      </Button>
      {status.manualMsg && (
        <StatusBanner
          variant={status.state === "connected" ? "ok" : "warn"}
        >
          {status.manualMsg}
        </StatusBanner>
      )}
    </div>
  );
}
