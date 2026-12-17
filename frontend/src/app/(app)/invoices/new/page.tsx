"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr, dmy, todayISO } from "@/lib/format";
import { Alert, Badge, Button, Card, Empty, Field, PageHeader, useAction } from "@/components/ui";

export default function NewInvoice() {
  const router = useRouter();
  const { data: customers } = useApi<any[]>("/customers");
  const [cid, setCid] = useState("");
  const [sel, setSel] = useState<string[]>([]);
  const [date, setDate] = useState(todayISO());
  const [notes, setNotes] = useState("");
  const { data: trips } = useApi<any[]>(cid ? `/trips?uninvoiced=true&customer_id=${cid}` : null, [cid]);
  const { busy, run } = useAction();
  useEffect(() => { const p = new URLSearchParams(window.location.search); if (p.get("customer")) setCid(p.get("customer")!); if (p.get("trip")) setSel([p.get("trip")!]); }, []);
  const cust = customers?.find((c) => c.id === cid);
  const chosen = (trips || []).filter((t) => sel.includes(t.id));
  const sub = chosen.reduce((a, t) => a + Number(t.freight_amount), 0);
  const tax = cust && !cust.reverse_charge ? (sub * Number(cust.gst_rate)) / 100 : 0;
  const unready = chosen.filter((t) => t.pod_status !== "APPROVED");
  return (
    <>
      <PageHeader title="New freight invoice" crumbs={[{ label: "Invoices", href: "/invoices" }]} />
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
        <Card title="1. Customer & delivered trips">
          <div className="mb-4 grid gap-3 sm:grid-cols-2">
            <Field label="Customer"><select className="input" value={cid} onChange={(e) => { setCid(e.target.value); setSel([]); }}><option value="">Select…</option>{customers?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
            <Field label="Invoice date"><input type="date" className="input" value={date} onChange={(e) => setDate(e.target.value)} /></Field>
          </div>
          {!cid ? <Empty>Choose a customer to see their delivered, un-invoiced trips.</Empty> : trips?.length === 0 ? <Empty>No delivered trips waiting to be billed for this customer.</Empty> :
            <table className="tbl w-full"><thead><tr><th></th><th>Trip / LR</th><th>Route</th><th>Vehicle</th><th>Delivered</th><th>POD</th><th className="text-right">Freight</th></tr></thead><tbody>
              {trips?.map((t) => <tr key={t.id} className="cursor-pointer" onClick={() => setSel(sel.includes(t.id) ? sel.filter((x) => x !== t.id) : [...sel, t.id])}>
                <td><input type="checkbox" readOnly checked={sel.includes(t.id)} aria-label={`Select ${t.trip_no}`} /></td>
                <td><Link onClick={(e) => e.stopPropagation()} className="text-navy-700" href={`/trips/${t.id}`}>{t.trip_no}</Link><div className="text-2xs text-ink-500">{t.lr_number}</div></td>
                <td>{t.origin} → {t.destination}</td><td className="font-mono text-xs">{t.vehicle_no}</td><td>{dmy(t.delivered_at)}</td><td><Badge status={t.pod_status} /></td><td className="num text-right">{inr(t.freight_amount)}</td></tr>)}</tbody></table>}
        </Card>
        <Card title="2. Review">
          {cust && <div className="mb-3 text-sm text-ink-600">{cust.name}<br /><span className="text-xs">GSTIN {cust.gstin || "—"} · {cust.payment_terms_days}-day terms · needs {cust.billing_requirements.join(", ")}</span></div>}
          <dl className="space-y-1.5 text-sm">
            <div className="flex justify-between"><dt>Trips</dt><dd>{chosen.length}</dd></div>
            <div className="flex justify-between"><dt>Taxable value</dt><dd className="num">{inr(sub, { decimals: true })}</dd></div>
            {cust?.reverse_charge ? <div className="flex justify-between text-ink-500"><dt>GST (RCM – paid by customer)</dt><dd>₹0.00</dd></div> :
              <div className="flex justify-between"><dt>GST {cust ? `${Number(cust.gst_rate)}% ${cust.state_code === "27" ? "(CGST+SGST)" : "(IGST)"}` : ""}</dt><dd className="num">{inr(tax, { decimals: true })}</dd></div>}
            <div className="flex justify-between border-t border-ink-200 pt-1.5 font-semibold"><dt>Total</dt><dd className="num">{inr(sub + tax, { decimals: true })}</dd></div>
          </dl>
          {unready.length > 0 && <div className="mt-3"><Alert tone="amber">{unready.length} trip(s) do not have an approved POD yet. The invoice will be saved as <b>Documentation pending</b> and becomes ready automatically once documents are verified.</Alert></div>}
          <Field label="Notes" className="mt-3"><textarea className="input" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
          <Button className="mt-3 w-full" disabled={!chosen.length} loading={busy === "c"} onClick={() => run("c", async () => {
            const inv = await post("/invoices", { customer_id: cid, trip_ids: sel, invoice_date: date, notes: notes || null }); router.push(`/invoices/${inv.id}`); }, "Invoice created")}>Create invoice</Button>
        </Card>
      </div>
    </>
  );
}
