"use client";
import Link from "next/link";
import { useState } from "react";
import { Sparkles } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis, Legend } from "recharts";
import { post, qs } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr, dmy, label } from "@/lib/format";
import { Alert, Badge, Button, Card, DataTable, PageHeader, Stat, Tabs, useAction } from "@/components/ui";
import { useSession } from "@/components/session";

const EXAMPLES = ["Which customers owe us the most overdue?", "Profit by route", "Contribution by vehicle", "Any fuel anomalies?", "Cash flow forecast", "Which trips are delayed?", "Upcoming insurance expiries"];

export default function Analytics() {
  const { can } = useSession();
  const [by, setBy] = useState(can("profitability.view") ? "trip" : "ai");
  const [range, setRange] = useState<any>({});
  const { data: p } = useApi<any>(can("profitability.view") && by !== "ai" ? `/analytics/profitability${qs({ group_by: by === "trip" ? undefined : by, ...range })}` : null, [by, JSON.stringify(range)]);
  const { data: ex } = useApi<any>(can("ai.use") ? "/ai/exceptions" : null);
  const [q, setQ] = useState("");
  const [ans, setAns] = useState<any>(null);
  const { busy, run } = useAction();
  const rows = p?.rows || [];
  const tot = rows.reduce((a: any, r: any) => ({ rev: a.rev + r.revenue, cost: a.cost + r.total_cost, con: a.con + r.contribution, col: a.col + r.collected }), { rev: 0, cost: 0, con: 0, col: 0 });
  const ask = (text: string) => { setQ(text); run("ask", async () => setAns(await post("/ai/ask", { question: text }))); };
  return (
    <>
      <PageHeader title="Analytics" subtitle="Trip profitability and operational intelligence, computed from live records" />
      {ex && <Card className="mb-4" title={<span className="flex items-center gap-2"><Sparkles className="h-4 w-4 text-navy-600" />Operational exceptions</span>} subtitle={`Generated ${dmy(ex.generated_at)} · ${ex.method}`}>
        <ul className="list-disc space-y-1 pl-5 text-sm">{ex.lines.map((l: string, i: number) => <li key={i}>{l}</li>)}</ul></Card>}
      <Tabs value={by} onChange={setBy} tabs={[...(can("profitability.view") ? [{ id: "trip", label: "By trip" }, { id: "route", label: "By route" }, { id: "vehicle", label: "By vehicle" }, { id: "driver", label: "By driver" }, { id: "customer", label: "By customer" }] : []), ...(can("ai.use") ? [{ id: "ai", label: "Ask TransportOS" }] : [])]} />
      {by !== "ai" && p && <>
        <div className="mb-3 flex flex-wrap items-center gap-2"><span className="text-xs text-ink-500">Dispatched between</span>
          <input type="date" className="input w-auto" value={range.date_from || ""} onChange={(e) => setRange({ ...range, date_from: e.target.value })} aria-label="From" />
          <input type="date" className="input w-auto" value={range.date_to || ""} onChange={(e) => setRange({ ...range, date_to: e.target.value })} aria-label="To" /></div>
        <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
          <Stat label="Accrued revenue" value={inr(tot.rev, { compact: true })} hint="Freight earned on trips" />
          <Stat label="Total trip cost" value={inr(tot.cost, { compact: true })} />
          <Stat label="Contribution" value={inr(tot.con, { compact: true })} tone="green" hint={tot.rev ? `${((tot.con / tot.rev) * 100).toFixed(1)}% margin` : ""} />
          <Stat label="Cash collected" value={inr(tot.col, { compact: true })} hint="Bank-verified receipts" />
        </div>
        {by !== "trip" && <Card className="mb-4" title={`Contribution by ${by}`}><div className="h-64"><ResponsiveContainer><BarChart data={rows.slice(0, 12)}>
          <CartesianGrid stroke="#eceff3" vertical={false} /><XAxis dataKey="key" tick={{ fontSize: 10 }} interval={0} angle={-15} textAnchor="end" height={50} />
          <YAxis tick={{ fontSize: 11 }} tickFormatter={(v) => inr(v, { compact: true })} width={70} /><Tooltip formatter={(v: any) => inr(v)} /><Legend wrapperStyle={{ fontSize: 12 }} />
          <Bar dataKey="revenue" name="Revenue" fill="#b5c8e2" /><Bar dataKey="contribution" name="Contribution" fill="#1d4b82" /></BarChart></ResponsiveContainer></div></Card>}
        <Card pad={false}>
          {by === "trip" ? <DataTable rows={rows} search searchKeys={["trip_no", "route", "customer", "vehicle", "driver"]} rowHref={(r) => `/trips/${r.trip_id}`}
            cols={[{ key: "trip_no", label: "Trip", render: (r) => <div><div className="font-medium">{r.trip_no.split("/").pop()}</div><div className="text-2xs text-ink-500">{dmy(r.date)}</div></div> },
              { key: "route", label: "Route", render: (r) => <div><div>{r.route}</div><div className="text-2xs text-ink-500">{r.customer}</div></div> }, { key: "vehicle", label: "Vehicle", render: (r) => <span className="font-mono text-xs">{r.vehicle}</span> },
              { key: "revenue", label: "Revenue", align: "right", render: (r) => inr(r.revenue) }, { key: "diesel", label: "Diesel", align: "right", render: (r) => inr(r.diesel) },
              { key: "toll", label: "Toll", align: "right", render: (r) => inr(r.toll) }, { key: "driver_cost", label: "Driver", align: "right", render: (r) => inr(r.driver_cost) },
              { key: "maintenance_allocation", label: "Maint. alloc.", align: "right", render: (r) => inr(r.maintenance_allocation) },
              { key: "contribution", label: "Contribution", align: "right", render: (r) => <span className={r.contribution < 0 ? "font-semibold text-red-700" : "font-semibold"}>{inr(r.contribution)}</span> },
              { key: "margin_pct", label: "Margin", align: "right", render: (r) => r.margin_pct !== null ? `${r.margin_pct}%` : "—" },
              { key: "collected", label: "Collected", align: "right", render: (r) => inr(r.collected) }, { key: "invoice_status", label: "Billing", render: (r) => <Badge status={r.invoice_status === "NOT_INVOICED" ? "PENDING" : r.invoice_status}>{label(r.invoice_status)}</Badge> }]} />
          : <DataTable rows={rows} cols={[{ key: "key", label: label(by) }, { key: "trips", label: "Trips", align: "right" }, { key: "km", label: "Km", align: "right", render: (r) => r.km.toLocaleString("en-IN") },
              { key: "revenue", label: "Revenue", align: "right", render: (r) => inr(r.revenue) }, { key: "total_cost", label: "Cost", align: "right", render: (r) => inr(r.total_cost) },
              { key: "contribution", label: "Contribution", align: "right", render: (r) => <b>{inr(r.contribution)}</b> }, { key: "margin_pct", label: "Margin", align: "right", render: (r) => `${r.margin_pct ?? "—"}%` },
              { key: "collected", label: "Collected", align: "right", render: (r) => inr(r.collected) }, { key: "outstanding", label: "Outstanding", align: "right", render: (r) => inr(r.outstanding) }]} />}
        </Card>
        <div className="mt-3"><Alert tone="blue" title="How to read these numbers"><ul className="mt-1 list-disc pl-5 text-xs">{Object.entries(p.definitions).map(([k, v]: any) => <li key={k}><b>{label(k)}:</b> {v}</li>)}</ul></Alert></div>
      </>}
      {by === "ai" && <Card title="Ask a question about your operations" subtitle="Answers come from live data and show the rows behind them. AI never edits records.">
        <form onSubmit={(e) => { e.preventDefault(); if (q.trim()) ask(q); }} className="flex gap-2"><input className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. Which customers owe us the most overdue?" /><Button loading={busy === "ask"}>Ask</Button></form>
        <div className="mt-2 flex flex-wrap gap-1.5">{EXAMPLES.map((x) => <button key={x} onClick={() => ask(x)} className="rounded-full border border-ink-200 px-2.5 py-1 text-xs text-ink-600 hover:border-navy-500">{x}</button>)}</div>
        {ans && <div className="mt-4 space-y-3"><Alert tone="green">{ans.answer}{ans.note && <div className="mt-1 text-xs">{ans.note}</div>}</Alert>
          {ans.data?.length > 0 && <div className="max-h-96 overflow-auto rounded border border-ink-200"><table className="tbl w-full"><thead><tr>{Object.keys(ans.data[0]).filter((k) => !k.endsWith("_id")).slice(0, 8).map((k) => <th key={k}>{label(k)}</th>)}</tr></thead>
            <tbody>{ans.data.slice(0, 30).map((r: any, i: number) => <tr key={i}>{Object.keys(ans.data[0]).filter((k) => !k.endsWith("_id")).slice(0, 8).map((k) => <td key={k} className="text-xs">{typeof r[k] === "number" && /amount|revenue|cost|contribution|overdue|outstanding|expected|collected/.test(k) ? inr(r[k]) : String(r[k] ?? "—")}</td>)}</tr>)}</tbody></table></div>}
          <p className="text-2xs text-ink-500">Interpreted as: {ans.intent ? label(ans.intent) : "not recognised"} (rule-based parser; an LLM adapter can be enabled in Integrations).</p></div>}
      </Card>}
    </>
  );
}
