"use client";

import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useApiClient } from "@/hooks/useApiClient";
import {
  loadSession,
  setProjectContext,
  type SessionState,
} from "@/lib/auth/session";

type Props = {
  onContextChange?: (s: SessionState) => void;
  compact?: boolean;
};

export function ProjectSwitcher({ onContextChange, compact }: Props) {
  const api = useApiClient();
  const [session, setSession] = useState<SessionState>(() => loadSession());
  const [orgId, setOrgId] = useState(session.orgId || "");
  const [projectId, setProjectId] = useState(session.projectId || "");

  const orgs = useQuery({
    queryKey: ["orgs"],
    queryFn: () => api.listOrgs(),
    retry: false,
  });

  const projects = useQuery({
    queryKey: ["projects", orgId],
    queryFn: () => api.listProjects(orgId),
    enabled: !!orgId,
    retry: false,
  });

  useEffect(() => {
    if (!orgId && orgs.data?.length === 1) {
      setOrgId(orgs.data[0].id);
    }
  }, [orgs.data, orgId]);

  const activeProjectName = useMemo(() => {
    const p = projects.data?.find((x) => x.id === projectId);
    return p?.name;
  }, [projects.data, projectId]);

  function apply(nextOrg: string, nextProject: string) {
    setOrgId(nextOrg);
    setProjectId(nextProject);
    setProjectContext(nextOrg || null, nextProject || null);
    const next = loadSession();
    setSession(next);
    onContextChange?.(next);
  }

  return (
    <div
      className={
        compact
          ? "flex min-w-0 max-w-[14rem] flex-col gap-0.5"
          : "flex min-w-0 flex-col gap-1 sm:flex-row sm:items-center sm:gap-2"
      }
    >
      <label className="sr-only" htmlFor="uab-org-select">
        Organization
      </label>
      <select
        id="uab-org-select"
        className="min-h-[40px] w-full max-w-full truncate rounded border border-surface-border bg-surface px-2 py-2 text-sm text-ink"
        value={orgId}
        disabled={orgs.isLoading || orgs.isError}
        onChange={(e) => {
          const o = e.target.value;
          apply(o, "");
        }}
        title={orgs.isError ? "Organizations unavailable" : undefined}
      >
        <option value="">
          {orgs.isLoading
            ? "Loading orgs…"
            : orgs.isError
              ? "Orgs unavailable"
              : "Select organization"}
        </option>
        {(orgs.data || []).map((o) => (
          <option key={o.id} value={o.id}>
            {o.name}
          </option>
        ))}
      </select>

      <label className="sr-only" htmlFor="uab-project-select">
        Project
      </label>
      <select
        id="uab-project-select"
        className="min-h-[40px] w-full max-w-full truncate rounded border border-surface-border bg-surface px-2 py-2 text-sm text-ink"
        value={projectId}
        disabled={!orgId || projects.isLoading}
        onChange={(e) => apply(orgId, e.target.value)}
      >
        <option value="">
          {!orgId
            ? "Select org first"
            : projects.isLoading
              ? "Loading…"
              : projects.isError
                ? "Projects unavailable"
                : "Select project"}
        </option>
        {(projects.data || []).map((p) => (
          <option key={p.id} value={p.id}>
            {p.name}
          </option>
        ))}
      </select>
      {!compact && activeProjectName && (
        <span className="hidden text-xs text-ink-subtle lg:inline">
          Active: {activeProjectName}
        </span>
      )}
    </div>
  );
}
