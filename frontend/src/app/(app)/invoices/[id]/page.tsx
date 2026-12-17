"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { CheckCircle2, XCircle, FileDown, ExternalLink } from "lucide-react";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr, dmy, dmyhm, label, todayISO, uuid } from "@/lib/format";
import { Alert, Badge, Button, Card, Empty, Field, KV, Modal, PageHeader, Tabs, useAction } from "@/components/ui";
import { Can, useSession } from "@/components/session";

const NEXT_LABEL: Record<string, string> = { READY_FOR_SUBMISSION: "Mark ready", SUBMITTED: "Mark submitted to customer", ACKNOWLEDGED: "Record acknowledgement",
  UNDER_VERIFICATION: "Customer verifying", APPROVED: "Customer approved", CANCELLED: "Cancel invoice" };

export default function InvoiceDetail() {
  const { id } = useParams<{ id: string }>();
  const { data: inv, reload } = useApi<any>(`/invoices/${id}`);
  const { can } = useSession();
  const { busy, run } = useAction();
  const [tab, setTab] = useState("collection");
  const [m, setM] = useState<string | null>(null);
  const [f, setF] = useState<any>({});
  if (!inv) return null;
  const close = () => { setM(null); setF({}); };
  const act = (k: string, fn: () => Promise<any>, ok: string) => run(k, async () => { await fn(); close(); reload(); }, ok);
  const r = inv.readiness;
  const pendingPay = inv.allocations.filter((a: any) => a.payment_verification === "PENDING");
  return (
    <>
      <PageHeader title={<span className="flex flex-wrap items-center gap-2">{inv.invoice_no}<Badge status={inv.status} />{inv.status !== inv.workflow_status && <Badge>{label(inv.workflow_status)}</Badge>}</span>}
        subtitle={<><Link className="hover:text-navy-700" href={`/customers/${inv.customer_id}`}>{inv.customer_name}</Link> · {dmy(inv.invoice_date)} · due {dmy(inv.due_date)}{inv.overdue_days > 0 && <span className="text-red-700"> · {inv.overdue_days} days overdue</span>}</>}
        crumbs={[{ label: "Invoices", href: "/invoices" }]}
        actions={<>
          <Can perm="invoices.write">
            {inv.allowed_actions.filter((a: string) => a !== "CANCELLED" && a !== "DOCUMENTATION_PENDING").map((a: string) => (
              <Button key={a} variant={a === "SUBMITTED" ? "primary" : "secondary"} disabled={a === "READY_FOR_SUBMISSION" && !r.ready}
                onClick={() => { setF({ to: a, mode: "EMAIL" }); setM("wf"); }}>{NEXT_LABEL[a] || label(a)}</Button>))}
            <Button variant="secondary" loading={busy === "pdf"} onClick={() => run("pdf", async () => { const d = await post(`/invoices/${id}/pdf`); reload(); window.open(d.url, "_blank"); }, "Invoice PDF generated")}><FileDown className="h-4 w-4" />{inv.pdf ? "Regenerate PDF" : "Generate PDF"}</Button>
          </Can>
          {inv.allowed_actions.includes("CANCELLED") && can("invoices.cancel") && <Button variant="ghost" onClick={() => { setF({ to: "CANCELLED" }); setM("wf"); }}>Cancel</Button>}
        </>} />
      {inv.status === "DISPUTED" && <div className="mb-4"><Alert tone="red" title="Under dispute">Automatic reminders are held until an accounts manager reviews the dispute.</Alert></div>}
      {pendingPay.length > 0 && <div className="mb-4"><Alert tone="amber" title="Payment awaiting verification">{pendingPay.map((a: any) => `${a.payment_no} (${inr(a.amount)})`).join(", ")} recorded but not yet verified against the bank. The balance changes only after verification.</Alert></div>}

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
        <div className="space-y-4">
          <Card title="Line items" pad={false}>
            <table className="tbl w-full"><thead><tr><th>Description</th><th>LR</th><th>Vehicle</th><th className="text-right">Amount</th></tr></thead><tbody>
              {inv.items.map((i: any) => <tr key={i.id}><td>{i.trip_id ? <Link className="text-navy-700" href={`/trips/${i.trip_id}`}>{i.description}</Link> : i.description}</td><td className="text-xs">{i.lr_number || "—"}</td><td className="font-mono text-xs">{i.vehicle_no || "—"}</td><td className="num text-right">{inr(i.amount, { decimals: true })}</td></tr>)}
            </tbody></table>
            <dl className="ml-auto max-w-sm space-y-1 p-4 text-sm">
              <div className="flex justify-between"><dt className="text-ink-600">Taxable value (SAC {inv.sac_code})</dt><dd className="num">{inr(inv.subtotal, { decimals: true })}</dd></div>
              {inv.reverse_charge ? <div className="flex justify-between text-ink-500"><dt>GST {inv.gst_rate}% under reverse charge</dt><dd>payable by recipient</dd></div> : Number(inv.igst) > 0 ?
                <div className="flex justify-between"><dt className="text-ink-600">IGST {Number(inv.gst_rate)}%</dt><dd className="num">{inr(inv.igst, { decimals: true })}</dd></div> : <>
                <div className="flex justify-between"><dt className="text-ink-600">CGST {Number(inv.gst_rate) / 2}%</dt><dd className="num">{inr(inv.cgst, { decimals: true })}</dd></div>
                <div className="flex justify-between"><dt className="text-ink-600">SGST {Number(inv.gst_rate) / 2}%</dt><dd className="num">{inr(inv.sgst, { decimals: true })}</dd></div></>}
              <div className="flex justify-between border-t border-ink-200 pt-1 font-semibold"><dt>Invoice total</dt><dd className="num">{inr(inv.total, { decimals: true })}</dd></div>
              <div className="flex justify-between text-emerald-700"><dt>Received (verified)</dt><dd className="num">− {inr(inv.paid, { decimals: true })}</dd></div>
              {Number(inv.deductions) > 0 && <div className="flex justify-between text-ink-600"><dt>Approved deductions</dt><dd className="num">− {inr(inv.deductions, { decimals: true })}</dd></div>}
              <div className="flex justify-between border-t border-ink-200 pt-1 text-base font-semibold"><dt>Balance due</dt><dd className="num">{inr(inv.balance, { decimals: true })}</dd></div>
            </dl>
          </Card>

          <Card pad={false}>
            <div className="px-4 pt-3"><Tabs value={tab} onChange={setTab} tabs={[{ id: "collection", label: `Reminders (${inv.reminders.length})` }, { id: "comms", label: `Messages (${inv.communications.length})` },
              { id: "responses", label: `Responses & promises` }, { id: "disputes", label: `Disputes & deductions` }, { id: "payments", label: `Payments (${inv.allocations.length})` }, { id: "history", label: "History" }]} /></div>
            <div className="px-4 pb-4">
              {tab === "collection" && <>
                <div className="mb-3 flex flex-wrap gap-2"><Can perm="collections.manage"><Button size="sm" onClick={() => { setF({ channels: ["EMAIL", "WHATSAPP"] }); setM("remind"); }}>Send reminder now</Button>
                  <Button size="sm" variant="secondary" onClick={() => { setF({ response_type: "PAYMENT_PROMISED", channel: "PHONE" }); setM("resp"); }}>Log customer response</Button></Can>
                  <Link href="/recovery/settings" className="self-center text-xs text-navy-700 hover:underline">Reminder schedule settings →</Link></div>
                {inv.reminders.length === 0 ? <Empty>No reminders. They are scheduled automatically once the invoice is submitted.</Empty> :
                  <table className="tbl w-full"><thead><tr><th>Scheduled</th><th>Stage</th><th>Channels</th><th>Status</th><th>Reason</th></tr></thead><tbody>
                    {inv.reminders.map((x: any) => <tr key={x.id}><td>{dmy(x.scheduled_for)}</td><td>{label(x.stage)}{x.offset_days !== null && <span className="text-2xs text-ink-500"> ({x.offset_days > 0 ? "+" : ""}{x.offset_days}d)</span>}</td>
                      <td className="text-xs">{x.channels.replace(/,/g, ", ")}</td><td><Badge status={x.status} /></td><td className="text-xs text-ink-600">{x.status_reason || "—"}</td></tr>)}</tbody></table>}
              </>}
              {tab === "comms" && (inv.communications.length === 0 ? <Empty>No messages sent.</Empty> :
                <ul className="space-y-2">{inv.communications.map((c: any) => <li key={c.id} className="rounded border border-ink-200 p-3 text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2"><span className="font-medium">{c.channel} → {c.recipient || "no recipient"}</span><span className="flex gap-1"><Badge status={c.mode} /><Badge status={c.delivery_status} /></span></div>
                  {c.subject && <div className="mt-1 text-xs font-medium">{c.subject}</div>}<p className="mt-1 whitespace-pre-line text-xs text-ink-600">{c.body}</p>
                  <div className="mt-1 text-2xs text-ink-400">{dmyhm(c.created_at)} · {c.provider}{c.error ? ` · ${c.error}` : ""}</div></li>)}</ul>)}
              {tab === "responses" && <div className="space-y-3">
                {inv.promises.length > 0 && <table className="tbl w-full"><thead><tr><th>Promised date</th><th className="text-right">Amount</th><th>Status</th><th>Logged</th></tr></thead><tbody>
                  {inv.promises.map((p: any) => <tr key={p.id}><td>{dmy(p.promised_date)}</td><td className="num text-right">{p.promised_amount ? inr(p.promised_amount) : "Full"}</td><td><Badge status={p.status} /></td><td>{dmy(p.created_at)}</td></tr>)}</tbody></table>}
                {inv.responses.length === 0 ? <Empty>No customer responses yet.</Empty> : <ul className="space-y-2">{inv.responses.map((x: any) => <li key={x.id} className="rounded border border-ink-200 p-3 text-sm">
                  <div className="flex justify-between"><span className="font-medium">{label(x.response_type)}</span><span className="text-2xs text-ink-500">{x.channel} · {dmyhm(x.created_at)}</span></div>
                  <div className="text-xs text-ink-600">{x.responder_name}{x.claimed_amount ? ` · claimed ${inr(x.claimed_amount)}` : ""}{x.claimed_reference ? ` · ref ${x.claimed_reference}` : ""}{x.promised_date ? ` · pay by ${dmy(x.promised_date)}` : ""}</div>
                  {x.message && <p className="mt-1 text-xs">“{x.message}”</p>}
                  {["PAYMENT_COMPLETED", "PARTIALLY_PAID"].includes(x.response_type) && <p className="mt-1 text-2xs text-amber-700">Customer claim only — invoice stays unpaid until the payment is verified in Reconciliation.</p>}</li>)}</ul>}
              </div>}
              {tab === "disputes" && <div className="space-y-3">
                <div className="flex gap-2"><Can perm="collections.manage"><Button size="sm" variant="secondary" onClick={() => { setF({ category: "SHORTAGE" }); setM("dispute"); }}>Record dispute</Button></Can>
                  <Can perm="invoices.write"><Button size="sm" variant="secondary" onClick={() => { setF({ kind: "TDS" }); setM("ded"); }}>Propose deduction</Button></Can></div>
                {inv.disputes.map((d: any) => <div key={d.id} className="rounded border border-ink-200 p-3 text-sm">
                  <div className="flex justify-between"><span className="font-medium">{label(d.category)} · raised by {d.raised_by.toLowerCase()}</span><Badge status={d.status} /></div>
                  <p className="mt-1 text-xs">{d.description}</p>{d.disputed_amount && <p className="text-xs text-ink-600">Disputed amount {inr(d.disputed_amount)}</p>}
                  {d.resolution && <p className="mt-1 text-xs text-emerald-800">Resolution: {d.resolution}</p>}
                  {["OPEN", "UNDER_REVIEW"].includes(d.status) && <Can perm="collections.manage"><div className="mt-2 flex gap-2">
                    {d.status === "OPEN" && <Button size="sm" variant="secondary" onClick={() => act("ur", () => post(`/disputes/${d.id}/resolve`, { status: "UNDER_REVIEW" }), "Under review")}>Start review</Button>}
                    <Button size="sm" onClick={() => { setF({ dispute: d.id, status: "RESOLVED", resume_reminders: true }); setM("resolve"); }}>Resolve</Button></div></Can>}</div>)}
                {inv.deductions.map((d: any) => <div key={d.id} className="flex items-center justify-between rounded border border-ink-200 p-3 text-sm">
                  <span>{label(d.kind)} · {inr(d.amount)} <span className="text-xs text-ink-500">{d.reason}</span></span>
                  <span className="flex items-center gap-2"><Badge status={d.status} />{d.status === "PROPOSED" && <Can perm="invoices.cancel">
                    <Button size="sm" variant="success" onClick={() => act("da", () => post(`/deductions/${d.id}/decide`, { decision: "APPROVED" }), "Deduction approved")}>Approve</Button>
                    <Button size="sm" variant="secondary" onClick={() => act("dr", () => post(`/deductions/${d.id}/decide`, { decision: "REJECTED" }), "Deduction rejected")}>Reject</Button></Can>}</span></div>)}
                {inv.disputes.length === 0 && inv.deductions.length === 0 && <Empty>No disputes or deductions.</Empty>}
              </div>}
              {tab === "payments" && <div className="space-y-3">
                <Can perm="payments.record"><Button size="sm" onClick={() => { setF({ amount: inv.balance, method: "NEFT", payment_date: todayISO() }); setM("pay"); }} disabled={Number(inv.balance) <= 0}>Record payment</Button></Can>
                {inv.allocations.length === 0 ? <Empty>No payments allocated.</Empty> : <table className="tbl w-full"><thead><tr><th>Receipt</th><th>Reference</th><th className="text-right">Amount</th><th>Type</th><th>Verification</th><th>Date</th></tr></thead><tbody>
                  {inv.allocations.map((a: any) => <tr key={a.id}><td>{a.payment_no}</td><td className="font-mono text-xs">{a.payment_ref || "—"}</td><td className="num text-right">{inr(a.amount)}</td><td>{label(a.kind)}</td><td><Badge status={a.payment_verification === "VERIFIED" ? "VERIFIED" : "PENDING"} /></td><td>{dmy(a.created_at)}</td></tr>)}</tbody></table>}
              </div>}
              {tab === "history" && <ol className="space-y-2">{inv.events.map((e: any) => <li key={e.id} className="flex justify-between gap-3 text-sm"><span>{label(e.event)}{e.to_status && <> → <Badge status={e.to_status} /></>}{e.detail && <span className="text-xs text-ink-500"> · {e.detail}</span>}</span><span className="shrink-0 text-2xs text-ink-400">{dmyhm(e.created_at)}</span></li>)}</ol>}
            </div>
          </Card>
        </div>

        <div className="space-y-4">
          <Card title="Invoice readiness" subtitle={`Customer requires: ${r.required.join(", ")}`} actions={<Can perm="invoices.write"><Button size="sm" variant="ghost" onClick={() => act("rc", () => post(`/invoices/${id}/recheck`), "Rechecked")}>Recheck</Button></Can>}>
            <div className={`mb-2 text-sm font-medium ${r.ready ? "text-emerald-700" : "text-amber-700"}`}>{r.ready ? "All required documents verified" : "Waiting for documents"}</div>
            <ul className="space-y-1.5">{r.checks.map((c: any, i: number) => <li key={i} className="flex items-center justify-between text-sm">
              <span className="flex items-center gap-1.5">{c.passed ? <CheckCircle2 className="h-4 w-4 text-emerald-600" /> : <XCircle className="h-4 w-4 text-amber-600" />}{c.doc_type} <Link href={`/trips/${c.trip_id}`} className="text-2xs text-ink-500 hover:text-navy-700">{c.trip_no.split("/").pop()}</Link></span>
              <Badge status={c.passed ? "VERIFIED" : c.state === "MISSING" ? "MISSING" : c.state} /></li>)}</ul>
          </Card>
          <Card title="Supporting documents" subtitle="Shared with the customer via the secure invoice link">
            {inv.pdf && <a href={inv.pdf.url} target="_blank" rel="noreferrer" className="mb-2 flex items-center gap-2 text-sm font-medium text-navy-700"><FileDown className="h-4 w-4" />Tax invoice PDF</a>}
            <ul className="space-y-1.5">{inv.documents.map((d: any) => <li key={d.id} className="flex items-center justify-between text-sm"><Link href={`/documents/${d.id}`} className="truncate text-navy-700 hover:underline">{d.title}</Link><Badge status={d.status} /></li>)}</ul>
            {["SUBMITTED", "ACKNOWLEDGED", "UNDER_VERIFICATION", "APPROVED"].includes(inv.workflow_status) && <a href={`/pay/${inv.portal_token}`} target="_blank" rel="noreferrer" className="mt-3 flex items-center gap-1 text-xs text-navy-700 hover:underline"><ExternalLink className="h-3.5 w-3.5" />Customer invoice link (as the customer sees it)</a>}
          </Card>
          <Card title="Submission"><KV items={[["Submitted", dmyhm(inv.submitted_at)], ["Mode", inv.submission_mode], ["Acknowledged", inv.acknowledged_at ? `${dmy(inv.acknowledged_at)} · ${inv.acknowledged_by_name || ""}` : "—"], ["Approved", dmy(inv.approved_at)], ["Place of supply", inv.place_of_supply], ["Aging", label(inv.aging)]]} /></Card>
        </div>
      </div>

      <Modal open={m === "wf"} onClose={close} title={NEXT_LABEL[f.to] || ""}
        footer={<Button variant={f.to === "CANCELLED" ? "danger" : "primary"} loading={busy === "wf"} onClick={() => act("wf", () => post(`/invoices/${id}/workflow`, f), "Invoice updated")}>Confirm</Button>}>
        <div className="space-y-3">
          {f.to === "SUBMITTED" && <><Field label="Submitted via"><select className="input" value={f.mode} onChange={(e) => setF({ ...f, mode: e.target.value })}>{["EMAIL", "PORTAL", "COURIER", "HAND"].map((x) => <option key={x}>{x}</option>)}</select></Field>
            <Alert tone="blue">Submitting starts the reminder schedule from the customer's policy, relative to the due date ({dmy(inv.due_date)}).</Alert></>}
          {f.to === "ACKNOWLEDGED" && <Field label="Acknowledged by"><input className="input" value={f.by_name || ""} onChange={(e) => setF({ ...f, by_name: e.target.value })} /></Field>}
          <Field label={f.to === "CANCELLED" ? "Reason (required)" : "Note"}><textarea className="input" rows={2} value={f.reason || ""} onChange={(e) => setF({ ...f, reason: e.target.value })} /></Field>
        </div>
      </Modal>
      <Modal open={m === "remind"} onClose={close} title="Send reminder now"
        footer={<Button loading={busy === "rm"} onClick={() => act("rm", () => post(`/invoices/${id}/remind`, f), "Reminder sent")}>Send</Button>}>
        <div className="space-y-3"><div className="flex flex-wrap gap-3">{["EMAIL", "WHATSAPP", "SMS"].map((c) => <label key={c} className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={f.channels?.includes(c)} onChange={(e) => setF({ ...f, channels: e.target.checked ? [...f.channels, c] : f.channels.filter((x: string) => x !== c) })} />{c}</label>)}</div>
          {inv.status === "DISPUTED" && can("collections.configure") && <><Alert tone="red">This invoice is disputed. Override only after reviewing the dispute.</Alert>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!f.override_dispute} onChange={(e) => setF({ ...f, override_dispute: e.target.checked })} />I have reviewed the dispute</label>
            <Field label="Override reason"><input className="input" value={f.override_reason || ""} onChange={(e) => setF({ ...f, override_reason: e.target.value })} /></Field></>}
          <Alert tone="amber">Channels in sandbox mode record the message without delivering it. Configure live providers in Integrations.</Alert></div>
      </Modal>
      <Modal open={m === "resp"} onClose={close} title="Log customer response"
        footer={<Button loading={busy === "rs"} onClick={() => act("rs", () => post(`/invoices/${id}/responses`, { ...f, amount: f.amount || null, promised_date: f.promised_date || null }), "Response logged")}>Save</Button>}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Response"><select className="input" value={f.response_type} onChange={(e) => setF({ ...f, response_type: e.target.value })}>{["PAYMENT_PROMISED", "PAYMENT_COMPLETED", "PARTIALLY_PAID", "NEEDS_CLARIFICATION", "DISPUTED"].map((x) => <option key={x} value={x}>{label(x)}</option>)}</select></Field>
          <Field label="Channel"><select className="input" value={f.channel} onChange={(e) => setF({ ...f, channel: e.target.value })}>{["PHONE", "EMAIL", "WHATSAPP"].map((x) => <option key={x}>{x}</option>)}</select></Field>
          <Field label="Spoke with"><input className="input" value={f.responder_name || ""} onChange={(e) => setF({ ...f, responder_name: e.target.value })} /></Field>
          {f.response_type === "PAYMENT_PROMISED" && <Field label="Promised date" required><input type="date" className="input" value={f.promised_date || ""} onChange={(e) => setF({ ...f, promised_date: e.target.value })} /></Field>}
          {["PAYMENT_COMPLETED", "PARTIALLY_PAID", "PAYMENT_PROMISED"].includes(f.response_type) && <Field label="Amount"><input className="input" value={f.amount || ""} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>}
          {["PAYMENT_COMPLETED", "PARTIALLY_PAID"].includes(f.response_type) && <Field label="UTR / reference"><input className="input" value={f.reference || ""} onChange={(e) => setF({ ...f, reference: e.target.value })} /></Field>}
          <Field label="Notes" className="sm:col-span-2"><textarea className="input" rows={2} value={f.message || ""} onChange={(e) => setF({ ...f, message: e.target.value })} /></Field>
        </div>
      </Modal>
      <Modal open={m === "dispute"} onClose={close} title="Record dispute"
        footer={<Button loading={busy === "dp"} onClick={() => act("dp", () => post(`/invoices/${id}/disputes`, { ...f, disputed_amount: f.disputed_amount || null }), "Dispute recorded – reminders held")}>Save</Button>}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Category"><select className="input" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>{["RATE", "SHORTAGE", "DAMAGE", "DOCS_MISSING", "DUPLICATE", "OTHER"].map((x) => <option key={x} value={x}>{label(x)}</option>)}</select></Field>
          <Field label="Disputed amount"><input className="input" value={f.disputed_amount || ""} onChange={(e) => setF({ ...f, disputed_amount: e.target.value })} /></Field>
          <Field label="Description" className="sm:col-span-2" required><textarea className="input" rows={3} value={f.description || ""} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field></div>
      </Modal>
      <Modal open={m === "resolve"} onClose={close} title="Resolve dispute"
        footer={<Button loading={busy === "rv"} onClick={() => act("rv", () => post(`/disputes/${f.dispute}/resolve`, f), "Dispute closed")}>Close dispute</Button>}>
        <div className="space-y-3">
          <Field label="Outcome"><select className="input" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}><option value="RESOLVED">Resolved</option><option value="REJECTED">Rejected (claim not accepted)</option></select></Field>
          <Field label="Resolution notes" required><textarea className="input" rows={3} value={f.resolution || ""} onChange={(e) => setF({ ...f, resolution: e.target.value })} /></Field>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.resume_reminders} onChange={(e) => setF({ ...f, resume_reminders: e.target.checked })} />Resume automatic reminders</label></div>
      </Modal>
      <Modal open={m === "ded"} onClose={close} title="Propose deduction"
        footer={<Button loading={busy === "dd"} onClick={() => act("dd", () => post(`/invoices/${id}/deductions`, f), "Deduction proposed for approval")}>Save</Button>}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Type"><select className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>{["TDS", "SHORTAGE", "DAMAGE", "DELAY_PENALTY", "OTHER"].map((x) => <option key={x} value={x}>{label(x)}</option>)}</select></Field>
          <Field label="Amount" required><input className="input" value={f.amount || ""} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>
          <Field label="Reason" className="sm:col-span-2"><input className="input" value={f.reason || ""} onChange={(e) => setF({ ...f, reason: e.target.value })} /></Field></div>
      </Modal>
      <Modal open={m === "pay"} onClose={close} title="Record payment"
        footer={<Button loading={busy === "py"} onClick={() => act("py", () => post("/payments", { customer_id: inv.customer_id, amount: f.amount, payment_date: f.payment_date, method: f.method, reference_no: f.reference_no, allocations: [{ invoice_id: id, amount: f.amount }] }, { headers: { "Idempotency-Key": f.key || (f.key = uuid()) } }), "Payment recorded – awaiting verification")}>Record</Button>}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Amount" required><input className="input" value={f.amount || ""} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>
          <Field label="Date" required><input type="date" className="input" value={f.payment_date} onChange={(e) => setF({ ...f, payment_date: e.target.value })} /></Field>
          <Field label="Method"><select className="input" value={f.method} onChange={(e) => setF({ ...f, method: e.target.value })}>{["NEFT", "RTGS", "IMPS", "UPI", "CHEQUE", "CASH"].map((x) => <option key={x}>{x}</option>)}</select></Field>
          <Field label="UTR / cheque no."><input className="input" value={f.reference_no || ""} onChange={(e) => setF({ ...f, reference_no: e.target.value })} /></Field>
          <div className="sm:col-span-2"><Alert tone="blue">A different authorised user must verify this payment against the bank before the invoice balance changes.</Alert></div></div>
      </Modal>
    </>
  );
}
