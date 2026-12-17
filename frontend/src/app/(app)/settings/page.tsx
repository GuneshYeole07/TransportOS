"use client";
import { useState } from "react";
import { patch, post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { dmyhm, label } from "@/lib/format";
import { Badge, Button, Card, DataTable, KV, PageHeader, Tabs, useAction } from "@/components/ui";
import { useSession } from "@/components/session";
import { FormModal } from "@/components/form-modal";

export default function Settings() {
  const { can } = useSession();
  const [tab, setTab] = useState("company");
  const { data: co, reload } = useApi<any>("/company");
  const { data: users, reload: ru } = useApi<any[]>(can("users.manage") && tab === "users" ? "/users" : null, [tab]);
  const { data: roles } = useApi<any>(can("users.manage") && (tab === "roles" || tab === "users") ? "/roles" : null, [tab]);
  const { data: audit } = useApi<any[]>(can("audit.view") && tab === "audit" ? "/audit?financial=true" : null, [tab]);
  const { data: plans } = useApi<any[]>(tab === "plan" ? "/plans" : null, [tab]);
  const { data: drivers } = useApi<any[]>(tab === "users" && can("drivers.read") ? "/drivers" : null, [tab]);
  const { data: customers } = useApi<any[]>(tab === "users" && can("customers.read") ? "/customers" : null, [tab]);
  const [m, setM] = useState<string | null>(null);
  const { run } = useAction();
  if (!co) return null;
  const tabs = [{ id: "company", label: "Company" }, ...(can("users.manage") ? [{ id: "users", label: "Users" }, { id: "roles", label: "Roles & permissions" }] : []),
    { id: "plan", label: "Plan & entitlements" }, ...(can("audit.view") ? [{ id: "audit", label: "Financial audit trail" }] : [])];
  return (
    <>
      <PageHeader title="Settings" subtitle={co.name} />
      <Tabs value={tab} onChange={setTab} tabs={tabs} />
      {tab === "company" && <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Company profile" actions={can("settings.manage") && <Button size="sm" variant="secondary" onClick={() => setM("co")}>Edit</Button>}>
          <KV items={[["Legal name", co.name], ["Code", co.code], ["GSTIN", co.gstin], ["PAN", co.pan], ["GST state", co.state_code], ["Phone", co.phone], ["Email", co.email], ["Address", co.address]]} /></Card>
        <Card title="Bank details (printed on invoices & reminders)"><KV items={[["Bank", co.bank_name], ["Account", co.bank_account], ["IFSC", co.bank_ifsc], ["UPI", co.upi_id]]} /></Card>
        <Card title="Branches" pad={false} actions={can("settings.manage") && <Button size="sm" variant="secondary" onClick={() => setM("br")}>Add branch</Button>}>
          <table className="tbl w-full"><thead><tr><th>Branch</th><th>Code</th><th>City</th></tr></thead><tbody>{co.branches.map((b: any) => <tr key={b.id}><td>{b.name}</td><td>{b.code}</td><td>{b.city}</td></tr>)}</tbody></table></Card>
      </div>}
      {tab === "users" && <Card pad={false} actions={<Button size="sm" onClick={() => setM("user")}>Invite user</Button>} title="Users">
        <DataTable rows={users} search cols={[{ key: "full_name", label: "Name", render: (u) => <div><div className="font-medium">{u.full_name}</div><div className="text-2xs text-ink-500">{u.email}</div></div> },
          { key: "role_name", label: "Role", render: (u) => <select className="input w-auto py-1 text-xs" value={u.role_code} onChange={(e) => run("r", () => patch(`/users/${u.id}`, { role_code: e.target.value }).then(ru), "Role updated")}>
            {roles?.roles.filter((r: any) => r.code !== "super_admin").map((r: any) => <option key={r.code} value={r.code}>{r.name}</option>)}</select> },
          { key: "last_login_at", label: "Last login", render: (u) => dmyhm(u.last_login_at) },
          { key: "is_active", label: "Status", render: (u) => <button onClick={() => run("a", () => patch(`/users/${u.id}`, { is_active: !u.is_active }).then(ru), u.is_active ? "Deactivated – sessions revoked" : "Activated")}><Badge tone={u.is_active ? "green" : "gray"}>{u.is_active ? "Active" : "Inactive"}</Badge></button> }]} />
      </Card>}
      {tab === "roles" && roles && <Card pad={false} title="Permission matrix" subtitle="Enforced on every API call, not just by hiding menus">
        <div className="overflow-x-auto"><table className="tbl w-full text-xs"><thead><tr><th>Permission</th>{roles.roles.map((r: any) => <th key={r.code} className="text-center">{r.name}</th>)}</tr></thead>
          <tbody>{Object.entries(roles.permissions).map(([code, desc]: any) => <tr key={code}><td><div className="font-mono text-2xs">{code}</div><div className="text-2xs text-ink-500">{desc}</div></td>
            {roles.roles.map((r: any) => <td key={r.code} className="text-center">{r.permissions.includes(code) ? <span className="text-emerald-700">●</span> : <span className="text-ink-200">·</span>}</td>)}</tr>)}</tbody></table></div></Card>}
      {tab === "plan" && <div className="grid gap-4 md:grid-cols-3">{plans?.map((p) => (
        <Card key={p.id} title={<span className="flex items-center gap-2">{p.name}{co.plan?.id === p.id && <Badge tone="blue">Current</Badge>}</span>} subtitle={`${label(p.pricing_model)} · ${label(p.deployment)}`}>
          <ul className="space-y-1 text-sm">{p.entitlements.map((e: any) => <li key={e.id} className="flex justify-between"><span>{label(e.feature)}</span><span>{e.limit_value !== null ? e.limit_value : e.enabled ? "✓" : "—"}</span></li>)}</ul>
        </Card>))}</div>}
      {tab === "audit" && <Card pad={false} title="Financial audit trail" subtitle="Append-only: the database rejects updates and deletes on this log">
        <DataTable rows={audit} search cols={[{ key: "created_at", label: "When", render: (a) => dmyhm(a.created_at) }, { key: "actor_label", label: "Who" }, { key: "entity_type", label: "Entity" },
          { key: "action", label: "Action" }, { key: "after", label: "Detail", render: (a) => <code className="line-clamp-2 text-2xs text-ink-600">{JSON.stringify(a.after)}</code> }, { key: "ip", label: "IP" }]} /></Card>}
      <FormModal open={m === "co"} onClose={() => setM(null)} title="Edit company" initial={co}
        fields={["name", "gstin", "pan", "state_code", "phone", "email", "address", "bank_name", "bank_account", "bank_ifsc", "upi_id"].map((k) => ({ key: k, label: label(k), full: k === "address" }))}
        onSubmit={(v) => patch("/company", v).then(reload)} />
      <FormModal open={m === "br"} onClose={() => setM(null)} title="Add branch" fields={[{ key: "name", label: "Name", required: true }, { key: "code", label: "Code", required: true }, { key: "city", label: "City" }, { key: "address", label: "Address", full: true }]}
        onSubmit={(v) => post("/branches", v).then(reload)} />
      <FormModal open={m === "user"} onClose={() => setM(null)} title="Invite user" submitLabel="Create user"
        fields={[{ key: "full_name", label: "Full name", required: true }, { key: "email", label: "Email", required: true }, { key: "phone", label: "Phone" },
          { key: "role_code", label: "Role", type: "select", required: true, options: (roles?.roles || []).filter((r: any) => r.code !== "super_admin").map((r: any) => [r.code, r.name]) },
          { key: "branch_id", label: "Branch (branch managers)", type: "select", options: co.branches.map((b: any) => [b.id, b.name]) },
          { key: "driver_id", label: "Linked driver (driver role)", type: "select", options: (drivers || []).map((d: any) => [d.id, d.full_name]) },
          { key: "customer_id", label: "Linked customer (customer role)", type: "select", options: (customers || []).map((c: any) => [c.id, c.name]) },
          { key: "password", label: "Temporary password", required: true, hint: "Min. 10 characters" }]}
        onSubmit={(v) => post("/users", v).then(ru)} />
    </>
  );
}
