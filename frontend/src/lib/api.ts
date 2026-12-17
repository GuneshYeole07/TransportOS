export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

function detail(body: any): string {
  if (!body) return "Request failed";
  if (typeof body.detail === "string") return body.detail;
  if (Array.isArray(body.detail)) return body.detail.map((d: any) => `${(d.loc || []).slice(-1)[0]}: ${d.msg}`).join("; ");
  return "Request failed";
}

export async function api<T = any>(path: string, opts: RequestInit & { json?: any } = {}): Promise<T> {
  const headers: Record<string, string> = { "X-Requested-With": "TransportOS", ...(opts.headers as any) };
  if (typeof window !== "undefined") {
    const co = window.localStorage.getItem("tos_company");  // super-admin company switch
    if (co) headers["X-Company-Id"] = co;
  }
  let body = opts.body;
  if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(opts.json); }
  const res = await fetch(`/api/v1${path}`, { ...opts, body, headers, credentials: "same-origin" });
  if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/") && !path.startsWith("/public/")) {
    window.location.href = `/login?next=${encodeURIComponent(window.location.pathname)}`;
  }
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) throw new ApiError(res.status, detail(data));
  return data as T;
}

export const post = <T = any>(path: string, json?: any, extra: RequestInit = {}) => api<T>(path, { method: "POST", json: json ?? {}, ...extra });
export const put = <T = any>(path: string, json?: any) => api<T>(path, { method: "PUT", json });
export const patch = <T = any>(path: string, json?: any) => api<T>(path, { method: "PATCH", json });
export const upload = <T = any>(path: string, form: FormData) => api<T>(path, { method: "POST", body: form });
export const qs = (o: Record<string, any>) => {
  const p = Object.entries(o).filter(([, v]) => v !== undefined && v !== null && v !== "" && v !== false);
  return p.length ? "?" + p.map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join("&") : "";
};
