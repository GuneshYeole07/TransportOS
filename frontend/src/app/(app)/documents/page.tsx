"use client";
import Link from "next/link";
import { useState } from "react";
import { upload } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { dmy, label } from "@/lib/format";
import { Badge, Button, Card, DataTable, Field, Modal, PageHeader, Tabs, useAction, Alert } from "@/components/ui";
import { Can } from "@/components/session";

const TYPES = ["LR", "GR", "POD", "POD_PHOTO", "SIGNATURE", "WEIGHBRIDGE", "LOADING", "UNLOADING", "EXPENSE_RECEIPT", "FUEL_RECEIPT", "TOLL_RECEIPT", "GATE_ENTRY", "GATE_EXIT", "INVOICE", "PO", "OTHER"];

export default function Documents() {
  const [tab, setTab] = useState("all");
  const { data, loading, reload } = useApi<any[]>(tab === "all" ? "/documents" : tab === "dups" ? "/documents?duplicates=true" : null, [tab]);
  const { data: missing } = useApi<any[]>(tab === "missing" ? "/documents/missing" : null, [tab]);
  const { data: ocr } = useApi<any[]>(tab === "ocr" ? "/ocr?status=PENDING_REVIEW,FAILED" : null, [tab]);
  const { data: trips } = useApi<any[]>("/trips");
  const [up, setUp] = useState(false);
  const [f, setF] = useState<any>({ doc_type: "WEIGHBRIDGE" });
  const { busy, run } = useAction();
  return (
    <>
      <PageHeader title="Documents" subtitle="Digitised transport paperwork with versioning, verification and QR authenticity"
        actions={<Can perm="documents.write"><Button onClick={() => setUp(true)}>Upload document</Button></Can>} />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "all", label: "All documents" }, { id: "missing", label: "Missing for billing" }, { id: "ocr", label: "OCR review queue" }, { id: "dups", label: "Possible duplicates" }]} />
      {(tab === "all" || tab === "dups") && <Card pad={false}>
        <DataTable rows={data} loading={loading} search rowHref={(r) => `/documents/${r.id}`} searchKeys={["doc_no", "title", "external_ref", "trip_no"]}
          filters={[{ key: "doc_type", label: "Type", options: TYPES }, { key: "status", label: "Status", options: ["SUBMITTED", "VERIFIED", "REJECTED"] }, { key: "source", label: "Source", options: ["UPLOAD", "GENERATED", "DRIVER_APP", "PORTAL"] }]}
          cols={[
            { key: "doc_no", label: "Doc no.", render: (r) => <span className="font-mono text-xs">{r.doc_no}</span> },
            { key: "title", label: "Title", render: (r) => <span className="font-medium">{r.title}{r.is_duplicate_suspect && <Badge tone="red" className="ml-2">Duplicate?</Badge>}</span> },
            { key: "doc_type", label: "Type", render: (r) => <Badge>{label(r.doc_type)}</Badge> },
            { key: "trip_no", label: "Trip", render: (r) => r.trip_no ? <Link onClick={(e) => e.stopPropagation()} href={`/trips/${r.trip_id}`} className="text-navy-700">{r.trip_no.split("/").pop()}</Link> : "—" },
            { key: "source", label: "Source", render: (r) => label(r.source) },
            { key: "version", label: "Ver.", align: "right" },
            { key: "created_at", label: "Added", render: (r) => dmy(r.created_at) },
            { key: "status", label: "Status", render: (r) => <Badge status={r.status} /> },
          ]} />
      </Card>}
      {tab === "missing" && <Card pad={false} subtitle="Delivered trips whose customer-required documents are not yet verified" title="Documentation gaps">
        <DataTable rows={missing} search rowHref={(r) => `/trips/${r.trip_id}`} searchKeys={["trip_no", "customer"]} empty="All delivered trips are fully documented."
          cols={[{ key: "trip_no", label: "Trip", render: (r) => <span className="font-medium text-navy-800">{r.trip_no}</span> }, { key: "customer", label: "Customer" }, { key: "route", label: "Route" },
            { key: "status", label: "Trip status", render: (r) => <Badge status={r.status} /> },
            { key: "missing", label: "Missing / unverified", render: (r) => <div className="flex flex-wrap gap-1">{r.missing.map((m: any) => <Badge key={m.doc_type} status={m.state === "MISSING" ? "MISSING" : "PENDING"}>{m.doc_type}: {label(m.state)}</Badge>)}</div> }]} />
      </Card>}
      {tab === "ocr" && <Card pad={false} title="Machine-read values awaiting human approval">
        <div className="p-3"><Alert tone="blue">OCR suggestions never change financial records until someone reviews and approves them.</Alert></div>
        <DataTable rows={ocr} rowHref={(r) => `/documents/${r.document.id}`} empty="No documents waiting for OCR review."
          cols={[{ key: "doc", label: "Document", render: (r) => <span className="font-medium">{r.document.title}</span> },
            { key: "classified_type", label: "Detected type", render: (r) => r.classified_type ? label(r.classified_type) : "—" },
            { key: "fields", label: "Extracted", render: (r) => <span className="text-xs text-ink-600">{Object.entries(r.extracted || {}).slice(0, 4).map(([k, v]: any) => `${label(k)}: ${v.value}`).join(" · ") || r.error || "Nothing readable"}</span> },
            { key: "confidence", label: "Confidence", align: "right", render: (r) => r.confidence ? `${Math.round(Number(r.confidence) * 100)}%` : "—" },
            { key: "status", label: "Status", render: (r) => <Badge status={r.status} /> }]} />
      </Card>}
      <Modal open={up} onClose={() => setUp(false)} title="Upload document"
        footer={<Button loading={busy === "u"} disabled={!f.file} onClick={() => run("u", async () => {
          const fd = new FormData(); fd.append("file", f.file); fd.append("doc_type", f.doc_type);
          if (f.trip_id) fd.append("trip_id", f.trip_id); if (f.title) fd.append("title", f.title); if (f.ref) fd.append("external_ref", f.ref);
          await upload("/documents", fd); setUp(false); setF({ doc_type: "WEIGHBRIDGE" }); reload();
        }, "Uploaded – OCR queued where applicable")}>Upload</Button>}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Type"><select className="input" value={f.doc_type} onChange={(e) => setF({ ...f, doc_type: e.target.value })}>{TYPES.map((t) => <option key={t} value={t}>{label(t)}</option>)}</select></Field>
          <Field label="Trip"><select className="input" value={f.trip_id || ""} onChange={(e) => setF({ ...f, trip_id: e.target.value })}><option value="">Not linked</option>{trips?.slice(0, 200).map((t) => <option key={t.id} value={t.id}>{t.trip_no} · {t.vehicle_no}</option>)}</select></Field>
          <Field label="Title"><input className="input" value={f.title || ""} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
          <Field label="Reference no."><input className="input" value={f.ref || ""} onChange={(e) => setF({ ...f, ref: e.target.value })} /></Field>
          <Field label="File" className="sm:col-span-2" hint="PDF, JPEG, PNG, WebP · max 10 MB · file type is checked from its contents"><input type="file" accept="application/pdf,image/*" className="input" onChange={(e) => setF({ ...f, file: e.target.files?.[0] })} /></Field>
        </div>
      </Modal>
    </>
  );
}
