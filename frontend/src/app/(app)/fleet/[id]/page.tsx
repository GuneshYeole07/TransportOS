"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { patch, post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr, dmy, label } from "@/lib/format";
import { Badge, Button, Card, KV, PageHeader, Stat, useAction, Empty } from "@/components/ui";
import { Can } from "@/components/session";
import { FormModal } from "@/components/form-modal";
import { VEHICLE_FIELDS } from "../fields";

export default function VehicleDetail() {
  const { id } = useParams<{ id: string }>();
  const { data: v, reload } = useApi<any>(`/vehicles/${id}`);
  const [edit, setEdit] = useState(false);
  const [maint, setMaint] = useState(false);
  const { busy, run } = useAction();
  if (!v) return null;
  const oc = v.operating_costs;
  return (
    <>
      <PageHeader title={<span className="font-mono">{v.registration_no}</span>} subtitle={`${v.make_model || ""} · ${v.vehicle_type} · ${Number(v.capacity_tonnes)} t · ${v.ownership.toLowerCase()}`}
        crumbs={[{ label: "Fleet", href: "/fleet" }]}
        actions={<><Badge status={v.availability} className="text-xs" /><Can perm="fleet.write">
          {v.availability === "AVAILABLE" && <Button variant="secondary" onClick={() => run("m", () => patch(`/vehicles/${id}`, { availability: "MAINTENANCE" }).then(reload), "Moved to workshop")}>Send to workshop</Button>}
          {v.availability === "MAINTENANCE" && <Button variant="secondary" onClick={() => run("m", () => patch(`/vehicles/${id}`, { availability: "AVAILABLE" }).then(reload), "Back in service")}>Back in service</Button>}
          <Button variant="secondary" onClick={() => setMaint(true)}>Log maintenance</Button><Button onClick={() => setEdit(true)}>Edit</Button>
          {!v.archived && v.availability !== "ON_TRIP" && <Button variant="ghost" loading={busy === "a"} onClick={() => confirm("Archive this vehicle?") && run("a", () => post(`/vehicles/${id}/archive`).then(reload), "Archived")}>Archive</Button>}</Can></>} />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Revenue (delivered trips)" value={inr(oc.revenue, { compact: true })} />
        <Stat label="Operating cost" value={inr(oc.total, { compact: true })} />
        <Stat label="Km on trips" value={Number(oc.km).toLocaleString("en-IN")} />
        <Stat label="Cost / km" value={oc.cost_per_km ? `₹${oc.cost_per_km}` : "—"} />
        <Stat label="Odometer" value={`${Number(v.odometer_km).toLocaleString("en-IN")} km`} />
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Registration & compliance" className="lg:col-span-2">
          <KV cols={4} items={[["RC number", v.rc_number], ["Chassis", v.chassis_no], ["Registered", dmy(v.registration_date)], ["Owner", v.owner_name],
            ["Insurance", dmy(v.insurance_expiry)], ["Fitness", dmy(v.fitness_expiry)], ["Permit", dmy(v.permit_expiry)], ["PUC", dmy(v.puc_expiry)], ["Expected km/L", v.expected_kmpl]]} />
          {v.expiry_alerts.length > 0 && <div className="mt-3 flex flex-wrap gap-2">{v.expiry_alerts.map((a: any) => <Badge key={a.document} tone={a.days_left < 8 ? "red" : "amber"}>{a.document}: {a.days_left < 0 ? `expired ${-a.days_left} days ago` : `expires in ${a.days_left} days`}</Badge>)}</div>}
        </Card>
        <Card title="Operating cost breakdown">
          <dl className="space-y-1.5 text-sm">{Object.entries(oc.by_category).map(([k, val]: any) => <div key={k} className="flex justify-between"><dt>{label(k)}</dt><dd className="num">{inr(val)}</dd></div>)}
            <div className="flex justify-between"><dt>Maintenance</dt><dd className="num">{inr(oc.maintenance)}</dd></div>
            <div className="flex justify-between border-t border-ink-200 pt-1.5 font-semibold"><dt>Total</dt><dd className="num">{inr(oc.total)}</dd></div></dl>
        </Card>
        <Card title="Maintenance history" className="lg:col-span-1" pad={false}>
          {v.maintenance.length === 0 ? <div className="p-4"><Empty>No records.</Empty></div> :
            <ul className="divide-y divide-ink-100">{v.maintenance.map((m: any) => <li key={m.id} className="px-4 py-2 text-sm"><div className="flex justify-between"><span className="font-medium">{label(m.kind)}</span><Badge status={m.status} /></div>
              <div className="text-xs text-ink-500">{m.description} · {dmy(m.completed_date || m.scheduled_date)} · {inr(m.cost)}</div></li>)}</ul>}
        </Card>
        <Card title="Trip history" className="lg:col-span-2" pad={false}>
          <table className="tbl w-full"><thead><tr><th>Trip</th><th>Route</th><th>Dispatched</th><th className="text-right">Freight</th><th>Status</th></tr></thead><tbody>
            {v.trips.map((t: any) => <tr key={t.id}><td><Link href={`/trips/${t.id}`} className="text-navy-700">{t.trip_no}</Link></td><td>{t.route}</td><td>{dmy(t.dispatched_at)}</td><td className="num text-right">{inr(t.freight)}</td><td><Badge status={t.status} /></td></tr>)}</tbody></table>
        </Card>
      </div>
      <FormModal open={edit} onClose={() => setEdit(false)} title="Edit vehicle" fields={VEHICLE_FIELDS} initial={v} onSubmit={(x) => patch(`/vehicles/${id}`, x).then(reload)} />
      <FormModal open={maint} onClose={() => setMaint(false)} title="Log maintenance" initial={{ kind: "SERVICE", status: "SCHEDULED" }}
        fields={[{ key: "kind", label: "Type", type: "select", required: true, options: [["SERVICE", "Service"], ["TYRE", "Tyres"], ["REPAIR", "Repair"], ["BATTERY", "Battery"]] },
          { key: "status", label: "Status", type: "select", required: true, options: [["SCHEDULED", "Scheduled"], ["DONE", "Done"]] }, { key: "description", label: "Description", full: true },
          { key: "scheduled_date", label: "Scheduled date", type: "date" }, { key: "completed_date", label: "Completed date", type: "date" },
          { key: "cost", label: "Cost (₹)", type: "number" }, { key: "vendor", label: "Workshop" }, { key: "odometer_km", label: "Odometer", type: "number" }]}
        onSubmit={(x) => post(`/vehicles/${id}/maintenance`, { ...x, cost: x.cost ?? 0 }).then(reload)} />
    </>
  );
}
