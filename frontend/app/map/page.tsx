"use client";
import dynamic from "next/dynamic";
import { useMemo, useRef, useState } from "react";
import { IncidentPanel, LinkButtons } from "@/components/IncidentPanel";
import { Shell } from "@/components/Shell";
import { Loading, Notice } from "@/components/ui";
import { message, post } from "@/lib/api";
import { applyFilters, dateOf, LAYERS, layersOf, NO_FILTERS, patterns, pinsFor, PRECISION, type Basis, type Filters, type Layer } from "@/lib/geo";
import { runStatus, words } from "@/lib/labels";
import type { MapData } from "@/lib/types";
import { useLoad } from "@/lib/useLoad";

const IncidentMap = dynamic(() => import("@/components/IncidentMap"), { ssr: false, loading: () => <Loading what="the map" /> });
const PERIODS = [[null, "All time"], [1, "24 h"], [7, "7 days"], [30, "30 days"], [90, "90 days"], ["custom", "Custom"]] as const;
const BASES: Record<Basis, [string, string]> = {
  event: ["Event time", "when the incident is said to have happened, in local time"], publication: ["Publication time", "when the earliest source naming its place was published"],
  submission: ["Submission time", "when the report was submitted to GOS-IP"],
};

export default function MapPage() {
  const { data, error, reload } = useLoad<MapData>("/map", () => 30_000);
  return (
    <Shell full>
      {error && <div className="mb-3 px-4 sm:px-6"><Notice tone="contra">{data ? `The map could not be refreshed. ${error}` : error}</Notice></div>}
      {data ? <Workspace data={data} reload={reload} /> : !error && <div className="px-6"><Loading what="incident locations" /></div>}
    </Shell>
  );
}

function Workspace({ data, reload }: { data: MapData; reload: () => void }) {
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [off, setOff] = useState<Set<Layer>>(new Set<Layer>(["earlier"]));
  const [grouped, setGrouped] = useState(true);
  const [selected, setSelected] = useState<string | null>(null);
  const panel = useRef<HTMLElement>(null);
  const choose = (id: string) => { setSelected(id); if (window.innerWidth < 1024) setTimeout(() => panel.current?.scrollIntoView({ block: "start" }), 0); };
  const [linkError, setLinkError] = useState<string | null>(null);
  const set = (f: Partial<Filters>) => setFilters((x) => ({ ...x, ...f }));

  const { incidents, undated } = useMemo(() => applyFilters(data, filters), [data, filters]);
  const available = useMemo(() => {
    const by = new Map(incidents.map((i) => [i.id, i]));
    const n = new Map<Layer, number>();
    for (const [key] of LAYERS) n.set(key, pinsFor(data, incidents, new Set([key])).filter((p) => layersOf(p.location, by.get(p.incident.id)!).includes(key)).length);
    return n;
  }, [data, incidents]);
  const pins = useMemo(() => pinsFor(data, incidents, new Set(LAYERS.map(([k]) => k).filter((k) => !off.has(k)))), [data, incidents, off]);
  const found = useMemo(() => patterns(data, incidents), [data, incidents]);
  const located = new Set(data.locations.map((l) => l.investigation_id));
  const missing = incidents.filter((i) => !located.has(i.id));
  const dates = useMemo(() => data.incidents.map((i) => dateOf(i, data, filters.basis)).filter((d): d is number => d !== null).sort((a, b) => a - b), [data, filters.basis]);
  const incident = data.incidents.find((i) => i.id === selected);
  const select = "rounded-full border border-line bg-card px-3 py-1.5 text-sm";

  async function decide(id: string, status: "confirmed" | "dismissed") {
    setLinkError(null);
    try { await post(`/incident-links/${id}`, { status }); reload(); } catch (e) { setLinkError(message(e)); }
  }

  return (
    <>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-3 px-4 pb-4 sm:px-6">
        <h1 className="mr-auto text-2xl font-medium">Geospatial intelligence</h1>
        <div role="group" aria-label="Period" className="flex overflow-x-auto rounded-full border border-line bg-card text-sm">
          {PERIODS.map(([v, label]) => <button key={label} aria-pressed={filters.days === v} onClick={() => set({ days: v, until: null })} className={`whitespace-nowrap px-3 py-1.5 ${filters.days === v ? "bg-pine text-card" : "text-soft hover:bg-raised"}`}>{label}</button>)}
        </div>
        {filters.days === "custom" && <span className="flex items-center gap-2 text-sm"><input type="date" aria-label="From" className={select} value={filters.from} max={filters.to || undefined} onChange={(e) => set({ from: e.target.value })} />to<input type="date" aria-label="To" className={select} value={filters.to} min={filters.from || undefined} onChange={(e) => set({ to: e.target.value })} /></span>}
        <select aria-label="Which date to use" className={select} value={filters.basis} onChange={(e) => set({ basis: e.target.value as Basis, until: null })}>{Object.entries(BASES).map(([k, [l]]) => <option key={k} value={k}>{l}</option>)}</select>
        <select aria-label="Category" className={select} value={filters.category} onChange={(e) => set({ category: e.target.value })}><option value="">All categories</option>{[...new Set(data.incidents.map((i) => i.category))].sort().map((c) => <option key={c} value={c}>{words(c)}</option>)}</select>
        <select aria-label="Status" className={select} value={filters.status} onChange={(e) => set({ status: e.target.value })}><option value="">All statuses</option>{[...new Set(data.incidents.map((i) => i.status))].map((s) => <option key={s} value={s}>{runStatus[s].label}</option>)}<option value="conflicting">Conflicting locations</option></select>
        <select aria-label="Location precision" className={select} value={filters.precision} onChange={(e) => set({ precision: e.target.value })}><option value="">Any precision</option>{Object.entries(PRECISION).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
      </div>

      <div className="grid border-y border-line lg:h-[calc(100dvh-8.2rem)] lg:min-h-[34rem] lg:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="flex h-[62dvh] min-h-80 flex-col lg:h-auto lg:min-h-0">
          <div className="relative min-h-0 flex-1">
            <IncidentMap pins={pins} grouped={grouped} selected={selected} onSelect={choose} />
            {!pins.length && <div className="pointer-events-none absolute inset-0 grid place-items-center p-6"><p className="panel max-w-sm p-5 text-center text-sm text-soft">{
              !data.incidents.length ? "No finished investigations with real sources yet. Their places appear here once a report is ready." : !incidents.length ? "No investigation matches these filters." : "Nothing to show in the selected layers."}</p></div>}
          </div>
          {dates.length > 1 && dates[0] < dates.at(-1)! && <Timeline dates={dates} until={filters.until} label={BASES[filters.basis][0]} onChange={(until) => set({ until })} />}
        </div>

        <aside ref={panel} className="border-line bg-card lg:overflow-y-auto lg:border-l" aria-label={incident ? "Selected incident" : "Layers and patterns"}>
          {incident ? <IncidentPanel key={incident.id} incident={incident} data={data} onClose={() => setSelected(null)} onSelect={choose} onDecide={decide} error={linkError} /> : (
            <div className="space-y-7 p-5 text-sm">
              <fieldset><legend className="font-medium">Layers</legend>
                <div className="mt-2 space-y-2">
                  {LAYERS.filter(([k]) => available.get(k)).map(([key, label, hint]) => (
                    <label key={key} className="flex items-start gap-2.5"><input type="checkbox" className="mt-1 accent-pine" checked={!off.has(key)} onChange={() => setOff((o) => { const n = new Set(o); if (!n.delete(key)) n.add(key); return n; })} />
                      <span><span className="text-text">{label}</span> <span className="tabular-nums text-muted">{available.get(key)}</span><span className="block text-muted">{hint}</span></span></label>))}
                  {pins.length > 1 && <label className="flex items-start gap-2.5"><input type="checkbox" className="mt-1 accent-pine" checked={grouped} onChange={() => setGrouped(!grouped)} /><span>Clusters<span className="block text-muted">Group places that overlap on screen. Not a sign of a connection.</span></span></label>}
                </div>
              </fieldset>
              <section><h2 className="font-medium">Reading the map</h2>
                <p className="mt-1 text-soft">Solid pins are exact places. A dashed circle covers a street, area or city, when that is all that is known. Green is approved by a person, amber is not approved or comes from an anonymous community report. Red means that sources disagree about the place. A blue ring means Watchtower is following it.</p></section>
              <section><h2 className="font-medium">Patterns</h2>
                {linkError && <p role="alert" className="mt-1 text-contra">{linkError}</p>}
                {found.length ? <ul className="mt-2 divide-y divide-line border-y border-line">{found.map((p) => (
                  <li key={`${p.kind}${p.ids}`} className="py-3"><p className="nav text-signal">{p.kind}</p><button className="mt-1 text-left font-medium hover:underline" onClick={() => choose(p.ids[0])}>{p.title}</button><p className="mt-0.5 text-muted">{p.why}</p>
                    {p.kind === "Potential relationship" && <LinkButtons onDecide={(s) => decide(p.link!.id, s)} />}</li>))}</ul>
                  : <p className="mt-1 text-muted">None in this view. A concentration needs 3 investigations within 5 km. A possible relationship needs two within 10 km and 72 hours.</p>}</section>
              <section><h2 className="font-medium">{incidents.length} of {data.incidents.length} {data.incidents.length === 1 ? "investigation" : "investigations"}</h2>
                <p className="mt-1 text-muted">Filtered by {BASES[filters.basis][1]}.{undated > 0 && ` ${undated} without that date ${undated === 1 ? "is" : "are"} hidden.`}</p>
                <ul className="mt-2 divide-y divide-line border-y border-line">{incidents.map((i) => (
                  <li key={i.id}><button className="w-full py-2.5 text-left hover:bg-raised" onClick={() => choose(i.id)}><span className="font-medium">{i.title}</span><span className="block text-muted">{missing.includes(i) ? "No usable location was found" : `${words(i.category)}, ${(i.update_pending ? "update needs review" : runStatus[i.status].label.toLowerCase())}`}</span></button></li>))}</ul>
                {data.synthetic > 0 && <p className="mt-3 text-muted">{data.synthetic} demo {data.synthetic === 1 ? "investigation is" : "investigations are"} left out, because the places are fictional.</p>}</section>
            </div>)}
        </aside>
      </div>
    </>
  );
}

function Timeline({ dates, until, label, onChange }: { dates: number[]; until: number | null; label: string; onChange: (until: number | null) => void }) {
  const min = dates[0], max = dates.at(-1)!, at = until ?? max;
  const day = (n: number) => new Date(n).toLocaleDateString(undefined, { dateStyle: "medium" });
  return (
    <div className="flex items-center gap-4 border-t border-line bg-card px-4 py-2.5 text-sm">
      <span className="hidden text-muted sm:inline">{label}</span>
      <div className="relative flex-1">
        {dates.map((d, i) => <span key={i} aria-hidden className={`absolute top-0 h-2 w-0.5 ${d <= at ? "bg-pine" : "bg-line"}`} style={{ left: `calc(8px + (100% - 16px) * ${(d - min) / (max - min)})` }} />)}
        <input type="range" className="mt-2 block w-full accent-pine" min={0} max={100} step={1} aria-label="Show incidents up to" aria-valuetext={day(at)}
          value={Math.round(((at - min) / (max - min)) * 100)} onChange={(e) => { const n = Number(e.target.value), top = Number(e.target.max); onChange(n === top ? null : min + ((max - min) * n) / top); }} />
      </div>
      <span className="w-40 text-right tabular-nums">{until === null ? "All dates" : `Up to ${day(at)}`}</span>
    </div>
  );
}
