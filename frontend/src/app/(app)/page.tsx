"use client";
import Link from "next/link";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis, Cell } from "recharts";
import { AlertTriangle, ArrowRight } from "lucide-react";
import { useApi } from "@/lib/hooks";
import { inr, label, ago, dmy } from "@/lib/format";
import { Card, PageHeader, Stat, Badge, Empty } from "@/components/ui";
import { useSession } from "@/components/session";

const AGING_LABEL: Record<string, string> = { NOT_DUE: "Not due", "1_15": "1–15 d", "16_30": "16–30 d", "31_60": "31–60 d", "60_PLUS": "60+ d" };
const AGING_COLOR: Record<string, string> = { NOT_DUE: "#2f6db8", "1_15": "#d4a017", "16_30": "#c7781a", "31_60": "#b4441f", "60_PLUS": "#8c1d18" };
const axis = { fontSize: 11, fill: "#66768a" };

export default function Dashboard() {
  const { data: d } = useApi<any>("/dashboard");
  const { me, can } = useSession();
  if (!d) return <div className="py-20 text-center text-sm text-ink-500">Loading dashboard…</div>;
  const k = d.kpis;
  const fin = can("invoices.read");
  return (
    <>
      <PageHeader title={`Good ${new Date().getHours() < 12 ? "morning" : new Date().getHours() < 17 ? "afternoon" : "evening"}, ${me?.full_name.split(" ")[0]}`}
        subtitle={`${me?.company.name}${me?.branch ? " · " + me.branch.name : ""} · as of ${dmy(d.as_of)}`} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-6">
        <Stat label="Active vehicles" value={k.vehicles_total} hint={`${k.vehicles_available} available · ${k.vehicles_maintenance} in workshop`} href="/fleet" />
        <Stat label="On trip" value={k.vehicles_on_trip} hint={`${k.trips_active} active trips`} href="/trips?active=1" />
        <Stat label="Delayed trips" value={k.trips_delayed} tone={k.trips_delayed ? "red" : undefined} href="/trips?delayed=1" />
        <Stat label="Completed (month)" value={k.trips_completed_month} href="/trips" />
        <Stat label="Pending PODs" value={k.pods_pending} tone={k.pods_pending ? "amber" : undefined} hint="Blocks invoicing" href="/pod" />
        <Stat label="Un-invoiced trips" value={k.uninvoiced_trips} tone={k.uninvoiced_trips ? "amber" : undefined} href="/invoices/new" />
        {fin && <>
          <Stat label="Receivables" value={inr(k.receivable_total, { compact: true })} hint={`${k.invoices_pending} invoices not yet submitted`} href="/recovery" />
          <Stat label="Overdue" value={inr(k.overdue_total, { compact: true })} tone="red" hint={`${k.overdue_count} invoices`} href="/invoices?status=OVERDUE" />
          <Stat label="Received this month" value={inr(k.received_this_month, { compact: true })} tone="green" hint="Bank-verified only" href="/reconciliation" />
          <Stat label="Disputed" value={k.disputed_count} tone={k.disputed_count ? "red" : undefined} href="/recovery?tab=disputes" />
        </>}
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        {fin && <Card title="Revenue, collections & expenses" subtitle="Invoiced (taxable value) vs bank-verified collections vs approved expenses" className="xl:col-span-2">
          <div className="h-64"><ResponsiveContainer>
            <AreaChart data={d.trend} margin={{ left: 0, right: 8, top: 8 }}>
              <CartesianGrid stroke="#eceff3" vertical={false} />
              <XAxis dataKey="month" tick={axis} axisLine={false} tickLine={false} />
              <YAxis tick={axis} axisLine={false} tickLine={false} tickFormatter={(v) => inr(v, { compact: true })} width={70} />
              <Tooltip formatter={(v: any) => inr(v)} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Area type="monotone" dataKey="invoiced" name="Invoiced" stroke="#1d4b82" fill="#1d4b82" fillOpacity={0.08} strokeWidth={2} />
              <Area type="monotone" dataKey="collected" name="Collected" stroke="#0f7a55" fill="#0f7a55" fillOpacity={0.06} strokeWidth={2} />
              <Area type="monotone" dataKey="expenses" name="Expenses" stroke="#b4441f" fill="none" strokeDasharray="4 3" strokeWidth={1.5} />
            </AreaChart></ResponsiveContainer></div>
        </Card>}
        {fin && <Card title="Receivables aging" actions={<Link href="/recovery" className="text-xs text-navy-700 hover:underline">Recovery →</Link>}>
          <div className="h-64"><ResponsiveContainer>
            <BarChart data={d.aging.map((a: any) => ({ ...a, name: AGING_LABEL[a.bucket] }))} margin={{ left: 0, right: 8, top: 8 }}>
              <CartesianGrid stroke="#eceff3" vertical={false} />
              <XAxis dataKey="name" tick={axis} axisLine={false} tickLine={false} />
              <YAxis tick={axis} axisLine={false} tickLine={false} tickFormatter={(v) => inr(v, { compact: true })} width={64} />
              <Tooltip formatter={(v: any) => inr(v)} />
              <Bar dataKey="amount" radius={[3, 3, 0, 0]}>{d.aging.map((a: any) => <Cell key={a.bucket} fill={AGING_COLOR[a.bucket]} />)}</Bar>
            </BarChart></ResponsiveContainer></div>
        </Card>}
        <Card title="Alerts" className={fin ? "" : "xl:col-span-1"} pad={false}>
          {d.alerts.length === 0 ? <div className="p-4"><Empty>No alerts.</Empty></div> :
            <ul className="divide-y divide-ink-100">{d.alerts.map((a: any, i: number) => (
              <li key={i}><Link href={a.link} className="flex items-start gap-2 px-4 py-2.5 text-sm hover:bg-ink-50">
                <AlertTriangle className={a.severity === "CRITICAL" ? "mt-0.5 h-4 w-4 shrink-0 text-red-600" : "mt-0.5 h-4 w-4 shrink-0 text-amber-600"} />{a.text}</Link></li>))}</ul>}
        </Card>
        {d.profitability.length > 0 && <Card title="Recent trip contribution" subtitle="Revenue − direct costs − maintenance allocation" className="xl:col-span-2"
          actions={<Link href="/analytics" className="text-xs text-navy-700 hover:underline">Profitability report →</Link>}>
          <div className="h-56"><ResponsiveContainer>
            <BarChart data={[...d.profitability].reverse()} margin={{ left: 0, right: 8, top: 8 }}>
              <CartesianGrid stroke="#eceff3" vertical={false} />
              <XAxis dataKey="trip_no" tick={axis} tickFormatter={(v) => v.split("/").pop()} axisLine={false} tickLine={false} />
              <YAxis tick={axis} axisLine={false} tickLine={false} tickFormatter={(v) => inr(v, { compact: true })} width={64} />
              <Tooltip formatter={(v: any) => inr(v)} labelFormatter={(l) => l} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Bar dataKey="revenue" name="Revenue" fill="#b5c8e2" radius={[2, 2, 0, 0]} />
              <Bar dataKey="contribution" name="Contribution" fill="#1d4b82" radius={[2, 2, 0, 0]} />
            </BarChart></ResponsiveContainer></div>
        </Card>}
        <Card title="Vehicle utilisation (30 days)" pad={false}>
          <ul className="divide-y divide-ink-100">{d.utilisation.slice(0, 8).map((u: any) => (
            <li key={u.vehicle} className="flex items-center gap-3 px-4 py-2">
              <span className="w-28 font-mono text-xs">{u.vehicle}</span>
              <div className="h-2 flex-1 overflow-hidden rounded bg-ink-100"><div className="h-full bg-navy-600" style={{ width: `${u.utilisation}%` }} /></div>
              <span className="num w-12 text-right text-xs text-ink-600">{u.utilisation}%</span></li>))}</ul>
        </Card>
        {fin && <Card title="Expense mix (6 months)" pad={false}>
          <ul className="divide-y divide-ink-100">{[...d.expenses_by_category].sort((a: any, b: any) => b.amount - a.amount).map((e: any) => (
            <li key={e.category} className="flex justify-between px-4 py-2 text-sm"><span>{label(e.category)}</span><span className="num">{inr(e.amount)}</span></li>))}</ul>
        </Card>}
        {fin && <Card title="Customer payment patterns" subtitle="Historical behaviour — not a prediction" className="xl:col-span-2" pad={false}>
          <div className="overflow-x-auto"><table className="tbl w-full"><thead><tr><th>Customer</th><th className="text-right">Outstanding</th><th className="text-right">Overdue</th><th className="text-right">Avg days to pay</th><th className="text-right">Paid late</th></tr></thead>
            <tbody>{d.customer_payments.map((c: any) => <tr key={c.customer_id}><td><Link className="hover:text-navy-700" href={`/customers/${c.customer_id}`}>{c.customer}</Link></td>
              <td className="num text-right">{inr(c.outstanding)}</td><td className="num text-right text-red-700">{c.overdue ? inr(c.overdue) : "—"}</td>
              <td className="num text-right">{c.avg_days_to_pay ?? "—"}</td><td className="num text-right">{c.overdue_frequency_pct}%</td></tr>)}</tbody></table></div>
        </Card>}
        <Card title="Document expiries (30 days)" pad={false}>
          {d.expiries.length === 0 ? <div className="p-4"><Empty>Nothing expiring.</Empty></div> :
            <ul className="divide-y divide-ink-100">{d.expiries.map((e: any, i: number) => (
              <li key={i}><Link href={`/${e.kind === "vehicle" ? "fleet" : "drivers"}/${e.id}`} className="flex items-center justify-between px-4 py-2 text-sm hover:bg-ink-50">
                <span><span className="font-medium">{e.name}</span> <span className="text-ink-500">· {e.document}</span></span>
                <Badge tone={e.days_left < 0 ? "red" : e.days_left <= 7 ? "red" : "amber"}>{e.days_left < 0 ? `Expired ${-e.days_left}d` : `${e.days_left}d left`}</Badge></Link></li>))}</ul>}
        </Card>
        <Card title="Recent activity" className="xl:col-span-2" pad={false}>
          <ul className="divide-y divide-ink-100">{d.recent_activity.map((a: any, i: number) => (
            <li key={i} className="flex items-center justify-between gap-3 px-4 py-2 text-sm"><span className="min-w-0 truncate"><span className="font-medium">{a.actor}</span> <span className="text-ink-500">{a.action.replace(/_/g, " ")} · {a.entity}</span></span><span className="shrink-0 text-xs text-ink-400">{ago(a.at)}</span></li>))}</ul>
        </Card>
      </div>
    </>
  );
}
