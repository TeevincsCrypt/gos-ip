import type { Metadata } from "next";
import { Suspense } from "react";
import { ContributeForm } from "@/components/ContributeForm";
import { Loading, Mark } from "@/components/ui";

// The address is the key to the form, so it stays out of search engines and of the sites a visitor goes to next.
export const metadata: Metadata = { title: "Send evidence | GOS-IP", robots: { index: false, follow: false }, referrer: "no-referrer" };

export default function ContributePage() {
  return (
    <main className="mx-auto max-w-2xl px-4 py-8 sm:py-12">
      <p className="flex items-center gap-2 text-lg font-medium"><Mark className="size-6" />GOS-IP</p>
      <Suspense fallback={<Loading what="the form" />}><ContributeForm /></Suspense>
    </main>
  );
}
