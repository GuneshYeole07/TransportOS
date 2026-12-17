"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, Camera, MapPin, Phone, RefreshCw, WifiOff, LogOut } from "lucide-react";
import { api, post, upload } from "@/lib/api";
import { dmyhm, inr, label, todayISO, uuid } from "@/lib/format";
import { enqueue, list, remove, toForm, QueuedPod } from "@/lib/offline";
import { Alert, Badge, Button, Field, useToast } from "@/components/ui";

/** Downscale photos on the phone: cheaper uploads on 2G/3G and low-end devices. */
async function compress(file: File, max = 1280): Promise<Blob> {
  try {
    const url = URL.createObjectURL(file);
    const img = await new Promise<HTMLImageElement>((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = url; });
    const s = Math.min(1, max / Math.max(img.width, img.height));
    const c = document.createElement("canvas"); c.width = Math.round(img.width * s); c.height = Math.round(img.height * s);
    c.getContext("2d")!.drawImage(img, 0, 0, c.width, c.height); URL.revokeObjectURL(url);
    return await new Promise<Blob>((res) => c.toBlob((b) => res(b || file), "image/jpeg", 0.72));
  } catch { return file; }
}

function SignaturePad({ onChange }: { onChange: (b: Blob | null) => void }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const drawing = useRef(false);
  const dirty = useRef(false);
  const pos = (e: any) => { const r = ref.current!.getBoundingClientRect(); const t = e.touches ? e.touches[0] : e; return [t.clientX - r.left, t.clientY - r.top]; };
  useEffect(() => { const c = ref.current!; c.width = c.offsetWidth; c.height = 160; const x = c.getContext("2d")!; x.lineWidth = 2.2; x.lineCap = "round"; x.strokeStyle = "#0f1722"; }, []);
  const start = (e: any) => { e.preventDefault(); drawing.current = true; const [x, y] = pos(e); const g = ref.current!.getContext("2d")!; g.beginPath(); g.moveTo(x, y); };
  const move = (e: any) => { if (!drawing.current) return; e.preventDefault(); const [x, y] = pos(e); const g = ref.current!.getContext("2d")!; g.lineTo(x, y); g.stroke(); dirty.current = true; };
  const end = () => { if (!drawing.current) return; drawing.current = false; if (dirty.current) ref.current!.toBlob((b) => onChange(b)); };
  const clear = () => { const c = ref.current!; c.getContext("2d")!.clearRect(0, 0, c.width, c.height); dirty.current = false; onChange(null); };
  return <div><canvas ref={ref} className="h-40 w-full touch-none rounded-md border border-ink-300 bg-white" onMouseDown={start} onMouseMove={move} onMouseUp={end} onMouseLeave={end} onTouchStart={start} onTouchMove={move} onTouchEnd={end} aria-label="Receiver signature" />
    <button type="button" onClick={clear} className="mt-1 text-xs text-navy-700">Clear signature</button></div>;
}

function PodForm({ trip, onDone }: { trip: any; onDone: () => void }) {
  const toast = useToast();
  const [f, setF] = useState<any>({ shortage_qty: "0", damage_qty: "0" });
  const [photos, setPhotos] = useState<Blob[]>([]);
  const [sig, setSig] = useState<Blob | null>(null);
  const [geo, setGeo] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (navigator.geolocation) navigator.geolocation.getCurrentPosition((p) => setGeo({ lat: p.coords.latitude, lng: p.coords.longitude, acc: Math.round(p.coords.accuracy) }), () => setGeo(false), { timeout: 10000, maximumAge: 60000 });
  }, []);
  const submit = async () => {
    if (!f.receiver_name || photos.length === 0) { toast("Receiver name and at least one photo are required", "err"); return; }
    setBusy(true);
    const item: QueuedPod = { client_ref: uuid(), trip_id: trip.id, trip_no: trip.trip_no, photos, signature: sig || undefined, queued_at: new Date().toISOString(),
      fields: { receiver_name: f.receiver_name, receiver_phone: f.receiver_phone || "", receiver_designation: f.receiver_designation || "", shortage_qty: f.shortage_qty || "0", damage_qty: f.damage_qty || "0",
        damage_notes: f.damage_notes || "", odometer_end: f.odometer_end || "", delivered_at: new Date().toISOString(), lat: geo ? String(geo.lat) : "", lng: geo ? String(geo.lng) : "", accuracy: geo ? String(geo.acc) : "" } };
    try {
      if (!navigator.onLine) throw new TypeError("offline");
      await upload(`/driver/trips/${trip.id}/pod`, toForm(item, false));
      toast("POD submitted. Office will verify it.");
      onDone();
    } catch (e: any) {
      if (e instanceof TypeError) { await enqueue(item); toast("No network – POD saved on phone, will upload automatically"); onDone(); }
      else toast(e.message, "err");
    } finally { setBusy(false); }
  };
  return (
    <div className="space-y-3">
      <Field label="Delivery photos (signed LR / goods)" required>
        <label className="flex cursor-pointer items-center justify-center gap-2 rounded-md border-2 border-dashed border-ink-300 bg-white py-5 text-sm text-ink-600"><Camera className="h-5 w-5" />Take photo ({photos.length})
          <input type="file" accept="image/*" capture="environment" multiple className="hidden" onChange={async (e) => { const fs = Array.from(e.target.files || []); const c = await Promise.all(fs.map((x) => compress(x))); setPhotos([...photos, ...c]); e.target.value = ""; }} /></label>
        {photos.length > 0 && <div className="mt-2 flex gap-2 overflow-x-auto">{photos.map((p, i) => <img key={i} src={URL.createObjectURL(p)} alt="" className="h-16 w-16 rounded object-cover" onClick={() => setPhotos(photos.filter((_, j) => j !== i))} />)}</div>}
      </Field>
      <Field label="Received by (name)" required><input className="input text-base" value={f.receiver_name || ""} onChange={(e) => setF({ ...f, receiver_name: e.target.value })} /></Field>
      <div className="grid grid-cols-2 gap-2">
        <Field label="Receiver mobile"><input className="input text-base" inputMode="tel" value={f.receiver_phone || ""} onChange={(e) => setF({ ...f, receiver_phone: e.target.value })} /></Field>
        <Field label="Designation"><input className="input text-base" value={f.receiver_designation || ""} onChange={(e) => setF({ ...f, receiver_designation: e.target.value })} /></Field>
        <Field label="Short (qty)"><input className="input text-base" inputMode="numeric" value={f.shortage_qty} onChange={(e) => setF({ ...f, shortage_qty: e.target.value })} /></Field>
        <Field label="Damaged (qty)"><input className="input text-base" inputMode="numeric" value={f.damage_qty} onChange={(e) => setF({ ...f, damage_qty: e.target.value })} /></Field>
      </div>
      {(Number(f.shortage_qty) > 0 || Number(f.damage_qty) > 0) && <Field label="What happened?"><textarea className="input text-base" rows={2} value={f.damage_notes || ""} onChange={(e) => setF({ ...f, damage_notes: e.target.value })} /></Field>}
      <Field label="Closing odometer (km)"><input className="input text-base" inputMode="numeric" value={f.odometer_end || ""} onChange={(e) => setF({ ...f, odometer_end: e.target.value })} /></Field>
      <Field label="Receiver signature"><SignaturePad onChange={setSig} /></Field>
      <p className="flex items-center gap-1 text-xs text-ink-500"><MapPin className="h-3.5 w-3.5" />{geo ? `Location captured (±${geo.acc} m)` : geo === false ? "Location not available – POD can still be submitted" : "Getting location…"}</p>
      <Button className="w-full py-3 text-base" loading={busy} onClick={submit}>Submit proof of delivery</Button>
    </div>
  );
}

function ExpenseForm({ trip, onDone }: { trip: any; onDone: () => void }) {
  const toast = useToast();
  const [f, setF] = useState<any>({ category: "DIESEL", payment_mode: "CASH" });
  const [busy, setBusy] = useState(false);
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-2">
        <Field label="Type"><select className="input text-base" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>{["DIESEL", "TOLL", "PARKING", "LOADING", "UNLOADING", "POLICE_RTO", "MISC"].map((c) => <option key={c} value={c}>{label(c)}</option>)}</select></Field>
        <Field label="Amount ₹"><input className="input text-base" inputMode="decimal" value={f.amount || ""} onChange={(e) => setF({ ...f, amount: e.target.value })} /></Field>
        {f.category === "DIESEL" && <Field label="Litres"><input className="input text-base" inputMode="decimal" value={f.litres || ""} onChange={(e) => setF({ ...f, litres: e.target.value })} /></Field>}
        <Field label="Paid by"><select className="input text-base" value={f.payment_mode} onChange={(e) => setF({ ...f, payment_mode: e.target.value })}>{["CASH", "ADVANCE", "UPI", "FASTAG", "FUEL_CARD"].map((c) => <option key={c} value={c}>{label(c)}</option>)}</select></Field>
      </div>
      <label className="flex cursor-pointer items-center justify-center gap-2 rounded-md border-2 border-dashed border-ink-300 bg-white py-4 text-sm text-ink-600"><Camera className="h-5 w-5" />{f.receipt ? "Receipt captured ✓" : "Photo of receipt"}
        <input type="file" accept="image/*" capture="environment" className="hidden" onChange={async (e) => { const x = e.target.files?.[0]; if (x) setF({ ...f, receipt: await compress(x, 1600) }); }} /></label>
      <Button className="w-full py-3" loading={busy} onClick={async () => {
        if (!f.amount) return toast("Enter the amount", "err");
        setBusy(true);
        try { const fd = new FormData(); ["category", "amount", "litres", "payment_mode"].forEach((k) => f[k] && fd.append(k, f[k])); fd.append("expense_date", todayISO()); if (f.receipt) fd.append("receipt", f.receipt, "receipt.jpg");
          await upload(`/driver/trips/${trip.id}/expenses`, fd); toast("Expense sent for approval"); onDone(); } catch (e: any) { toast(e.message, "err"); } finally { setBusy(false); }
      }}>Submit expense</Button>
    </div>
  );
}

export default function DriverApp() {
  const toast = useToast();
  const [data, setData] = useState<any>(null);
  const [me, setMe] = useState<any>(null);
  const [sel, setSel] = useState<any>(null);
  const [mode, setMode] = useState<"view" | "pod" | "expense">("view");
  const [queue, setQueue] = useState<QueuedPod[]>([]);
  const [online, setOnline] = useState(true);
  const load = useCallback(async () => {
    try { const d = await api("/driver/trips"); setData(d); if (sel) setSel(d.trips.find((t: any) => t.id === sel.id) || null); } catch { /* offline */ }
  }, [sel]);
  const sync = useCallback(async () => {
    const items = await list().catch(() => []); setQueue(items);
    if (!navigator.onLine) return;
    for (const it of items) {
      try { await upload(`/driver/trips/${it.trip_id}/pod`, toForm(it, true)); await remove(it.client_ref); toast(`Uploaded saved POD for ${it.trip_no}`); }
      catch (e: any) { if (!(e instanceof TypeError)) { await remove(it.client_ref); toast(`${it.trip_no}: ${e.message}`, "err"); } }
    }
    setQueue(await list().catch(() => []));
  }, [toast]);
  useEffect(() => {
    api("/auth/me").then((m) => { if (m.role !== "driver") window.location.replace("/"); setMe(m); }).catch(() => {});
    load(); sync(); setOnline(navigator.onLine);
    const on = () => { setOnline(true); sync(); load(); }; const off = () => setOnline(false);
    window.addEventListener("online", on); window.addEventListener("offline", off);
    return () => { window.removeEventListener("online", on); window.removeEventListener("offline", off); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const active = (data?.trips || []).filter((t: any) => !["COMPLETED", "CANCELLED"].includes(t.status));
  const past = (data?.trips || []).filter((t: any) => ["COMPLETED", "CANCELLED"].includes(t.status));
  return (
    <div className="mx-auto min-h-screen max-w-md bg-ink-50 pb-10">
      <header className="sticky top-0 z-10 flex items-center gap-2 bg-ink-950 px-4 py-3 text-white">
        {sel ? <button onClick={() => { setSel(null); setMode("view"); }} aria-label="Back"><ArrowLeft className="h-5 w-5" /></button> : <span className="flex h-7 w-7 items-center justify-center rounded bg-navy-600 text-xs font-bold">T</span>}
        <div className="min-w-0 flex-1"><div className="truncate text-sm font-semibold">{sel ? sel.trip_no : `Namaste, ${me?.full_name?.split(" ")[0] || ""}`}</div><div className="text-2xs text-ink-300">{sel ? `${sel.origin} → ${sel.destination}` : "My trips"}</div></div>
        <button onClick={() => { load(); sync(); }} aria-label="Refresh"><RefreshCw className="h-5 w-5" /></button>
        {!sel && <button onClick={async () => { await post("/auth/logout").catch(() => {}); window.location.href = "/login"; }} aria-label="Sign out"><LogOut className="h-5 w-5" /></button>}
      </header>
      {!online && <div className="flex items-center gap-2 bg-amber-100 px-4 py-2 text-xs text-amber-900"><WifiOff className="h-4 w-4" />Offline. PODs are saved on this phone and upload when network returns.</div>}
      {queue.length > 0 && <div className="bg-navy-50 px-4 py-2 text-xs text-navy-900">{queue.length} POD(s) waiting to upload: {queue.map((q) => q.trip_no.split("/").pop()).join(", ")}</div>}
      <main className="space-y-3 p-3">
        {!sel && <>
          {data && Number(data.open_advance) > 0 && <div className="rounded-md bg-white p-3 text-sm shadow-card">Open advance: <b>{inr(data.open_advance)}</b></div>}
          {active.length === 0 && data && <div className="rounded-md bg-white p-6 text-center text-sm text-ink-500">No active trips assigned to you.</div>}
          {active.map((t: any) => (
            <button key={t.id} onClick={() => setSel(t)} className="block w-full rounded-lg bg-white p-4 text-left shadow-card">
              <div className="flex items-center justify-between"><span className="font-semibold">{t.origin} → {t.destination}</span><Badge status={t.status} /></div>
              <div className="mt-1 text-sm text-ink-600">{t.goods} · {t.packages ?? "—"} pkgs</div>
              <div className="mt-1 text-xs text-ink-500"><span className="font-mono">{t.vehicle_no}</span> · LR {t.lr_number || "—"}</div>
              {t.pod?.status === "RESUBMISSION_REQUIRED" && <div className="mt-2 rounded bg-red-50 p-2 text-xs text-red-800">POD sent back: {t.pod.review_notes}</div>}
            </button>))}
          {past.length > 0 && <><div className="label px-1 pt-2">Completed</div>{past.slice(0, 8).map((t: any) => <div key={t.id} className="flex justify-between rounded-md bg-white px-3 py-2 text-sm"><span>{t.origin} → {t.destination}</span><Badge status={t.status} /></div>)}</>}
        </>}
        {sel && mode === "view" && <>
          <div className="rounded-lg bg-white p-4 shadow-card">
            <div className="mb-2 flex justify-between"><Badge status={sel.status} />{sel.pod && <Badge status={sel.pod.status}>POD: {label(sel.pod.status)}</Badge>}</div>
            <div className="text-xs text-ink-500">Pickup</div><div className="mb-2 text-sm">{sel.pickup_address}</div>
            <div className="text-xs text-ink-500">Deliver to {sel.consignee ? `· ${sel.consignee}` : ""}</div><div className="mb-2 text-sm">{sel.delivery_address}</div>
            <div className="grid grid-cols-2 gap-2 text-sm"><div><div className="text-xs text-ink-500">Goods</div>{sel.goods}</div><div><div className="text-xs text-ink-500">Weight</div>{Number(sel.weight_kg).toLocaleString("en-IN")} kg</div>
              <div><div className="text-xs text-ink-500">Vehicle</div><span className="font-mono">{sel.vehicle_no}</span></div><div><div className="text-xs text-ink-500">ETA</div>{dmyhm(sel.expected_arrival)}</div></div>
            {sel.pod?.review_notes && <div className="mt-3"><Alert tone="red" title="Office says">{sel.pod.review_notes}</Alert></div>}
          </div>
          {sel.next_statuses.length > 0 && <div className="grid grid-cols-2 gap-2">{sel.next_statuses.map((s: string) => <Button key={s} variant="secondary" className="py-3" onClick={async () => { try { await post(`/driver/trips/${sel.id}/status`, { status: s }); toast(`Marked ${label(s).toLowerCase()}`); load(); } catch (e: any) { toast(e.message, "err"); } }}>{label(s)}</Button>)}</div>}
          {["DISPATCHED", "IN_TRANSIT", "AT_CHECKPOINT", "ARRIVED", "DELIVERED"].includes(sel.status) && (!sel.pod || ["PENDING", "RESUBMISSION_REQUIRED", "REJECTED"].includes(sel.pod.status)) &&
            <Button className="w-full py-3 text-base" onClick={() => setMode("pod")}>Deliver – capture POD</Button>}
          {!["COMPLETED", "CANCELLED", "PLANNED"].includes(sel.status) && <div className="grid grid-cols-2 gap-2">
            <Button variant="secondary" className="py-3" onClick={() => setMode("expense")}>Add expense</Button>
            <Button variant="secondary" className="py-3" onClick={async () => { const r = prompt("Reason for delay?"); const m = r && prompt("Expected delay in minutes?", "60"); if (r && m) { try { await post(`/driver/trips/${sel.id}/delay`, { reason: r, delay_minutes: Number(m) }); toast("Office informed"); load(); } catch (e: any) { toast(e.message, "err"); } } }}>Report delay</Button></div>}
          <div className="rounded-lg bg-white p-3 shadow-card"><div className="label mb-1">Documents</div>{sel.documents.map((d: any) => <a key={d.id} href={d.url} target="_blank" rel="noreferrer" className="flex justify-between py-1 text-sm"><span className="text-navy-700">{d.title}</span><Badge status={d.status} /></a>)}</div>
          {sel.expenses.length > 0 && <div className="rounded-lg bg-white p-3 shadow-card"><div className="label mb-1">My expenses</div>{sel.expenses.map((e: any) => <div key={e.id} className="flex justify-between py-1 text-sm"><span>{label(e.category)} {inr(e.amount)}</span><Badge status={e.status} /></div>)}</div>}
          <a href="tel:02027650000" className="flex items-center justify-center gap-2 py-2 text-sm text-navy-700"><Phone className="h-4 w-4" />Call dispatch office</a>
        </>}
        {sel && mode === "pod" && <div className="rounded-lg bg-white p-4 shadow-card"><h2 className="mb-3 font-semibold">Proof of delivery</h2><PodForm trip={sel} onDone={() => { setMode("view"); load(); list().then(setQueue); }} /></div>}
        {sel && mode === "expense" && <div className="rounded-lg bg-white p-4 shadow-card"><h2 className="mb-3 font-semibold">Trip expense</h2><ExpenseForm trip={sel} onDone={() => { setMode("view"); load(); }} /></div>}
      </main>
    </div>
  );
}
