"use client";
import { useEffect, useState } from "react";
import { Button, Field, Modal, useAction } from "./ui";

export type FieldDef = { key: string; label: string; type?: "text" | "date" | "number" | "select" | "checkbox" | "textarea"; options?: [string, string][]; required?: boolean; hint?: string; full?: boolean };

export function FormModal({ open, onClose, title, fields, initial, onSubmit, submitLabel = "Save" }:
  { open: boolean; onClose: () => void; title: string; fields: FieldDef[]; initial?: any; onSubmit: (v: any) => Promise<any>; submitLabel?: string }) {
  const [v, setV] = useState<any>(initial || {});
  const { busy, run } = useAction();
  useEffect(() => { if (open) setV(initial || {}); }, [open, initial]);
  const submit = () => {
    const out: any = {};
    for (const f of fields) {
      let x = v[f.key];
      if (x === "" || x === undefined) x = f.type === "checkbox" ? false : null;
      if (f.type === "number" && x !== null) x = Number(x);
      out[f.key] = x;
    }
    run("save", async () => { await onSubmit(out); onClose(); }, "Saved");
  };
  return (
    <Modal open={open} onClose={onClose} title={title} wide footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy === "save"} onClick={submit}>{submitLabel}</Button></>}>
      <div className="grid gap-3 sm:grid-cols-2">
        {fields.map((f) => (
          <Field key={f.key} label={f.label} required={f.required} hint={f.hint} className={f.full || f.type === "textarea" ? "sm:col-span-2" : ""}>
            {f.type === "select" ? <select className="input" value={v[f.key] ?? ""} onChange={(e) => setV({ ...v, [f.key]: e.target.value })}>
              {!f.required && <option value="">—</option>}{f.options!.map(([val, lab]) => <option key={val} value={val}>{lab}</option>)}</select>
              : f.type === "checkbox" ? <input type="checkbox" className="h-4 w-4" checked={!!v[f.key]} onChange={(e) => setV({ ...v, [f.key]: e.target.checked })} />
              : f.type === "textarea" ? <textarea className="input" rows={3} value={v[f.key] ?? ""} onChange={(e) => setV({ ...v, [f.key]: e.target.value })} />
              : <input className="input" type={f.type === "date" ? "date" : "text"} inputMode={f.type === "number" ? "decimal" : undefined} value={v[f.key] ?? ""} onChange={(e) => setV({ ...v, [f.key]: e.target.value })} />}
          </Field>))}
      </div>
    </Modal>
  );
}
