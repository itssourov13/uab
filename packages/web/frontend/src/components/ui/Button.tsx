import clsx from "clsx";

type Variant = "primary" | "secondary" | "danger" | "ghost";

export function Button({
  children,
  variant = "secondary",
  className,
  type = "button",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      type={type}
      className={clsx(
        "inline-flex min-h-[36px] items-center justify-center rounded px-3 py-2 text-sm font-medium disabled:opacity-40",
        variant === "primary" && "bg-accent text-white hover:bg-accent-hover",
        variant === "secondary" &&
          "border border-surface-border bg-surface-raised text-ink hover:bg-surface-overlay",
        variant === "danger" &&
          "border border-status-err/50 bg-status-err/10 text-status-err hover:bg-status-err/20",
        variant === "ghost" && "text-ink-muted hover:bg-surface-overlay hover:text-ink",
        className
      )}
      {...props}
    >
      {children}
    </button>
  );
}
