"use client";
import { useState } from "react";
import { post, upload } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr, dmy, label, todayISO, uuid } from "@/lib/format";
import { Alert, Badge, Button, Card, DataTable, Field, Modal, PageHeader, Stat, Tabs, useAction } from "@/components/ui";
import { Can, useSession } from "@/components/session";

function Allocator({ customerId, amount, initial, onChange }: { customerId: string; amount: number; initial?: Record<string, string>; onChange: (a: Record<string, string>) => void }) {
  const { data: invs } = useApi<any[]>(customerId ? `/invoices?customer_id=${customerId}` : null, [customerId]);
  const [a, setA] = useState<Record<string, string>>(initial || {});
  const open = (invs || []).filter((i) => Number(i.balance) > 0 && i.workflow_status !== "CANCELLED").sort((x, y) => x.due_date.localeCompare(y.due_date));
  const total = Object.values(a).reduce((s, v) => s + Number(v || 0), 0);
  const set = (n: Record<string, string>) => { setA(n); onChange(n); };
  const autoFill = () => { let left = amount; const n: Record<string, string> = {}; for (const i of open) { if (left <= 0) break; const x = Math.min(left, Number(i.balance)); n[i.id] = x.toFixed(2); left -= x; } set(n); };
  if (!customerId) return <Alert>Select the customer first.</Alert>;
  return (
    <div>
      <div className="mb-2 flex items-center justify-between text-sm"><span>Allocated <b className="num">{inr(total, { decimals: true })}</b> of {inr(amount, { decimals: true })}{total > amount && <span className="text-red-700"> – exceeds payment</span>}</span>
        <Button size="sm" variant="ghost" onClick={autoFill}>Oldest first</Button></div>
      <table className="tbl w-full"><thead><tr><th>Invoice</th><th>Due</th><th className="text-right">Balance</th><th className="w-32 text-right">Allocate</th></tr></thead><tbody>
        {open.map((i) => <tr key={i.id}><td>{i.invoice_no}</td><td>{dmy(i.due_date)}</td><td className="num text-right">{inr(i.balance)}</td>
          <td><input className="input text-right" inputMode="decimal" value={a[i.id] || ""} onChange={(e) => set({ ...a, [i.id]: e.target.value })} aria-label={`Allocate to ${i.invoice_no}`} /></td></tr>)}
        {open.length === 0 && <tr><td colSpan={4} className="text-center text-ink-500">No open invoices — the amount stays unallocated (on account).</td></tr>}</tbody></table>
    </div>
  );
}
const toList = (a: Record<string, string>) => Object.entries(a).filter(([, v]) => Number(v) > 0).map(([invoice_id, amount]) => ({ invoice_id, amount }));

export default function Reconciliation() {
  const [tab, setTab] = useState("bank");
  const { data: lines, reload: rl } = useApi<any[]>("/bank-lines");
  const { data: pays, reload: rp } = useApi<any[]>("/payments");
  const { data: customers } = useApi<any[]>("/customers");
  const { me, can } = useSession();
  const { busy, run } = useAction();
  const [rec, setRec] = useState<any>(null);
  const [rec_alloc, setRecAlloc] = useState<Record<string, string>>({});
  const [newPay, setNewPay] = useState<any>(null);
  const [alloc, setAlloc] = useState<Record<string, string>>({});
  const reload = () => { rl(); rp(); };
  const pending = (pays || []).filter((p) => p.verification === "PENDING");
  const openRec = (l: any) => {
    const init: Record<string, string> = {}; let left = Number(l.amount);
    for (const s of l.suggested_invoices) { const x = Math.min(left, Number(s.balance)); if (x > 0) { init[s.id] = x.toFixed(2); left -= x; } }
    setRecAlloc(init); setRec({ ...l, customer_id: l.suggested_customer_id || "" });
  };
  return (
    <>
      <PageHeader title="Payment reconciliation" subtitle="Match bank credits to invoices. Only verified money reduces receivables."
        actions={<Can perm="payments.record"><label className="inline-flex cursor-pointer items-center rounded-md border border-ink-200 bg-white px-3.5 py-2 text-sm font-medium hover:bg-ink-50">Import bank statement (CSV)
          <input type="file" accept=".csv,text/csv" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (!f) return; const fd = new FormData(); fd.append("file", f); run("imp", async () => { const r = await upload("/bank-imports", fd); reload(); return r; }, "Statement imported – review the suggested matches"); e.target.value = ""; }} /></label>
          <Button onClick={() => { setAlloc({}); setNewPay({ method: "NEFT", payment_date: todayISO(), key: uuid() }); }}>Record payment</Button></Can>} />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Unmatched bank credits" value={(lines || []).filter((l) => ["UNMATCHED", "SUGGESTED"].includes(l.status)).length} tone="amber" />
        <Stat label="Value to reconcile" value={inr((lines || []).filter((l) => ["UNMATCHED", "SUGGESTED"].includes(l.status)).reduce((a, l) => a + Number(l.amount), 0))} />
        <Stat label="Payments awaiting verification" value={pending.length} tone={pending.length ? "amber" : undefined} />
        <Stat label="Unallocated receipts" value={inr((pays || []).reduce((a, p) => a + Number(p.amount) - Number(p.allocated_amount), 0))} />
      </div>
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "bank", label: "Bank statement lines" }, { id: "pending", label: `Verification queue (${pending.length})` }, { id: "all", label: "All payments" }]} />
      {tab === "bank" && <Card pad={false}>
        <DataTable rows={lines} filters={[{ key: "status", label: "Status", options: ["UNMATCHED", "SUGGESTED", "MATCHED", "IGNORED"] }]} search searchKeys={["description", "reference_no"]} empty="Import a CSV statement (date, description, reference, credit) to start."
          cols={[{ key: "txn_date", label: "Date", render: (l) => dmy(l.txn_date) }, { key: "description", label: "Narration", render: (l) => <div className="max-w-xs"><div className="text-sm">{l.description}</div><div className="font-mono text-2xs text-ink-500">{l.reference_no}</div></div> },
            { key: "amount", label: "Credit", align: "right", render: (l) => inr(l.amount, { decimals: true }) },
            { key: "suggestion", label: "Suggested match", render: (l) => l.suggestion ? <div className="text-xs"><div>{l.suggested_customer}</div>{l.suggested_invoices.map((s: any) => <Badge key={s.id} className="mr-1">{s.invoice_no.split("/").pop()}</Badge>)}<div className="text-ink-500">{l.suggestion}</div></div> : <span className="text-xs text-ink-400">No match found</span> },
            { key: "status", label: "Status", render: (l) => <Badge status={l.status} /> },
            { key: "act", label: "", render: (l) => ["UNMATCHED", "SUGGESTED"].includes(l.status) && can("payments.reconcile") ? <div className="flex gap-1" onClick={(e) => e.stopPropagation()}>
              <Button size="sm" onClick={() => openRec(l)}>Reconcile</Button>
              <Button size="sm" variant="ghost" onClick={() => { const r = prompt("Why ignore this credit? (e.g. bank interest)"); if (r) run("ig", () => post(`/bank-lines/${l.id}/ignore`, { reason: r }).then(reload), "Ignored"); }}>Ignore</Button></div> : null }]} />
      </Card>}
      {tab !== "bank" && <Card pad={false}>
        <DataTable rows={tab === "pending" ? pending : pays} search searchKeys={["payment_no", "reference_no", "customer"]} empty="Nothing waiting."
          cols={[{ key: "payment_no", label: "Receipt", render: (p) => <span className="font-medium">{p.payment_no}</span> }, { key: "customer", label: "Customer" }, { key: "payment_date", label: "Date", render: (p) => dmy(p.payment_date) },
            { key: "method", label: "Method / ref", render: (p) => <div>{p.method}<div className="font-mono text-2xs text-ink-500">{p.reference_no}</div></div> }, { key: "source", label: "Source", render: (p) => label(p.source) },
            { key: "amount", label: "Amount", align: "right", render: (p) => inr(p.amount) },
            { key: "alloc", label: "Allocated to", render: (p) => <span className="text-xs">{p.allocations.map((a: any) => `${a.invoice_no.split("/").pop()} ${inr(a.amount)}${a.kind === "REVERSAL" ? " (rev)" : ""}`).join(", ") || "—"}</span> },
            { key: "verification", label: "Verification", render: (p) => <Badge status={p.verification === "VERIFIED" ? "VERIFIED" : "PENDING"} /> },
            { key: "act", label: "", render: (p) => p.verification === "PENDING" && can("payments.reconcile") ? (p.recorded_by === me?.id && me?.role !== "owner" ? <span className="text-2xs text-ink-500">Needs another approver</span> :
              <Button size="sm" variant="success" loading={busy === p.id} onClick={(e) => { e.stopPropagation(); run(p.id, () => post(`/payments/${p.id}/verify`).then(reload), "Verified against bank – invoices updated"); }}>Verify</Button>) : null }]} />
      </Card>}
      <Modal open={!!rec} onClose={() => setRec(null)} title="Reconcile bank credit" wide
        footer={<Button loading={busy === "rc"} disabled={!rec?.customer_id} onClick={() => run("rc", async () => { await post(`/bank-lines/${rec.id}/reconcile`, { customer_id: rec.customer_id, allocations: toList(rec_alloc) }); setRec(null); reload(); }, "Reconciled – payment recorded as bank-verified")}>Confirm match</Button>}>
        {rec && <div className="space-y-3">
          <Alert tone="blue">{dmy(rec.txn_date)} · {inr(rec.amount, { decimals: true })} · {rec.description}</Alert>
          <Field label="Customer"><select className="input" value={rec.customer_id} onChange={(e) => { setRec({ ...rec, customer_id: e.target.value }); setRecAlloc({}); }}><option value="">Select…</option>{customers?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
          <Allocator key={rec.customer_id} customerId={rec.customer_id} amount={Number(rec.amount)} initial={rec_alloc} onChange={setRecAlloc} />
        </div>}
      </Modal>
      <Modal open={!!newPay} onClose={() => setNewPay(null)} title="Record payment" wide
        footer={<Button loading={busy === "np"} onClick={() => run("np", async () => { await post("/payments", { customer_id: newPay.customer_id, amount: newPay.amount, payment_date: newPay.payment_date, method: newPay.method, reference_no: newPay.reference_no, notes: newPay.notes, allocations: toList(alloc) }, { headers: { "Idempotency-Key": newPay.key } }); setNewPay(null); reload(); }, "Recorded – awaiting verification")}>Record</Button>}>
        {newPay && <div className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Customer" required><select className="input" value={newPay.customer_id || ""} onChange={(e) => { setNewPay({ ...newPay, customer_id: e.target.value }); setAlloc({}); }}><option value="">Select…</option>{customers?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
            <Field label="Amount" required><input className="input" inputMode="decimal" value={newPay.amount || ""} onChange={(e) => setNewPay({ ...newPay, amount: e.target.value })} /></Field>
            <Field label="Date"><input type="date" className="input" value={newPay.payment_date} onChange={(e) => setNewPay({ ...newPay, payment_date: e.target.value })} /></Field>
            <Field label="Method"><select className="input" value={newPay.method} onChange={(e) => setNewPay({ ...newPay, method: e.target.value })}>{["NEFT", "RTGS", "IMPS", "UPI", "CHEQUE", "CASH"].map((m) => <option key={m}>{m}</option>)}</select></Field>
            <Field label="UTR / cheque no."><input className="input" value={newPay.reference_no || ""} onChange={(e) => setNewPay({ ...newPay, reference_no: e.target.value })} /></Field>
            <Field label="Notes"><input className="input" value={newPay.notes || ""} onChange={(e) => setNewPay({ ...newPay, notes: e.target.value })} /></Field>
          </div>
          <Allocator key={newPay.customer_id} customerId={newPay.customer_id} amount={Number(newPay.amount || 0)} onChange={setAlloc} />
          <Alert tone="amber">Manual entries stay <b>pending</b> until another authorised user verifies them against the bank (maker–checker).</Alert>
        </div>}
      </Modal>
    </>
  );
}
