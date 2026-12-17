"use client";
import { useEffect, useState } from "react";
import { useApi } from "@/lib/hooks";
import { qs } from "@/lib/api";
import { inr, dmyhm } from "@/lib/format";
import { Badge, Card, DataTable, PageHeader, Tabs } from "@/components/ui";

export default function Trips() {
  const [tab, setTab] = useState("all");
  useEffect(() => {
    const p = new URLSearchParams(window.location.search);
    if (p.get("active")) setTab("active"); if (p.get("delayed")) setTab("delayed");
  }, []);
  const { data, loading } = useApi<any[]>(`/trips${qs({ active: tab === "active", delayed: tab === "delayed", uninvoiced: tab === "uninvoiced" })}`, [tab]);
  return (
    <>
      <PageHeader title="Trips" subtitle="Every movement, from planning to proof of delivery" />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "all", label: "All trips" }, { id: "active", label: "Active" }, { id: "delayed", label: "Delayed" }, { id: "uninvoiced", label: "Delivered, not invoiced" }]} />
      <Card pad={false}>
        <DataTable rows={data} loading={loading} search rowHref={(r) => `/trips/${r.id}`}
          searchKeys={["trip_no", "lr_number", "customer_name", "vehicle_no", "driver_name", "origin", "destination"]}
          filters={[{ key: "status", label: "Status", options: ["PLANNED", "VEHICLE_ASSIGNED", "DISPATCHED", "IN_TRANSIT", "AT_CHECKPOINT", "ARRIVED", "DELIVERED", "COMPLETED", "CANCELLED"] },
                    { key: "pod_status", label: "POD", options: ["PENDING", "SUBMITTED", "APPROVED", "RESUBMISSION_REQUIRED", "REJECTED"] }]}
          cols={[
            { key: "trip_no", label: "Trip", render: (r) => <div><div className="font-medium text-navy-800">{r.trip_no}</div><div className="text-2xs text-ink-500">{r.lr_number || "No LR yet"}</div></div> },
            { key: "customer_name", label: "Customer" },
            { key: "route", label: "Route", render: (r) => `${r.origin} → ${r.destination}` },
            { key: "vehicle_no", label: "Vehicle / driver", render: (r) => <div><div className="font-mono text-xs">{r.vehicle_no || "—"}</div><div className="text-2xs text-ink-500">{r.driver_name || "Unassigned"}</div></div> },
            { key: "dispatched_at", label: "Dispatched", render: (r) => dmyhm(r.dispatched_at) },
            { key: "freight_amount", label: "Freight", align: "right", render: (r) => inr(r.freight_amount), sort: (r) => Number(r.freight_amount) },
            { key: "status", label: "Status", render: (r) => <div className="flex flex-wrap gap-1"><Badge status={r.status} />{r.is_delayed && <Badge tone="red">Delayed</Badge>}</div> },
            { key: "pod_status", label: "POD", render: (r) => r.pod_status ? <Badge status={r.pod_status} /> : "—" },
            { key: "invoice", label: "Invoice", render: (r) => r.invoice ? <Badge status={r.invoice.status}>{r.invoice.invoice_no.split("/").pop()}</Badge> : "—" },
          ]} />
      </Card>
    </>
  );
}
