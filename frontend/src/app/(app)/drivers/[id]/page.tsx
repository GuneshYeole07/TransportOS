"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { patch, post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr, dmy, label, todayISO } from "@/lib/format";
import { Badge, Button, Card, KV, PageHeader, Stat, useAction } from "@/components/ui";
import { Can } from "@/components/session";
import { FormModal } from "@/components/form-modal";
import { DRIVER_FIELDS } from "../fields";

export default function DriverDetail() {
  const { id } = useParams<{ id: string }>();
  const { data: d, reload } = useApi<any>(`/drivers/${id}`);
  const [edit, setEdit] = useState(false);
  const [adv, setAdv] = useState(false);
  const { run } = useAction();
  if (!d) return null;
  const p = d.performance;
  return (
    <>
      <PageHeader title={d.full_name} subtitle={`${d.phone} · Licence ${d.licence_no} (${d.licence_class})`} crumbs={[{ label: "Drivers", href: "/drivers" }]}
        actions={<><Badge status={d.status} className="text-xs" /><Can perm="drivers.write">
          <Button variant="secondary" onClick={() => setAdv(true)}>Give advance</Button>
          {d.status === "AVAILABLE" && <Button variant="secondary" onClick={() => run("l", () => patch(`/drivers/${id}`, { status: "LEAVE" }).then(reload), "Marked on leave")}>Mark on leave</Button>}
          {d.status === "LEAVE" && <Button variant="secondary" onClick={() => run("l", () => patch(`/drivers/${id}`, { status: "AVAILABLE" }).then(reload), "Available")}>Mark available</Button>}
          <Button onClick={() => setEdit(true)}>Edit</Button></Can></>} />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Trips completed" value={p.trips_completed} /><Stat label="On-time arrival" value={p.on_time_pct !== null ? `${p.on_time_pct}%` : "—"} />
        <Stat label="Km driven" value={Number(p.km_driven).toLocaleString("en-IN")} /><Stat label="POD first-time approval" value={p.pod_first_time_approval_pct !== null ? `${p.pod_first_time_approval_pct}%` : "—"} />
        <Stat label="Open advance" value={inr(d.open_advance)} tone={Number(d.open_advance) ? "amber" : undefined} />
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Profile"><KV items={[["Licence expiry", <span key="l" className="flex gap-2">{dmy(d.licence_expiry)}{d.licence_days_left !== null && d.licence_days_left <= 30 && <Badge tone={d.licence_days_left < 0 ? "red" : "amber"}>{d.licence_days_left < 0 ? "Expired" : `${d.licence_days_left}d`}</Badge>}</span>],
          ["Assigned vehicle", d.assigned_vehicle], ["Emergency contact", `${d.emergency_contact_name || "—"} ${d.emergency_contact_phone || ""}`], ["Joined", dmy(d.joined_on)], ["Address", d.address], ["Alt phone", d.alt_phone]]} /></Card>
        <Card title="Advances & settlement" className="lg:col-span-2" pad={false}>
          <table className="tbl w-full"><thead><tr><th>Given on</th><th className="text-right">Amount</th><th className="text-right">Settled</th><th className="text-right">Returned</th><th>Status</th><th></th></tr></thead><tbody>
            {d.advances.map((a: any) => <tr key={a.id}><td>{dmy(a.given_on)}</td><td className="num text-right">{inr(a.amount)}</td><td className="num text-right">{inr(a.settled_amount)}</td><td className="num text-right">{inr(a.returned_amount)}</td><td><Badge status={a.status} /></td>
              <td className="text-right">{a.status === "OPEN" && <Can perm="expenses.approve"><Button size="sm" variant="secondary" onClick={() => { const r = prompt("Cash returned by driver (₹)", "0"); if (r !== null) run("s", async () => { const x = await post(`/advances/${a.id}/settle`, { returned_amount: r || "0" }); alert(`Expenses against advance: ₹${x.expenses_against_advance}\nDifference: ₹${x.difference}\n${x.note}`); reload(); }, "Settled"); }}>Settle</Button></Can>}</td></tr>)}
            {d.advances.length === 0 && <tr><td colSpan={6} className="text-center text-ink-500">No advances</td></tr>}</tbody></table>
        </Card>
        <Card title="Trip history" className="lg:col-span-2" pad={false}>
          <table className="tbl w-full"><thead><tr><th>Trip</th><th>Route</th><th>Vehicle</th><th>Dispatched</th><th>Status</th></tr></thead><tbody>
            {d.trips.map((t: any) => <tr key={t.id}><td><Link className="text-navy-700" href={`/trips/${t.id}`}>{t.trip_no}</Link></td><td>{t.route}</td><td className="font-mono text-xs">{t.vehicle}</td><td>{dmy(t.dispatched_at)}</td><td><Badge status={t.status} /></td></tr>)}</tbody></table>
        </Card>
        <Card title="Recent expenses" pad={false}>
          <ul className="divide-y divide-ink-100">{d.expenses.slice(0, 12).map((e: any) => <li key={e.id} className="flex justify-between px-4 py-2 text-sm"><span>{label(e.category)} <span className="text-xs text-ink-500">{dmy(e.expense_date)}</span></span><span className="flex items-center gap-2"><span className="num">{inr(e.amount)}</span><Badge status={e.status} /></span></li>)}</ul>
        </Card>
      </div>
      <FormModal open={edit} onClose={() => setEdit(false)} title="Edit driver" fields={DRIVER_FIELDS} initial={d} onSubmit={(x) => patch(`/drivers/${id}`, x).then(reload)} />
      <FormModal open={adv} onClose={() => setAdv(false)} title="Give advance" initial={{ given_on: todayISO(), mode: "CASH" }}
        fields={[{ key: "amount", label: "Amount (₹)", required: true }, { key: "given_on", label: "Date", type: "date", required: true },
          { key: "mode", label: "Mode", type: "select", required: true, options: [["CASH", "Cash"], ["UPI", "UPI"], ["BANK", "Bank"]] }]}
        onSubmit={(x) => post(`/drivers/${id}/advances`, x).then(reload)} />
    </>
  );
}
