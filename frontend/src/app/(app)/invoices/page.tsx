"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useApi } from "@/lib/hooks";
import { qs } from "@/lib/api";
import { inr, dmy } from "@/lib/format";
import { Badge, Button, Card, DataTable, PageHeader, Stat } from "@/components/ui";
import { Can } from "@/components/session";

const AG: Record<string, string> = { NOT_DUE: "Not due", "1_15": "1–15 days", "16_30": "16–30 days", "31_60": "31–60 days", "60_PLUS": "60+ days" };

export default function Invoices() {
  const [flt, setFlt] = useState<any>({});
  useEffect(() => { const s = new URLSearchParams(window.location.search).get("status"); if (s) setFlt((f: any) => ({ ...f, status: s })); }, []);
  const { data, loading } = useApi<any[]>(`/invoices${qs(flt)}`, [JSON.stringify(flt)]);
  const { data: customers } = useApi<any[]>("/customers");
  const sum = (xs: any[], k: string) => xs.reduce((a, x) => a + Number(x[k]), 0);
  const rows = data || [];
  return (
    <>
      <PageHeader title="Invoices" subtitle="Freight billing with GST, supporting documents and payment status"
        actions={<Can perm="invoices.write"><Link href="/invoices/new"><Button>New invoice</Button></Link></Can>} />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Invoiced (filtered)" value={inr(sum(rows, "total"), { compact: true })} hint={`${rows.length} invoices`} />
        <Stat label="Balance due" value={inr(sum(rows, "balance"), { compact: true })} />
        <Stat label="Overdue" value={inr(sum(rows.filter((r) => r.overdue_days > 0), "balance"), { compact: true })} tone="red" />
        <Stat label="Not yet submitted" value={rows.filter((r) => ["DRAFT", "DOCUMENTATION_PENDING", "READY_FOR_SUBMISSION"].includes(r.workflow_status)).length} tone="amber" />
      </div>
      <Card pad={false}>
        <div className="flex flex-wrap gap-2 border-b border-ink-100 p-3">
          <select className="input w-auto" value={flt.customer_id || ""} onChange={(e) => setFlt({ ...flt, customer_id: e.target.value })} aria-label="Customer"><option value="">All customers</option>{customers?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
          <select className="input w-auto" value={flt.status || ""} onChange={(e) => setFlt({ ...flt, status: e.target.value })} aria-label="Status"><option value="">All statuses</option>
            {["DRAFT", "DOCUMENTATION_PENDING", "READY_FOR_SUBMISSION", "SUBMITTED", "ACKNOWLEDGED", "UNDER_VERIFICATION", "APPROVED", "DISPUTED", "PARTIALLY_PAID", "PAID", "OVERDUE", "CANCELLED"].map((s) => <option key={s} value={s}>{s.replace(/_/g, " ").toLowerCase()}</option>)}</select>
          <select className="input w-auto" value={flt.aging || ""} onChange={(e) => setFlt({ ...flt, aging: e.target.value })} aria-label="Aging"><option value="">Any age</option>{Object.entries(AG).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
          <input type="date" className="input w-auto" value={flt.date_from || ""} onChange={(e) => setFlt({ ...flt, date_from: e.target.value })} aria-label="From" />
          <input type="date" className="input w-auto" value={flt.date_to || ""} onChange={(e) => setFlt({ ...flt, date_to: e.target.value })} aria-label="To" />
          {Object.values(flt).some(Boolean) && <Button variant="ghost" size="sm" onClick={() => setFlt({})}>Clear</Button>}
        </div>
        <DataTable rows={data} loading={loading} search rowHref={(r) => `/invoices/${r.id}`} searchKeys={["invoice_no", "customer_name"]}
          cols={[
            { key: "invoice_no", label: "Invoice", render: (r) => <span className="font-medium text-navy-800">{r.invoice_no}</span> },
            { key: "customer_name", label: "Customer" },
            { key: "invoice_date", label: "Date", render: (r) => dmy(r.invoice_date) },
            { key: "due_date", label: "Due", render: (r) => <span>{dmy(r.due_date)}{r.overdue_days > 0 && <span className="ml-1 text-2xs font-medium text-red-700">{r.overdue_days}d late</span>}</span> },
            { key: "total", label: "Total", align: "right", render: (r) => inr(r.total), sort: (r) => Number(r.total) },
            { key: "paid", label: "Received", align: "right", render: (r) => Number(r.paid) ? inr(r.paid) : "—" },
            { key: "balance", label: "Balance", align: "right", render: (r) => <span className="font-medium">{inr(r.balance)}</span>, sort: (r) => Number(r.balance) },
            { key: "aging", label: "Aging", render: (r) => Number(r.balance) > 0 && r.workflow_status !== "CANCELLED" ? <Badge status={r.aging}>{AG[r.aging]}</Badge> : "—" },
            { key: "status", label: "Status", render: (r) => <Badge status={r.status} /> },
          ]} />
      </Card>
    </>
  );
}
