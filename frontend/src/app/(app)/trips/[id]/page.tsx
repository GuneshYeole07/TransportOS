"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import clsx from "clsx";
import { FileDown, CheckCircle2, Circle } from "lucide-react";
import { post, upload } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr, dmy, dmyhm, label } from "@/lib/format";
import { Alert, Badge, Button, Card, Empty, Field, KV, Modal, PageHeader, useAction } from "@/components/ui";
import { Can, useSession } from "@/components/session";

const FLOW = ["PLANNED", "VEHICLE_ASSIGNED", "DISPATCHED", "IN_TRANSIT", "ARRIVED", "DELIVERED", "COMPLETED"];

export default function TripDetail() {
  const { id } = useParams<{ id: string }>();
  const { data: t, reload } = useApi<any>(`/trips/${id}`);
  const { can } = useSession();
  const { busy, run } = useAction();
  const [modal, setModal] = useState<string | null>(null);
  const [f, setF] = useState<any>({});
  const { data: vehicles } = useApi<any[]>(modal === "assign" ? "/vehicles?availability=AVAILABLE" : null, [modal]);
  const { data: drivers } = useApi<any[]>(modal === "assign" ? "/drivers?status=AVAILABLE" : null, [modal]);
  if (!t) return null;
  const close = () => { setModal(null); setF({}); };
  const act = (k: string, fn: () => Promise<any>, ok: string) => run(k, async () => { await fn(); close(); reload(); }, ok);
  const step = FLOW.indexOf(t.status === "AT_CHECKPOINT" ? "IN_TRANSIT" : t.status);
  const p = t.profitability;
  return (
    <>
      <PageHeader title={<span className="flex flex-wrap items-center gap-2">{t.trip_no}<Badge status={t.status} />{t.is_delayed && <Badge tone="red">Delayed</Badge>}</span>}
        subtitle={`${t.customer_name} · ${t.origin} → ${t.destination} · Order ${t.order_no}`} crumbs={[{ label: "Trips", href: "/trips" }]}
        actions={<>
          {["PLANNED", "VEHICLE_ASSIGNED"].includes(t.status) && can("trips.write") && <Button variant="secondary" onClick={() => setModal("assign")}>{t.vehicle_no ? "Reassign" : "Assign vehicle"}</Button>}
          {t.status === "VEHICLE_ASSIGNED" && can("trips.dispatch") && <Button onClick={() => { setF({ odometer_start: "" }); setModal("dispatch"); }}>Dispatch</Button>}
          {can("trips.dispatch") && t.allowed_transitions.filter((s: string) => !["DISPATCHED", "CANCELLED", "COMPLETED", "PLANNED", "VEHICLE_ASSIGNED"].includes(s)).map((s: string) =>
            <Button key={s} variant="secondary" onClick={() => { setF({ status: s }); setModal("status"); }}>Mark {label(s).toLowerCase()}</Button>)}
          {can("trips.dispatch") && !["COMPLETED", "CANCELLED", "PLANNED"].includes(t.status) && <Button variant="ghost" onClick={() => { setF({ event_type: "DELAY" }); setModal("event"); }}>Log delay / exception</Button>}
          {t.allowed_transitions.includes("CANCELLED") && can("trips.dispatch") && <Button variant="ghost" onClick={() => { setF({ status: "CANCELLED" }); setModal("status"); }}>Cancel</Button>}
        </>} />

      <Card className="mb-4" pad={false}>
        <ol className="flex overflow-x-auto px-2 py-3">
          {FLOW.map((s, i) => (
            <li key={s} className="flex min-w-[110px] flex-1 items-center gap-2 px-2">
              {i <= step && t.status !== "CANCELLED" ? <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" /> : <Circle className="h-4 w-4 shrink-0 text-ink-300" />}
              <span className={clsx("whitespace-nowrap text-xs", i === step ? "font-semibold text-ink-900" : "text-ink-500")}>{label(s)}</span>
              {i < FLOW.length - 1 && <span className="hidden h-px flex-1 bg-ink-200 md:block" />}
            </li>))}
        </ol>
      </Card>

      <div className="grid gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          <Card title="Trip">
            <KV cols={4} items={[["Vehicle", t.vehicle_no ? <Link className="font-mono text-navy-700" href={`/fleet/${t.vehicle_id}`}>{t.vehicle_no}</Link> : "Unassigned"],
              ["Driver", t.driver_name ? <Link className="text-navy-700" href={`/drivers/${t.driver_id}`}>{t.driver_name}</Link> : "Unassigned"], ["Driver phone", t.driver_phone],
              ["LR number", t.lr_number], ["Planned distance", t.planned_distance_km ? `${t.planned_distance_km} km` : "—"], ["Planned transit", t.planned_hours ? `${t.planned_hours} h` : "—"],
              ["Dispatched", dmyhm(t.dispatched_at)], ["Expected arrival", dmyhm(t.expected_arrival)], ["Arrived", dmyhm(t.arrived_at)], ["Delivered", dmyhm(t.delivered_at)],
              ["Odometer", t.odometer_start ? `${t.odometer_start.toLocaleString("en-IN")} → ${t.odometer_end ? t.odometer_end.toLocaleString("en-IN") : "…"}` : "—"],
              ["Loaded / unloaded", `${t.loaded_weight_kg ?? "—"} / ${t.unloaded_weight_kg ?? "—"} kg`], ["Freight", inr(t.freight_amount)],
              ["Hire cost", Number(t.vehicle_hire_cost) ? inr(t.vehicle_hire_cost) : "—"], ["Route", t.route_description], ["Seal", t.dispatch?.seal_no]]} />
          </Card>

          <Card title="Documents" subtitle="Paperwork attached to this trip" actions={<Can perm="documents.write">
            {t.status !== "PLANNED" && t.status !== "CANCELLED" && <Button size="sm" variant="secondary" loading={busy === "lr"} onClick={() => run("lr", () => post(`/trips/${id}/lr`).then(reload), "LR generated")}>{t.lr_number ? "Regenerate LR" : "Generate LR"}</Button>}
            <Button size="sm" variant="secondary" onClick={() => { setF({ doc_type: "WEIGHBRIDGE" }); setModal("upload"); }}>Upload document</Button></Can>}>
            <div className="mb-3 flex flex-wrap gap-2">{t.doc_checklist.map((c: any) => <Badge key={c.doc_type} status={["VERIFIED", "APPROVED"].includes(c.state) ? "VERIFIED" : c.state === "MISSING" ? "MISSING" : "PENDING"}>{c.doc_type}: {label(c.state)}</Badge>)}</div>
            {t.documents.length === 0 ? <Empty>No documents yet.</Empty> :
              <ul className="divide-y divide-ink-100">{t.documents.map((d: any) => (
                <li key={d.id} className="flex items-center justify-between gap-2 py-2 text-sm">
                  <span className="min-w-0"><Link href={`/documents/${d.id}`} className="font-medium text-navy-700 hover:underline">{d.title}</Link>
                    <span className="block text-2xs text-ink-500">{d.doc_no} · {label(d.source)} · v{d.version}</span></span>
                  <span className="flex items-center gap-2"><Badge status={d.status} />{d.url && <a href={d.url} target="_blank" rel="noreferrer" className="text-ink-500 hover:text-navy-700" aria-label="Open file"><FileDown className="h-4 w-4" /></a>}</span>
                </li>))}</ul>}
          </Card>

          <Card title="Expenses" actions={<Can perm="expenses.submit"><Link href={`/expenses?trip=${id}`}><Button size="sm" variant="secondary">Add expense</Button></Link></Can>} pad={false}>
            {t.expenses.length === 0 ? <div className="p-4"><Empty>No expenses recorded.</Empty></div> :
              <table className="tbl w-full"><thead><tr><th>Date</th><th>Category</th><th>Vendor</th><th className="text-right">Amount</th><th>Status</th></tr></thead><tbody>
                {t.expenses.map((e: any) => <tr key={e.id}><td>{dmy(e.expense_date)}</td><td>{label(e.category)}{e.litres && <span className="text-ink-500"> · {e.litres} L</span>}</td><td>{e.vendor || "—"}</td><td className="num text-right">{inr(e.amount)}</td><td><Badge status={e.status} /></td></tr>)}
              </tbody></table>}
          </Card>
        </div>

        <div className="space-y-4">
          <Card title="Proof of delivery" actions={t.pod && <Link href="/pod" className="text-xs text-navy-700 hover:underline">POD queue →</Link>}>
            {!t.pod ? <Empty>POD opens when the trip is dispatched.</Empty> : <>
              <div className="mb-2"><Badge status={t.pod.status} /></div>
              <KV items={[["Receiver", t.pod.receiver_name], ["Delivered at", dmyhm(t.pod.delivered_at)], ["Shortage / damage", `${t.pod.shortage_qty} / ${t.pod.damage_qty}`], ["Captured offline", t.pod.captured_offline ? "Yes" : "No"]]} />
              {t.pod.review_notes && <Alert tone="red" title="Reviewer notes">{t.pod.review_notes}</Alert>}
            </>}
          </Card>
          {t.invoice && <Card title="Billing"><div className="flex items-center justify-between"><Link href={`/invoices/${t.invoice.id}`} className="font-medium text-navy-700 hover:underline">{t.invoice.invoice_no}</Link><Badge status={t.invoice.status} /></div></Card>}
          {!t.invoice && ["DELIVERED", "COMPLETED"].includes(t.status) && can("invoices.write") && <Card title="Billing"><p className="mb-2 text-sm text-ink-600">This trip has not been invoiced.</p><Link href={`/invoices/new?customer=${t.customer_id}&trip=${t.id}`}><Button size="sm">Create invoice</Button></Link></Card>}
          {p && can("profitability.view") && <Card title="Trip contribution" subtitle="Management view, not accounting profit">
            <dl className="space-y-1.5 text-sm">
              {[["Revenue", p.revenue], ["Diesel", -p.diesel], ["Toll", -p.toll], ["Driver", -p.driver_cost], ["Other expenses", -p.other_expenses], ["Hire cost", -p.hire_cost], ["Maintenance allocation", -p.maintenance_allocation]].map(([k, v]: any) =>
                <div key={k} className="flex justify-between"><dt className="text-ink-600">{k}</dt><dd className={clsx("num", v < 0 && "text-ink-700")}>{inr(v)}</dd></div>)}
              <div className="flex justify-between border-t border-ink-200 pt-1.5 font-semibold"><dt>Contribution</dt><dd className={clsx("num", p.contribution < 0 ? "text-red-700" : "text-emerald-700")}>{inr(p.contribution)} {p.margin_pct !== null && <span className="text-xs font-normal text-ink-500">({p.margin_pct}%)</span>}</dd></div>
              <div className="flex justify-between text-xs text-ink-500"><dt>Collected / outstanding</dt><dd className="num">{inr(p.collected)} / {inr(p.outstanding)}</dd></div>
            </dl></Card>}
          <Card title="Timeline" pad={false}>
            <ol className="max-h-[420px] overflow-y-auto px-4 py-3">{[...t.events].reverse().map((e: any) => (
              <li key={e.id} className="relative border-l border-ink-200 pb-3 pl-4 last:pb-0">
                <span className={clsx("absolute -left-[5px] top-1 h-2.5 w-2.5 rounded-full", e.event_type === "DELAY" || e.event_type === "EXCEPTION" ? "bg-red-500" : "bg-navy-500")} />
                <div className="text-sm font-medium">{e.event_type === "STATUS" ? `${label(e.to_status)}` : label(e.event_type)}</div>
                {e.reason && <div className="text-xs text-ink-600">{e.reason}{e.delay_minutes ? ` (+${e.delay_minutes} min)` : ""}</div>}
                <div className="text-2xs text-ink-400">{dmyhm(e.occurred_at)}</div></li>))}</ol>
          </Card>
        </div>
      </div>

      <Modal open={modal === "assign"} onClose={close} title="Assign vehicle & driver"
        footer={<Button loading={busy === "a"} onClick={() => act("a", () => post(`/trips/${id}/assign`, f), "Assigned")}>Assign</Button>}>
        <div className="space-y-3">
          <Field label="Vehicle"><select className="input" value={f.vehicle_id || ""} onChange={(e) => setF({ ...f, vehicle_id: e.target.value })}><option value="">Select…</option>
            {vehicles?.map((v) => <option key={v.id} value={v.id}>{v.registration_no} · {v.vehicle_type} · {v.capacity_tonnes} t</option>)}</select></Field>
          <Field label="Driver"><select className="input" value={f.driver_id || ""} onChange={(e) => setF({ ...f, driver_id: e.target.value })}><option value="">Select…</option>
            {drivers?.filter((d) => d.licence_days_left === null || d.licence_days_left >= 0).map((d) => <option key={d.id} value={d.id}>{d.full_name}</option>)}</select></Field>
        </div>
      </Modal>
      <Modal open={modal === "dispatch"} onClose={close} title={`Dispatch ${t.vehicle_no}`}
        footer={<Button loading={busy === "d"} onClick={() => act("d", () => post(`/trips/${id}/dispatch`, { odometer_start: Number(f.odometer_start), loaded_weight_kg: f.loaded_weight_kg || null, seal_no: f.seal_no, driver_advance: f.driver_advance || "0", remarks: f.remarks }), "Dispatched – LR generated")}>Dispatch & generate LR</Button>}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Opening odometer (km)" required><input className="input" inputMode="numeric" value={f.odometer_start} onChange={(e) => setF({ ...f, odometer_start: e.target.value })} /></Field>
          <Field label="Loaded weight (kg)"><input className="input" inputMode="decimal" value={f.loaded_weight_kg || ""} onChange={(e) => setF({ ...f, loaded_weight_kg: e.target.value })} /></Field>
          <Field label="Seal number"><input className="input" value={f.seal_no || ""} onChange={(e) => setF({ ...f, seal_no: e.target.value })} /></Field>
          <Field label="Driver advance (₹)"><input className="input" inputMode="decimal" value={f.driver_advance || ""} onChange={(e) => setF({ ...f, driver_advance: e.target.value })} /></Field>
          <Field label="Remarks" className="sm:col-span-2"><input className="input" value={f.remarks || ""} onChange={(e) => setF({ ...f, remarks: e.target.value })} /></Field>
        </div>
      </Modal>
      <Modal open={modal === "status"} onClose={close} title={`Mark ${label(f.status).toLowerCase()}`}
        footer={<Button variant={f.status === "CANCELLED" ? "danger" : "primary"} loading={busy === "s"} onClick={() => act("s", () => post(`/trips/${id}/status`, { status: f.status, reason: f.reason, odometer_end: f.odometer_end ? Number(f.odometer_end) : null, unloaded_weight_kg: f.unloaded_weight_kg || null }), "Trip updated")}>Confirm</Button>}>
        <div className="space-y-3">
          {["ARRIVED", "DELIVERED"].includes(f.status) && <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Closing odometer (km)"><input className="input" inputMode="numeric" value={f.odometer_end || ""} onChange={(e) => setF({ ...f, odometer_end: e.target.value })} /></Field>
            <Field label="Unloaded weight (kg)"><input className="input" inputMode="decimal" value={f.unloaded_weight_kg || ""} onChange={(e) => setF({ ...f, unloaded_weight_kg: e.target.value })} /></Field></div>}
          {f.status === "DELIVERED" && <Alert tone="blue">Delivery is usually confirmed by the driver's POD submission from the mobile app.</Alert>}
          <Field label={f.status === "CANCELLED" ? "Reason (required)" : "Note"}><textarea className="input" rows={2} value={f.reason || ""} onChange={(e) => setF({ ...f, reason: e.target.value })} /></Field>
        </div>
      </Modal>
      <Modal open={modal === "event"} onClose={close} title="Log delay or exception"
        footer={<Button loading={busy === "e"} onClick={() => act("e", () => post(`/trips/${id}/events`, { event_type: f.event_type, reason: f.reason, delay_minutes: f.delay_minutes ? Number(f.delay_minutes) : null }), "Logged")}>Save</Button>}>
        <div className="space-y-3">
          <Field label="Type"><select className="input" value={f.event_type} onChange={(e) => setF({ ...f, event_type: e.target.value })}>
            {["DELAY", "EXCEPTION", "CHECKPOINT", "NOTE"].map((x) => <option key={x} value={x}>{label(x)}</option>)}</select></Field>
          {f.event_type === "DELAY" && <Field label="Delay (minutes)" hint="Pushes expected arrival forward"><input className="input" inputMode="numeric" value={f.delay_minutes || ""} onChange={(e) => setF({ ...f, delay_minutes: e.target.value })} /></Field>}
          <Field label="Details" required><textarea className="input" rows={2} value={f.reason || ""} onChange={(e) => setF({ ...f, reason: e.target.value })} placeholder="e.g. Breakdown near Lonavala – mechanic called" /></Field>
        </div>
      </Modal>
      <Modal open={modal === "upload"} onClose={close} title="Upload trip document"
        footer={<Button loading={busy === "u"} disabled={!f.file} onClick={() => act("u", () => { const fd = new FormData(); fd.append("file", f.file); fd.append("doc_type", f.doc_type); fd.append("trip_id", id); if (f.ref) fd.append("external_ref", f.ref); return upload("/documents", fd); }, "Uploaded")}>Upload</Button>}>
        <div className="space-y-3">
          <Field label="Document type"><select className="input" value={f.doc_type} onChange={(e) => setF({ ...f, doc_type: e.target.value })}>
            {["WEIGHBRIDGE", "GR", "LOADING", "UNLOADING", "GATE_ENTRY", "GATE_EXIT", "TOLL_RECEIPT", "FUEL_RECEIPT", "OTHER"].map((x) => <option key={x} value={x}>{label(x)}</option>)}</select></Field>
          <Field label="Reference no."><input className="input" value={f.ref || ""} onChange={(e) => setF({ ...f, ref: e.target.value })} /></Field>
          <Field label="File" hint="PDF, JPEG, PNG or WebP up to 10 MB"><input type="file" accept="application/pdf,image/*" capture="environment" className="input" onChange={(e) => setF({ ...f, file: e.target.files?.[0] })} /></Field>
        </div>
      </Modal>
    </>
  );
}
