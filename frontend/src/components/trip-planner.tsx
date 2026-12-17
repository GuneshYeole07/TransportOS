"use client";
import { useState } from "react";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr } from "@/lib/format";
import { Button, Field, Alert, useAction } from "./ui";

export function TripPlanner({ order, onDone }: { order: any; onDone: (t: any) => void }) {
  const { data: vehicles } = useApi<any[]>("/vehicles?availability=AVAILABLE");
  const { data: drivers } = useApi<any[]>("/drivers?status=AVAILABLE");
  const { busy, run } = useAction();
  const [f, setF] = useState<any>({ freight_amount: order.freight_amount, vehicle_hire_cost: "0" });
  const v = vehicles?.find((x) => x.id === f.vehicle_id);
  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Vehicle" hint="Only available vehicles are listed"><select className="input" value={f.vehicle_id || ""} onChange={(e) => setF({ ...f, vehicle_id: e.target.value })}>
          <option value="">Assign later</option>{vehicles?.map((x) => <option key={x.id} value={x.id}>{x.registration_no} · {x.vehicle_type} · {x.capacity_tonnes} t · {x.ownership.toLowerCase()}</option>)}</select></Field>
        <Field label="Driver"><select className="input" value={f.driver_id || ""} onChange={(e) => setF({ ...f, driver_id: e.target.value })}>
          <option value="">Assign later</option>{drivers?.filter((d) => d.licence_days_left === null || d.licence_days_left >= 0).map((x) => <option key={x.id} value={x.id}>{x.full_name} · {x.phone}</option>)}</select></Field>
        <Field label="Trip freight (₹)" hint="Defaults to order freight; split for multi-truck orders"><input className="input" value={f.freight_amount} onChange={(e) => setF({ ...f, freight_amount: e.target.value })} /></Field>
        {v && v.ownership !== "OWNED" && <Field label="Vehicle hire cost (₹)" hint="Payable to fleet owner; used in profitability"><input className="input" value={f.vehicle_hire_cost} onChange={(e) => setF({ ...f, vehicle_hire_cost: e.target.value })} /></Field>}
        <Field label="Planned start"><input type="datetime-local" className="input" value={f.planned_start || ""} onChange={(e) => setF({ ...f, planned_start: e.target.value })} /></Field>
        <Field label="Route"><input className="input" placeholder="Via NH48" value={f.route_description || ""} onChange={(e) => setF({ ...f, route_description: e.target.value })} /></Field>
      </div>
      {v && Number(order.weight_kg) / 1000 > Number(v.capacity_tonnes) && <Alert tone="amber">Load {Number(order.weight_kg) / 1000} t exceeds {v.registration_no}'s capacity of {v.capacity_tonnes} t.</Alert>}
      <div className="flex items-center justify-between border-t border-ink-100 pt-3">
        <span className="text-sm text-ink-600">Revenue on this trip: <b>{inr(f.freight_amount)}</b></span>
        <Button loading={busy === "t"} onClick={() => run("t", async () => {
          const t = await post("/trips", { order_id: order.id, vehicle_id: f.vehicle_id || null, driver_id: f.driver_id || null, freight_amount: f.freight_amount,
            vehicle_hire_cost: f.vehicle_hire_cost || "0", planned_start: f.planned_start ? new Date(f.planned_start).toISOString() : null, route_description: f.route_description });
          onDone(t);
        }, "Trip created")}>Create trip</Button>
      </div>
    </div>
  );
}
