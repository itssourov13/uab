"use client";

import clsx from "clsx";

export type ProjectTabId =
  | "overview"
  | "tasks"
  | "capabilities"
  | "governance"
  | "team"
  | "reports"
  | "audit";

const TABS: { id: ProjectTabId; label: string; gated?: boolean }[] = [
  { id: "overview", label: "Overview" },
  { id: "tasks", label: "Tasks" },
  { id: "capabilities", label: "Capabilities", gated: true },
  { id: "governance", label: "Governance", gated: true },
  { id: "team", label: "Team", gated: true },
  { id: "reports", label: "Reports", gated: true },
  { id: "audit", label: "Audit", gated: true },
];

export function ProjectTabs({
  active,
  onChange,
}: {
  active: ProjectTabId;
  onChange: (id: ProjectTabId) => void;
}) {
  return (
    <nav
      className="-mx-1 flex gap-0.5 overflow-x-auto overscroll-x-contain border-b border-surface-border pb-px [scrollbar-width:thin]"
      aria-label="Project sections"
    >
      {TABS.map((t) => (
        <button
          key={t.id}
          type="button"
          onClick={() => onChange(t.id)}
          className={clsx(
            "min-h-[40px] shrink-0 rounded-t px-3 py-2.5 text-sm",
            active === t.id
              ? "border border-b-0 border-surface-border bg-surface-raised text-ink"
              : "text-ink-muted hover:text-ink"
          )}
        >
          {t.label}
          {t.gated && (
            <span className="ml-1 text-[9px] uppercase text-ink-subtle">
              api
            </span>
          )}
        </button>
      ))}
    </nav>
  );
}
