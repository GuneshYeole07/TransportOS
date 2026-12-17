"use client";
import { createContext, ReactNode, useContext, useEffect, useState } from "react";
import { api } from "@/lib/api";

export type Me = {
  id: string; full_name: string; email: string; role: string; role_name: string; scope: string; permissions: string[];
  company: { id: string; name: string; code: string }; branch: { id: string; name: string } | null;
  driver_id: string | null; customer_id: string | null; companies: { id: string; name: string }[];
};
const Ctx = createContext<{ me: Me | null; can: (p: string) => boolean }>({ me: null, can: () => false });

export function SessionProvider({ children, fallback }: { children: ReactNode; fallback?: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  useEffect(() => { api<Me>("/auth/me").then(setMe).catch(() => {}); }, []);
  if (!me) return <>{fallback ?? <div className="flex h-screen items-center justify-center text-sm text-ink-500">Loading TransportOS…</div>}</>;
  return <Ctx.Provider value={{ me, can: (p) => me.permissions.includes(p) }}>{children}</Ctx.Provider>;
}
export const useSession = () => useContext(Ctx);

export function Can({ perm, children }: { perm: string; children: ReactNode }) {
  const { can } = useSession();
  return can(perm) ? <>{children}</> : null;
}
