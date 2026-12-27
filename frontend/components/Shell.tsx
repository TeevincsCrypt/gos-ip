"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { ReactNode } from "react";
import { supabase } from "@/lib/auth";
import type { Notification } from "@/lib/types";
import { useLoad } from "@/lib/useLoad";
import { Mark } from "./ui";

const NAV = [["/dashboard", "Dashboard"], ["/investigations", "Investigations"], ["/map", "Geospatial intelligence"], ["/watchtower", "Watchtower"]] as const;

export function Shell({ children, wide, full }: { children: ReactNode; wide?: boolean; full?: boolean }) {
  const path = usePathname();
  const router = useRouter();
  const { data } = useLoad<{ items: Notification[]; unread: number }>("/notifications", () => 60_000);
  const width = full ? "max-w-none" : wide ? "max-w-7xl" : "max-w-6xl";
  return (
    <>
      <header>
        <div className={`mx-auto flex flex-wrap items-center gap-x-6 gap-y-3 px-4 py-4 sm:px-6 ${width}`}>
          <Link href="/" className="flex items-center gap-2 text-lg font-medium"><Mark className="size-5" />GOS-IP</Link>
          <nav className="nav order-last flex w-full flex-wrap gap-x-5 gap-y-2 lg:order-none lg:w-auto" aria-label="Main">
            {NAV.map(([href, label]) => (
              <Link key={href} href={href} aria-current={path === href ? "page" : undefined}
                className={path === href ? "text-text underline underline-offset-8" : "text-muted hover:text-text"}>{label}</Link>
            ))}
            <Link href="/notifications" aria-current={path === "/notifications" ? "page" : undefined} className={path === "/notifications" ? "text-text underline underline-offset-8" : "text-muted hover:text-text"}>
              Notifications{data && data.unread > 0 && <span className="ml-1.5 rounded-full bg-contra px-1.5 py-0.5 text-card">{data.unread}<span className="sr-only"> unread</span></span>}
            </Link>
          </nav>
          <div className="ml-auto flex items-center gap-3">
            {supabase && <button className="nav text-muted hover:text-text" onClick={async () => { await supabase!.auth.signOut(); router.push("/"); }}>Sign out</button>}
            <Link href="/investigations/new" className="btn-primary">New investigation</Link>
          </div>
        </div>
      </header>
      <main className={full ? "w-full pt-2" : `mx-auto w-full px-4 py-8 sm:px-6 ${width}`}>{children}</main>
    </>
  );
}
