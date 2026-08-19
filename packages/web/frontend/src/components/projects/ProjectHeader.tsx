"use client";

import Link from "next/link";
import type { Project } from "@/lib/api/client";
import { Badge } from "@/components/ui/Badge";
import { ProjectSwitcher } from "@/components/ProjectSwitcher";
import { loadSession } from "@/lib/auth/session";

export function ProjectHeader({ project }: { project: Project }) {
  const active = loadSession().projectId === project.id;

  return (
    <div className="space-y-3 border-b border-surface-border pb-4">
      <Link
        href="/projects"
        className="inline-block text-xs text-accent hover:underline"
      >
        ← Projects
      </Link>
      <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-start sm:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-semibold tracking-tight text-ink">
              {project.name}
            </h1>
            <Badge status={project.status}>{project.status}</Badge>
            {active && (
              <span className="rounded bg-status-ok/15 px-1.5 py-0.5 text-[10px] font-medium uppercase tracking-wide text-status-ok">
                Active
              </span>
            )}
          </div>
          <p className="mt-1 font-mono text-[11px] text-ink-muted truncate">
            {project.id}
          </p>
          <p className="mt-1 text-sm text-ink-muted">
            Organization{" "}
            <span className="font-mono text-xs text-ink-subtle">
              {project.org_id}
            </span>
          </p>
        </div>
        <div className="w-full max-w-xs sm:w-auto">
          <p className="mb-1 text-[10px] font-medium uppercase tracking-wide text-ink-subtle">
            Switch context
          </p>
          <ProjectSwitcher compact />
        </div>
      </div>
    </div>
  );
}
