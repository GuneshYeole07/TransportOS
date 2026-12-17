"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { QrCode } from "lucide-react";
import { post, upload } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { dmyhm, label } from "@/lib/format";
import { Alert, Badge, Button, Card, Field, KV, Modal, PageHeader, useAction } from "@/components/ui";
import { Can } from "@/components/session";

function Preview({ url, type }: { url: string; type: string }) {
  if (type === "application/pdf") return <iframe src={url} title="Document preview" className="h-[70vh] w-full rounded border border-ink-200" />;
  return <img src={url} alt="Document" className="max-h-[70vh] w-full rounded border border-ink-200 object-contain" />;
}

function OcrReview({ o, onDone }: { o: any; onDone: () => void }) {
  const [vals, setVals] = useState<Record<string, any>>({});
  const { busy, run } = useAction();
  useEffect(() => { const v: any = {}; Object.entries(o.extracted || {}).forEach(([k, x]: any) => (v[k] = x.value)); setVals(v); }, [o]);
  const keys = Array.from(new Set([...Object.keys(o.extracted || {}), "amount", "document_no", "date"]));
  return (
    <div className="space-y-3">
      <Alert tone="amber">Machine-read values. Check each one against the image before approving — approved values update the linked expense.</Alert>
      {o.error && <Alert tone="red">OCR failed: {o.error}. Enter values manually.</Alert>}
      <div className="grid gap-3 sm:grid-cols-2">{keys.map((k) => {
        const conf = o.extracted?.[k]?.confidence;
        return <Field key={k} label={label(k)} hint={conf !== undefined ? `Confidence ${Math.round(conf * 100)}%` : "Not detected"}>
          <input className="input" value={vals[k] ?? ""} onChange={(e) => setVals({ ...vals, [k]: e.target.value })} /></Field>;
      })}</div>
      <div className="flex gap-2"><Button loading={busy === "a"} onClick={() => run("a", async () => {
        const clean: any = {}; Object.entries(vals).forEach(([k, v]) => { if (v !== "" && v !== undefined) clean[k] = v; });
        await post(`/ocr/${o.id}/approve`, { values: clean, apply_to_expense: true }); onDone(); }, "Values approved")}>Approve values</Button>
        <Button variant="secondary" loading={busy === "r"} onClick={() => run("r", () => post(`/ocr/${o.id}/reject`).then(onDone), "OCR result discarded")}>Discard</Button></div>
      {o.raw_text && <details className="text-xs text-ink-500"><summary className="cursor-pointer">Raw OCR text</summary><pre className="mt-2 whitespace-pre-wrap rounded bg-ink-50 p-2">{o.raw_text}</pre></details>}
    </div>
  );
}

export default function DocumentDetail() {
  const { id } = useParams<{ id: string }>();
  const { data: d, reload } = useApi<any>(`/documents/${id}`);
  const [reject, setReject] = useState(false);
  const [reason, setReason] = useState("");
  const { busy, run } = useAction();
  if (!d) return null;
  const pendingOcr = d.ocr.find((o: any) => ["PENDING_REVIEW", "FAILED"].includes(o.status));
  return (
    <>
      <PageHeader title={d.title} subtitle={`${d.doc_no} · ${label(d.doc_type)} · version ${d.version}`} crumbs={[{ label: "Documents", href: "/documents" }]}
        actions={<><Badge status={d.status} className="text-xs" />
          <Can perm="documents.verify">{d.status === "SUBMITTED" && <><Button variant="success" loading={busy === "v"} onClick={() => run("v", () => post(`/documents/${id}/review`, { status: "VERIFIED" }).then(reload), "Verified")}>Verify</Button>
            <Button variant="secondary" onClick={() => setReject(true)}>Reject</Button></>}</Can>
          {d.source !== "GENERATED" && <Can perm="documents.write"><label className="inline-flex cursor-pointer items-center rounded-md border border-ink-200 bg-white px-3.5 py-2 text-sm font-medium hover:bg-ink-50">Upload new version
            <input type="file" accept="application/pdf,image/*" className="hidden" onChange={(e) => { const file = e.target.files?.[0]; if (!file) return; const fd = new FormData(); fd.append("file", file); run("nv", () => upload(`/documents/${id}/versions`, fd).then(reload), "New version uploaded"); }} /></label></Can>}
          {d.url && <a href={d.url} target="_blank" rel="noreferrer"><Button variant="secondary">Download</Button></a>}</>} />
      {d.is_duplicate_suspect && <div className="mb-4"><Alert tone="red" title="Possible duplicate">The same file content exists in: {d.duplicates_of.map((x: any) => <Link key={x.id} className="ml-1 underline" href={`/documents/${x.id}`}>{x.doc_no}</Link>)}. Check before approving any expense against it.</Alert></div>}
      {d.rejection_reason && <div className="mb-4"><Alert tone="red" title="Rejected">{d.rejection_reason}</Alert></div>}
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_380px]">
        <Card title="Preview" subtitle="Served through a short-lived signed link">{d.url ? <Preview url={d.url} type={d.content_type} /> : "—"}</Card>
        <div className="space-y-4">
          {pendingOcr && <Card title="OCR extraction"><OcrReview o={pendingOcr} onDone={reload} /></Card>}
          <Card title="Details"><KV items={[["Type", label(d.doc_type)], ["Source", label(d.source)], ["Reference", d.external_ref], ["Linked trip", d.trip_id ? <Link key="t" href={`/trips/${d.trip_id}`} className="text-navy-700">Open trip</Link> : "—"],
            ["Linked invoice", d.invoice_id ? <Link key="i" href={`/invoices/${d.invoice_id}`} className="text-navy-700">Open invoice</Link> : "—"], ["Added", dmyhm(d.created_at)], ["Verified", dmyhm(d.verified_at)], ["File", `${d.filename} · ${Math.round((d.size_bytes || 0) / 1024)} KB`]]} /></Card>
          <Card title="QR verification"><div className="flex items-start gap-3 text-sm"><QrCode className="h-8 w-8 shrink-0 text-ink-400" /><div>Anyone scanning the QR on the printed copy sees issuer, number and status at
            <Link className="block break-all text-navy-700 hover:underline" href={`/verify/${d.verify_token}`} target="_blank">/verify/{d.verify_token.slice(0, 10)}…</Link></div></div></Card>
          <Card title="Version history" pad={false}><ul className="divide-y divide-ink-100">{d.versions.map((v: any) => (
            <li key={v.id} className="flex items-center justify-between px-4 py-2 text-sm"><span>v{v.version} · {v.filename}<span className="block text-2xs text-ink-500">{dmyhm(v.created_at)} · sha256 {v.sha256.slice(0, 12)}…{v.note ? ` · ${v.note}` : ""}</span></span>
              <a href={v.url} target="_blank" rel="noreferrer" className="text-xs text-navy-700">Open</a></li>))}</ul></Card>
          {d.ocr.filter((o: any) => o !== pendingOcr).length > 0 && <Card title="Past OCR results" pad={false}><ul className="divide-y divide-ink-100">{d.ocr.filter((o: any) => o !== pendingOcr).map((o: any) => <li key={o.id} className="flex justify-between px-4 py-2 text-xs"><span>{o.provider} · v{o.version}</span><Badge status={o.status} /></li>)}</ul></Card>}
        </div>
      </div>
      <Modal open={reject} onClose={() => setReject(false)} title="Reject document"
        footer={<Button variant="danger" loading={busy === "r"} onClick={() => run("r", () => post(`/documents/${id}/review`, { status: "REJECTED", reason }).then(() => { setReject(false); reload(); }), "Rejected")}>Reject</Button>}>
        <Field label="Reason" required><textarea className="input" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. Stamp illegible, weight not visible" /></Field>
      </Modal>
    </>
  );
}
