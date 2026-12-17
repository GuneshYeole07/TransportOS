"use client";
import { useState } from "react";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr, dmy } from "@/lib/format";
import { Badge, Button, Card, DataTable, PageHeader } from "@/components/ui";
import { Can } from "@/components/session";
import { FormModal } from "@/components/form-modal";
import { DRIVER_FIELDS } from "./fields";



export default function Drivers() {
  const { data, loading, reload } = useApi<any[]>("/drivers");
  const [add, setAdd] = useState(false);
  return (
    <>
      <PageHeader title="Drivers" actions={<Can perm="drivers.write"><Button onClick={() => setAdd(true)}>Add driver</Button></Can>} />
      <Card pad={false}>
        <DataTable rows={data} loading={loading} search rowHref={(r) => `/drivers/${r.id}`} searchKeys={["full_name", "phone", "licence_no", "assigned_vehicle"]}
          filters={[{ key: "status", label: "Status", options: ["AVAILABLE", "ON_TRIP", "LEAVE", "INACTIVE"] }]}
          cols={[
            { key: "full_name", label: "Driver", render: (r) => <div><div className="font-medium">{r.full_name}</div><div className="text-2xs text-ink-500">{r.phone}</div></div> },
            { key: "licence_no", label: "Licence", render: (r) => <span className="font-mono text-xs">{r.licence_no}</span> },
            { key: "licence_expiry", label: "Licence expiry", render: (r) => <span className="flex items-center gap-2">{dmy(r.licence_expiry)}{r.licence_days_left !== null && r.licence_days_left <= 30 && <Badge tone={r.licence_days_left < 0 ? "red" : "amber"}>{r.licence_days_left < 0 ? "Expired" : `${r.licence_days_left}d`}</Badge>}</span> },
            { key: "emergency_contact_phone", label: "Emergency", render: (r) => r.emergency_contact_phone || "—" },
            { key: "open_advance", label: "Open advance", align: "right", render: (r) => Number(r.open_advance) ? inr(r.open_advance) : "—" },
            { key: "status", label: "Status", render: (r) => <Badge status={r.status} /> },
          ]} />
      </Card>
      <FormModal open={add} onClose={() => setAdd(false)} title="Add driver" fields={DRIVER_FIELDS} initial={{ licence_class: "HTV" }} onSubmit={(v) => post("/drivers", v).then(reload)} />
    </>
  );
}
