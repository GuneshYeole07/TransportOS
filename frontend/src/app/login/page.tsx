"use client";
import { useState } from "react";
import { post } from "@/lib/api";
import { Button, Field, Alert } from "@/components/ui";

const DEMO = [
  ["owner@demo.transportos.in", "Company Owner"], ["ops@demo.transportos.in", "Operations Manager"],
  ["dispatch@demo.transportos.in", "Dispatcher"], ["accounts.manager@demo.transportos.in", "Accounts Manager"],
  ["accountant@demo.transportos.in", "Accountant"], ["branch.mumbai@demo.transportos.in", "Branch Manager"],
  ["driver@demo.transportos.in", "Driver (mobile)"], ["customer@demo.transportos.in", "Customer portal"],
  ["superadmin@transportos.in", "Super Administrator"],
];

export default function Login() {
  const [email, setEmail] = useState("owner@demo.transportos.in");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try {
      await post("/auth/login", { email, password });
      localStorage.removeItem("tos_company");
      const next = new URLSearchParams(window.location.search).get("next");
      window.location.href = next && next.startsWith("/") ? next : "/";
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <div className="flex min-h-screen flex-col lg:flex-row">
      <div className="flex flex-col justify-between bg-ink-950 p-8 text-white lg:w-[44%] lg:p-12">
        <div className="flex items-center gap-2"><span className="flex h-8 w-8 items-center justify-center rounded bg-navy-600 text-sm font-bold">T</span><span className="text-lg font-semibold">TransportOS</span></div>
        <div className="my-10 max-w-md">
          <h1 className="text-2xl font-semibold leading-snug lg:text-3xl">Every delivered load becomes a documented, billed and collected transaction.</h1>
          <p className="mt-4 text-sm text-ink-300">Orders, dispatch, digital LR and POD, GST freight billing, automated payment reminders and bank reconciliation — in one system built for Indian FTL operators.</p>
        </div>
        <div className="hidden text-xs text-ink-500 lg:block">Demo environment · fictional data · messaging runs in sandbox mode</div>
      </div>
      <div className="flex flex-1 items-center justify-center p-6">
        <form onSubmit={submit} className="w-full max-w-sm space-y-4">
          <div><h2 className="text-lg font-semibold">Sign in</h2><p className="text-sm text-ink-500">Use your company account.</p></div>
          {err && <Alert tone="red">{err}</Alert>}
          <Field label="Email"><input className="input" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
          <Field label="Password"><input className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
          <Button type="submit" className="w-full" loading={busy}>Sign in</Button>
          <div className="rounded-md border border-ink-200 bg-white p-3">
            <div className="label mb-2">Demo accounts · password Demo@12345</div>
            <div className="grid gap-1">{DEMO.map(([e, r]) => (
              <button type="button" key={e} onClick={() => { setEmail(e); setPassword("Demo@12345"); }} className="flex justify-between rounded px-2 py-1 text-left text-xs hover:bg-ink-50">
                <span className="text-ink-700">{r}</span><span className="truncate pl-2 text-ink-400">{e.split("@")[0]}</span></button>))}</div>
          </div>
        </form>
      </div>
    </div>
  );
}
