"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ReactNode, useEffect, useRef, useState } from "react";
import clsx from "clsx";
import { LayoutDashboard, ClipboardList, Route, Send, Truck, Users, FileText, FileCheck2, Receipt, FileSpreadsheet,
  BellRing, Landmark, BarChart3, Plug, Settings, Search, Bell, LogOut, Menu, X, Building2, UserSquare2, ShieldCheck } from "lucide-react";
import { api, post } from "@/lib/api";
import { ago } from "@/lib/format";
import { useSession } from "./session";
import { Badge } from "./ui";

const NAV: { href: string; label: string; icon: any; perm: string; group?: string }[] = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard, perm: "dashboard.view" },
  { href: "/orders", label: "Orders", icon: ClipboardList, perm: "orders.read", group: "Operations" },
  { href: "/trips", label: "Trips", icon: Route, perm: "trips.read" },
  { href: "/dispatch", label: "Dispatch", icon: Send, perm: "trips.dispatch" },
  { href: "/fleet", label: "Fleet", icon: Truck, perm: "fleet.read" },
  { href: "/drivers", label: "Drivers", icon: Users, perm: "drivers.read" },
  { href: "/documents", label: "Documents", icon: FileText, perm: "documents.read", group: "Paperwork" },
  { href: "/pod", label: "POD Management", icon: FileCheck2, perm: "pod.verify" },
  { href: "/expenses", label: "Expenses", icon: Receipt, perm: "expenses.read" },
  { href: "/invoices", label: "Invoices", icon: FileSpreadsheet, perm: "invoices.read", group: "Finance" },
  { href: "/recovery", label: "Payment Recovery", icon: BellRing, perm: "collections.read" },
  { href: "/reconciliation", label: "Reconciliation", icon: Landmark, perm: "payments.read" },
  { href: "/customers", label: "Customers", icon: Building2, perm: "customers.read" },
  { href: "/analytics", label: "Analytics", icon: BarChart3, perm: "analytics.view", group: "Insight" },
  { href: "/integrations", label: "Integrations", icon: Plug, perm: "integrations.manage", group: "Admin" },
  { href: "/settings", label: "Settings", icon: Settings, perm: "dashboard.view" },
];

function GlobalSearch() {
  const [q, setQ] = useState("");
  const [res, setRes] = useState<{ label: string; sub: string; href: string; kind: string }[]>([]);
  const [open, setOpen] = useState(false);
  const { can } = useSession();
  const router = useRouter();
  useEffect(() => {
    if (q.trim().length < 2) { setRes([]); return; }
    const t = setTimeout(async () => {
      const e = encodeURIComponent(q.trim());
      const jobs: Promise<any[]>[] = [];
      if (can("trips.read")) jobs.push(api<any[]>(`/trips?q=${e}`).then((r) => r.slice(0, 5).map((x) => ({ kind: "Trip", label: x.trip_no, sub: `${x.origin} → ${x.destination} · ${x.vehicle_no || ""}`, href: `/trips/${x.id}` }))).catch(() => []));
      if (can("orders.read")) jobs.push(api<any[]>(`/orders?q=${e}`).then((r) => r.slice(0, 4).map((x) => ({ kind: "Order", label: x.order_no, sub: x.customer_name, href: `/orders/${x.id}` }))).catch(() => []));
      if (can("invoices.read")) jobs.push(api<any[]>(`/invoices?q=${e}`).then((r) => r.slice(0, 5).map((x) => ({ kind: "Invoice", label: x.invoice_no, sub: x.customer_name, href: `/invoices/${x.id}` }))).catch(() => []));
      if (can("fleet.read")) jobs.push(api<any[]>(`/vehicles?q=${e}`).then((r) => r.slice(0, 3).map((x) => ({ kind: "Vehicle", label: x.registration_no, sub: x.vehicle_type, href: `/fleet/${x.id}` }))).catch(() => []));
      if (can("documents.read")) jobs.push(api<any[]>(`/documents?q=${e}`).then((r) => r.slice(0, 3).map((x) => ({ kind: "Document", label: x.doc_no, sub: x.title, href: `/documents/${x.id}` }))).catch(() => []));
      setRes((await Promise.all(jobs)).flat());
      setOpen(true);
    }, 250);
    return () => clearTimeout(t);
  }, [q, can]);
  return (
    <div className="relative w-full max-w-md">
      <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-ink-400" />
      <input className="input pl-8" placeholder="Search trips, LR, invoices, vehicles…" value={q} onChange={(e) => setQ(e.target.value)}
        onFocus={() => res.length && setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)} aria-label="Global search" />
      {open && res.length > 0 && (
        <div className="absolute left-0 right-0 top-11 z-40 max-h-96 overflow-y-auto rounded-md border border-ink-200 bg-white py-1 shadow-pop">
          {res.map((r, i) => <button key={i} onMouseDown={() => { router.push(r.href); setOpen(false); setQ(""); }}
            className="flex w-full items-center gap-3 px-3 py-2 text-left hover:bg-ink-50">
            <span className="w-16 text-2xs uppercase tracking-wide text-ink-400">{r.kind}</span>
            <span className="min-w-0"><span className="block truncate text-sm font-medium">{r.label}</span><span className="block truncate text-xs text-ink-500">{r.sub}</span></span></button>)}
        </div>)}
    </div>
  );
}

function Notifications() {
  const [data, setData] = useState<any>(null);
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const load = () => api("/notifications").then(setData).catch(() => {});
  useEffect(() => { load(); const t = setInterval(load, 60000); return () => clearInterval(t); }, []);
  useEffect(() => {
    const h = (e: MouseEvent) => ref.current && !ref.current.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", h); return () => document.removeEventListener("mousedown", h);
  }, []);
  return (
    <div className="relative" ref={ref}>
      <button onClick={() => setOpen(!open)} className="relative rounded-md p-2 text-ink-600 hover:bg-ink-100" aria-label="Notifications">
        <Bell className="h-5 w-5" />{data?.unread > 0 && <span className="absolute right-1 top-1 min-w-[16px] rounded-full bg-red-600 px-1 text-[10px] font-semibold leading-4 text-white">{data.unread}</span>}
      </button>
      {open && (
        <div className="absolute right-0 top-11 z-40 w-[min(92vw,380px)] rounded-md border border-ink-200 bg-white shadow-pop">
          <div className="flex items-center justify-between border-b border-ink-100 px-3 py-2"><span className="text-sm font-semibold">Notifications</span>
            <button className="text-xs text-navy-700 hover:underline" onClick={async () => { await post("/notifications/read"); load(); }}>Mark all read</button></div>
          <div className="max-h-96 overflow-y-auto">
            {(data?.items || []).length === 0 && <div className="p-4 text-center text-sm text-ink-500">You are all caught up.</div>}
            {(data?.items || []).map((n: any) => (
              <Link key={n.id} href={n.link || "#"} onClick={() => setOpen(false)} className={clsx("block border-b border-ink-50 px-3 py-2.5 hover:bg-ink-50", !n.read_at && "bg-navy-50/50")}>
                <div className="flex items-start justify-between gap-2"><span className="text-sm font-medium">{n.title}</span><Badge status={n.severity} /></div>
                {n.body && <p className="mt-0.5 line-clamp-2 text-xs text-ink-600">{n.body}</p>}<p className="mt-1 text-2xs text-ink-400">{ago(n.created_at)}</p>
              </Link>))}
          </div>
        </div>)}
    </div>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const { me, can } = useSession();
  const path = usePathname();
  const [mobile, setMobile] = useState(false);
  const [menu, setMenu] = useState(false);
  useEffect(() => setMobile(false), [path]);
  if (!me) return null;
  const items = NAV.filter((n) => can(n.perm));
  const active = (h: string) => (h === "/" ? path === "/" : path.startsWith(h));
  const logout = async () => { await post("/auth/logout").catch(() => {}); localStorage.removeItem("tos_company"); window.location.href = "/login"; };
  const nav = (
    <nav className="flex-1 overflow-y-auto px-2 py-3">
      {items.map((n) => (
        <div key={n.href}>
          {n.group && <div className="mb-1 mt-4 px-2 text-[10px] font-semibold uppercase tracking-widest text-ink-400">{n.group}</div>}
          <Link href={n.href} className={clsx("flex items-center gap-2.5 rounded-md px-2 py-1.5 text-sm", active(n.href) ? "bg-navy-800 text-white" : "text-ink-300 hover:bg-ink-800 hover:text-white")}>
            <n.icon className="h-4 w-4 shrink-0" />{n.label}</Link>
        </div>))}
    </nav>);
  return (
    <div className="min-h-screen">
      <aside className={clsx("fixed inset-y-0 left-0 z-40 flex w-60 flex-col bg-ink-950 transition-transform lg:translate-x-0", mobile ? "translate-x-0" : "-translate-x-full")}>
        <div className="flex h-14 items-center justify-between border-b border-ink-800 px-4">
          <Link href="/" className="flex items-center gap-2 text-white"><span className="flex h-7 w-7 items-center justify-center rounded bg-navy-600 text-xs font-bold">T</span><span className="font-semibold tracking-tight">TransportOS</span></Link>
          <button className="text-ink-400 lg:hidden" onClick={() => setMobile(false)} aria-label="Close menu"><X className="h-5 w-5" /></button>
        </div>
        {nav}
        <div className="border-t border-ink-800 p-3 text-xs text-ink-400">
          <div className="truncate font-medium text-ink-200">{me.company.name}</div>
          <div className="truncate">{me.branch ? me.branch.name : "All branches"}</div>
        </div>
      </aside>
      {mobile && <div className="fixed inset-0 z-30 bg-ink-950/40 lg:hidden" onClick={() => setMobile(false)} />}
      <div className="lg:pl-60">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-ink-200 bg-white/95 px-3 backdrop-blur sm:px-5">
          <button className="rounded p-1.5 text-ink-600 hover:bg-ink-100 lg:hidden" onClick={() => setMobile(true)} aria-label="Open menu"><Menu className="h-5 w-5" /></button>
          <GlobalSearch />
          <div className="ml-auto flex items-center gap-1">
            <Notifications />
            <div className="relative">
              <button onClick={() => setMenu(!menu)} className="flex items-center gap-2 rounded-md px-2 py-1.5 hover:bg-ink-100" aria-label="User menu">
                <span className="flex h-7 w-7 items-center justify-center rounded-full bg-navy-100 text-xs font-semibold text-navy-800">{me.full_name.split(" ").map((x) => x[0]).slice(0, 2).join("")}</span>
                <span className="hidden text-left sm:block"><span className="block text-sm font-medium leading-tight">{me.full_name}</span><span className="block text-2xs text-ink-500">{me.role_name}</span></span>
              </button>
              {menu && (
                <div className="absolute right-0 top-11 z-40 w-64 rounded-md border border-ink-200 bg-white py-1 shadow-pop" onMouseLeave={() => setMenu(false)}>
                  <div className="border-b border-ink-100 px-3 py-2 text-xs text-ink-500">{me.email}</div>
                  {me.companies.length > 0 && <div className="border-b border-ink-100 px-3 py-2">
                    <div className="label mb-1">Switch company</div>
                    {me.companies.map((c) => <button key={c.id} onClick={() => { localStorage.setItem("tos_company", c.id); window.location.reload(); }}
                      className={clsx("block w-full truncate rounded px-2 py-1 text-left text-sm hover:bg-ink-50", c.id === me.company.id && "font-semibold text-navy-800")}>{c.name}</button>)}
                  </div>}
                  <Link href="/settings" className="flex items-center gap-2 px-3 py-2 text-sm hover:bg-ink-50"><ShieldCheck className="h-4 w-4" />Company & permissions</Link>
                  <button onClick={logout} className="flex w-full items-center gap-2 px-3 py-2 text-sm text-red-700 hover:bg-ink-50"><LogOut className="h-4 w-4" />Sign out</button>
                </div>)}
            </div>
          </div>
        </header>
        <main className="mx-auto max-w-[1440px] p-3 sm:p-5">{children}</main>
      </div>
    </div>
  );
}
