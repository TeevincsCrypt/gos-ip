"use client";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import dynamic from "next/dynamic";
import { LiveView } from "@/components/LiveView";
import { ReportView } from "@/components/ReportView";
import { Shell } from "@/components/Shell";
import { Loading, Notice, RunBadge, SyntheticNotice } from "@/components/ui";
import type { Live } from "@/lib/types";
import { useLoad } from "@/lib/useLoad";

const GraphView = dynamic(() => import("@/components/GraphView"), { ssr: false, loading: () => <Loading what="the evidence graph" /> });
const TABS = [["activity", "Activity"], ["report", "Report"], ["graph", "Evidence graph"]] as const;

function Investigation() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const live = useLoad<Live>(`/investigations/${id}/live`, (d) => (["queued", "running"].includes(d.investigation.status) ? 2000 : null));
  const inv = live.data?.investigation;
  const hasReport = !!inv && ["awaiting_review", "completed", "rejected"].includes(inv.status);
  const asked = useSearchParams().get("view");
  const view = TABS.some(([t]) => t === asked) ? asked : hasReport ? "report" : "activity";

  if (!inv) return live.error ? <Notice tone="contra">{live.error}</Notice> : <Loading what="the investigation" />;
  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h1 className="max-w-3xl text-3xl font-medium sm:text-4xl">{inv.title}</h1><RunBadge status={inv.status} />
      </div>
      <div className="mt-4 space-y-3">
        {inv.data_mode === "synthetic_demo" && <SyntheticNotice />}
        {live.error && <Notice tone="contra">{live.error}</Notice>}
      </div>
      <div role="tablist" aria-label="Investigation views" className="mt-6 flex gap-6 border-b border-line">
        {TABS.map(([key, label]) => (
          <button key={key} role="tab" aria-selected={view === key} onClick={() => router.replace(`/investigations/${id}?view=${key}`, { scroll: false })}
            className={`-mb-px border-b-2 pb-2.5 text-sm ${view === key ? "border-pine text-text" : "border-transparent text-muted hover:text-text"}`}>{label}</button>
        ))}
      </div>
      <div className="mt-6" role="tabpanel">
        {view === "activity" ? <LiveView live={live.data!} reload={live.reload} />
          : view === "graph" ? <GraphView id={id} refreshKey={`${inv.status}-${inv.current_stage}`} />
          : hasReport ? <ReportView id={id} key={inv.status} onReviewed={live.reload} />
          : <Notice>The report appears here when the agents finish. The Activity tab shows progress.</Notice>}
      </div>
    </>
  );
}

export default function InvestigationPage() {
  return <Suspense fallback={<Loading what="the investigation" />}><Shell wide><Investigation /></Shell></Suspense>;
}
