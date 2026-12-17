"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api, post } from "@/lib/api";
import { inr, dmy } from "@/lib/format";
import { Badge, Button, Card, PageHeader, Stat } from "@/components/ui";

export default function Portal() {
  const [d, setD] = useState<any>(null);
  useEffect(() => { api("/auth/me").then((m) => { if (m.role !== "customer") window.location.replace("/"); }); api("/portal/summary").then(setD); }, []);
  if (!d) return <div className="p-10 text-center text-sm text-ink-500">Loading…</div>;
  const open = d.invoices.filter((i: any) => Number(i.balance) > 0);
  return (
    <div className="mx-auto max-w-5xl p-4 sm:p-6">
      <div className="mb-6 flex items-center justify-between"><div className="flex items-center gap-2"><span className="flex h-7 w-7 items-center justify-center rounded bg-navy-700 text-xs font-bold text-white">T</span><span className="font-semibold">Customer portal</span></div>
        <Button variant="ghost" size="sm" onClick={async () => { await post("/auth/logout").catch(() => {}); window.location.href = "/login"; }}>Sign out</Button></div>
      <PageHeader title={d.customer} subtitle="Your shipments, invoices, supporting documents and payment status" />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-3">
        <Stat label="Outstanding" value={inr(open.reduce((a: number, i: any) => a + Number(i.balance), 0))} />
        <Stat label="Overdue" value={inr(open.filter((i: any) => i.overdue_days > 0).reduce((a: number, i: any) => a + Number(i.balance), 0))} tone="red" />
        <Stat label="Shipments (recent)" value={d.shipments.length} />
      </div>
      <Card title="Invoices" pad={false} className="mb-4"><div className="overflow-x-auto"><table className="tbl w-full"><thead><tr><th>Invoice</th><th>Date</th><th>Due</th><th className="text-right">Total</th><th className="text-right">Balance</th><th>Status</th><th></th></tr></thead><tbody>
        {d.invoices.map((i: any) => <tr key={i.id}><td className="font-medium">{i.invoice_no}</td><td>{dmy(i.invoice_date)}</td><td>{dmy(i.due_date)}</td><td className="num text-right">{inr(i.total)}</td><td className="num text-right">{inr(i.balance)}</td><td><Badge status={i.status} /></td>
          <td><Link href={`/pay/${i.portal_token}`} className="text-xs font-medium text-navy-700">View · documents · respond →</Link></td></tr>)}</tbody></table></div></Card>
      <Card title="Shipments" pad={false}><div className="overflow-x-auto"><table className="tbl w-full"><thead><tr><th>LR</th><th>Your PO</th><th>Route</th><th>Vehicle</th><th>Dispatched</th><th>Delivered</th><th>Status</th></tr></thead><tbody>
        {d.shipments.map((s: any) => <tr key={s.trip_no}><td className="text-xs">{s.lr_number || "—"}</td><td className="text-xs">{s.order_ref}</td><td>{s.route}</td><td className="font-mono text-xs">{s.vehicle_no}</td><td>{dmy(s.dispatched_at)}</td><td>{dmy(s.delivered_at)}</td><td><Badge status={s.status} /></td></tr>)}</tbody></table></div></Card>
      <p className="mt-4 text-xs text-ink-500">Live vehicle location is shown only when the transporter connects a GPS provider. Statuses here are updated by the transporter and driver.</p>
    </div>
  );
}
