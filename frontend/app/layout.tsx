import type { Metadata } from "next";
import type { ReactNode } from "react";
import "@fontsource-variable/schibsted-grotesk";
import "@fontsource/ibm-plex-mono/400.css";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "GOS-IP: evidence-backed incident intelligence", template: "%s | GOS-IP" },
  description: "Six AI agents investigate a public incident report, check every claim against independent sources and show the evidence.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="en"><body className="min-h-dvh antialiased">{children}</body></html>;
}
