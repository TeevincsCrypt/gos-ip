"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { ReactNode } from "react";
import { supabase } from "@/lib/auth";
import { Mark } from "./ui";

const NAV = [["/dashboard", "Dashboard"], ["/investigations", "History"]] as const;

export function Shell({ children, wide }: { children: ReactNode; wide?: boolean }) {
  const path = usePathname();
  const router = useRouter();
  return (
    <>
      <header className="border-b border-line">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3 sm:px-6">
          <Link href="/" className="flex items-center gap-2 font-semibold"><Mark className="size-5 text-signal" />GOS-IP</Link>
          <nav className="flex gap-4 text-sm" aria-label="Main">
            {NAV.map(([href, label]) => (
              <Link key={href} href={href} aria-current={path === href ? "page" : undefined}
                className={path === href ? "text-paper underline decoration-signal underline-offset-8" : "text-muted hover:text-paper"}>{label}</Link>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            {supabase && <button className="text-sm text-muted hover:text-paper" onClick={async () => { await supabase!.auth.signOut(); router.push("/"); }}>Sign out</button>}
            <Link href="/investigations/new" className="btn-primary">New investigation</Link>
          </div>
        </div>
      </header>
      <main className={`mx-auto w-full px-4 py-8 sm:px-6 ${wide ? "max-w-7xl" : "max-w-6xl"}`}>{children}</main>
    </>
  );
}
