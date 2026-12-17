"use client";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ShieldCheck, ShieldAlert } from "lucide-react";
import { api } from "@/lib/api";
import { dmyhm, label } from "@/lib/format";

export default function Verify() {
  const { token } = useParams<{ token: string }>();
  const [d, setD] = useState<any>(null);
  useEffect(() => { api(`/public/verify/${token}`).then(setD).catch(() => setD({ valid: false, message: "Could not verify right now." })); }, [token]);
  if (!d) return <div className="p-10 text-center text-sm text-ink-500">Verifying…</div>;
  return (
    <div className="mx-auto max-w-md p-6">
      <div className={`rounded-lg border p-5 ${d.valid ? "border-emerald-200 bg-emerald-50" : "border-red-200 bg-red-50"}`}>
        <div className="flex items-center gap-2">{d.valid ? <ShieldCheck className="h-6 w-6 text-emerald-700" /> : <ShieldAlert className="h-6 w-6 text-red-700" />}<h1 className="font-semibold">{d.valid ? "Genuine document" : "Not verified"}</h1></div>
        <p className="mt-1 text-sm">{d.message}</p>
        {d.doc_no && <dl className="mt-4 space-y-1 text-sm">
          {[["Issued by", d.issuer], ["Document", `${label(d.doc_type)} · ${d.reference || d.doc_no}`], ["System no.", d.doc_no], ["Status", label(d.status)], ["Issued", dmyhm(d.issued_at)], ["Version", d.version], ["Fingerprint", d.sha256?.slice(0, 16) + "…"]].map(([k, v]) =>
            <div key={k} className="flex justify-between gap-3"><dt className="text-ink-600">{k}</dt><dd className="text-right font-medium">{v}</dd></div>)}</dl>}
      </div>
      <p className="mt-3 text-center text-2xs text-ink-400">TransportOS document verification</p>
    </div>
  );
}
