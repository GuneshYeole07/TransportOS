"use client";
import clsx from "clsx";
import Link from "next/link";
import { ReactNode, useEffect, useMemo, useState, createContext, useContext, useCallback } from "react";
import { X, Search, Loader2, Inbox } from "lucide-react";
import { label } from "@/lib/format";

export function Button({ variant = "primary", size = "md", loading, className, children, ...p }:
  React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "ghost" | "danger" | "success"; size?: "sm" | "md"; loading?: boolean }) {
  return (
    <button {...p} disabled={p.disabled || loading}
      className={clsx("inline-flex items-center justify-center gap-1.5 rounded-md font-medium transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-navy-500 focus-visible:ring-offset-1 disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" ? "px-2.5 py-1.5 text-xs" : "px-3.5 py-2 text-sm",
        { primary: "bg-navy-700 text-white hover:bg-navy-800", secondary: "border border-ink-200 bg-white text-ink-800 hover:bg-ink-50",
          ghost: "text-ink-600 hover:bg-ink-100", danger: "bg-red-700 text-white hover:bg-red-800", success: "bg-emerald-700 text-white hover:bg-emerald-800" }[variant],
        className)}>
      {loading && <Loader2 className="h-3.5 w-3.5 animate-spin" />}{children}
    </button>
  );
}

const TONES: Record<string, string> = {
  green: "bg-emerald-50 text-emerald-800 ring-emerald-600/20", blue: "bg-navy-50 text-navy-800 ring-navy-600/20",
  amber: "bg-amber-50 text-amber-800 ring-amber-600/25", red: "bg-red-50 text-red-800 ring-red-600/20",
  gray: "bg-ink-100 text-ink-700 ring-ink-500/15", violet: "bg-violet-50 text-violet-800 ring-violet-600/20",
};
const STATUS_TONE: Record<string, string> = {
  AVAILABLE: "green", ON_TRIP: "blue", MAINTENANCE: "amber", INACTIVE: "gray", LEAVE: "amber",
  DRAFT: "gray", CONFIRMED: "blue", ASSIGNED: "blue", IN_TRANSIT: "violet", DELIVERED: "green", COMPLETED: "green", CANCELLED: "gray",
  PLANNED: "gray", VEHICLE_ASSIGNED: "blue", DISPATCHED: "violet", AT_CHECKPOINT: "violet", ARRIVED: "blue",
  PENDING: "amber", SUBMITTED: "blue", UNDER_VERIFICATION: "violet", APPROVED: "green", REJECTED: "red", RESUBMISSION_REQUIRED: "red",
  VERIFIED: "green", SUPERSEDED: "gray", MISSING: "red",
  DOCUMENTATION_PENDING: "amber", READY_FOR_SUBMISSION: "blue", ACKNOWLEDGED: "blue", DISPUTED: "red", PARTIALLY_PAID: "amber", PAID: "green", OVERDUE: "red",
  SCHEDULED: "gray", SENT: "green", PARTIAL: "amber", SUPPRESSED: "gray", HELD_FOR_REVIEW: "red", FAILED: "red",
  SANDBOX_RECORDED: "amber", QUEUED: "blue", READ: "green", NO_RECIPIENT: "red",
  OPEN: "amber", KEPT: "green", BROKEN: "red", UNALLOCATED: "amber", PARTIALLY_ALLOCATED: "amber", ALLOCATED: "green", REVERSED: "gray",
  UNMATCHED: "red", SUGGESTED: "amber", MATCHED: "green", IGNORED: "gray", PENDING_REVIEW: "amber", RESOLVED: "green",
  SANDBOX: "amber", LIVE: "green", SUCCESS: "green", SETTLED: "green", DONE: "green",
  NOT_DUE: "green", "1_15": "amber", "16_30": "amber", "31_60": "red", "60_PLUS": "red", CRITICAL: "red", WARNING: "amber", INFO: "blue", HIGH: "red", MEDIUM: "amber", NORMAL: "gray",
};
export function Badge({ children, tone, status, className }: { children?: ReactNode; tone?: string; status?: string; className?: string }) {
  const t = tone || (status ? STATUS_TONE[status] : undefined) || "gray";
  return <span className={clsx("inline-flex items-center whitespace-nowrap rounded px-1.5 py-0.5 text-2xs font-medium ring-1 ring-inset", TONES[t], className)}>
    {children ?? (status === "SANDBOX_RECORDED" ? "Sandbox (not delivered)" : label(status))}</span>;
}

export function Card({ title, actions, children, className, pad = true, subtitle }: { title?: ReactNode; subtitle?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string; pad?: boolean }) {
  return (
    <section className={clsx("rounded-lg border border-ink-200 bg-white shadow-card", className)}>
      {(title || actions) && (
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-ink-100 px-4 py-3">
          <div><h3 className="text-sm font-semibold text-ink-900">{title}</h3>{subtitle && <p className="mt-0.5 text-xs text-ink-500">{subtitle}</p>}</div>
          <div className="flex flex-wrap items-center gap-2">{actions}</div>
        </header>)}
      <div className={pad ? "p-4" : ""}>{children}</div>
    </section>
  );
}

export function Stat({ label: l, value, hint, tone, href }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "red" | "amber" | "green"; href?: string }) {
  const body = (
    <div className={clsx("h-full rounded-lg border bg-white px-4 py-3 shadow-card transition-colors", href && "hover:border-navy-500",
      tone === "red" ? "border-red-200" : tone === "amber" ? "border-amber-200" : "border-ink-200")}>
      <div className="label">{l}</div>
      <div className={clsx("num mt-1 text-xl font-semibold", tone === "red" ? "text-red-700" : tone === "amber" ? "text-amber-700" : tone === "green" ? "text-emerald-700" : "text-ink-900")}>{value}</div>
      {hint && <div className="mt-0.5 text-xs text-ink-500">{hint}</div>}
    </div>);
  return href ? <Link href={href} className="block">{body}</Link> : body;
}

export function PageHeader({ title, subtitle, actions, crumbs }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; crumbs?: { label: string; href: string }[] }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        {crumbs && <div className="mb-1 flex gap-1 text-xs text-ink-500">{crumbs.map((c, i) => <span key={c.href}>{i > 0 && " / "}<Link className="hover:text-navy-700" href={c.href}>{c.label}</Link></span>)}</div>}
        <h1 className="truncate text-xl font-semibold text-ink-950">{title}</h1>
        {subtitle && <p className="mt-0.5 text-sm text-ink-500">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">{actions}</div>
    </div>
  );
}

export function Field({ label: l, children, hint, required, className }: { label: string; children: ReactNode; hint?: ReactNode; required?: boolean; className?: string }) {
  return <label className={clsx("block", className)}><span className="mb-1 block text-xs font-medium text-ink-700">{l}{required && <span className="text-red-600"> *</span>}</span>{children}{hint && <span className="mt-1 block text-2xs text-ink-500">{hint}</span>}</label>;
}

export function Modal({ open, onClose, title, children, footer, wide }: { open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    if (open) window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-ink-950/40 p-3 pt-[6vh]" onMouseDown={onClose} role="dialog" aria-modal aria-label={title}>
      <div className={clsx("w-full rounded-lg bg-white shadow-pop", wide ? "max-w-3xl" : "max-w-lg")} onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between border-b border-ink-100 px-4 py-3"><h2 className="text-sm font-semibold">{title}</h2>
          <button onClick={onClose} className="rounded p-1 text-ink-500 hover:bg-ink-100" aria-label="Close"><X className="h-4 w-4" /></button></div>
        <div className="max-h-[70vh] overflow-y-auto p-4">{children}</div>
        {footer && <div className="flex justify-end gap-2 border-t border-ink-100 px-4 py-3">{footer}</div>}
      </div>
    </div>
  );
}

export function Tabs({ tabs, value, onChange }: { tabs: { id: string; label: ReactNode }[]; value: string; onChange: (v: string) => void }) {
  return (
    <div className="mb-4 flex gap-1 overflow-x-auto border-b border-ink-200">
      {tabs.map((t) => <button key={t.id} onClick={() => onChange(t.id)}
        className={clsx("-mb-px whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium", value === t.id ? "border-navy-700 text-navy-800" : "border-transparent text-ink-500 hover:text-ink-800")}>{t.label}</button>)}
    </div>
  );
}

export type Col<T> = { key: string; label: ReactNode; render?: (r: T) => ReactNode; className?: string; sort?: (r: T) => any; align?: "right" };
export function DataTable<T extends Record<string, any>>({ rows, cols, search, searchKeys, filters, onRow, empty, loading, rowHref, toolbar, pageSize = 50 }:
  { rows: T[] | null; cols: Col<T>[]; search?: boolean; searchKeys?: string[]; filters?: { key: string; label: string; options: string[] }[];
    onRow?: (r: T) => void; empty?: string; loading?: boolean; rowHref?: (r: T) => string; toolbar?: ReactNode; pageSize?: number }) {
  const [q, setQ] = useState("");
  const [f, setF] = useState<Record<string, string>>({});
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 } | null>(null);
  const [limit, setLimit] = useState(pageSize);
  const shown = useMemo(() => {
    let r = rows || [];
    if (q) {
      const ql = q.toLowerCase();
      r = r.filter((x) => (searchKeys || Object.keys(x)).some((k) => String(x[k] ?? "").toLowerCase().includes(ql)));
    }
    for (const [k, v] of Object.entries(f)) if (v) r = r.filter((x) => String(x[k]) === v);
    if (sort) {
      const c = cols.find((c) => c.key === sort.key);
      const get = c?.sort || ((x: T) => x[sort.key]);
      r = [...r].sort((a, b) => { const A = get(a), B = get(b); return (A > B ? 1 : A < B ? -1 : 0) * sort.dir; });
    }
    return r;
  }, [rows, q, f, sort, cols, searchKeys]);
  return (
    <div>
      {(search || filters || toolbar) && (
        <div className="flex flex-wrap items-center gap-2 border-b border-ink-100 p-3">
          {search && <div className="relative w-full sm:w-64"><Search className="absolute left-2.5 top-2.5 h-4 w-4 text-ink-400" />
            <input className="input pl-8" placeholder="Search…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search table" /></div>}
          {filters?.map((fl) => (
            <select key={fl.key} className="input w-auto" value={f[fl.key] || ""} onChange={(e) => setF({ ...f, [fl.key]: e.target.value })} aria-label={fl.label}>
              <option value="">{fl.label}: all</option>{fl.options.map((o) => <option key={o} value={o}>{label(o)}</option>)}</select>))}
          <div className="ml-auto flex items-center gap-2">{toolbar}<span className="text-xs text-ink-500">{shown.length} rows</span></div>
        </div>)}
      <div className="overflow-x-auto">
        <table className="tbl w-full min-w-[640px]">
          <thead><tr>{cols.map((c) => <th key={c.key} className={clsx(c.className, c.align === "right" && "text-right", "cursor-pointer select-none")}
            onClick={() => setSort(sort?.key === c.key ? { key: c.key, dir: (sort.dir * -1) as 1 | -1 } : { key: c.key, dir: 1 })}>
            {c.label}{sort?.key === c.key ? (sort.dir === 1 ? " ↑" : " ↓") : ""}</th>)}</tr></thead>
          <tbody>
            {loading && !rows && <tr><td colSpan={cols.length} className="py-10 text-center text-ink-400"><Loader2 className="mx-auto h-5 w-5 animate-spin" /></td></tr>}
            {shown.slice(0, limit).map((r, i) => (
              <tr key={r.id ?? i} onClick={() => { if (onRow) onRow(r); else if (rowHref) window.location.assign(rowHref(r)); }}
                className={clsx((onRow || rowHref) && "cursor-pointer")}>
                {cols.map((c) => <td key={c.key} className={clsx(c.className, c.align === "right" && "num text-right")}>{c.render ? c.render(r) : r[c.key] ?? "—"}</td>)}
              </tr>))}
            {rows && shown.length === 0 && <tr><td colSpan={cols.length} className="py-10 text-center text-sm text-ink-500"><Inbox className="mx-auto mb-1 h-5 w-5 text-ink-300" />{empty || "Nothing here yet."}</td></tr>}
          </tbody>
        </table>
      </div>
      {shown.length > limit && <div className="p-3 text-center"><Button variant="ghost" size="sm" onClick={() => setLimit(limit + pageSize)}>Show more ({shown.length - limit})</Button></div>}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="rounded-md border border-dashed border-ink-200 px-4 py-6 text-center text-sm text-ink-500">{children}</div>;
}

export function KV({ items, cols = 2 }: { items: [string, ReactNode][]; cols?: 2 | 3 | 4 }) {
  return <dl className={clsx("grid gap-x-6 gap-y-3", { 2: "grid-cols-2", 3: "grid-cols-2 md:grid-cols-3", 4: "grid-cols-2 md:grid-cols-4" }[cols])}>
    {items.map(([k, v]) => <div key={k} className="min-w-0"><dt className="label">{k}</dt><dd className="mt-0.5 break-words text-sm text-ink-900">{v ?? "—"}</dd></div>)}</dl>;
}

export function Alert({ tone = "amber", children, title }: { tone?: "amber" | "red" | "blue" | "green"; children: ReactNode; title?: string }) {
  return <div className={clsx("rounded-md border px-3 py-2.5 text-sm", { amber: "border-amber-200 bg-amber-50 text-amber-900", red: "border-red-200 bg-red-50 text-red-900",
    blue: "border-navy-100 bg-navy-50 text-navy-900", green: "border-emerald-200 bg-emerald-50 text-emerald-900" }[tone])}>
    {title && <div className="font-semibold">{title}</div>}{children}</div>;
}

// ---- toasts ----
type Toast = { id: number; text: string; tone: "ok" | "err" };
const ToastCtx = createContext<(text: string, tone?: "ok" | "err") => void>(() => {});
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((text: string, tone: "ok" | "err" = "ok") => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x, { id, text, tone }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), tone === "err" ? 6000 : 3500);
  }, []);
  return <ToastCtx.Provider value={push}>{children}
    <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[min(92vw,380px)] flex-col gap-2" aria-live="polite">
      {items.map((t) => <div key={t.id} className={clsx("pointer-events-auto rounded-md px-3 py-2.5 text-sm text-white shadow-pop", t.tone === "ok" ? "bg-ink-900" : "bg-red-700")}>{t.text}</div>)}
    </div></ToastCtx.Provider>;
}
export const useToast = () => useContext(ToastCtx);

/** Wraps an async action with loading state + toast on success/failure. */
export function useAction() {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const run = useCallback(async (key: string, fn: () => Promise<any>, ok?: string) => {
    setBusy(key);
    try { const r = await fn(); if (ok) toast(ok); return r; }
    catch (e: any) { toast(e.message || "Something went wrong", "err"); return undefined; }
    finally { setBusy(null); }
  }, [toast]);
  return { busy, run };
}
