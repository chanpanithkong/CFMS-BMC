"use client";

import React, { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ArrowDown, ArrowUp, ArrowUpDown, Check, ChevronDown, ChevronLeft, ChevronRight, Inbox, Search, X } from "lucide-react";
import { useAuth } from "@/components/auth-provider";

export function useDismissPopover(open: boolean, onClose: () => void, refs: React.RefObject<HTMLElement | null>[]) {
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      const target = e.target as Node;
      if (refs.some((r) => r.current && r.current.contains(target))) return;
      onClose();
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
      }
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey, true);
    };
  }, [open, onClose, refs]);
}

// ─── Button ─────────────────────────────────────────────────────────────────

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "outline" | "ghost" | "danger" | "success";
  size?: "xs" | "sm" | "md" | "lg";
}

export function Button({
  variant = "primary",
  size = "md",
  className = "",
  children,
  type = "button",
  ...rest
}: ButtonProps) {
  const variants: Record<string, string> = {
    primary: "border border-primary bg-primary text-primary-foreground shadow-sm hover:bg-primary/90",
    secondary: "border border-border bg-secondary text-secondary-foreground shadow-sm hover:border-primary/30 hover:bg-accent hover:text-accent-foreground",
    outline: "border border-input bg-background text-foreground shadow-sm hover:border-primary/40 hover:bg-accent hover:text-accent-foreground",
    ghost: "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
    danger: "border border-danger/25 bg-danger-soft text-danger hover:opacity-90",
    success: "border border-success/25 bg-success-soft text-success hover:opacity-90",
  };
  const sizes: Record<string, string> = {
    xs: "whitespace-nowrap min-h-7 rounded-md px-2.5 py-1 text-xs gap-1",
    sm: "whitespace-nowrap min-h-8 rounded-lg px-3 py-1 text-xs gap-1.5",
    md: "whitespace-nowrap min-h-9 rounded-lg px-4 py-1.5 text-sm gap-2",
    lg: "min-h-[48px] rounded-lg px-5 py-2 text-sm gap-2",
  };
  return (
    <button
      type={type}
      className={`khmer-safe inline-flex items-center justify-center font-medium transition-all active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40 disabled:cursor-not-allowed disabled:opacity-50 ${variants[variant]} ${sizes[size]} ${className}`}
      {...rest}
    >
      {children}
    </button>
  );
}

// ─── Input & FieldLabel ─────────────────────────────────────────────────────

export function FieldLabel({ children, required }: { children: React.ReactNode; required?: boolean }) {
  const { tr } = useAuth();
  const content = typeof children === "string" ? tr(children) : children;
  return (
    <label className="khmer-safe mb-1.5 block text-sm font-medium text-foreground">
      {content}
      {required ? <span className="ml-1 text-danger">*</span> : null}
    </label>
  );
}

export function Input({
  className = "",
  placeholder,
  ...rest
}: React.InputHTMLAttributes<HTMLInputElement>) {
  const { tr } = useAuth();
  const translatedPlaceholder = placeholder ? tr(placeholder) : undefined;
  return (
    <input
      placeholder={translatedPlaceholder}
      className={`khmer-safe min-h-9 w-full rounded-lg border border-input bg-card px-3 py-1.5 text-sm text-foreground shadow-sm transition-colors placeholder:text-muted-foreground focus-visible:border-ring focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/25 disabled:opacity-50 ${className}`}
      {...rest}
    />
  );
}

// ─── Portal Select (Zero Native OS <select> Popups) ─────────────────────────

export interface SelectOptionItem {
  value: string;
  label: string;
  group?: string;
  disabled?: boolean;
}

export interface SelectProps {
  value: string;
  onChange: (value: string) => void;
  options?: SelectOptionItem[];
  placeholder?: string;
  searchable?: boolean;
  compact?: boolean;
  required?: boolean;
  disabled?: boolean;
  className?: string;
}

export function Select({
  value,
  onChange,
  options = [],
  placeholder = "Select...",
  searchable,
  compact = false,
  disabled = false,
  className = "",
}: SelectProps) {
  const { tr } = useAuth();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [coords, setCoords] = useState<{ top: number; left: number; width: number; flipUp: boolean }>({
    top: 0,
    left: 0,
    width: 220,
    flipUp: false,
  });

  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const listboxId = useId();

  useDismissPopover(open, () => setOpen(false), [triggerRef, menuRef]);

  const showSearch = searchable ?? options.length >= 8;

  const updatePosition = () => {
    if (!triggerRef.current) return;
    const rect = triggerRef.current.getBoundingClientRect();
    const spaceBelow = window.innerHeight - rect.bottom;
    const estHeight = Math.min(300, options.length * 36 + (showSearch ? 52 : 16));
    const flipUp = spaceBelow < estHeight && rect.top > estHeight;
    setCoords({
      top: flipUp ? rect.top - 6 : rect.bottom + 6,
      left: Math.max(8, Math.min(rect.left, window.innerWidth - Math.max(rect.width, 190) - 8)),
      width: Math.max(rect.width, compact ? 110 : 190),
      flipUp,
    });
  };

  useLayoutEffect(() => {
    if (!open) return;
    updatePosition();
    const onResize = () => updatePosition();
    window.addEventListener("resize", onResize);
    window.addEventListener("scroll", onResize, true);
    return () => {
      window.removeEventListener("resize", onResize);
      window.removeEventListener("scroll", onResize, true);
    };
  }, [open, options.length]);

  const translatedOptions = useMemo(
    () =>
      options.map((o) => ({
        ...o,
        displayLabel: tr(o.label),
      })),
    [options, tr]
  );

  const selected = translatedOptions.find((o) => o.value === String(value ?? ""));

  const filtered = useMemo(() => {
    if (!query.trim()) return translatedOptions;
    const q = query.toLowerCase();
    return translatedOptions.filter(
      (o) => o.displayLabel.toLowerCase().includes(q) || o.value.toLowerCase().includes(q)
    );
  }, [translatedOptions, query]);

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listboxId}
        onClick={() => {
          setQuery("");
          setOpen((v) => !v);
        }}
        className={`khmer-safe inline-flex w-full items-center justify-between gap-2 border border-input bg-card text-left font-medium text-foreground shadow-sm transition-colors hover:border-primary/40 focus-visible:border-ring focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/25 disabled:opacity-50 ${
          compact ? "min-h-7 rounded-md px-2.5 py-0.5 text-xs" : "min-h-9 rounded-lg px-3 py-1.5 text-sm"
        } ${className}`}
      >
        <span className={`truncate ${selected ? "text-foreground" : "text-muted-foreground"}`}>
          {selected ? selected.displayLabel : tr(placeholder)}
        </span>
        <ChevronDown className={`h-4 w-4 shrink-0 text-muted-foreground transition-transform ${open ? "rotate-180" : ""}`} />
      </button>

      {open && typeof document !== "undefined"
        ? createPortal(
            <div
              ref={menuRef}
              id={listboxId}
              role="listbox"
              style={{
                position: "fixed",
                top: coords.top,
                left: coords.left,
                width: coords.width,
                transform: coords.flipUp ? "translateY(-100%)" : undefined,
              }}
              className="z-[130] overflow-hidden rounded-xl border border-border bg-popover text-popover-foreground shadow-xl"
            >
              {showSearch ? (
                <div className="border-b border-border p-2">
                  <div className="relative">
                    <Search className="pointer-events-none absolute left-2.5 top-2.5 h-3.5 w-3.5 text-muted-foreground" />
                    <input
                      autoFocus
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                      placeholder={tr("Search options...")}
                      className="khmer-safe w-full rounded-lg border border-border bg-muted/50 py-1.5 pl-8 pr-2.5 text-xs text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-none"
                    />
                  </div>
                </div>
              ) : null}
              <div className="scrollbar-thin max-h-64 space-y-0.5 overflow-y-auto p-1.5">
                {filtered.length === 0 ? (
                  <div className="khmer-safe px-3 py-2.5 text-center text-xs text-muted-foreground">
                    {tr("No matching options")}
                  </div>
                ) : (
                  filtered.map((opt) => {
                    const isSel = opt.value === String(value ?? "");
                    return (
                      <button
                        key={opt.value}
                        type="button"
                        role="option"
                        aria-selected={isSel}
                        disabled={opt.disabled}
                        onClick={() => {
                          onChange(opt.value);
                          setOpen(false);
                        }}
                        className={`khmer-safe flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-xs transition-colors ${
                          isSel
                            ? "bg-accent font-semibold text-primary"
                            : "text-foreground hover:bg-muted"
                        } disabled:opacity-40`}
                      >
                        <span className="truncate">{opt.displayLabel}</span>
                        {isSel ? <Check className="h-3.5 w-3.5 shrink-0 text-primary" /> : null}
                      </button>
                    );
                  })
                )}
              </div>
            </div>,
            document.body
          )
        : null}
    </>
  );
}

// ─── Badge (Semantic Light & Dark Safe) ─────────────────────────────────────

export type BadgeTone = "neutral" | "success" | "warning" | "danger" | "info" | "primary";

export function statusToTone(status: string | undefined | null): BadgeTone {
  const s = (status || "").toLowerCase();
  if (["settled", "ready", "fulfilled", "approved", "posted", "confirmed", "applied", "verified", "reconciled", "committed", "validated", "acknowledged", "eligible", "balanced", "active", "delivered"].includes(s))
    return "success";
  if (["preparing", "partially_paid", "pending", "pending_review", "requested", "queued", "staged", "frozen", "counted", "dispatched"].includes(s))
    return "warning";
  if (["cancelled", "rejected", "failed", "disputed", "exception", "quarantined", "expired", "revoked", "suspended", "voided", "disposed", "shortage"].includes(s))
    return "danger";
  if (["open", "submitted", "split", "handed_over"].includes(s)) return "info";
  return "neutral";
}

export function Badge({
  children,
  tone = "neutral",
  dot = false,
  className = "",
}: {
  children: React.ReactNode;
  tone?: BadgeTone;
  dot?: boolean;
  className?: string;
}) {
  const { tr } = useAuth();
  const tones: Record<BadgeTone, string> = {
    neutral: "border-border bg-secondary text-secondary-foreground",
    primary: "border-primary/20 bg-accent text-accent-foreground",
    success: "border-success/25 bg-success-soft text-success",
    warning: "border-warning/30 bg-warning-soft text-warning",
    danger: "border-danger/25 bg-danger-soft text-danger",
    info: "border-info/25 bg-info-soft text-info",
  };
  const dotColors: Record<BadgeTone, string> = {
    neutral: "bg-muted-foreground",
    primary: "bg-primary",
    success: "bg-success",
    warning: "bg-warning",
    danger: "bg-danger",
    info: "bg-info",
  };
  const text = typeof children === "string" ? tr(children) : children;
  return (
    <span
      className={`khmer-safe inline-flex items-center gap-1.5 whitespace-nowrap rounded-full align-middle border px-2 text-[11px] font-medium leading-[1.65] ${tones[tone]} ${className}`}
    >
      {dot ? <span className={`h-1.5 w-1.5 rounded-full ${dotColors[tone]}`} /> : null}
      {text}
    </span>
  );
}

// ─── PageHeader, StatCard, Section ──────────────────────────────────────────

export function PageHeader({
  icon: Icon,
  title,
  subtitle,
  action,
  badge,
}: {
  icon?: React.ComponentType<{ className?: string }>;
  title: string;
  subtitle?: string;
  action?: React.ReactNode;
  badge?: React.ReactNode;
}) {
  const { tr } = useAuth();
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div className="flex min-w-0 items-center gap-3">
        {Icon ? (
          <div className="grid size-10 shrink-0 place-items-center rounded-xl bg-accent text-primary">
            <Icon className="h-5 w-5" />
          </div>
        ) : null}
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="khmer-safe truncate text-2xl font-semibold tracking-tight text-foreground">{tr(title)}</h1>
            {badge}
          </div>
          {subtitle ? <p className="khmer-safe mt-0.5 max-w-3xl text-sm text-muted-foreground">{tr(subtitle)}</p> : null}
        </div>
      </div>
      {action ? <div className="flex flex-wrap items-center gap-2 shrink-0">{action}</div> : null}
    </div>
  );
}

export function StatCard({
  label,
  value,
  subvalue,
  footer,
  icon: Icon,
  tone = "primary",
}: {
  label: string;
  value: React.ReactNode;
  subvalue?: React.ReactNode;
  footer?: React.ReactNode;
  icon?: React.ComponentType<{ className?: string }>;
  tone?: BadgeTone;
}) {
  const { tr } = useAuth();
  const iconBox: Record<BadgeTone, string> = {
    primary: "bg-accent text-primary",
    success: "bg-success-soft text-success",
    warning: "bg-warning-soft text-warning",
    danger: "bg-danger-soft text-danger",
    info: "bg-info-soft text-info",
    neutral: "bg-muted text-muted-foreground",
  };
  return (
    <div className="h-full rounded-xl border border-border bg-gradient-to-b from-card to-muted/30 p-4 shadow-[0_1px_2px_0_rgb(0_0_0/0.04)] transition-all hover:-translate-y-px hover:border-primary/30 hover:shadow-md">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="khmer-safe text-[13px] font-medium text-muted-foreground">{tr(label)}</p>
          <p className="tabular-nums khmer-safe mt-1 text-[1.65rem] font-semibold !leading-tight tracking-tight text-foreground">{value}</p>
          {subvalue ? (
            <p className="tabular-nums khmer-safe mt-0.5 text-xs text-muted-foreground">
              {typeof subvalue === "string" ? tr(subvalue) : subvalue}
            </p>
          ) : null}
        </div>
        {Icon ? (
          <div className={`grid size-8 shrink-0 place-items-center rounded-lg ${iconBox[tone]}`}>
            <Icon className="size-4" />
          </div>
        ) : null}
      </div>
      {footer ? <div className="mt-3 border-t border-border pt-2.5 text-xs text-muted-foreground">{footer}</div> : null}
    </div>
  );
}

export function Section({
  title,
  description,
  actions,
  flush = false,
  className = "",
  children,
}: {
  title?: string;
  description?: string;
  actions?: React.ReactNode;
  flush?: boolean;
  className?: string;
  children: React.ReactNode;
}) {
  const { tr } = useAuth();
  return (
    <section className={`overflow-hidden rounded-xl border border-border bg-card shadow-[0_1px_2px_0_rgb(0_0_0/0.04)] ${className}`}>
      {title || description || actions ? (
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 px-5 pb-3 pt-4 sm:flex-nowrap">
          <div>
            {title ? <h2 className="khmer-safe text-[15px] font-semibold tracking-tight text-foreground">{tr(title)}</h2> : null}
            {description ? <p className="khmer-safe mt-0.5 text-xs text-muted-foreground">{tr(description)}</p> : null}
          </div>
          {actions ? <div className="flex flex-wrap items-center gap-2 sm:shrink-0 sm:whitespace-nowrap">{actions}</div> : null}
        </div>
      ) : null}
      <div className={flush ? (title || actions ? "border-t border-border" : "") : title || actions ? "px-5 pb-5" : "p-5"}>{children}</div>
    </section>
  );
}

// ─── Modal, PillToggle, Th, TableEmpty, PaginationBar ──────────────────────

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  maxWidth = "max-w-xl",
  children,
  footer,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  maxWidth?: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
}) {
  const { tr } = useAuth();

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open || typeof document === "undefined") return null;

  return createPortal(
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-black/50 p-4 backdrop-blur-sm">
      <div className={`flex max-h-[90vh] w-full ${maxWidth} flex-col overflow-hidden rounded-xl border border-border bg-card shadow-xl`}
        role="dialog"
        aria-modal="true"
        aria-label={tr(title)}
      >
        <div className="flex items-start justify-between gap-4 border-b border-border bg-muted/50 px-6 py-4">
          <div>
            <h3 className="khmer-safe text-lg font-semibold text-foreground">{tr(title)}</h3>
            {subtitle ? <p className="khmer-safe mt-0.5 text-xs text-muted-foreground">{tr(subtitle)}</p> : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={tr("Close")}
            className="grid size-8 shrink-0 place-items-center rounded-lg border border-border bg-card text-muted-foreground shadow-sm transition-colors hover:bg-accent hover:text-foreground"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="scrollbar-thin overflow-y-auto p-6">{children}</div>
        {footer ? <div className="flex items-center justify-end gap-2 border-t border-border bg-muted/40 px-6 py-3.5">{footer}</div> : null}
      </div>
    </div>,
    document.body
  );
}

export function PillToggle({
  checked,
  onChange,
  label,
  description,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  description?: string;
}) {
  const { tr } = useAuth();
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className="flex w-full items-center justify-between gap-3 rounded-lg border border-border bg-muted/30 px-3.5 py-2.5 text-left transition-colors hover:border-primary/40"
    >
      <div>
        <p className="khmer-safe text-sm font-medium text-foreground">{tr(label)}</p>
        {description ? <p className="khmer-safe text-xs text-muted-foreground">{tr(description)}</p> : null}
      </div>
      <span
        className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors ${
          checked ? "bg-primary" : "bg-border"
        }`}
      >
        <span
          className={`inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform ${
            checked ? "translate-x-6" : "translate-x-1"
          }`}
        />
      </span>
    </button>
  );
}

export function Th({
  children,
  align = "left",
  sortable = false,
  sortDir = null,
  onSort,
  className = "",
}: {
  children: React.ReactNode;
  align?: "left" | "right" | "center";
  sortable?: boolean;
  sortDir?: "asc" | "desc" | null;
  onSort?: () => void;
  className?: string;
}) {
  const { tr } = useAuth();
  const label = typeof children === "string" ? tr(children) : children;
  const alignCls = align === "right" ? "text-right justify-end" : align === "center" ? "text-center justify-center" : "text-left justify-start";
  return (
    <th
      onClick={sortable ? onSort : undefined}
      className={`khmer-safe border-b border-border bg-muted/50 px-4 py-2.5 text-xs font-medium uppercase tracking-wider text-muted-foreground ${
        sortable ? "cursor-pointer select-none hover:text-foreground" : ""
      } ${className}`}
    >
      <div className={`flex items-center gap-1 ${alignCls}`}>
        <span>{label}</span>
        {sortable ? (
          sortDir === "asc" ? (
            <ArrowUp className="h-3.5 w-3.5 text-primary" />
          ) : sortDir === "desc" ? (
            <ArrowDown className="h-3.5 w-3.5 text-primary" />
          ) : (
            <ArrowUpDown className="h-3 w-3 opacity-50" />
          )
        ) : null}
      </div>
    </th>
  );
}

export function TableEmpty({ message = "No records found", colSpan = 6 }: { message?: string; colSpan?: number }) {
  const { tr } = useAuth();
  return (
    <tr>
      <td colSpan={colSpan} className="khmer-safe px-4 py-12 text-center text-sm text-muted-foreground">
        <span className="mx-auto mb-2 grid size-10 place-items-center rounded-full bg-muted">
          <Inbox className="size-5" />
        </span>
        {tr(message)}
      </td>
    </tr>
  );
}

export function PaginationBar({
  page,
  pageSize,
  total,
  onPageChange,
  onPageSizeChange,
}: {
  page: number;
  pageSize: number;
  total: number;
  onPageChange: (p: number) => void;
  onPageSizeChange?: (ps: number) => void;
}) {
  const { tr } = useAuth();
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const start = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const end = Math.min(total, page * pageSize);

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border bg-muted/25 px-4 py-2.5 text-xs text-muted-foreground">
      <div className="tabular-nums khmer-safe">
        {start}–{end} / {total}
      </div>
      <div className="flex items-center gap-3">
        {onPageSizeChange ? (
          <div className="flex items-center gap-1.5">
            <span className="khmer-safe">{tr("Rows")}:</span>
            <div className="w-20">
              <Select
                compact
                value={String(pageSize)}
                onChange={(v) => onPageSizeChange(Number(v))}
                options={[
                  { value: "10", label: "10" },
                  { value: "25", label: "25" },
                  { value: "50", label: "50" },
                ]}
              />
            </div>
          </div>
        ) : null}
        <div className="flex items-center gap-1">
          <Button
            variant="outline"
            size="xs"
            disabled={page <= 1}
            onClick={() => onPageChange(page - 1)}
          >
            <ChevronLeft className="h-3.5 w-3.5" />
            {tr("Previous")}
          </Button>
          <span className="tabular-nums px-2 font-medium text-foreground">
            {page} / {totalPages}
          </span>
          <Button
            variant="outline"
            size="xs"
            disabled={page >= totalPages}
            onClick={() => onPageChange(page + 1)}
          >
            {tr("Next")}
            <ChevronRight className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>
    </div>
  );
}
