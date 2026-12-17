"use client";
import Link from "next/link";
import { useState } from "react";
import { useApi } from "@/lib/hooks";
import { dmyhm, label } from "@/lib/format";
import { Badge, Card, Modal, PageHeader } from "@/components/ui";
import { TripPlanner } from "@/components/trip-planner";

const COLS = [["To plan", ["PLANNED"]], ["Ready to dispatch", ["VEHICLE_ASSIGNED"]], ["On the road", ["DISPATCHED", "IN_TRANSIT", "AT_CHECKPOINT"]], ["Arrived", ["ARRIVED"]]] as const;

export default function Dispatch() {
  const { data: trips } = useApi<any[]>("/trips?status=PLANNED,VEHICLE_ASSIGNED,DISPATCHED,IN_TRANSIT,AT_CHECKPOINT,ARRIVED");
  const { data: orders } = useApi<any[]>("/orders?status=CONFIRMED");
  const { data: vehicles } = useApi<any[]>("/vehicles");
  const { data: drivers } = useApi<any[]>("/drivers");
  const [plan, setPlan] = useState<any>(null);
  return (
    <>
      <PageHeader title="Dispatch board" subtitle="Confirmed orders waiting for trucks, and every live movement" />
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_300px]">
        <div className="grid gap-3 md:grid-cols-2 2xl:grid-cols-5">
          <Card title={`Confirmed orders (${orders?.length ?? 0})`} pad={false} className="2xl:col-span-1">
            <ul className="divide-y divide-ink-100">{orders?.map((o) => (
              <li key={o.id} className="px-3 py-2.5 text-sm">
                <Link href={`/orders/${o.id}`} className="font-medium text-navy-800">{o.order_no.split("/").pop()} · {o.customer_name}</Link>
                <div className="text-xs text-ink-500">{o.pickup_city} → {o.delivery_city} · {Number(o.weight_kg) / 1000} t</div>
                <button onClick={() => setPlan(o)} className="mt-1 text-xs font-medium text-navy-700 hover:underline">Plan trip →</button></li>))}
              {orders?.length === 0 && <li className="p-3 text-xs text-ink-500">No unplanned orders.</li>}</ul>
          </Card>
          {COLS.map(([title, sts]) => {
            const list = (trips || []).filter((t) => (sts as readonly string[]).includes(t.status));
            return <Card key={title} title={`${title} (${list.length})`} pad={false}>
              <ul className="divide-y divide-ink-100">{list.map((t) => (
                <li key={t.id}><Link href={`/trips/${t.id}`} className="block px-3 py-2.5 text-sm hover:bg-ink-50">
                  <div className="flex items-center justify-between gap-2"><span className="font-medium">{t.trip_no.split("/").pop()}</span>{t.is_delayed ? <Badge tone="red">Delayed</Badge> : <Badge status={t.status} />}</div>
                  <div className="text-xs text-ink-600">{t.origin} → {t.destination}</div>
                  <div className="text-2xs text-ink-500"><span className="font-mono">{t.vehicle_no || "No vehicle"}</span> · {t.driver_name || "No driver"}</div>
                  {t.expected_arrival && <div className="text-2xs text-ink-400">ETA {dmyhm(t.expected_arrival)}</div>}</Link></li>))}
                {list.length === 0 && <li className="p-3 text-xs text-ink-500">Empty</li>}</ul></Card>;
          })}
        </div>
        <div className="space-y-4">
          <Card title="Vehicles" pad={false}><ul className="max-h-[360px] divide-y divide-ink-100 overflow-y-auto">{vehicles?.map((v) => (
            <li key={v.id} className="flex items-center justify-between px-3 py-2 text-sm"><Link href={`/fleet/${v.id}`} className="font-mono text-xs">{v.registration_no}</Link><Badge status={v.availability} /></li>))}</ul></Card>
          <Card title="Drivers" pad={false}><ul className="max-h-[360px] divide-y divide-ink-100 overflow-y-auto">{drivers?.map((d) => (
            <li key={d.id} className="flex items-center justify-between px-3 py-2 text-sm"><Link href={`/drivers/${d.id}`}>{d.full_name}</Link>
              {d.licence_days_left !== null && d.licence_days_left < 0 ? <Badge tone="red">Licence expired</Badge> : <Badge status={d.status} />}</li>))}</ul></Card>
        </div>
      </div>
      <Modal open={!!plan} onClose={() => setPlan(null)} title={plan ? `Plan trip · ${plan.order_no}` : ""} wide>
        {plan && <TripPlanner order={plan} onDone={(t) => { window.location.href = `/trips/${t.id}`; }} />}
      </Modal>
    </>
  );
}
