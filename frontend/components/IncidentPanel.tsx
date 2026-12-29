import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { km, PRECISION } from "@/lib/geo";
import { ago, safeUrl, when, words } from "@/lib/labels";
import type { IncidentLink, MapData, MapIncident, MapLocation } from "@/lib/types";
import { ConfidenceMeter, RunBadge } from "./ui";

const STATED: Record<MapLocation["verification"], string> = { stated_by_several: "Stated by independent sources", stated_by_one: "Stated by one source", report_only: "Only in the submitted report", community: "Given by an anonymous sender, not verified" };

export function LinkButtons({ onDecide }: { onDecide: (s: "confirmed" | "dismissed") => void }) {
  return <div className="mt-2 flex gap-4"><button className="text-signal underline" onClick={() => onDecide("confirmed")}>Confirm connection</button><button className="text-signal underline" onClick={() => onDecide("dismissed")}>Dismiss</button></div>;
}

function PlaceItem({ l, data }: { l: MapLocation; data: MapData }) {
  const sources = data.sources.filter((s) => s.investigation_id === l.investigation_id && l.source_keys.includes(s.source_key));
  return (
    <li className="py-3">
      <p className="font-medium">{l.original_text}</p>
      {l.normalized_name && l.normalized_name !== l.original_text && <p className="text-muted">{l.normalized_name}</p>}
      <p className={l.conflicts && l.last_version === null ? "text-contra" : "text-soft"}>{STATED[l.verification]}{l.conflicts && l.last_version === null && ". Conflicts with another stated place"}</p>
      <p className="text-soft">{PRECISION[l.precision_level]}{l.precision_level !== "EXACT_LOCATION" && `, within about ${l.radius_km < 1 ? `${Math.round(l.radius_km * 1000)} m` : `${Math.round(l.radius_km)} km`}`}. <span className="font-mono text-xs">{l.latitude.toFixed(5)}, {l.longitude.toFixed(5)}</span></p>
      <p className="text-muted">{l.origin === "supplied" ? "Coordinates typed in by the person who reported it" : `Read from text, then geocoded by ${words(l.geocoder)}${l.geocoded_at ? ` on ${when(l.geocoded_at)}` : ""}`}{l.last_version !== null ? `. Versions ${l.first_version} to ${l.last_version}` : l.first_version > 1 ? `. As recorded since version ${l.first_version}` : ""}</p>
      {sources.length > 0 && <ul className="mt-1">{sources.map((s) => <li key={s.source_key} className="[overflow-wrap:anywhere]"><span className="font-mono text-xs text-muted">{s.source_key}</span> <a className="text-signal underline" href={safeUrl(s.url)} target="_blank" rel="noopener noreferrer">{s.title}</a></li>)}</ul>}
    </li>
  );
}

export function IncidentPanel({ incident: i, data, onClose, onSelect, onDecide, error }: {
  incident: MapIncident; data: MapData; onClose?: () => void; onSelect: (id: string) => void; onDecide: (id: string, s: "confirmed" | "dismissed") => void; error: string | null;
}) {
  const all = data.locations.filter((l) => l.investigation_id === i.id);
  const community = all.filter((l) => l.origin === "community");
  const now = all.filter((l) => l.last_version === null && l.origin !== "community").sort((a, b) => Number(b.is_primary) - Number(a.is_primary));
  const earlier = all.filter((l) => l.last_version !== null && !now.some((n) => km(n, l) < 0.05));
  const best = now.find((l) => l.is_primary);
  const other = (l: IncidentLink) => data.incidents.find((x) => x.id === (l.investigation_a === i.id ? l.investigation_b : l.investigation_a));
  const links = data.links.filter((l) => l.status !== "dismissed" && [l.investigation_a, l.investigation_b].includes(i.id) && other(l));
  const conflict = now.some((l) => l.conflicts);
  const facts: [string, string][] = [
    ["Location", best ? `${best.original_text} (${PRECISION[best.precision_level].toLowerCase()})` : "Unknown"],
    ["Coordinates", best ? `${best.latitude.toFixed(5)}, ${best.longitude.toFixed(5)}` : "None"],
    ["Happened", i.event_at_local ? `${i.event_at_local.slice(0, 10)}${i.event_has_hour ? ` ${i.event_at_local.slice(11, 16)}` : ""}, local time per ${i.event_basis === "sources" ? "sources" : "the report"}` : "Unknown"],
    ["Submitted", when(i.created_at)],
    ["Reports", `${1 + links.filter((l) => l.status === "confirmed").length}${i.uploads ? `, with ${i.uploads} uploaded ${i.uploads === 1 ? "file" : "files"}` : ""}${i.community_reports ? `, and ${i.community_reports} from the community, unverified` : ""}`],
    ["Supporting", `${i.supporting_sources} independent ${i.supporting_sources === 1 ? "source" : "sources"}`],
    ["Contradicting", `${i.contradicting_sources} independent ${i.contradicting_sources === 1 ? "source" : "sources"}`],
    ["Watchtower", i.last_check ? `${ago(i.last_check.at)}: ${i.last_check.summary}` : i.monitoring ? "Activated, no completed check yet" : "Not monitored"],
  ];
  return (
    <div className="p-5 text-sm">
      {onClose && <button onClick={onClose} className="inline-flex items-center gap-1.5 text-signal hover:underline"><ArrowLeft className="size-4" aria-hidden />All incidents</button>}
      <h2 className="mt-3 text-xl font-medium">{i.title}</h2>
      <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1"><RunBadge status={i.status} updated={i.update_pending} />{i.overall_confidence && <ConfidenceMeter level={i.overall_confidence} />}</div>
      {(i.status !== "completed" || i.update_pending) && <p className="mt-2 text-doubt">Not approved by a person. Treat this as a draft.</p>}
      {i.summary && <p className="mt-3 text-soft">{i.summary}</p>}
      {onClose && <Link href={`/investigations/${i.id}`} className="btn-primary mt-4">Open investigation</Link>}
      <dl className="mt-5 grid grid-cols-[6.5rem_1fr] gap-y-1.5 border-t border-line pt-4">{facts.map(([k, v]) => <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd className="[overflow-wrap:anywhere]">{v}</dd></div>)}</dl>
      {now.length > 0 && <section className="mt-5"><h3 className="font-medium">{conflict ? "Sources disagree about the place" : "Stated places"}</h3>
        {conflict && <p className="mt-1 text-muted">All of them are shown. GOS-IP does not decide which is right.</p>}
        <ul className="mt-1 divide-y divide-line border-y border-line">{now.map((l) => <PlaceItem key={l.id} l={l} data={data} />)}</ul></section>}
      {community.length > 0 && <section className="mt-5"><h3 className="font-medium">Community reports</h3><p className="mt-1 text-muted">Shown apart from the places that sources state.</p>
        <ul className="mt-1 divide-y divide-line border-y border-line">{community.map((l) => <PlaceItem key={l.id} l={l} data={data} />)}</ul></section>}
      {earlier.length > 0 && <section className="mt-5"><h3 className="font-medium">Earlier locations</h3><ul className="mt-1 divide-y divide-line border-y border-line">{earlier.map((l) => <PlaceItem key={l.id} l={l} data={data} />)}</ul></section>}
      {links.length > 0 && <section className="mt-5"><h3 className="font-medium">Nearby reports</h3>{error && <p role="alert" className="text-contra">{error}</p>}
        <ul className="mt-1 divide-y divide-line border-y border-line">{links.map((l) => <li key={l.id} className="py-3"><p className="nav text-signal">{l.status === "confirmed" ? "Confirmed by you" : "Potential relationship"}</p>
          <button className="mt-1 text-left font-medium hover:underline" onClick={() => onSelect(other(l)!.id)}>{other(l)!.title}</button><p className="text-muted">{l.factors.join(", ")}.{l.status === "possible" && " Closeness alone does not show a connection."}</p>
          {l.status === "possible" && <LinkButtons onDecide={(s) => onDecide(l.id, s)} />}</li>)}</ul></section>}
    </div>
  );
}
