import clsx from "clsx";

export function StatusDot({
  state,
  label,
}: {
  state: "ok" | "warn" | "err" | "unknown";
  label?: string;
}) {
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-ink-muted">
      <span
        className={clsx(
          "h-2 w-2 rounded-full",
          state === "ok" && "bg-status-ok",
          state === "warn" && "bg-status-warn",
          state === "err" && "bg-status-err",
          state === "unknown" && "bg-ink-subtle"
        )}
        aria-hidden
      />
      {label && <span>{label}</span>}
    </span>
  );
}
