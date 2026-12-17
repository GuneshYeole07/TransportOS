import "./globals.css";
import type { Metadata, Viewport } from "next";
import { ToastProvider } from "@/components/ui";

export const metadata: Metadata = { title: "TransportOS", description: "Transport operations & paper-to-payment platform" };
export const viewport: Viewport = { width: "device-width", initialScale: 1, themeColor: "#0f1722" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return <html lang="en-IN"><body><ToastProvider>{children}</ToastProvider></body></html>;
}
