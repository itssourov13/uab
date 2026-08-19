"use client";

import { useState } from "react";
import { Button } from "@/components/ui/Button";
import type { ApiClient, TaskSummary } from "@/lib/api/client";

function canStart(s: string) {
  return ["pending", "queued", "created"].includes(s);
}
function canPause(s: string) {
  return s === "running";
}
function canResume(s: string) {
  return s === "paused";
}
function canCancel(s: string) {
  return ["running", "paused", "pending", "queued"].includes(s);
}

export function TaskControls({
  task,
  api,
  onDone,
}: {
  task: TaskSummary;
  api: ApiClient;
  onDone: () => void;
}) {
  const status = String(task.status || "").toLowerCase();
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  async function run(action: string, fn: () => Promise<unknown>) {
    setBusy(action);
    setErr(null);
    try {
      await fn();
      onDone();
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Action failed");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2 [&>button]:min-h-[40px] [&>button]:min-w-[4.5rem]">
        <Button
          variant="primary"
          disabled={!canStart(status) || !!busy}
          aria-label="Start task"
          aria-busy={busy === "start"}
          onClick={() => run("start", () => api.startTask(task.id))}
        >
          {busy === "start" ? "Starting…" : "Start"}
        </Button>
        <Button
          disabled={!canPause(status) || !!busy}
          aria-label="Pause task"
          aria-busy={busy === "pause"}
          onClick={() => run("pause", () => api.pauseTask(task.id))}
        >
          Pause
        </Button>
        <Button
          disabled={!canResume(status) || !!busy}
          aria-label="Resume task"
          aria-busy={busy === "resume"}
          onClick={() => run("resume", () => api.resumeTask(task.id))}
        >
          Resume
        </Button>
        <Button
          variant="danger"
          disabled={!canCancel(status) || !!busy}
          aria-label="Cancel task"
          aria-busy={busy === "cancel"}
          onClick={() => {
            if (!confirm("Cancel this task?")) return;
            run("cancel", () => api.cancelTask(task.id));
          }}
        >
          Cancel
        </Button>
      </div>
      {err && (
        <p className="text-sm text-status-err" role="alert">
          {err}
        </p>
      )}
    </div>
  );
}
