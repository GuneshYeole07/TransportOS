"use client";
import Link from "next/link";
import { useState } from "react";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { Badge, Button, Card, DataTable, PageHeader, Stat } from "@/components/ui";
import { Can } from "@/components/session";
import { FormModal } from "@/components/form-modal";
import { VEHICLE_FIELDS } from "./fields";

export default function Fleet() {
  const { data, loading, reload } = useApi<any[]>("/vehicles");
  const { data: maint } = useApi<any[]>("/maintenance?status=SCHEDULED");
  const [add, setAdd] = useState(false);
  const c = (s: string) => data?.filter((v) => v.availability === s).length ?? 0;
  return (
    <>
      <PageHeader title="Fleet" subtitle="Owned, attached and hired vehicles" actions={<Can perm="fleet.write"><Button onClick={() => setAdd(true)}>Add vehicle</Button></Can>} />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Total" value={data?.length ?? "—"} /><Stat label="Available" value={c("AVAILABLE")} tone="green" /><Stat label="On trip" value={c("ON_TRIP")} />
        <Stat label="In workshop" value={c("MAINTENANCE")} tone={c("MAINTENANCE") ? "amber" : undefined} />
        <Stat label="Docs expiring ≤30d" value={data?.filter((v) => v.expiry_alerts.length).length ?? "—"} tone="red" />
      </div>
      <Card pad={false}>
        <DataTable rows={data} loading={loading} search rowHref={(r) => `/fleet/${r.id}`} searchKeys={["registration_no", "vehicle_type", "make_model", "owner_name"]}
          filters={[{ key: "availability", label: "Availability", options: ["AVAILABLE", "ON_TRIP", "MAINTENANCE", "INACTIVE"] }, { key: "ownership", label: "Ownership", options: ["OWNED", "ATTACHED", "HIRED"] }]}
          cols={[
            { key: "registration_no", label: "Vehicle", render: (r) => <span className="font-mono text-sm font-medium">{r.registration_no}</span> },
            { key: "vehicle_type", label: "Type", render: (r) => <div><div>{r.vehicle_type}</div><div className="text-2xs text-ink-500">{r.make_model} · {r.category}</div></div> },
            { key: "capacity_tonnes", label: "Capacity", align: "right", render: (r) => `${Number(r.capacity_tonnes)} t` },
            { key: "ownership", label: "Ownership", render: (r) => <Badge tone={r.ownership === "OWNED" ? "blue" : "gray"}>{r.ownership.toLowerCase()}</Badge> },
            { key: "odometer_km", label: "Odometer", align: "right", render: (r) => `${Number(r.odometer_km).toLocaleString("en-IN")} km` },
            { key: "expiry_alerts", label: "Compliance", render: (r) => r.expiry_alerts.length ? <div className="flex flex-wrap gap-1">{r.expiry_alerts.map((a: any) => <Badge key={a.document} tone={a.days_left < 8 ? "red" : "amber"}>{a.document} {a.days_left < 0 ? "expired" : `${a.days_left}d`}</Badge>)}</div> : <Badge tone="green">OK</Badge> },
            { key: "availability", label: "Status", render: (r) => <Badge status={r.availability} /> },
          ]} />
      </Card>
      {maint && maint.length > 0 && <Card title="Scheduled maintenance" className="mt-4" pad={false}>
        <table className="tbl w-full"><thead><tr><th>Vehicle</th><th>Work</th><th>Scheduled</th><th className="text-right">Est. cost</th></tr></thead><tbody>
          {maint.map((m) => <tr key={m.id}><td><Link href={`/fleet/${m.vehicle_id}`} className="font-mono text-xs">{m.vehicle}</Link></td><td>{m.kind} · {m.description}</td><td>{m.scheduled_date}</td><td className="num text-right">₹{Number(m.cost).toLocaleString("en-IN")}</td></tr>)}</tbody></table>
      </Card>}
      <FormModal open={add} onClose={() => setAdd(false)} title="Add vehicle" fields={VEHICLE_FIELDS} initial={{ category: "HCV", ownership: "OWNED", vehicle_type: "Open Body", expected_kmpl: "4" }}
        onSubmit={(v) => post("/vehicles", v).then(reload)} />
    </>
  );
}
