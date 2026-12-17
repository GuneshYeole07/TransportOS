"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { post, upload } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr, dmy, label } from "@/lib/format";
import { Badge, Button, Card, Field, KV, Modal, PageHeader, useAction, Empty } from "@/components/ui";
import { Can } from "@/components/session";
import { TripPlanner } from "@/components/trip-planner";

export default function OrderDetail() {
  const { id } = useParams<{ id: string }>();
  const { data: o, reload } = useApi<any>(`/orders/${id}`);
  const { busy, run } = useAction();
  const [plan, setPlan] = useState(false);
  const [cancel, setCancel] = useState(false);
  const [reason, setReason] = useState("");
  if (!o) return null;
  const attach = (file: File) => { const fd = new FormData(); fd.append("file", file); fd.append("doc_type", "PO"); run("att", () => upload(`/orders/${id}/attachments`, fd).then(reload), "Attached"); };
  return (
    <>
      <PageHeader title={o.order_no} subtitle={`${o.customer_name} · ${o.pickup_city} → ${o.delivery_city}`} crumbs={[{ label: "Orders", href: "/orders" }]}
        actions={<>
          <Badge status={o.status} className="text-xs" />
          <Can perm="orders.write">
            {o.status === "DRAFT" && <Button loading={busy === "c"} onClick={() => run("c", () => post(`/orders/${id}/confirm`).then(reload), "Order confirmed")}>Confirm order</Button>}
            {["CONFIRMED", "ASSIGNED"].includes(o.status) && <Button onClick={() => setPlan(true)}>Convert to trip</Button>}
            {!["COMPLETED", "CANCELLED", "DELIVERED", "IN_TRANSIT"].includes(o.status) && <Button variant="secondary" onClick={() => setCancel(true)}>Cancel</Button>}
          </Can></>} />
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Order details" className="lg:col-span-2">
          <KV cols={3} items={[["Customer", o.customer_name], ["Customer PO", o.customer_ref], ["Goods", o.goods_description],
            ["Consignor", o.consignor_name], ["Consignee", o.consignee_name], ["Packages / weight", `${o.packages ?? "—"} / ${Number(o.weight_kg).toLocaleString("en-IN")} kg`],
            ["Pickup", `${o.pickup_address}, ${o.pickup_city}`], ["Delivery", `${o.delivery_address}, ${o.delivery_city}`], ["Distance", o.distance_km ? `${o.distance_km} km` : "—"],
            ["Rate", `${inr(o.rate)} (${label(o.rate_type)})`], ["Freight", <b key="f">{inr(o.freight_amount)}</b>], ["Expected", `${dmy(o.expected_pickup)} → ${dmy(o.expected_delivery)}`]]} />
          {o.cancel_reason && <p className="mt-3 text-sm text-red-700">Cancelled: {o.cancel_reason}</p>}
        </Card>
        <Card title="Attachments" actions={<Can perm="orders.write"><label className="cursor-pointer text-xs font-medium text-navy-700 hover:underline">Upload PO<input type="file" accept="application/pdf,image/*" className="hidden" onChange={(e) => e.target.files?.[0] && attach(e.target.files[0])} /></label></Can>}>
          {o.documents.length === 0 ? <Empty>No purchase order attached.</Empty> :
            <ul className="space-y-2">{o.documents.map((d: any) => <li key={d.id} className="flex justify-between text-sm"><Link href={`/documents/${d.id}`} className="text-navy-700 hover:underline">{d.title}</Link><Badge status={d.status} /></li>)}</ul>}
        </Card>
        <Card title="Trips" className="lg:col-span-3" pad={false}>
          {o.trips.length === 0 ? <div className="p-4"><Empty>No trips yet. Convert this order into a trip to assign a vehicle and driver.</Empty></div> :
            <table className="tbl w-full"><thead><tr><th>Trip</th><th>Vehicle</th><th>Status</th></tr></thead><tbody>
              {o.trips.map((t: any) => <tr key={t.id}><td><Link className="font-medium text-navy-800" href={`/trips/${t.id}`}>{t.trip_no}</Link></td><td className="font-mono text-xs">{t.vehicle || "—"}</td><td><Badge status={t.status} /></td></tr>)}</tbody></table>}
        </Card>
      </div>
      <Modal open={plan} onClose={() => setPlan(false)} title="Create trip from order" wide>
        <TripPlanner order={o} onDone={(t) => { window.location.href = `/trips/${t.id}`; }} />
      </Modal>
      <Modal open={cancel} onClose={() => setCancel(false)} title="Cancel order"
        footer={<Button variant="danger" loading={busy === "x"} onClick={() => run("x", () => post(`/orders/${id}/cancel`, { reason }).then(() => { setCancel(false); reload(); }), "Order cancelled")}>Cancel order</Button>}>
        <Field label="Reason" required><textarea className="input" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
      </Modal>
    </>
  );
}
