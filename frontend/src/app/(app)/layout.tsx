"use client";
import { useEffect } from "react";
import { SessionProvider, useSession } from "@/components/session";
import { Shell } from "@/components/shell";

function Gate({ children }: { children: React.ReactNode }) {
  const { me } = useSession();
  useEffect(() => {
    if (me?.role === "driver") window.location.replace("/driver");
    if (me?.role === "customer") window.location.replace("/portal");
  }, [me]);
  if (me?.role === "driver" || me?.role === "customer") return null;
  return <Shell>{children}</Shell>;
}

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return <SessionProvider><Gate>{children}</Gate></SessionProvider>;
}
