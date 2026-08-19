"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useApiClient } from "@/hooks/useApiClient";
import { loadSession } from "@/lib/auth/session";
import { ApiError } from "@/lib/api/client";
import { Button } from "@/components/ui/Button";
import { StatusBanner } from "@/components/StatusBanner";

export function TaskCreateForm({ onCreated }: { onCreated?: () => void }) {
  const api = useApiClient();
  const router = useRouter();
  const session = loadSession();
  const [goal, setGoal] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const orgId = session.orgId;
  const projectId = session.projectId;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!goal.trim()) {
      setError("Enter a task goal.");
      return;
    }
    if (!projectId) {
      setError("Select an active project first (header switcher or Projects).");
      return;
    }
    setBusy(true);
    try {
      const task = await api.createTask({
        goal: goal.trim(),
        project_id: projectId,
        org_id: orgId || undefined,
      });
      onCreated?.();
      router.push(`/tasks/${task.id}`);
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 401) setError("Authentication failed. Check your session token in Settings.");
        else if (err.status === 403) setError("Access denied. You cannot create tasks for this project.");
        else if (err.status === 404) setError("Project or resource not found.");
        else if (err.status === 400 || err.status === 422)
          setError(err.message || "Validation error. Check the goal and try again.");
        else if (err.status === 0) setError("Control API unreachable. Check connection and try again.");
        else setError(err.message || "Unable to create task.");
      } else {
        setError("Unable to create task. Check the Control API and try again.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      onSubmit={submit}
      className="space-y-3 rounded border border-surface-border bg-surface-raised p-4"
    >
      <h2 className="text-sm font-medium text-ink">Create task</h2>
      <dl className="grid gap-1 text-sm sm:grid-cols-2">
        <div>
          <dt className="text-xs text-ink-subtle">Organization</dt>
          <dd className="font-mono text-xs text-ink-muted truncate">
            {orgId || "— select org —"}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-ink-subtle">Project</dt>
          <dd className="font-mono text-xs text-ink-muted truncate">
            {projectId || "— select project —"}
          </dd>
        </div>
      </dl>
      <label className="block space-y-1 text-sm">
        <span className="text-ink-muted">Goal</span>
        <textarea
          className="min-h-[4.5rem] w-full rounded border border-surface-border bg-surface px-3 py-2 text-sm text-ink"
          value={goal}
          onChange={(e) => setGoal(e.target.value)}
          placeholder="Describe what the agent should do…"
          disabled={busy}
        />
      </label>
      {error && (
        <StatusBanner variant="err">{error}</StatusBanner>
      )}
      <Button type="submit" variant="primary" disabled={busy || !projectId}>
        {busy ? "Creating…" : "Create task"}
      </Button>
    </form>
  );
}
