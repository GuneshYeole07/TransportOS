"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr, todayISO } from "@/lib/format";
import { Button, Card, Field, PageHeader, useAction } from "@/components/ui";

export default function NewOrder() {
  const router = useRouter();
  const { data: customers } = useApi<any[]>("/customers");
  const { busy, run } = useAction();
  const [f, setF] = useState<any>({ rate_type: "FIXED", status: "CONFIRMED", expected_pickup: todayISO(), weight_kg: "", rate: "" });
  const set = (k: string) => (e: any) => setF({ ...f, [k]: e.target.value });
  const freight = f.rate_type === "PER_TONNE" ? (Number(f.rate) * Number(f.weight_kg || 0)) / 1000 : f.rate_type === "PER_KM" ? Number(f.rate) * Number(f.distance_km || 0) : Number(f.rate || 0);
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    run("save", async () => {
      const o = await post("/orders", { ...f, distance_km: f.distance_km ? Number(f.distance_km) : null, packages: f.packages ? Number(f.packages) : null,
        weight_kg: f.weight_kg || "0", rate: f.rate || "0", expected_delivery: f.expected_delivery || null });
      router.push(`/orders/${o.id}`);
    }, "Order created");
  };
  return (
    <form onSubmit={submit}>
      <PageHeader title="New transport order" crumbs={[{ label: "Orders", href: "/orders" }]}
        actions={<><Button type="button" variant="secondary" onClick={() => router.back()}>Cancel</Button><Button loading={busy === "save"}>Save order</Button></>} />
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Customer & commercial terms" className="lg:col-span-2">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Customer" required><select className="input" required value={f.customer_id || ""} onChange={set("customer_id")}>
              <option value="">Select…</option>{customers?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
            <Field label="Customer PO / reference"><input className="input" value={f.customer_ref || ""} onChange={set("customer_ref")} placeholder="PO/2612/4471" /></Field>
            <Field label="Consignor"><input className="input" value={f.consignor_name || ""} onChange={set("consignor_name")} /></Field>
            <Field label="Consignee"><input className="input" value={f.consignee_name || ""} onChange={set("consignee_name")} /></Field>
            <Field label="Pickup address" required><input className="input" required value={f.pickup_address || ""} onChange={set("pickup_address")} /></Field>
            <Field label="Pickup city" required><input className="input" required value={f.pickup_city || ""} onChange={set("pickup_city")} placeholder="Pune" /></Field>
            <Field label="Delivery address" required><input className="input" required value={f.delivery_address || ""} onChange={set("delivery_address")} /></Field>
            <Field label="Delivery city" required><input className="input" required value={f.delivery_city || ""} onChange={set("delivery_city")} placeholder="Mumbai" /></Field>
            <Field label="Goods description" required><input className="input" required value={f.goods_description || ""} onChange={set("goods_description")} /></Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="Packages"><input className="input" inputMode="numeric" value={f.packages || ""} onChange={set("packages")} /></Field>
              <Field label="Weight (kg)"><input className="input" inputMode="decimal" value={f.weight_kg} onChange={set("weight_kg")} /></Field>
            </div>
            <Field label="Vehicle type required"><input className="input" value={f.vehicle_type_required || ""} onChange={set("vehicle_type_required")} placeholder="32 ft container" /></Field>
            <Field label="Distance (km)"><input className="input" inputMode="numeric" value={f.distance_km || ""} onChange={set("distance_km")} /></Field>
          </div>
        </Card>
        <div className="space-y-4">
          <Card title="Freight">
            <div className="space-y-3">
              <Field label="Rate type"><select className="input" value={f.rate_type} onChange={set("rate_type")}>
                <option value="FIXED">Fixed per trip</option><option value="PER_TONNE">Per tonne</option><option value="PER_KM">Per km</option></select></Field>
              <Field label={f.rate_type === "FIXED" ? "Agreed freight (₹)" : f.rate_type === "PER_TONNE" ? "Rate per tonne (₹)" : "Rate per km (₹)"} required>
                <input className="input" inputMode="decimal" required value={f.rate} onChange={set("rate")} /></Field>
              <div className="rounded-md bg-ink-50 px-3 py-2"><div className="label">Freight amount</div><div className="num text-lg font-semibold">{inr(freight)}</div><div className="text-2xs text-ink-500">GST is applied at invoicing per customer setup</div></div>
            </div>
          </Card>
          <Card title="Schedule">
            <div className="space-y-3">
              <Field label="Expected pickup"><input type="date" className="input" value={f.expected_pickup} onChange={set("expected_pickup")} /></Field>
              <Field label="Expected delivery"><input type="date" className="input" value={f.expected_delivery || ""} onChange={set("expected_delivery")} /></Field>
              <Field label="Save as"><select className="input" value={f.status} onChange={set("status")}><option value="CONFIRMED">Confirmed (ready to plan)</option><option value="DRAFT">Draft</option></select></Field>
            </div>
          </Card>
        </div>
      </div>
    </form>
  );
}
