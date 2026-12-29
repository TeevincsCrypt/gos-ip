"use client";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo } from "react";
import { HistoryView } from "@/components/HistoryView";
import { IncidentPanel } from "@/components/IncidentPanel";
import { LiveView } from "@/components/LiveView";
import { ReportView } from "@/components/ReportView";
import { Loading, Mark, Notice, RunBadge } from "@/components/ui";
import { LAYERS, pinsFor } from "@/lib/geo";
import type { Live, MapData } from "@/lib/types";
import { useLoad } from "@/lib/useLoad";

const GraphView = dynamic(() => import("@/components/GraphView"), { ssr: false, loading: () => <Loading what="the evidence graph" /> });
const IncidentMap = dynamic(() => import("@/components/IncidentMap"), { ssr: false, loading: () => <Loading what="the map" /> });
const TABS = [["report", "Report"], ["activity", "What the agents did"], ["graph", "Evidence graph"], ["map", "Map"], ["history", "History"]] as const;
const HINT: Record<(typeof TABS)[number][0], string> = {
  report: "Each claim has a rating, the quotes behind it and the reasons. Open \"How this was rated\" on any claim.",
  activity: "Every step as it was recorded, with the time, model, tokens and tool calls.",
  graph: "Select a claim to see which sources support or contradict it.",
  map: "Where the sources and the report place the incident, and how exactly. A dashed circle means only the area is known.",
  history: "Watchtower adds a version when it finds something important later. Earlier versions stay as they were.",
};
const none = () => {};

function ExampleMap() {
  const { data, error } = useLoad<MapData>("/example/map");
  const pins = useMemo(() => (data ? pinsFor(data, data.incidents, new Set(LAYERS.map(([k]) => k).filter((k) => k !== "earlier"))) : []), [data]);
  if (!data) return error ? <Notice tone="contra">{error}</Notice> : <Loading what="the map" />;
  if (!data.incidents.length) return <Notice>This investigation has no place on the map.</Notice>;
  return (
    <div className="panel grid overflow-hidden lg:h-[40rem] lg:grid-cols-[minmax(0,1fr)_24rem]">
      <div className="h-[60dvh] min-h-80 lg:h-auto"><IncidentMap pins={pins} grouped selected={data.incidents[0].id} onSelect={none} /></div>
      <aside className="border-line lg:overflow-y-auto lg:border-l" aria-label="The incident"><IncidentPanel incident={data.incidents[0]} data={data} onSelect={none} onDecide={none} error={null} /></aside>
    </div>
  );
}

function Finished({ id }: { id: string }) {
  const router = useRouter();
  const live = useLoad<Live>(`/investigations/${id}/live`);
  const asked = useSearchParams().get("view");
  const view = TABS.find(([t]) => t === asked)?.[0] ?? "report";
  if (!live.data) return live.error ? <Notice tone="contra">{live.error}</Notice> : <Loading what="the investigation" />;
  const inv = live.data.investigation;
  return (
    <>
      <p className="nav text-signal">Public example, read only</p>
      <div className="mt-1 flex flex-wrap items-start justify-between gap-3"><h1 className="max-w-3xl text-3xl font-medium sm:text-4xl">{inv.title}</h1><RunBadge status={inv.status} updated={inv.update_pending} /></div>
      <p className="mt-3 max-w-3xl text-soft">A real investigation from this app, with real sources. This is what was submitted. One statement in it is false:</p>
      <blockquote className="mt-3 max-w-3xl border-l-2 border-pine pl-4 text-lg">{inv.description}</blockquote>
      <div role="tablist" aria-label="Parts of the investigation" className="mt-8 flex gap-6 overflow-x-auto overflow-y-hidden border-b border-line">
        {TABS.map(([key, label]) => (
          <button key={key} role="tab" aria-selected={view === key} onClick={() => router.replace(`/example?view=${key}`, { scroll: false })}
            className={`-mb-px whitespace-nowrap border-b-2 pb-2.5 text-sm ${view === key ? "border-pine text-text" : "border-transparent text-muted hover:text-text"}`}>{label}</button>))}
      </div>
      <p className="mt-4 text-sm text-soft">{HINT[view]}</p>
      <div className="mt-6" role="tabpanel">
        {view === "activity" ? <LiveView live={live.data} reload={none} /> : view === "graph" ? <GraphView id={id} refreshKey="example" />
          : view === "map" ? <ExampleMap /> : view === "history" ? <HistoryView id={id} /> : <ReportView id={id} onReviewed={none} />}
      </div>
    </>
  );
}

function Example() {
  const { data, error } = useLoad<{ id: string }>("/example");
  return data ? <Finished id={data.id} /> : error ? <Notice tone="contra">{error}</Notice> : <Loading what="the example" />;
}

export default function ExamplePage() {
  return (
    <>
      <header className="mx-auto flex max-w-7xl flex-wrap items-center gap-3 px-4 py-4 sm:px-6">
        <Link href="/" className="mr-auto flex items-center gap-2 text-lg font-medium"><Mark className="size-5" />GOS-IP</Link>
        <Link href="/investigations/new" className="btn-primary">Start your own</Link>
      </header>
      <main className="mx-auto w-full max-w-7xl px-4 py-8 sm:px-6"><Suspense fallback={<Loading what="the example" />}><Example /></Suspense></main>
    </>
  );
}
