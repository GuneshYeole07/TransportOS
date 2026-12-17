"use client";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, post } from "@/lib/api";
import { inr, dmy, label } from "@/lib/format";
import { Alert, Badge, Button, Card, Field } from "@/components/ui";

const OPTIONS: [string, string][] = [["PAYMENT_COMPLETED", "I have paid this invoice"], ["PAYMENT_PROMISED", "I will pay on a specific date"], ["PARTIALLY_PAID", "I have paid part of it"],
  ["NEEDS_CLARIFICATION", "I need clarification"], ["DISPUTED", "I dispute this invoice"]];

export default function PayLink() {
  const { token } = useParams<{ token: string }>();
  const [d, setD] = useState<any>(null);
  const [err, setErr] = useState("");
  const [f, setF] = useState<any>({ response_type: "PAYMENT_COMPLETED" });
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { api(`/public/invoices/${token}`).then(setD).catch((e) => setErr(e.message)); }, [token]);
  if (err) return <div className="mx-auto max-w-lg p-6"><Alert tone="red">{err}</Alert></div>;
  if (!d) return <div className="p-10 text-center text-sm text-ink-500">Loading invoice…</div>;
  const i = d.invoice;
  return (
    <div className="mx-auto max-w-2xl space-y-4 p-4 sm:p-6">
      <div><div className="text-xs text-ink-500">Invoice from</div><h1 className="text-lg font-semibold">{d.payee.name}</h1></div>
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div><div className="text-sm text-ink-500">Invoice {i.invoice_no} · {i.customer_name}</div><div className="num mt-1 text-3xl font-semibold">{inr(i.balance, { decimals: true })}</div>
            <div className="text-sm text-ink-600">balance due · invoice dated {dmy(i.invoice_date)} · due {dmy(i.due_date)}</div></div>
          <Badge status={i.status} className="text-xs" /></div>
        {i.overdue_days > 0 && Number(i.balance) > 0 && <div className="mt-3"><Alert tone="red">This invoice is {i.overdue_days} days past due.</Alert></div>}
        <table className="tbl mt-4 w-full"><tbody>{d.items.map((x: any, k: number) => <tr key={k}><td>{x.description}<div className="text-2xs text-ink-500">LR {x.lr_number || "—"} · {x.vehicle_no}</div></td><td className="num text-right">{inr(x.amount, { decimals: true })}</td></tr>)}
          <tr><td className="text-ink-600">GST</td><td className="num text-right">{inr(Number(i.cgst) + Number(i.sgst) + Number(i.igst), { decimals: true })}</td></tr>
          <tr><td className="font-semibold">Total</td><td className="num text-right font-semibold">{inr(i.total, { decimals: true })}</td></tr>
          {Number(i.paid) > 0 && <tr><td className="text-emerald-700">Received</td><td className="num text-right text-emerald-700">− {inr(i.paid, { decimals: true })}</td></tr>}</tbody></table>
      </Card>
      <Card title="How to pay"><div className="text-sm">{d.payee.bank_name} · A/c <b>{d.payee.account}</b> · IFSC <b>{d.payee.ifsc}</b><br />UPI: <b>{d.payee.upi}</b><br /><span className="text-ink-500">Please quote {i.invoice_no} as the payment reference.</span></div></Card>
      <Card title="Invoice & supporting documents">
        <div id="documents" className="space-y-1.5">{d.pdf && <a className="block text-sm font-medium text-navy-700" href={d.pdf} target="_blank" rel="noreferrer">Tax invoice (PDF)</a>}
          {d.documents.map((x: any, k: number) => <a key={k} className="flex justify-between text-sm text-navy-700" href={x.url} target="_blank" rel="noreferrer"><span>{x.title}</span><span className="text-2xs text-ink-500">{label(x.doc_type)}</span></a>)}
          {!d.pdf && d.documents.length === 0 && <p className="text-sm text-ink-500">No documents shared yet.</p>}</div>
        <p className="mt-2 text-2xs text-ink-500">Document links expire after a few minutes; reload this page for fresh links.</p>
      </Card>
      {Number(i.balance) > 0 && <Card title="Let us know">
        {done ? <Alert tone="green">{done}</Alert> : <div className="space-y-3">
          <div className="space-y-1.5">{OPTIONS.map(([k, v]) => <label key={k} className="flex items-center gap-2 text-sm"><input type="radio" name="r" checked={f.response_type === k} onChange={() => setF({ ...f, response_type: k })} />{v}</label>)}</div>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Your name" required><input className="input" value={f.name || ""} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
            {f.response_type === "PAYMENT_PROMISED" && <Field label="Payment date" required><input type="date" className="input" value={f.promised_date || ""} onChange={(e) => setF({ ...f, promised_date: e.target.value })} /></Field>}
            {["PAYMENT_COMPLETED", "PARTIALLY_PAID"].includes(f.response_type) && <><Field label="Amount paid"><input className="input" inputMode="decimal" value={f.amount || ""} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>
              <Field label="UTR / transaction reference"><input className="input" value={f.reference || ""} onChange={(e) => setF({ ...f, reference: e.target.value })} /></Field></>}
            <Field label="Message" className="sm:col-span-2"><textarea className="input" rows={2} value={f.message || ""} onChange={(e) => setF({ ...f, message: e.target.value })} /></Field>
          </div>
          {err && <Alert tone="red">{err}</Alert>}
          <Button loading={busy} onClick={async () => { setBusy(true); setErr(""); try { const r = await post(`/public/invoices/${token}/respond`, { ...f, amount: f.amount || null, promised_date: f.promised_date || null }); setDone(r.message); } catch (e: any) { setErr(e.message); } finally { setBusy(false); } }}>Send</Button>
        </div>}
      </Card>}
      <p className="text-center text-2xs text-ink-400">Secure invoice link powered by TransportOS</p>
    </div>
  );
}
