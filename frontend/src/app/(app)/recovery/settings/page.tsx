"use client";
import { useEffect, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { post, put } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { label } from "@/lib/format";
import { Alert, Badge, Button, Card, Field, Modal, PageHeader, Tabs, useAction } from "@/components/ui";
import { useSession } from "@/components/session";

const STAGES = ["FRIENDLY", "UPCOMING", "DUE", "OVERDUE", "FOLLOW_UP", "ESCALATION", "RECOVERY"];
const CH = ["EMAIL", "WHATSAPP", "SMS", "IN_APP"];
const VARS = ["customer_name", "invoice_no", "amount_due", "invoice_total", "invoice_date", "due_date", "days_overdue", "payment_instructions", "portal_link", "documents_link", "company_name"];

function PolicyEditor({ p, templates, onSaved }: { p: any; templates: string[]; onSaved: () => void }) {
  const [v, setV] = useState<any>(null);
  const { can } = useSession();
  const { busy, run } = useAction();
  useEffect(() => setV({ ...p, rules: p.rules.map((r: any) => ({ ...r, channels: r.channels.split(",") })) }), [p]);
  if (!v) return null;
  const setRule = (i: number, k: string, val: any) => setV({ ...v, rules: v.rules.map((r: any, j: number) => (j === i ? { ...r, [k]: val } : r)) });
  const editable = can("collections.configure");
  return (
    <Card title={<span className="flex items-center gap-2">{v.name}{v.is_default && <Badge tone="blue">Default</Badge>}</span>} subtitle={v.customers.length ? `Assigned to: ${v.customers.join(", ")}` : "Used by all customers without a specific policy"}
      actions={editable && <Button loading={busy === "s"} onClick={() => run("s", async () => {
        const r = await put(`/reminder-policies/${p.id}`, { name: v.name, is_default: v.is_default, active: v.active, send_hour_ist: Number(v.send_hour_ist), skip_sundays: v.skip_sundays,
          rules: v.rules.map((r: any) => ({ offset_days: Number(r.offset_days), stage: r.stage, channels: r.channels, template_code: r.template_code, escalate_to_role: r.escalate_to_role || null, priority: r.priority, active: r.active })) });
        onSaved(); return r; }, "Policy saved – open invoices rescheduled")}>Save & reschedule</Button>}>
      <div className="mb-4 grid gap-3 sm:grid-cols-4">
        <Field label="Name"><input className="input" disabled={!editable} value={v.name} onChange={(e) => setV({ ...v, name: e.target.value })} /></Field>
        <Field label="Send at (IST hour)"><input className="input" disabled={!editable} value={v.send_hour_ist} onChange={(e) => setV({ ...v, send_hour_ist: e.target.value })} /></Field>
        <label className="flex items-center gap-2 pt-6 text-sm"><input type="checkbox" disabled={!editable} checked={v.skip_sundays} onChange={(e) => setV({ ...v, skip_sundays: e.target.checked })} />Skip Sundays</label>
        <label className="flex items-center gap-2 pt-6 text-sm"><input type="checkbox" disabled={!editable} checked={v.is_default} onChange={(e) => setV({ ...v, is_default: e.target.checked })} />Company default</label>
      </div>
      <div className="overflow-x-auto"><table className="tbl w-full min-w-[820px]"><thead><tr><th>When</th><th>Stage</th><th>Channels</th><th>Template</th><th>Escalate to</th><th>Priority</th><th>Active</th><th></th></tr></thead><tbody>
        {[...v.rules].map((r: any, i: number) => <tr key={i}>
          <td><div className="flex items-center gap-1"><input className="input w-20" disabled={!editable} value={r.offset_days} onChange={(e) => setRule(i, "offset_days", e.target.value)} />
            <span className="whitespace-nowrap text-xs text-ink-500">{Number(r.offset_days) < 0 ? "days before due" : Number(r.offset_days) === 0 ? "on due date" : "days overdue"}</span></div></td>
          <td><select className="input" disabled={!editable} value={r.stage} onChange={(e) => setRule(i, "stage", e.target.value)}>{STAGES.map((s) => <option key={s} value={s}>{label(s)}</option>)}</select></td>
          <td><div className="flex flex-wrap gap-2">{CH.map((c) => <label key={c} className="flex items-center gap-1 text-xs"><input type="checkbox" disabled={!editable} checked={r.channels.includes(c)} onChange={(e) => setRule(i, "channels", e.target.checked ? [...r.channels, c] : r.channels.filter((x: string) => x !== c))} />{c === "IN_APP" ? "In-app" : label(c)}</label>)}</div></td>
          <td><select className="input" disabled={!editable} value={r.template_code} onChange={(e) => setRule(i, "template_code", e.target.value)}>{templates.map((t) => <option key={t} value={t}>{label(t)}</option>)}</select></td>
          <td><select className="input" disabled={!editable} value={r.escalate_to_role || ""} onChange={(e) => setRule(i, "escalate_to_role", e.target.value)}><option value="">—</option><option value="accounts_manager">Accounts manager</option><option value="owner">Owner</option><option value="branch_manager">Branch manager</option></select></td>
          <td><select className="input" disabled={!editable} value={r.priority} onChange={(e) => setRule(i, "priority", e.target.value)}>{["NORMAL", "HIGH", "CRITICAL"].map((s) => <option key={s}>{s}</option>)}</select></td>
          <td><input type="checkbox" disabled={!editable} checked={r.active} onChange={(e) => setRule(i, "active", e.target.checked)} /></td>
          <td>{editable && <button onClick={() => setV({ ...v, rules: v.rules.filter((_: any, j: number) => j !== i) })} className="text-ink-400 hover:text-red-600" aria-label="Remove rule"><Trash2 className="h-4 w-4" /></button>}</td>
        </tr>)}</tbody></table></div>
      {editable && <Button size="sm" variant="ghost" className="mt-2" onClick={() => setV({ ...v, rules: [...v.rules, { offset_days: 45, stage: "RECOVERY", channels: ["EMAIL"], template_code: "recovery", priority: "HIGH", active: true }] })}><Plus className="h-4 w-4" />Add step</Button>}
    </Card>
  );
}

export default function ReminderSettings() {
  const { data: policies, reload } = useApi<any[]>("/reminder-policies");
  const { data: templates, reload: reloadT } = useApi<any[]>("/message-templates");
  const { data: invoices } = useApi<any[]>("/invoices?status=OVERDUE");
  const { can } = useSession();
  const [tab, setTab] = useState("policies");
  const [edit, setEdit] = useState<any>(null);
  const [preview, setPreview] = useState<any>(null);
  const { busy, run } = useAction();
  const codes = Array.from(new Set((templates || []).map((t) => t.code)));
  return (
    <>
      <PageHeader title="Reminder automation" subtitle="Schedules and message templates. Saving a policy reschedules every unsent reminder on open invoices." crumbs={[{ label: "Payment recovery", href: "/recovery" }]}
        actions={can("collections.configure") && tab === "policies" && <Button variant="secondary" onClick={() => run("np", () => post("/reminder-policies", { name: "Strict policy (key accounts)", is_default: false, rules: [
          { offset_days: -3, stage: "UPCOMING", channels: ["EMAIL", "WHATSAPP"], template_code: "upcoming" }, { offset_days: 0, stage: "DUE", channels: ["EMAIL", "WHATSAPP"], template_code: "due" },
          { offset_days: 3, stage: "OVERDUE", channels: ["EMAIL", "WHATSAPP"], template_code: "overdue" }, { offset_days: 10, stage: "ESCALATION", channels: ["EMAIL", "IN_APP"], template_code: "escalation", escalate_to_role: "accounts_manager", priority: "HIGH" }] }).then(reload), "Policy created")}>New policy</Button>} />
      <Alert tone="blue">Guards applied to every reminder: paid or cancelled invoices stop; disputed invoices are <b>held for review</b>; open payment promises pause overdue reminders; a customer is contacted at most once per invoice per day; customers can opt out.</Alert>
      <div className="mt-4"><Tabs value={tab} onChange={setTab} tabs={[{ id: "policies", label: "Schedules" }, { id: "templates", label: "Message templates" }]} /></div>
      {tab === "policies" && <div className="space-y-4">{policies?.map((p) => <PolicyEditor key={p.id} p={p} templates={codes} onSaved={reload} />)}</div>}
      {tab === "templates" && <Card pad={false}><table className="tbl w-full"><thead><tr><th>Template</th><th>Channel</th><th>Subject / body</th><th></th></tr></thead><tbody>
        {templates?.filter((t) => t.channel !== "IN_APP").map((t) => <tr key={t.id}><td className="font-medium">{label(t.code)}</td><td><Badge>{t.channel}</Badge></td><td className="max-w-xl"><div className="text-xs font-medium">{t.subject}</div><div className="line-clamp-2 text-xs text-ink-600">{t.body}</div></td>
          <td className="whitespace-nowrap text-right"><Button size="sm" variant="ghost" onClick={() => invoices?.[0] && run("pv", async () => setPreview(await post(`/message-templates/${t.id}/preview?invoice_id=${invoices[0].id}`)))}>Preview</Button>
            {can("collections.configure") && <Button size="sm" variant="secondary" onClick={() => setEdit({ ...t })}>Edit</Button>}</td></tr>)}</tbody></table></Card>}
      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit ? `${label(edit.code)} · ${edit.channel}` : ""} wide
        footer={<Button loading={busy === "t"} onClick={() => run("t", () => put(`/message-templates/${edit.id}`, { subject: edit.subject, body: edit.body, provider_template_name: edit.provider_template_name }).then(() => { setEdit(null); reloadT(); }), "Template saved")}>Save</Button>}>
        {edit && <div className="space-y-3">
          {edit.channel === "EMAIL" && <Field label="Subject"><input className="input" value={edit.subject || ""} onChange={(e) => setEdit({ ...edit, subject: e.target.value })} /></Field>}
          <Field label="Body" hint={<>Variables: {VARS.map((x) => <code key={x} className="mr-1 rounded bg-ink-100 px-1">{`{${x}}`}</code>)}</>}><textarea className="input font-mono text-xs" rows={8} value={edit.body} onChange={(e) => setEdit({ ...edit, body: e.target.value })} /></Field>
          {edit.channel === "WHATSAPP" && <Field label="Approved WhatsApp template name" hint="Business-initiated WhatsApp messages must use a Meta-approved template"><input className="input" value={edit.provider_template_name || ""} onChange={(e) => setEdit({ ...edit, provider_template_name: e.target.value })} /></Field>}
        </div>}
      </Modal>
      <Modal open={!!preview} onClose={() => setPreview(null)} title="Preview (using an overdue invoice)">
        {preview && <div className="space-y-2 text-sm">{preview.subject && <div className="font-medium">{preview.subject}</div>}<pre className="whitespace-pre-wrap rounded bg-ink-50 p-3 font-sans text-sm">{preview.body}</pre></div>}
      </Modal>
    </>
  );
}
