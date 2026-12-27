"use client";
import Link from "next/link";
import { Shell } from "@/components/Shell";
import { Loading, Notice } from "@/components/ui";
import { SchedulerNotice } from "@/components/WatchView";
import { ago, due, every } from "@/lib/labels";
import type { Investigation, Overview } from "@/lib/types";
import { useLoad } from "@/lib/useLoad";

const STATUS = { active: "Watching", paused: "Paused", stopped: "Stopped", expired: "Period ended" };

export default function WatchtowerPage() {
  const { data, error } = useLoad<Overview>("/watch", () => 20_000);
  const all = useLoad<Investigation[]>("/investigations");
  const open = new Set(data?.sessions.filter((s) => s.status === "active" || s.status === "paused").map((s) => s.investigation_id));
  const seen = new Set(data?.sessions.map((s) => s.investigation_id));
  const eligible = all.data?.filter((i) => i.data_mode === "live" && i.status === "completed" && !seen.has(i.id)) ?? [];
  return (
    <Shell wide>
      <h1 className="text-3xl font-medium sm:text-4xl">Watchtower</h1>
      <p className="mt-2 max-w-2xl text-soft">Follows approved investigations from the server and reports what changes. It runs whether or not you have GOS-IP open.</p>
      <div className="mt-6 space-y-4">
        {(error ?? all.error) && <Notice tone="contra">{error ?? all.error}</Notice>}
        {!data ? !error && <Loading what="monitoring" /> : (
          <>
            <SchedulerNotice scheduler={data.scheduler} />
            {data.sessions.length > 0 && (
              <div className="panel overflow-x-auto"><table className="w-full min-w-[820px] text-left text-sm">
                <thead className="border-b border-line text-muted"><tr>{["Investigation", "Status", "Last check", "Next check", "Checks", "New sources", "Material findings"].map((h) => <th key={h} className="px-4 py-2.5 font-normal">{h}</th>)}</tr></thead>
                <tbody className="divide-y divide-line">{data.sessions.map((s) => (
                  <tr key={s.id} className="align-top hover:bg-raised">
                    <td className="max-w-sm px-4 py-3"><Link href={`/investigations/${s.investigation_id}?view=watch`} className="font-medium hover:underline">{s.title}</Link><div className="text-muted">{s.last_summary ?? "No completed check yet"}</div></td>
                    <td className="px-4 py-3">{s.running ? "Checking now" : STATUS[s.status]}<div className="text-muted">{s.status === "active" ? every(s.interval_minutes) : s.status_reason}</div>{s.consecutive_failures > 0 && <div className="text-contra">{s.consecutive_failures} failed in a row</div>}</td>
                    <td className="whitespace-nowrap px-4 py-3">{s.last_success_at ? ago(s.last_success_at) : "None"}</td>
                    <td className="whitespace-nowrap px-4 py-3">{s.status === "active" && s.next_run_at ? due(s.next_run_at) : "None"}</td>
                    <td className="px-4 py-3 tabular-nums">{s.cycles}</td><td className="px-4 py-3 tabular-nums">{s.new_sources}</td><td className="px-4 py-3 tabular-nums">{s.developments}</td>
                  </tr>))}</tbody></table></div>)}
            <section className={data.sessions.length ? "pt-6" : ""}>
              <h2 className="text-lg font-medium">{open.size || data.sessions.length ? "Ready to watch" : "Nothing is being watched yet"}</h2>
              {eligible.length ? <ul className="mt-2 divide-y divide-line border-y border-line">{eligible.map((i) => (
                <li key={i.id} className="flex flex-wrap items-center justify-between gap-3 py-3"><Link href={`/investigations/${i.id}`} className="hover:underline">{i.title}</Link><Link href={`/investigations/${i.id}?view=watch`} className="btn-quiet">Set up Watchtower</Link></li>))}</ul>
                : all.data && <p className="mt-1 max-w-2xl text-sm text-soft">Approve the report of a real investigation, and it can be watched from here. The demo cannot be watched, because its sources are fictional and never change.</p>}
            </section>
            <p className="pt-4 text-sm text-muted">{data.scheduler.alive && `Scheduler last reported ${ago(data.scheduler.last_seen!)}. `}Shared allowance used in the last 24 hours: {data.usage.searches} of {data.usage.search_limit} searches, {data.usage.ai_calls} of {data.usage.ai_limit} AI calls. When it runs out, checks are postponed and marked as postponed.</p>
          </>)}
      </div>
    </Shell>
  );
}
