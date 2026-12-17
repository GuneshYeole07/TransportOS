"use client";
import Link from "next/link";
import { useState } from "react";
import { post } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { dmyhm } from "@/lib/format";
import { Alert, Badge, Button, Card, Empty, Field, KV, PageHeader, Tabs, useAction } from "@/components/ui";

export default function PodQueue() {
  const [tab, setTab] = useState("SUBMITTED,UNDER_VERIFICATION");
  const { data, reload } = useApi<any[]>(`/pods?status=${tab}`, [tab]);
  const [sel, setSel] = useState<any>(null);
  const [notes, setNotes] = useState("");
  const { busy, run } = useAction();
  const decide = (decision: string) => run(decision, async () => { await post(`/pods/${sel.id}/review`, { decision, notes: notes || null }); setSel(null); setNotes(""); reload(); },
    decision === "APPROVED" ? "POD approved – trip completed, invoice readiness rechecked" : "Sent back to driver");
  const current = sel && data?.find((p) => p.id === sel.id);
  return (
    <>
      <PageHeader title="Proof of delivery" subtitle="Verify driver-submitted PODs. Approval completes the trip and unlocks invoicing." />
      <Tabs value={tab} onChange={(v) => { setTab(v); setSel(null); }} tabs={[{ id: "SUBMITTED,UNDER_VERIFICATION", label: "Awaiting verification" }, { id: "PENDING", label: "Not yet submitted" }, { id: "RESUBMISSION_REQUIRED,REJECTED", label: "Sent back" }, { id: "APPROVED", label: "Approved" }]} />
      <div className="grid gap-4 lg:grid-cols-[380px_minmax(0,1fr)]">
        <Card pad={false}>
          {data?.length === 0 && <div className="p-4"><Empty>Queue is empty.</Empty></div>}
          <ul className="divide-y divide-ink-100">{data?.map((p) => (
            <li key={p.id}><button onClick={() => { setSel(p); setNotes(""); }} className={`block w-full px-4 py-3 text-left hover:bg-ink-50 ${sel?.id === p.id ? "bg-navy-50" : ""}`}>
              <div className="flex justify-between"><span className="font-medium">{p.trip_no}</span><Badge status={p.status} /></div>
              <div className="text-xs text-ink-600">{p.customer} · {p.route}</div>
              <div className="text-2xs text-ink-500"><span className="font-mono">{p.vehicle}</span> · {p.driver} · {dmyhm(p.submitted_at)}</div>
              {(p.shortage_qty > 0 || p.damage_qty > 0) && <Badge tone="red" className="mt-1">Shortage {p.shortage_qty} · Damage {p.damage_qty}</Badge>}</button></li>))}</ul>
        </Card>
        {current ? <Card title={`POD · ${current.trip_no}`} actions={<Link href={`/trips/${current.trip_id}`} className="text-xs text-navy-700">Open trip →</Link>}>
          <KV cols={4} items={[["Receiver", current.receiver_name], ["Phone", current.receiver_phone], ["Designation", current.receiver_designation], ["Delivered", dmyhm(current.delivered_at)],
            ["Shortage", current.shortage_qty], ["Damage", current.damage_qty], ["Location accuracy", current.location_accuracy_m ? `${current.location_accuracy_m} m` : "Not captured"], ["Captured offline", current.captured_offline ? "Yes – synced later" : "No"]]} />
          {current.damage_notes && <div className="mt-3"><Alert tone="red" title="Exception noted by driver">{current.damage_notes}</Alert></div>}
          <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-3">{current.documents.map((d: any) => (
            <a key={d.id} href={d.url} target="_blank" rel="noreferrer" className="block overflow-hidden rounded border border-ink-200">
              {d.content_type?.startsWith("image/") ? <img src={d.url} alt={d.title} className="h-40 w-full bg-ink-50 object-contain" /> : <div className="flex h-40 items-center justify-center bg-ink-50 text-xs">PDF</div>}
              <div className="flex justify-between px-2 py-1 text-2xs"><span className="truncate">{d.title}</span><Badge status={d.status} /></div></a>))}</div>
          {["SUBMITTED", "UNDER_VERIFICATION"].includes(current.status) && <div className="mt-4 space-y-3 border-t border-ink-100 pt-4">
            <Field label="Review notes" hint="Required when sending back – the driver sees this in the app"><textarea className="input" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
            <div className="flex flex-wrap gap-2">
              <Button variant="success" loading={busy === "APPROVED"} onClick={() => decide("APPROVED")}>Approve POD</Button>
              {current.status === "SUBMITTED" && <Button variant="secondary" loading={busy === "UNDER_VERIFICATION"} onClick={() => decide("UNDER_VERIFICATION")}>Mark under verification</Button>}
              <Button variant="secondary" loading={busy === "RESUBMISSION_REQUIRED"} onClick={() => decide("RESUBMISSION_REQUIRED")}>Request resubmission</Button>
              <Button variant="danger" loading={busy === "REJECTED"} onClick={() => decide("REJECTED")}>Reject</Button>
            </div></div>}
          {current.review_notes && <div className="mt-3"><Alert tone="amber" title="Reviewer notes">{current.review_notes}</Alert></div>}
        </Card> : <Card><Empty>Select a POD to review.</Empty></Card>}
      </div>
    </>
  );
}
