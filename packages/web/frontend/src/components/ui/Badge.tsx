import clsx from "clsx";

const STATUS: Record<string, string> = {
  pending: "bg-ink-subtle/20 text-ink-muted",
  queued: "bg-ink-subtle/20 text-ink-muted",
  running: "bg-status-info/20 text-status-info",
  paused: "bg-status-warn/20 text-status-warn",
  completed: "bg-status-ok/20 text-status-ok",
  failed: "bg-status-err/20 text-status-err",
  cancelled: "bg-ink-subtle/20 text-ink-muted",
  recovery_required: "bg-status-warn/20 text-status-warn",
  unknown_after_crash: "bg-status-err/20 text-status-err",
  active: "bg-status-ok/20 text-status-ok",
};

export function Badge({
  children,
  status,
  className,
}: {
  children: React.ReactNode;
  status?: string;
  className?: string;
}) {
  const key = (status || "").toLowerCase();
  return (
    <span
      className={clsx(
        "inline-flex items-center rounded px-1.5 py-0.5 text-xs font-medium uppercase tracking-wide",
        STATUS[key] || "bg-surface-overlay text-ink-muted",
        className
      )}
    >
      {children}
    </span>
  );
}
