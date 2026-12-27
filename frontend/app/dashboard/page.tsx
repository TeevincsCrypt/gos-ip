"use client";
import Link from "next/link";
import { DemoButton } from "@/components/DemoButton";
import { InvestigationTable } from "@/components/InvestigationTable";
import { Scene } from "@/components/Scene";
import { Shell } from "@/components/Shell";
import { Loading, Notice } from "@/components/ui";
import { when } from "@/lib/labels";
import type { Dashboard } from "@/lib/types";
import { useLoad } from "@/lib/useLoad";

export default function DashboardPage() {
  const { data, error } = useLoad<Dashboard>("/dashboard", (d) => (d.metrics.active ? 4000 : null));
  const m = data?.metrics;
  return (
    <Shell>
      <h1 className="text-3xl font-medium sm:text-4xl">Dashboard</h1>
      <div className="relative isolate mt-5 h-36 overflow-hidden rounded-2xl sm:h-52"><Scene position="object-[50%_78%]" priority /></div>
      {error && <div className="mt-4"><Notice tone="contra">{error}</Notice></div>}
      {!data ? !error && <Loading what="your investigations" /> : (
        <>
          <dl className="mt-4 grid grid-cols-2 border-b border-line sm:grid-cols-4">
            {([["Investigations", m!.total], ["In progress", m!.active], ["Need review", m!.awaiting_review], ["Approved", m!.completed]] as const).map(([k, v]) => (
              <div key={k} className="py-4"><dt className="text-sm text-muted">{k}</dt><dd className="mt-1 text-3xl font-medium tabular-nums">{v}</dd></div>
            ))}
          </dl>
          {m!.failed > 0 && <p className="mt-3 text-sm text-contra">{m!.failed} stopped before finishing. Open one to resume it.</p>}
          {data.recent.length === 0 ? (
            <div className="panel mt-8 p-8">
              <h2 className="text-lg font-medium">No investigations yet</h2>
              <p className="mt-1 max-w-lg text-sm text-soft">Submit a report to investigate, or run the synthetic demo to see the whole process first.</p>
              <div className="mt-5 flex flex-wrap gap-3"><Link href="/investigations/new" className="btn-primary">New investigation</Link><DemoButton /></div>
            </div>
          ) : (
            <div className="mt-8 grid gap-8 lg:grid-cols-[1fr_20rem]">
              <section className="min-w-0">
                <div className="mb-3 flex items-center justify-between"><h2 className="font-medium">Recent investigations</h2><Link href="/investigations" className="text-sm text-signal hover:underline">View all</Link></div>
                <InvestigationTable rows={data.recent} />
                <div className="mt-4"><DemoButton /></div>
              </section>
              <section>
                <h2 className="mb-3 font-medium">Recent activity</h2>
                <ol className="space-y-3 text-sm">
                  {data.activity.map((e) => (
                    <li key={e.id}><Link href={`/investigations/${e.investigation_id}`} className="text-soft hover:text-text">{e.message}</Link><div className="text-muted">{when(e.created_at)}</div></li>
                  ))}
                </ol>
              </section>
            </div>
          )}
        </>
      )}
    </Shell>
  );
}
