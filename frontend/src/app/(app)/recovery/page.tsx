"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr, dmy, dmyhm, label, todayISO } from "@/lib/format";
import { Alert, Badge, Button, Card, DataTable, Field, Modal, PageHeader, Stat, Tabs, useAction } from "@/components/ui";
import { Can } from "@/components/session";

const AG: Record<string, string> = { NOT_DUE: "Not due", "1_15": "1–15 days", "16_30": "16–30 days", "31_60": "31–60 days", "60_PLUS": "60+ days" };

export default function Recovery() {
  const [tab, setTab] = useState("worklist");
  useEffect(() => { const t = new URLSearchParams(window.location.search).get("tab"); if (t) setTab(t); }, []);
  const { data: r, reload } = useApi<any>("/receivables");
  const { data: beh } = useApi<any>(tab === "customers" ? "/analytics/customers" : null, [tab]);
  const { data: cash } = useApi<any>(tab === "cashflow" ? "/analytics/cashflow" : null, [tab]);
  const { data: comms } = useApi<any[]>(tab === "messages" ? "/communications" : null, [tab]);
  const { data: disputes } = useApi<any[]>(tab === "disputes" ? "/disputes" : null, [tab]);
  const { data: runs, reload: reloadRuns } = useApi<any[]>("/collections/runs");
  const [sim, setSim] = useState(false);
  const [asOf, setAsOf] = useState(todayISO());
  const [result, setResult] = useState<any>(null);
  const { busy, run } = useAction();
  if (!r) return null;
  const t = r.totals;
  return (
    <>
      <PageHeader title="Payment recovery" subtitle={`Receivables position as of ${dmy(r.as_of)}`}
        actions={<><Link href="/recovery/settings"><Button variant="secondary">Reminder automation</Button></Link>
          <Can perm="collections.manage"><Button onClick={() => setSim(true)}>Run reminder engine</Button></Can></>} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8">
        <Stat label="Outstanding" value={inr(t.outstanding, { compact: true })} hint={`${t.count_open} invoices`} />
        <Stat label="Overdue" value={inr(t.overdue, { compact: true })} tone="red" hint={`${t.count_overdue} invoices`} />
        <Stat label="Due this week" value={inr(t.due_this_week, { compact: true })} />
        <Stat label="Due this month" value={inr(t.due_this_month, { compact: true })} />
        <Stat label="Awaiting approval" value={inr(t.awaiting_approval, { compact: true })} hint="Submitted, not approved" />
        <Stat label="Disputed" value={inr(t.disputed, { compact: true })} tone={t.count_disputed ? "red" : undefined} hint={`${t.count_disputed} invoices`} />
        <Stat label="Promised" value={inr(t.promised, { compact: true })} tone="amber" />
        <Stat label="Partially paid" value={inr(t.partially_paid, { compact: true })} hint={`${t.total_overdue_days} total overdue days`} />
      </div>
      <div className="my-4 grid grid-cols-2 gap-2 md:grid-cols-5">
        {Object.entries(r.aging).map(([k, v]: any) => (
          <Link key={k} href={`/invoices?aging=${k}`} className="rounded-lg border border-ink-200 bg-white px-3 py-2 hover:border-navy-500">
            <div className="flex items-center justify-between"><span className="label">{AG[k]}</span><Badge status={k}>{v.count}</Badge></div>
            <div className="num mt-1 font-semibold">{inr(v.amount)}</div></Link>))}
      </div>
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "worklist", label: "Collection worklist" }, { id: "upcoming", label: "Upcoming reminders" }, { id: "promises", label: `Promises (${r.promises.length})` },
        { id: "disputes", label: "Disputes" }, { id: "messages", label: "Message log" }, { id: "customers", label: "Customer behaviour" }, { id: "cashflow", label: "Cash-flow outlook" }]} />
      {tab === "worklist" && <Card pad={false}>
        <DataTable rows={r.invoices} search rowHref={(x) => `/invoices/${x.id}`} searchKeys={["invoice_no", "customer_name"]}
          filters={[{ key: "aging", label: "Aging", options: Object.keys(AG) }, { key: "status", label: "Status", options: ["SUBMITTED", "ACKNOWLEDGED", "APPROVED", "OVERDUE", "PARTIALLY_PAID", "DISPUTED"] }]}
          cols={[{ key: "invoice_no", label: "Invoice", render: (x) => <span className="font-medium text-navy-800">{x.invoice_no}</span> }, { key: "customer_name", label: "Customer" },
            { key: "due_date", label: "Due", render: (x) => dmy(x.due_date) }, { key: "overdue_days", label: "Days overdue", align: "right", render: (x) => x.overdue_days ? <span className="font-semibold text-red-700">{x.overdue_days}</span> : "—" },
            { key: "balance", label: "Balance", align: "right", render: (x) => inr(x.balance), sort: (x) => Number(x.balance) },
            { key: "aging", label: "Bucket", render: (x) => <Badge status={x.aging}>{AG[x.aging]}</Badge> }, { key: "status", label: "Status", render: (x) => <Badge status={x.status} /> }]} />
      </Card>}
      {tab === "upcoming" && <Card pad={false}><DataTable rows={r.upcoming_reminders} rowHref={(x) => `/invoices/${x.invoice_id}`} empty="No reminders scheduled."
        cols={[{ key: "scheduled_for", label: "Date", render: (x) => dmy(x.scheduled_for) }, { key: "invoice_no", label: "Invoice" }, { key: "customer", label: "Customer" },
          { key: "stage", label: "Stage", render: (x) => label(x.stage) }, { key: "channels", label: "Channels", render: (x) => x.channels.replace(/,/g, ", ") },
          { key: "status", label: "Status", render: (x) => <Badge status={x.status} /> }, { key: "status_reason", label: "Note", render: (x) => <span className="text-xs text-ink-600">{x.status_reason || ""}</span> }]} /></Card>}
      {tab === "promises" && <Card pad={false}><DataTable rows={r.promises} rowHref={(x) => `/invoices/${x.invoice_id}`} empty="No open payment promises."
        cols={[{ key: "promised_date", label: "Promised for", render: (x) => dmy(x.promised_date) }, { key: "invoice_no", label: "Invoice" }, { key: "customer", label: "Customer" },
          { key: "promised_amount", label: "Amount", align: "right", render: (x) => x.promised_amount ? inr(x.promised_amount) : "Full balance" }, { key: "status", label: "Status", render: (x) => <Badge status={x.status} /> }]} />
        <div className="p-3 text-xs text-ink-500">Overdue reminders pause until a promised date. If the date passes without a verified payment, the promise is marked broken and a follow-up is sent.</div></Card>}
      {tab === "disputes" && <Card pad={false}><DataTable rows={disputes} rowHref={(x) => `/invoices/${x.invoice_id}`} empty="No disputes."
        cols={[{ key: "created_at", label: "Raised", render: (x) => dmy(x.created_at) }, { key: "invoice_no", label: "Invoice" }, { key: "customer", label: "Customer" },
          { key: "category", label: "Category", render: (x) => label(x.category) }, { key: "description", label: "Description", render: (x) => <span className="text-xs">{x.description}</span> },
          { key: "balance", label: "Balance", align: "right", render: (x) => inr(x.balance) }, { key: "status", label: "Status", render: (x) => <Badge status={x.status} /> }]} /></Card>}
      {tab === "messages" && <Card pad={false}><DataTable rows={comms} search searchKeys={["invoice_no", "customer", "recipient", "channel"]} filters={[{ key: "channel", label: "Channel", options: ["EMAIL", "WHATSAPP", "SMS", "IN_APP"] }, { key: "delivery_status", label: "Delivery", options: ["SANDBOX_RECORDED", "QUEUED", "SENT", "DELIVERED", "READ", "FAILED", "NO_RECIPIENT"] }]}
        cols={[{ key: "created_at", label: "When", render: (x) => dmyhm(x.created_at) }, { key: "invoice_no", label: "Invoice" }, { key: "customer", label: "Customer" }, { key: "channel", label: "Channel" },
          { key: "recipient", label: "To", render: (x) => <span className="text-xs">{x.recipient || "—"}</span> }, { key: "subject", label: "Message", render: (x) => <span className="line-clamp-2 text-xs text-ink-600">{x.subject || x.body}</span> },
          { key: "delivery_status", label: "Delivery", render: (x) => <Badge status={x.delivery_status} /> }]} />
        <div className="p-3"><Alert tone="amber">“Sandbox (not delivered)” means the message was generated and logged but no provider sent it. Connect live providers in Integrations.</Alert></div></Card>}
      {tab === "customers" && beh && <Card pad={false} title="Customer payment behaviour" subtitle={beh.disclaimer}>
        <DataTable rows={beh.rows} rowHref={(x) => `/customers/${x.customer_id}`}
          cols={[{ key: "customer", label: "Customer" }, { key: "invoices", label: "Invoices", align: "right" }, { key: "outstanding", label: "Outstanding", align: "right", render: (x) => inr(x.outstanding) },
            { key: "avg_days_to_pay", label: "Avg days to pay", align: "right", render: (x) => x.avg_days_to_pay ?? "—" }, { key: "avg_days_late", label: "Avg days late", align: "right", render: (x) => x.avg_days_late ?? "—" },
            { key: "overdue_frequency_pct", label: "Late %", align: "right", render: (x) => `${x.overdue_frequency_pct}%` }, { key: "dispute_frequency_pct", label: "Dispute %", align: "right", render: (x) => `${x.dispute_frequency_pct}%` },
            { key: "partial_payment_frequency_pct", label: "Partial %", align: "right", render: (x) => `${x.partial_payment_frequency_pct}%` }, { key: "promises", label: "Promises kept/broken", render: (x) => `${x.promises_kept} / ${x.promises_broken}` }]} /></Card>}
      {tab === "cashflow" && cash && <Card title="Expected collections (next 8 weeks)" subtitle={cash.disclaimer}>
        <div className="h-72"><ResponsiveContainer><BarChart data={cash.weeks.map((w: any) => ({ ...w, week: dmy(w.week_start).slice(0, 5) }))}>
          <CartesianGrid stroke="#eceff3" vertical={false} /><XAxis dataKey="week" tick={{ fontSize: 11 }} /><YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => inr(v, { compact: true })} width={70} />
          <Tooltip formatter={(v: any) => inr(v)} /><Legend wrapperStyle={{ fontSize: 12 }} />
          <Bar dataKey="by_due_date" name="Contractually due" fill="#b5c8e2" /><Bar dataKey="expected" name="Expected (history-adjusted)" fill="#1d4b82" /></BarChart></ResponsiveContainer></div>
        <p className="mt-2 text-xs text-ink-500">Beyond 8 weeks: {inr(cash.beyond_horizon)}</p>
        <div className="mt-3 max-h-72 overflow-y-auto"><table className="tbl w-full"><thead><tr><th>Invoice</th><th>Customer</th><th>Expected</th><th>Basis</th><th className="text-right">Amount</th></tr></thead>
          <tbody>{cash.invoices.map((x: any) => <tr key={x.invoice_no}><td>{x.invoice_no}</td><td>{x.customer}</td><td>{dmy(x.expected_date)}</td><td className="text-xs text-ink-600">{x.basis}</td><td className="num text-right">{inr(x.amount)}</td></tr>)}</tbody></table></div>
      </Card>}
      {runs && runs.length > 0 && <p className="mt-4 text-xs text-ink-500">Last engine run: {dmyhm(runs[0].created_at)} · sent {runs[0].summary.sent ?? 0}, held {runs[0].summary.held ?? 0}, suppressed {runs[0].summary.suppressed ?? 0}, escalations {runs[0].summary.escalations ?? 0}. Runs daily at 10:00 IST via the scheduler.</p>}
      <Modal open={sim} onClose={() => { setSim(false); setResult(null); }} title="Run reminder engine"
        footer={<Button loading={busy === "run"} onClick={() => run("run", async () => { setResult(await post("/collections/run", { as_of: asOf })); reload(); reloadRuns(); }, "Engine run complete")}>Run</Button>}>
        <div className="space-y-3">
          <Field label="Process as of date" hint="Use a future date to preview how the schedule plays out. Messages are still logged (sandbox) for that run."><input type="date" className="input" value={asOf} onChange={(e) => setAsOf(e.target.value)} /></Field>
          {result && <Alert tone="green" title="Result"><div className="grid grid-cols-2 gap-x-4 text-xs">{Object.entries(result).map(([k, v]: any) => <div key={k} className="flex justify-between"><span>{label(k)}</span><b>{String(v)}</b></div>)}</div></Alert>}
        </div>
      </Modal>
    </>
  );
}
