"use client";
import Link from "next/link";
import { useApi } from "@/lib/hooks";
import { inr, dmy } from "@/lib/format";
import { Badge, Button, Card, DataTable, PageHeader } from "@/components/ui";
import { Can } from "@/components/session";

export default function Orders() {
  const { data, loading } = useApi<any[]>("/orders");
  return (
    <>
      <PageHeader title="Transport orders" subtitle="Customer bookings, from draft to completion"
        actions={<Can perm="orders.write"><Link href="/orders/new"><Button>New order</Button></Link></Can>} />
      <Card pad={false}>
        <DataTable rows={data} loading={loading} search rowHref={(r) => `/orders/${r.id}`}
          searchKeys={["order_no", "customer_name", "pickup_city", "delivery_city", "goods_description", "customer_ref"]}
          filters={[{ key: "status", label: "Status", options: ["DRAFT", "CONFIRMED", "ASSIGNED", "IN_TRANSIT", "DELIVERED", "COMPLETED", "CANCELLED"] }]}
          cols={[
            { key: "order_no", label: "Order", render: (r) => <span className="font-medium text-navy-800">{r.order_no}</span> },
            { key: "customer_name", label: "Customer" },
            { key: "lane", label: "Lane", render: (r) => `${r.pickup_city} → ${r.delivery_city}` },
            { key: "goods_description", label: "Goods", render: (r) => <span className="text-ink-600">{r.goods_description} · {Number(r.weight_kg).toLocaleString("en-IN")} kg</span> },
            { key: "expected_pickup", label: "Pickup", render: (r) => dmy(r.expected_pickup) },
            { key: "freight_amount", label: "Freight", align: "right", render: (r) => inr(r.freight_amount), sort: (r) => Number(r.freight_amount) },
            { key: "trips", label: "Trips", render: (r) => r.trips.map((t: any) => t.vehicle).filter(Boolean).join(", ") || "—" },
            { key: "status", label: "Status", render: (r) => <Badge status={r.status} /> },
          ]} />
      </Card>
    </>
  );
}
