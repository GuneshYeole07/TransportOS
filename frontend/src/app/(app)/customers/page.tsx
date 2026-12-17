"use client";
import { useState } from "react";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr } from "@/lib/format";
import { Badge, Button, Card, DataTable, PageHeader } from "@/components/ui";
import { Can } from "@/components/session";
import { FormModal } from "@/components/form-modal";
import { CUSTOMER_FIELDS } from "./fields";

export default function Customers() {
  const { data, loading, reload } = useApi<any[]>("/customers");
  const [add, setAdd] = useState(false);
  return (
    <>
      <PageHeader title="Customers" subtitle="Billing terms, document requirements and payment history" actions={<Can perm="customers.write"><Button onClick={() => setAdd(true)}>Add customer</Button></Can>} />
      <Card pad={false}>
        <DataTable rows={data} loading={loading} search rowHref={(r) => `/customers/${r.id}`} searchKeys={["name", "code", "gstin", "contact_name"]}
          cols={[
            { key: "name", label: "Customer", render: (r) => <div><div className="font-medium">{r.name}</div><div className="text-2xs text-ink-500">{r.code} · {r.gstin || "Unregistered"}</div></div> },
            { key: "contact_name", label: "Contact", render: (r) => <div><div>{r.contact_name}</div><div className="text-2xs text-ink-500">{r.accounts_email}</div></div> },
            { key: "payment_terms_days", label: "Terms", render: (r) => `${r.payment_terms_days} days` },
            { key: "gst", label: "GST", render: (r) => r.reverse_charge ? <Badge tone="violet">RCM 5%</Badge> : `${Number(r.gst_rate)}%` },
            { key: "billing_requirements", label: "Required docs", render: (r) => <div className="flex gap-1">{r.billing_requirements.map((x: string) => <Badge key={x}>{x}</Badge>)}</div> },
            { key: "outstanding", label: "Outstanding", align: "right", render: (r) => inr(r.outstanding), sort: (r) => Number(r.outstanding) },
            { key: "reminders_enabled", label: "Reminders", render: (r) => r.reminders_enabled ? <Badge tone="green">On</Badge> : <Badge>Off</Badge> },
          ]} />
      </Card>
      <FormModal open={add} onClose={() => setAdd(false)} title="Add customer" fields={CUSTOMER_FIELDS} initial={{ state_code: "27", payment_terms_days: 30, gst_rate: "12", reminders_enabled: true }}
        onSubmit={(v) => post("/customers", { ...v, credit_limit: v.credit_limit || "0" }).then(reload)} />
    </>
  );
}
