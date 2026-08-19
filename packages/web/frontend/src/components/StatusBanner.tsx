"use client";

import clsx from "clsx";

type Variant = "info" | "ok" | "warn" | "err";

export function StatusBanner({
  variant = "info",
  children,
}: {
  variant?: Variant;
  children: React.ReactNode;
}) {
  return (
    <div
      role="status"
      className={clsx(
        "rounded border px-3 py-2 text-sm",
        variant === "info" && "border-status-info/40 bg-status-info/10 text-ink",
        variant === "ok" && "border-status-ok/40 bg-status-ok/10 text-ink",
        variant === "warn" && "border-status-warn/40 bg-status-warn/10 text-ink",
        variant === "err" && "border-status-err/40 bg-status-err/10 text-ink"
      )}
    >
      {children}
    </div>
  );
}
