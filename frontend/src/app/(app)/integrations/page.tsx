"use client";
import { useState } from "react";
import { post, put } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { dmyhm } from "@/lib/format";
import { Alert, Badge, Button, Card, Field, Modal, PageHeader, useAction } from "@/components/ui";

export default function Integrations() {
  const { data, reload } = useApi<any[]>("/integrations");
  const [edit, setEdit] = useState<any>(null);
  const { busy, run } = useAction();
  return (
    <>
      <PageHeader title="Integrations" subtitle="Messaging, OCR, bank and telematics adapters" />
      <Alert tone="amber" title="Sandbox by default">Nothing is reported as delivered, tracked or paid unless a live provider confirms it. Secrets are never stored here — configure the name of a server-side environment variable or secret-manager key.</Alert>
      <div className="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-3">{data?.map((i) => (
        <Card key={i.kind} title={i.label} actions={<><Badge status={i.mode} />{!i.implemented && <Badge>Interface only</Badge>}</>}>
          <p className="text-sm text-ink-600">{i.note}</p>
          <dl className="mt-3 space-y-1 text-xs">
            <div className="flex justify-between"><dt className="text-ink-500">Provider</dt><dd>{i.provider}</dd></div>
            <div className="flex justify-between"><dt className="text-ink-500">Sender identity</dt><dd className="truncate pl-2">{i.sender_identity || "—"}</dd></div>
            <div className="flex justify-between"><dt className="text-ink-500">Secret reference</dt><dd>{i.secret_ref ? <span className="font-mono">{i.secret_ref} {i.secret_present ? "✓" : "(not set)"}</span> : "—"}</dd></div>
            {i.last_test_at && <div className="text-ink-500">Last test {dmyhm(i.last_test_at)}: {i.last_test_result}</div>}
          </dl>
          <div className="mt-3 flex gap-2">
            {["WHATSAPP", "EMAIL", "SMS", "GPS", "LLM"].includes(i.kind) && <Button size="sm" variant="secondary" onClick={() => setEdit({ ...i, settingsText: JSON.stringify(i.settings || {}, null, 2) })}>Configure</Button>}
            <Button size="sm" variant="ghost" loading={busy === i.kind} onClick={() => run(i.kind, async () => { const r = await post(`/integrations/${i.kind}/test`); reload(); return r; }, "Test complete")}>Test</Button>
          </div>
        </Card>))}</div>
      <Modal open={!!edit} onClose={() => setEdit(null)} title={edit ? `Configure ${edit.label}` : ""} wide
        footer={<Button loading={busy === "save"} onClick={() => run("save", async () => {
          let settings = {}; try { settings = JSON.parse(edit.settingsText || "{}"); } catch { throw new Error("Settings must be valid JSON"); }
          await put(`/integrations/${edit.kind}`, { provider: edit.provider, mode: edit.mode, enabled: true, sender_identity: edit.sender_identity, settings, secret_ref: edit.secret_ref || null }); setEdit(null); reload(); }, "Saved")}>Save</Button>}>
        {edit && <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Provider"><input className="input" value={edit.provider} onChange={(e) => setEdit({ ...edit, provider: e.target.value })} /></Field>
          <Field label="Mode" hint="LIVE requires the secret env var to exist on the server"><select className="input" value={edit.mode} onChange={(e) => setEdit({ ...edit, mode: e.target.value })}><option>SANDBOX</option><option>LIVE</option></select></Field>
          <Field label="Sender identity" hint="From address, WhatsApp number or DLT sender ID"><input className="input" value={edit.sender_identity || ""} onChange={(e) => setEdit({ ...edit, sender_identity: e.target.value })} /></Field>
          <Field label="Secret reference (env var name)" hint="e.g. TOS_WA_TOKEN — the value lives only on the server"><input className="input font-mono" value={edit.secret_ref || ""} onChange={(e) => setEdit({ ...edit, secret_ref: e.target.value.toUpperCase() })} /></Field>
          <Field label="Non-secret settings (JSON)" className="sm:col-span-2"><textarea className="input font-mono text-xs" rows={5} value={edit.settingsText} onChange={(e) => setEdit({ ...edit, settingsText: e.target.value })} /></Field>
        </div>}
      </Modal>
    </>
  );
}
