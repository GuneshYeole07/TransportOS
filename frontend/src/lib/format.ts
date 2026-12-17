export function inr(v: any, opts: { decimals?: boolean; compact?: boolean } = {}): string {
  const n = Number(v ?? 0);
  if (!isFinite(n)) return "—";
  if (opts.compact) {
    const a = Math.abs(n);
    if (a >= 1e7) return `₹${(n / 1e7).toFixed(2)} Cr`;
    if (a >= 1e5) return `₹${(n / 1e5).toFixed(2)} L`;
    if (a >= 1e3) return `₹${(n / 1e3).toFixed(1)}k`;
  }
  const d = opts.decimals ? 2 : 0;
  const fixed = Math.abs(n).toFixed(d);
  const [w, f] = fixed.split(".");
  let out = w;
  if (w.length > 3) {
    const head = w.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ",");
    out = `${head},${w.slice(-3)}`;
  }
  return `${n < 0 ? "-" : ""}₹${out}${f ? "." + f : ""}`;
}

export function dmy(v?: string | null): string {
  if (!v) return "—";
  const d = new Date(v.length === 10 ? v + "T00:00:00" : v);
  if (isNaN(d.getTime())) return v;
  const p = (x: number) => String(x).padStart(2, "0");
  return `${p(d.getDate())}/${p(d.getMonth() + 1)}/${d.getFullYear()}`;
}

export function dmyhm(v?: string | null): string {
  if (!v) return "—";
  const d = new Date(v);
  if (isNaN(d.getTime())) return v;
  const p = (x: number) => String(x).padStart(2, "0");
  return `${dmy(v)} ${p(d.getHours())}:${p(d.getMinutes())}`;
}

export function ago(v?: string | null): string {
  if (!v) return "";
  const s = (Date.now() - new Date(v).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

export const label = (s?: string | null) => (s ? s.replace(/_/g, " ").toLowerCase().replace(/^\w/, (c) => c.toUpperCase()) : "—");
export const todayISO = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
export const uuid = () => (typeof crypto !== "undefined" && (crypto as any).randomUUID ? (crypto as any).randomUUID() :
  "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => { const r = (Math.random() * 16) | 0; return (c === "x" ? r : (r & 0x3) | 0x8).toString(16); }));
