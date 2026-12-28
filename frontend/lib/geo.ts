/** Map rules. Pure functions, so every number on the map can be tested. */
import type { IncidentLink, MapData, MapIncident, MapLocation, Precision } from "./types";

export const LAYERS = [
  ["incidents", "Incidents", "The best supported place of each investigation"],
  ["evidence", "Evidence locations", "Other places that sources give"],
  ["reports", "Report locations", "Places given in the submitted report"],
  ["community", "Community reports", "Places given by anonymous senders, not verified"],
  ["conflicts", "Conflicting locations", "Places too far apart to be the same"],
  ["monitored", "Monitored incidents", "Followed by Watchtower"],
  ["earlier", "Earlier locations", "Replaced by a later version, kept for the record"],
] as const;
export type Layer = (typeof LAYERS)[number][0];

export const PRECISION: Record<Precision, string> = {
  EXACT_LOCATION: "Exact place", APPROXIMATE_LOCATION: "Approximate (street)", AREA_LEVEL: "Area only", CITY_LEVEL: "City only", REGION_LEVEL: "Region only", AMBIGUOUS: "Ambiguous name",
};
export const isArea = (l: MapLocation) => l.precision_level !== "EXACT_LOCATION";

export type Basis = "event" | "publication" | "submission";
export interface Filters { days: number | "custom" | null; from: string; to: string; until: number | null; basis: Basis; category: string; status: string; precision: string }
export const NO_FILTERS: Filters = { days: null, from: "", to: "", until: null, basis: "event", category: "", status: "", precision: "" };

const DAY = 86_400_000;
/** Stated local times carry no zone, so they are compared as if they were in the viewer's own. */
export function dateOf(i: MapIncident, data: MapData, basis: Basis): number | null {
  if (basis === "submission") return Date.parse(i.created_at);
  if (basis === "event") return i.event_at_local ? Date.parse(i.event_at_local) : null;
  const dates = data.sources.filter((s) => s.investigation_id === i.id && s.published_at).map((s) => Date.parse(s.published_at!)).filter((n) => !Number.isNaN(n));
  return dates.length ? Math.min(...dates) : null;
}

export function applyFilters(data: MapData, f: Filters, now = Date.now()) {
  let undated = 0;
  const incidents = data.incidents.filter((i) => {
    if (f.category && i.category !== f.category) return false;
    if (f.status === "conflicting" ? !data.locations.some((l) => l.investigation_id === i.id && l.last_version === null && l.conflicts) : f.status && i.status !== f.status) return false;
    if (f.precision && !data.locations.some((l) => l.investigation_id === i.id && l.is_primary && l.last_version === null && l.precision_level === f.precision)) return false;
    const custom = f.days === "custom" && (f.from || f.to);
    if (typeof f.days !== "number" && !custom && f.until === null) return true;
    const at = dateOf(i, data, f.basis);
    if (at === null) { undated++; return false; }
    if (typeof f.days === "number" && (at < now - f.days * DAY || at > now)) return false;
    if (custom && ((f.from && at < Date.parse(`${f.from}T00:00`)) || (f.to && at >= Date.parse(`${f.to}T00:00`) + DAY))) return false;
    return f.until === null || at <= f.until;
  });
  return { incidents, undated };
}

export interface Pin { location: MapLocation; incident: MapIncident; role: Layer }
/** Which layers a place belongs to. One place can be in several; it is drawn once. */
export function layersOf(l: MapLocation, i: MapIncident): Layer[] {
  if (l.origin === "community") return ["community"];
  if (l.last_version !== null) return ["earlier"];
  const out: Layer[] = l.is_primary ? ["incidents"] : l.source_keys.length ? ["evidence"] : [];
  if (l.stated_by_report) out.push("reports");
  if (l.conflicts) out.push("conflicts");
  if (l.is_primary && i.monitoring) out.push("monitored");
  return out;
}

export function pinsFor(data: MapData, shown: MapIncident[], on: Set<Layer>): Pin[] {
  const by = new Map(shown.map((i) => [i.id, i]));
  return data.locations.flatMap((location) => {
    const incident = by.get(location.investigation_id);
    if (!incident || Math.abs(location.latitude) > 90 || Math.abs(location.longitude) > 180) return [];
    const role = layersOf(location, incident).find((r) => on.has(r));
    // An unchanged place whose record was replaced (new source, new conflict flag) is not an earlier location.
    if (role === "earlier" && data.locations.some((o) => o.last_version === null && o.investigation_id === location.investigation_id && km(o, location) < 0.05)) return [];
    return role ? [{ location, incident, role }] : [];
  });
}

type Point = { latitude: number; longitude: number };
export function km(a: Point, b: Point) {
  const r = Math.PI / 180, h = Math.sin(((b.latitude - a.latitude) * r) / 2) ** 2 + Math.cos(a.latitude * r) * Math.cos(b.latitude * r) * Math.sin(((b.longitude - a.longitude) * r) / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(h));
}

/** Groups pins that would overlap on screen. Being in one group says nothing about being connected. */
export function cluster(pins: Pin[], project: (p: Point) => { x: number; y: number }, gap: number): Pin[][] {
  const groups: { x: number; y: number; pins: Pin[] }[] = [];
  for (const pin of pins) {
    const { x, y } = project(pin.location);
    const near = groups.find((g) => Math.hypot(g.x - x, g.y - y) < gap);
    if (near) near.pins.push(pin); else groups.push({ x, y, pins: [pin] });
  }
  return groups.map((g) => g.pins);
}

/** A circle on the ground: the area a place name covers, drawn instead of a falsely exact point. */
export function circle({ latitude, longitude }: Point, radiusKm: number): [number, number][] {
  const dLat = radiusKm / 110.57, dLon = radiusKm / (111.32 * Math.max(0.01, Math.cos((latitude * Math.PI) / 180)));
  return Array.from({ length: 65 }, (_, k) => [longitude + dLon * Math.cos((k * Math.PI) / 32), latitude + dLat * Math.sin((k * Math.PI) / 32)]);
}

export const NEAR_KM = 5, MIN_CONCENTRATION = 3, MIN_TREND = 5;
export interface Pattern { kind: "Observed concentration" | "Statistical pattern" | "Potential relationship" | "Verified relationship"; title: string; why: string; ids: string[]; link?: IncidentLink }

/** P(X >= k) for a Poisson count with the given mean. */
export function poissonTail(k: number, mean: number) {
  let term = Math.exp(-mean), below = 0;
  for (let i = 0; i < k; i++) { below += term; term *= mean / (i + 1); }
  return Math.max(0, 1 - below);
}

export function patterns(data: MapData, shown: MapIncident[], now = Date.now()): Pattern[] {
  const by = new Map(shown.map((i) => [i.id, i]));
  const primary = data.locations.filter((l) => l.is_primary && l.last_version === null && by.has(l.investigation_id));
  const precise = primary.filter((l) => ["EXACT_LOCATION", "APPROXIMATE_LOCATION", "AREA_LEVEL"].includes(l.precision_level));
  const out: Pattern[] = [], used = new Set<string>();
  for (const l of precise) {
    const ids = precise.filter((o) => !used.has(o.id) && km(l, o) <= NEAR_KM);
    if (used.has(l.id) || ids.length < MIN_CONCENTRATION) continue;
    ids.forEach((o) => used.add(o.id));
    out.push({ kind: "Observed concentration", title: `${ids.length} investigations within ${NEAR_KM} km of ${l.original_text}`, ids: ids.map((o) => o.investigation_id),
      why: `Counts places known to area level or better. It reflects what was submitted to GOS-IP, not how often incidents happen there, and does not show a connection.` });
    const dated = ids.map((o) => by.get(o.investigation_id)!).filter((i) => i.event_at_local).map((i) => Date.parse(i.event_at_local!)).filter((t) => t <= now && t > now - 90 * DAY);
    const recent = dated.filter((t) => t > now - 7 * DAY).length, expected = ((dated.length - recent) / 83) * 7;
    const p = poissonTail(recent, Math.max(expected, 7 / 83));
    if (dated.length >= MIN_TREND && p < 0.05) out.push({ kind: "Statistical pattern", title: `More investigations than usual near ${l.original_text} this week`, ids: ids.map((o) => o.investigation_id),
      why: `${recent} dated in the last 7 days, against about ${Math.max(expected, 7 / 83).toFixed(1)} expected from the 83 days before (chance ${p < 0.001 ? "below 0.1" : (p * 100).toFixed(1)}% if nothing changed). A small sample; more reporting looks the same as more incidents.` });
  }
  for (const link of data.links) {
    const a = by.get(link.investigation_a), b = by.get(link.investigation_b);
    if (!a || !b || link.status === "dismissed") continue;
    out.push({ kind: link.status === "confirmed" ? "Verified relationship" : "Potential relationship", title: `${a.title} and ${b.title}`, ids: [a.id, b.id], link,
      why: `${link.factors.join(", ")}. ${link.status === "confirmed" ? "You confirmed this connection." : "Closeness alone does not show a connection."}` });
  }
  return out;
}
