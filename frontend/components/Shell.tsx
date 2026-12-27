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
  const width = wide ? "max-w-7xl" : "max-w-6xl";
  return (
    <>
      <header>
        <div className={`mx-auto flex flex-wrap items-center gap-x-6 gap-y-3 px-4 py-4 sm:px-6 ${width}`}>
          <Link href="/" className="flex items-center gap-2 text-lg font-medium"><Mark className="size-5" />GOS-IP</Link>
          <nav className="nav order-last flex w-full gap-5 sm:order-none sm:w-auto" aria-label="Main">
            {NAV.map(([href, label]) => (
              <Link key={href} href={href} aria-current={path === href ? "page" : undefined}
                className={path === href ? "text-text underline underline-offset-8" : "text-muted hover:text-text"}>{label}</Link>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            {supabase && <button className="nav text-muted hover:text-text" onClick={async () => { await supabase!.auth.signOut(); router.push("/"); }}>Sign out</button>}
            <Link href="/investigations/new" className="btn-primary">New investigation</Link>
          </div>
        </div>
      </header>
      <main className={`mx-auto w-full px-4 py-8 sm:px-6 ${width}`}>{children}</main>
    </>
  );
}
