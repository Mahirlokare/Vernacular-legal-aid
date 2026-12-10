import Link from "next/link";
import React from "react";
import { AlertTriangleIcon, CheckCircleIcon, InfoIcon } from "./Icons";

export function LoadingSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-3" aria-busy="true" aria-label="Loading content">
      {Array.from({ length: rows }).map((_, idx) => (
        <div
          key={idx}
          className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5 space-y-2.5"
        >
          <div className="skeleton h-4 w-1/3 rounded" />
          <div className="skeleton h-3 w-full rounded" />
          <div className="skeleton h-3 w-5/6 rounded" />
        </div>
      ))}
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  actionLabel,
  actionHref,
  onAction,
}: {
  icon?: React.ReactNode;
  title: string;
  description: string;
  actionLabel?: string;
  actionHref?: string;
  onAction?: () => void;
}) {
  return (
    <div className="rounded-lg border border-dashed border-[var(--border-strong)] bg-[var(--bg-surface)] px-6 py-10 text-center">
      {icon && (
        <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-md border border-[var(--border-subtle)] bg-[var(--bg-muted)] text-[var(--accent-navy)]">
          {icon}
        </div>
      )}
      <h3 className="text-lg font-semibold text-[var(--ink-primary)]">{title}</h3>
      <p className="mx-auto mt-1.5 max-w-md text-sm text-[var(--ink-secondary)]">{description}</p>
      {actionLabel && actionHref && (
        <div className="mt-5">
          <Link
            href={actionHref}
            className="inline-flex items-center rounded-md bg-[var(--accent-navy)] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[var(--accent-navy-hover)]"
          >
            {actionLabel}
          </Link>
        </div>
      )}
      {actionLabel && onAction && !actionHref && (
        <div className="mt-5">
          <button
            type="button"
            onClick={onAction}
            className="inline-flex items-center rounded-md bg-[var(--accent-navy)] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[var(--accent-navy-hover)]"
          >
            {actionLabel}
          </button>
        </div>
      )}
    </div>
  );
}

export function InlineAlert({
  variant = "info",
  title,
  children,
}: {
  variant?: "info" | "success" | "warning" | "error";
  title?: string;
  children: React.ReactNode;
}) {
  const styles = {
    info: "border-[var(--border-subtle)] bg-[var(--accent-navy-soft)] text-[var(--accent-navy)]",
    success: "border-[#b9decb] bg-[var(--status-verified-soft)] text-[var(--status-verified)]",
    warning: "border-[#e7cf9e] bg-[var(--status-caution-soft)] text-[var(--status-caution)]",
    error: "border-[#ebc2c4] bg-[var(--status-danger-soft)] text-[var(--status-danger)]",
  }[variant];

  const Icon =
    variant === "success"
      ? CheckCircleIcon
      : variant === "warning" || variant === "error"
      ? AlertTriangleIcon
      : InfoIcon;

  return (
    <div
      role={variant === "error" || variant === "warning" ? "alert" : "status"}
      className={`flex items-start gap-2.5 rounded-md border px-4 py-3 text-sm ${styles}`}
    >
      <Icon className="mt-0.5 h-4 w-4 shrink-0" />
      <div className="space-y-0.5">
        {title && <p className="font-semibold">{title}</p>}
        <div className="leading-relaxed">{children}</div>
      </div>
    </div>
  );
}
