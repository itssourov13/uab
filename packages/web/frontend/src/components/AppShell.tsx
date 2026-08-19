"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";
import clsx from "clsx";
import { ProjectSwitcher } from "@/components/ProjectSwitcher";
import { StatusDot } from "@/components/ui/StatusDot";
import { loadSession } from "@/lib/auth/session";
import { getControlApiUrl } from "@/lib/api/config";
import { useControlApiStatus } from "@/hooks/useControlApiStatus";

type NavItem = {
  href: string;
  label: string;
  gated?: boolean;
};

const WORKSPACE: NavItem[] = [
  { href: "/", label: "Overview" },
  { href: "/projects", label: "Projects" },
  { href: "/tasks", label: "Tasks" },
  { href: "/approvals", label: "Approvals" },
  { href: "/reports", label: "Reports", gated: true },
];

const SYSTEM: NavItem[] = [
  { href: "/settings", label: "Settings" },
];

function NavGroup({
  title,
  items,
  pathname,
  onNavigate,
}: {
  title: string;
  items: NavItem[];
  pathname: string;
  onNavigate?: () => void;
}) {
  return (
    <div className="mb-4">
      <p className="mb-1 px-2 text-[10px] font-semibold uppercase tracking-wider text-ink-subtle">
        {title}
      </p>
      <ul className="space-y-0.5">
        {items.map((item) => {
          const active =
            item.href === "/"
              ? pathname === "/"
              : pathname === item.href || pathname.startsWith(item.href + "/");
          return (
            <li key={item.href}>
              <Link
                href={item.href}
                onClick={onNavigate}
                className={clsx(
                  "flex items-center justify-between rounded px-2 py-1.5 text-sm",
                  active
                    ? "bg-accent-muted text-ink"
                    : "text-ink-muted hover:bg-surface-overlay hover:text-ink"
                )}
              >
                <span>{item.label}</span>
                {item.gated && (
                  <span className="text-[10px] uppercase text-ink-subtle">
                    soon
                  </span>
                )}
              </Link>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [menuOpen, setMenuOpen] = useState(false);
  const [session, setSession] = useState(() => loadSession());
  const apiStatus = useControlApiStatus();

  const projectNav: NavItem[] = session.projectId
    ? [
        {
          href: `/projects/${session.projectId}`,
          label: "Overview",
        },
        {
          href: `/projects/${session.projectId}?tab=tasks`,
          label: "Tasks",
        },
        {
          href: `/projects/${session.projectId}?tab=capabilities`,
          label: "Capabilities",
          gated: true,
        },
        {
          href: `/projects/${session.projectId}?tab=governance`,
          label: "Governance",
          gated: true,
        },
        {
          href: `/projects/${session.projectId}?tab=team`,
          label: "Team",
          gated: true,
        },
        {
          href: `/projects/${session.projectId}?tab=audit`,
          label: "Audit",
          gated: true,
        },
      ]
    : [];

  return (
    <div className="flex min-h-screen flex-col">
      <header className="flex flex-col gap-2 border-b border-surface-border bg-surface-raised px-3 py-2 sm:px-4 md:h-12 md:flex-row md:items-center md:justify-between md:gap-2 md:py-0">
        <div className="flex min-w-0 items-center gap-2">
          <button
            type="button"
            className="min-h-[36px] min-w-[44px] rounded border border-surface-border px-2 py-1.5 text-xs text-ink-muted md:hidden"
            aria-expanded={menuOpen}
            aria-label="Open navigation"
            onClick={() => setMenuOpen((v) => !v)}
          >
            Menu
          </button>
          <Link href="/" className="shrink-0 font-semibold tracking-tight text-ink">
            <span className="sm:hidden">UAB</span>
            <span className="hidden sm:inline">UniversalAIBridge</span>
          </Link>
          <span className="hidden text-xs text-ink-subtle md:inline">
            Control Plane
          </span>
          <div className="ml-auto md:hidden">
            <StatusDot
              state={
                apiStatus.state === "connected"
                  ? "ok"
                  : apiStatus.state === "connecting" || apiStatus.state === "unknown"
                    ? "unknown"
                    : apiStatus.state === "auth_required" ||
                        apiStatus.state === "access_denied"
                      ? "warn"
                      : "err"
              }
              label="API"
            />
          </div>
        </div>
        <div className="flex min-w-0 flex-1 items-center gap-2 sm:gap-3 md:justify-end">
          <div className="min-w-0 flex-1 md:max-w-xs">
          <ProjectSwitcher
            compact
            onContextChange={(s) => setSession(s)}
          />
          </div>
          <div className="hidden shrink-0 md:block">
          <StatusDot
            state={
              apiStatus.state === "connected"
                ? "ok"
                : apiStatus.state === "connecting" || apiStatus.state === "unknown"
                  ? "unknown"
                  : apiStatus.state === "auth_required" ||
                      apiStatus.state === "access_denied"
                    ? "warn"
                    : "err"
            }
            label={
              apiStatus.state === "connected"
                ? "API"
                : apiStatus.state === "connecting"
                  ? "…"
                  : "API"
            }
          />
          </div>
        </div>
      </header>

      {menuOpen && (
        <nav
          className="border-b border-surface-border bg-surface-raised p-3 md:hidden"
          aria-label="Mobile navigation"
        >
          <NavGroup
            title="Workspace"
            items={WORKSPACE}
            pathname={pathname}
            onNavigate={() => setMenuOpen(false)}
          />
          {projectNav.length > 0 && (
            <NavGroup
              title="Project"
              items={projectNav}
              pathname={pathname}
              onNavigate={() => setMenuOpen(false)}
            />
          )}
          <NavGroup
            title="System"
            items={SYSTEM}
            pathname={pathname}
            onNavigate={() => setMenuOpen(false)}
          />
          <p className="mt-2 px-2 text-[10px] text-ink-subtle">
            {getControlApiUrl()}
          </p>
        </nav>
      )}

      <div className="flex flex-1">
        <nav
          className="hidden w-56 shrink-0 border-r border-surface-border bg-surface-raised p-3 md:block"
          aria-label="Main"
        >
          <NavGroup title="Workspace" items={WORKSPACE} pathname={pathname} />
          {projectNav.length > 0 ? (
            <NavGroup title="Project" items={projectNav} pathname={pathname} />
          ) : (
            <div className="mb-4 px-2 text-xs text-ink-subtle">
              Select a project to enable project navigation.
            </div>
          )}
          <NavGroup title="System" items={SYSTEM} pathname={pathname} />
        </nav>
        <main id="main-content" className="min-w-0 flex-1 overflow-auto p-3 sm:p-4 md:p-6" tabIndex={-1}>
          {children}
        </main>
      </div>
    </div>
  );
}
