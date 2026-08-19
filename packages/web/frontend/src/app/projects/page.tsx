"use client";

import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useApiClient } from "@/hooks/useApiClient";
import { loadSession, setProjectContext } from "@/lib/auth/session";
import { StatusBanner } from "@/components/StatusBanner";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/EmptyState";
import { Skeleton } from "@/components/ui/Skeleton";
import { SectionHeader } from "@/components/ui/SectionHeader";
import { ProjectSwitcher } from "@/components/ProjectSwitcher";

export default function ProjectsPage() {
  const api = useApiClient();
  const [orgId, setOrgId] = useState(() => loadSession().orgId || "");
  const [activeProject, setActive] = useState(
    () => loadSession().projectId || ""
  );

  const orgs = useQuery({
    queryKey: ["orgs"],
    queryFn: () => api.listOrgs(),
    retry: false,
  });

  useEffect(() => {
    if (!orgId && orgs.data?.[0]) setOrgId(orgs.data[0].id);
  }, [orgs.data, orgId]);

  const projects = useQuery({
    queryKey: ["projects", orgId],
    queryFn: () => api.listProjects(orgId),
    enabled: !!orgId,
    retry: false,
  });

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <SectionHeader
        title="Projects"
        description="Select organization and project context for the Control Plane workspace."
        action={
          <Button
            onClick={() => {
              orgs.refetch();
              projects.refetch();
            }}
          >
            Refresh
          </Button>
        }
      />

      <div className="rounded border border-surface-border bg-surface-raised p-3 sm:p-4">
        <p className="mb-2 text-xs font-medium uppercase tracking-wide text-ink-subtle">
          Context
        </p>
        <ProjectSwitcher
          onContextChange={(s) => {
            setOrgId(s.orgId || "");
            setActive(s.projectId || "");
          }}
        />
      </div>

      {orgs.isError && (
        <StatusBanner variant="err">
          Cannot load organizations from Control API.
        </StatusBanner>
      )}
      {!orgId && orgs.isSuccess && (
        <StatusBanner variant="info">Select an organization.</StatusBanner>
      )}

      {projects.isLoading && <Skeleton className="h-32 w-full" />}
      {projects.isError && (
        <StatusBanner variant="err">
          Cannot load projects (auth or network).
        </StatusBanner>
      )}
      {projects.isSuccess && projects.data!.length === 0 && (
        <EmptyState
          title="No projects"
          description="Create a project via Control API, then refresh."
        />
      )}

      {/* Mobile cards */}
      {projects.isSuccess && projects.data!.length > 0 && (
        <>
          <ul className="space-y-3 md:hidden">
            {projects.data!.map((p) => (
              <li
                key={p.id}
                className="rounded border border-surface-border bg-surface-raised p-3"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <p className="font-medium text-ink">{p.name}</p>
                    <p className="mt-0.5 font-mono text-[10px] text-ink-muted">
                      {p.id}
                    </p>
                  </div>
                  <Badge status={p.status}>{p.status}</Badge>
                </div>
                {activeProject === p.id && (
                  <p className="mt-2 text-xs text-status-ok">Active project</p>
                )}
                <div className="mt-3 flex gap-2">
                  <Button
                    variant="primary"
                    onClick={() => {
                      setProjectContext(p.org_id, p.id);
                      setActive(p.id);
                    }}
                  >
                    Set active
                  </Button>
                  <Link
                    href={`/projects/${p.id}`}
                    className="inline-flex items-center rounded border border-surface-border px-3 py-1.5 text-sm text-ink-muted hover:bg-surface-overlay"
                  >
                    Open
                  </Link>
                </div>
              </li>
            ))}
          </ul>

          <div className="hidden overflow-x-auto rounded border border-surface-border md:block">
            <table className="w-full text-left text-sm">
              <thead className="bg-surface-raised text-ink-subtle">
                <tr>
                  <th className="px-3 py-2 font-medium">Name</th>
                  <th className="px-3 py-2 font-medium">ID</th>
                  <th className="px-3 py-2 font-medium">Status</th>
                  <th className="px-3 py-2 font-medium">Actions</th>
                </tr>
              </thead>
              <tbody>
                {projects.data!.map((p) => (
                  <tr
                    key={p.id}
                    className="border-t border-surface-border/60"
                  >
                    <td className="px-3 py-2 text-ink">
                      {p.name}
                      {activeProject === p.id && (
                        <span className="ml-2 text-xs text-status-ok">
                          active
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 font-mono text-xs text-ink-muted">
                      {p.id}
                    </td>
                    <td className="px-3 py-2">
                      <Badge status={p.status}>{p.status}</Badge>
                    </td>
                    <td className="px-3 py-2">
                      <Button
                        variant="ghost"
                        onClick={() => {
                          setProjectContext(p.org_id, p.id);
                          setActive(p.id);
                        }}
                      >
                        Set active
                      </Button>
                      <Link
                        href={`/projects/${p.id}`}
                        className="ml-2 text-sm text-accent hover:underline"
                      >
                        Open
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
