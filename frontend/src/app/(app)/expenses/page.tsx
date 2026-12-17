"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { post, upload } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr, dmy, label, todayISO } from "@/lib/format";
import { Alert, Badge, Button, Card, DataTable, Field, Modal, PageHeader, Tabs, useAction } from "@/components/ui";
import { Can, useSession } from "@/components/session";

const CATS = ["DIESEL", "TOLL", "PARKING", "DRIVER_ALLOWANCE", "LOADING", "UNLOADING", "MAINTENANCE", "POLICE_RTO", "MISC"];

export default function Expenses() {
  const [tab, setTab] = useState("pending");
  const { data, loading, reload } = useApi<any[]>(tab === "pending" ? "/expenses?status=PENDING" : tab === "all" ? "/expenses" : null, [tab]);
  const { data: summary } = useApi<any>(tab === "analysis" ? "/expenses/summary" : null, [tab]);
  const { data: trips } = useApi<any[]>("/trips");
  const { can } = useSession();
  const [add, setAdd] = useState(false);
  const [f, setF] = useState<any>({ category: "DIESEL", expense_date: todayISO(), payment_mode: "CASH" });
  const { busy, run } = useAction();
  useEffect(() => { const t = new URLSearchParams(window.location.search).get("trip"); if (t) { setF((x: any) => ({ ...x, trip_id: t })); setAdd(true); } }, []);
  const review = (e: any, decision: string) => {
    const reason = decision === "REJECTED" ? prompt("Reason for rejection") : null;
    if (decision === "REJECTED" && !reason) return;
    run(e.id + decision, () => post(`/expenses/${e.id}/review`, { decision, reason }).then(reload), decision === "APPROVED" ? "Approved" : "Rejected");
  };
  return (
    <>
      <PageHeader title="Expenses & fuel" subtitle="Trip costs with receipts, approvals and fuel-efficiency checks"
        actions={<Can perm="expenses.submit"><Button onClick={() => setAdd(true)}>Record expense</Button></Can>} />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "pending", label: "Awaiting approval" }, { id: "all", label: "All expenses" }, { id: "analysis", label: "Expected vs actual & fuel" }]} />
      {tab !== "analysis" && <Card pad={false}>
        <DataTable rows={data} loading={loading} search searchKeys={["trip_no", "vehicle_no", "vendor", "reference_no", "category"]}
          filters={[{ key: "category", label: "Category", options: CATS }, { key: "status", label: "Status", options: ["PENDING", "APPROVED", "REJECTED"] }]}
          cols={[
            { key: "expense_date", label: "Date", render: (r) => dmy(r.expense_date) },
            { key: "category", label: "Category", render: (r) => <div>{label(r.category)}{r.fuel && <div className="text-2xs text-ink-500">{r.fuel.litres} L @ ₹{r.fuel.rate_per_litre}</div>}</div> },
            { key: "trip_no", label: "Trip / vehicle", render: (r) => <div>{r.trip_no ? <Link className="text-navy-700" href={`/trips/${r.trip_id}`}>{r.trip_no.split("/").pop()}</Link> : "—"}<div className="font-mono text-2xs text-ink-500">{r.vehicle_no}</div></div> },
            { key: "vendor", label: "Vendor / ref", render: (r) => <div>{r.vendor || "—"}<div className="text-2xs text-ink-500">{r.reference_no}</div></div> },
            { key: "payment_mode", label: "Paid by", render: (r) => label(r.payment_mode) },
            { key: "amount", label: "Amount", align: "right", render: (r) => inr(r.amount), sort: (r) => Number(r.amount) },
            { key: "receipt", label: "Receipt", render: (r) => r.receipt ? <div className="flex flex-col gap-0.5"><Link className="text-xs text-navy-700" href={`/documents/${r.receipt.id}`}>View</Link>
              {r.ocr && <Badge status={r.ocr.status}>{r.ocr.status === "PENDING_REVIEW" ? `OCR: ${r.ocr.extracted?.amount ? inr(r.ocr.extracted.amount.value) : "check"}` : `OCR ${label(r.ocr.status)}`}</Badge>}
              {r.receipt.is_duplicate_suspect && <Badge tone="red">Duplicate?</Badge>}</div> : <span className="text-2xs text-amber-700">No receipt</span> },
            { key: "status", label: "Status", render: (r) => r.status === "PENDING" && can("expenses.approve") ? <div className="flex gap-1" onClick={(e) => e.stopPropagation()}>
              <Button size="sm" variant="success" loading={busy === r.id + "APPROVED"} onClick={() => review(r, "APPROVED")}>Approve</Button>
              <Button size="sm" variant="secondary" loading={busy === r.id + "REJECTED"} onClick={() => review(r, "REJECTED")}>Reject</Button></div> : <Badge status={r.status} /> },
          ]} />
      </Card>}
      {tab === "analysis" && summary && <div className="space-y-4">
        <Card title="Fuel efficiency anomalies" subtitle="Trips more than 15% below the vehicle's expected km/L — flagged with evidence, not accusations" pad={false}>
          <DataTable rows={summary.fuel_anomalies} empty="No anomalies." rowHref={(r) => `/trips/${r.trip_id}`}
            cols={[{ key: "trip_no", label: "Trip" }, { key: "vehicle", label: "Vehicle", render: (r) => <span className="font-mono text-xs">{r.vehicle}</span> },
              { key: "evidence", label: "Evidence" }, { key: "deviation_pct", label: "Deviation", align: "right", render: (r) => `${r.deviation_pct}%` },
              { key: "severity", label: "Severity", render: (r) => <Badge status={r.severity} /> }]} />
        </Card>
        <Card title="Expected vs actual diesel" subtitle={`Expected = km ÷ expected km/L × average rate (₹${summary.avg_diesel_rate.toFixed(2)}/L)`} pad={false}>
          <DataTable rows={summary.trips} rowHref={(r) => `/trips/${r.trip_id}`}
            cols={[{ key: "trip_no", label: "Trip" }, { key: "km", label: "Km", align: "right" }, { key: "expected_diesel", label: "Expected diesel", align: "right", render: (r) => inr(r.expected_diesel) },
              { key: "actual_diesel", label: "Actual diesel", align: "right", render: (r) => <span className={r.actual_diesel > r.expected_diesel * 1.15 ? "font-semibold text-red-700" : ""}>{inr(r.actual_diesel)}</span> },
              { key: "actual_total", label: "All expenses", align: "right", render: (r) => inr(r.actual_total) }]} />
        </Card></div>}
      <Modal open={add} onClose={() => setAdd(false)} title="Record expense" wide
        footer={<Button loading={busy === "add"} onClick={() => run("add", async () => {
          const fd = new FormData();
          Object.entries(f).forEach(([k, v]: any) => { if (v !== undefined && v !== null && v !== "" && k !== "receipt") fd.append(k, v); });
          if (f.receipt) fd.append("receipt", f.receipt);
          await upload("/expenses", fd); setAdd(false); setF({ category: "DIESEL", expense_date: todayISO(), payment_mode: "CASH" }); reload();
        }, "Expense submitted for approval")}>Submit</Button>}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Category" required><select className="input" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>{CATS.map((c) => <option key={c} value={c}>{label(c)}</option>)}</select></Field>
          <Field label="Trip"><select className="input" value={f.trip_id || ""} onChange={(e) => setF({ ...f, trip_id: e.target.value })}><option value="">Not trip-specific</option>{trips?.map((t) => <option key={t.id} value={t.id}>{t.trip_no} · {t.vehicle_no}</option>)}</select></Field>
          <Field label="Amount (₹)" required><input className="input" inputMode="decimal" value={f.amount || ""} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>
          <Field label="Date" required><input type="date" className="input" value={f.expense_date} onChange={(e) => setF({ ...f, expense_date: e.target.value })} /></Field>
          {f.category === "DIESEL" && <><Field label="Litres" required><input className="input" inputMode="decimal" value={f.litres || ""} onChange={(e) => setF({ ...f, litres: e.target.value })} /></Field>
            <Field label="Odometer at fill"><input className="input" inputMode="numeric" value={f.odometer_km || ""} onChange={(e) => setF({ ...f, odometer_km: e.target.value })} /></Field></>}
          <Field label="Vendor"><input className="input" value={f.vendor || ""} onChange={(e) => setF({ ...f, vendor: e.target.value })} /></Field>
          <Field label="Bill / reference no."><input className="input" value={f.reference_no || ""} onChange={(e) => setF({ ...f, reference_no: e.target.value })} /></Field>
          <Field label="Paid by"><select className="input" value={f.payment_mode} onChange={(e) => setF({ ...f, payment_mode: e.target.value })}>{["CASH", "ADVANCE", "FASTAG", "FUEL_CARD", "UPI", "BANK"].map((m) => <option key={m} value={m}>{label(m)}</option>)}</select></Field>
          <Field label="Receipt photo / PDF" hint="Receipts are OCR-read; values need approval"><input type="file" accept="image/*,application/pdf" capture="environment" className="input" onChange={(e) => setF({ ...f, receipt: e.target.files?.[0] })} /></Field>
        </div>
        {!f.trip_id && f.category === "DIESEL" && <div className="mt-3"><Alert>Diesel entries need a trip (or vehicle) so fuel efficiency can be checked.</Alert></div>}
      </Modal>
    </>
  );
}
