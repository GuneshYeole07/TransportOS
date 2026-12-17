"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { patch } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr, dmy } from "@/lib/format";
import { Alert, Badge, Button, Card, KV, PageHeader, Stat, useAction } from "@/components/ui";
import { Can } from "@/components/session";
import { FormModal } from "@/components/form-modal";
import { CUSTOMER_FIELDS } from "../fields";

const DOCS = ["LR", "POD", "WEIGHBRIDGE", "PO", "GATE_ENTRY", "LOADING", "UNLOADING"];

export default function CustomerDetail() {
  const { id } = useParams<{ id: string }>();
  const { data: c, reload } = useApi<any>(`/customers/${id}`);
  const { data: policies } = useApi<any[]>("/reminder-policies");
  const [edit, setEdit] = useState(false);
  const { run } = useAction();
  if (!c) return null;
  const b = c.behaviour;
  const toggleDoc = (d: string) => {
    const next = c.billing_requirements.includes(d) ? c.billing_requirements.filter((x: string) => x !== d) : [...c.billing_requirements, d];
    run("r", () => patch(`/customers/${id}`, { billing_requirements: next }).then(reload), "Billing requirements updated – invoice readiness rechecked");
  };
  return (
    <>
      <PageHeader title={c.name} subtitle={`${c.code} · GSTIN ${c.gstin || "—"} · ${c.payment_terms_days}-day terms`} crumbs={[{ label: "Customers", href: "/customers" }]}
        actions={<Can perm="customers.write"><Button onClick={() => setEdit(true)}>Edit</Button></Can>} />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-6">
        <Stat label="Outstanding" value={inr(c.outstanding)} />
        <Stat label="Overdue" value={b ? inr(b.overdue) : "—"} tone={b?.overdue ? "red" : undefined} />
        <Stat label="Avg days to pay" value={b?.avg_days_to_pay ?? "—"} hint={b ? `${b.sample_size} paid invoices` : ""} />
        <Stat label="Avg days late" value={b?.avg_days_late ?? "—"} />
        <Stat label="Paid late / overdue" value={b ? `${b.overdue_frequency_pct}%` : "—"} />
        <Stat label="Promises kept / broken" value={b ? `${b.promises_kept} / ${b.promises_broken}` : "—"} />
      </div>
      {b && <Alert tone="blue">Payment behaviour is calculated from this customer's recorded history (disputes {b.dispute_frequency_pct}%, partial payments {b.partial_payment_frequency_pct}%). It describes the past and is not a guarantee of future payment.</Alert>}
      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card title="Billing setup">
          <KV items={[["Contact", c.contact_name], ["Accounts email", c.accounts_email], ["WhatsApp", c.whatsapp_number], ["Phone", c.contact_phone],
            ["GST", c.reverse_charge ? "Reverse charge (5%, paid by recipient)" : `${Number(c.gst_rate)}% forward charge`], ["State code", c.state_code],
            ["Reminders", c.reminders_enabled ? "Automatic" : "Off"], ["Credit limit", inr(c.credit_limit)]]} />
          <div className="mt-4"><div className="label mb-1">Reminder policy</div>
            <Can perm="customers.write"><select className="input" value={c.reminder_policy_id || ""} onChange={(e) => run("p", () => patch(`/customers/${id}`, { reminder_policy_id: e.target.value || null }).then(reload), "Policy updated – reminders rescheduled")}>
              <option value="">Company default</option>{policies?.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></Can></div>
          <div className="mt-4"><div className="label mb-1">Documents required before billing</div>
            <div className="flex flex-wrap gap-1.5">{DOCS.map((d) => <button key={d} onClick={() => toggleDoc(d)} className={`rounded border px-2 py-1 text-xs ${c.billing_requirements.includes(d) ? "border-navy-600 bg-navy-50 text-navy-800" : "border-ink-200 text-ink-500"}`}>{d}</button>)}</div></div>
        </Card>
        <Card title="Invoices" className="lg:col-span-2" pad={false}>
          <div className="max-h-[420px] overflow-y-auto"><table className="tbl w-full"><thead><tr><th>Invoice</th><th>Date</th><th>Due</th><th className="text-right">Total</th><th className="text-right">Balance</th><th>Status</th></tr></thead><tbody>
            {c.invoices.map((i: any) => <tr key={i.id}><td><Link className="text-navy-700" href={`/invoices/${i.id}`}>{i.invoice_no}</Link></td><td>{dmy(i.invoice_date)}</td><td>{dmy(i.due_date)}</td><td className="num text-right">{inr(i.total)}</td><td className="num text-right">{inr(i.balance)}</td><td><Badge status={i.status} />{i.overdue_days > 0 && <span className="ml-1 text-2xs text-red-700">{i.overdue_days}d</span>}</td></tr>)}</tbody></table></div>
        </Card>
        <Card title="Payment history" className="lg:col-span-3" pad={false}>
          <table className="tbl w-full"><thead><tr><th>Receipt</th><th>Date</th><th>Method / ref</th><th className="text-right">Amount</th><th>Allocated to</th><th>Verification</th></tr></thead><tbody>
            {c.payments.map((p: any) => <tr key={p.id}><td>{p.payment_no}</td><td>{dmy(p.payment_date)}</td><td>{p.method} · <span className="font-mono text-xs">{p.reference_no}</span></td><td className="num text-right">{inr(p.amount)}</td>
              <td className="text-xs">{p.allocations.map((a: any) => `${a.invoice_no.split("/").pop()} (${inr(a.amount)})`).join(", ") || "—"}</td><td><Badge status={p.verification === "VERIFIED" ? "VERIFIED" : "PENDING"} /></td></tr>)}
            {c.payments.length === 0 && <tr><td colSpan={6} className="text-center text-ink-500">No payments recorded</td></tr>}</tbody></table>
        </Card>
      </div>
      <FormModal open={edit} onClose={() => setEdit(false)} title="Edit customer" fields={CUSTOMER_FIELDS} initial={{ ...c, gst_rate: String(Number(c.gst_rate)) }}
        onSubmit={(v) => patch(`/customers/${id}`, { ...v, credit_limit: v.credit_limit || "0" }).then(reload)} />
    </>
  );
}
