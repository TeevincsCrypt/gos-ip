import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import NotificationsPage from "@/app/notifications/page";
import { IncidentPanel } from "@/components/IncidentPanel";
import { WatchView } from "@/components/WatchView";
import { applyFilters, circle, cluster, km, layersOf, LAYERS, NO_FILTERS, patterns, pinsFor, poissonTail, type Layer } from "@/lib/geo";
import type { MapData, MapIncident, MapLocation, Watch } from "@/lib/types";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/notifications" }));
vi.mock("@/lib/auth", () => ({ authHeaders: async () => ({ "X-Dev-User": "t" }), supabase: null, devAuth: true }));

const calls: [string, unknown][] = [];
let respond: (path: string, method: string) => [number, unknown];
beforeEach(() => {
  calls.length = 0;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("/api")[1], method = init?.method ?? "GET";
    if (method !== "GET") calls.push([`${method} ${path}`, init?.body ? JSON.parse(init.body as string) : null]);
    const [status, body] = respond(path, method);
    return new Response(JSON.stringify(body), { status });
  }));
});

const NOW = Date.parse("2026-12-27T12:00:00Z");
const incident = (id: string, o: Partial<MapIncident> = {}): MapIncident => ({ id, title: `Incident ${id}`, category: "fire", status: "completed", overall_confidence: "LOW", reported_location: null, event_at_local: "2026-12-26T10:00:00", event_basis: "sources", event_has_hour: true, created_at: "2026-12-27T08:00:00Z", updated_at: "2026-12-27T08:00:00Z", current_version: 1, summary: "s", uploads: 0, supporting_sources: 2, contradicting_sources: 1, monitoring: null, last_check: null, ...o });
const place = (id: string, inv: string, o: Partial<MapLocation> = {}): MapLocation => ({ id, investigation_id: inv, original_text: `Place ${id}`, normalized_name: null, latitude: 51.5, longitude: -0.1, precision_level: "EXACT_LOCATION", radius_km: 0.1, place_type: "building", origin: "extracted", stated_by_report: false, source_keys: ["S1"], independent_groups: 1, verification: "stated_by_one", conflicts: false, is_primary: true, geocoder: "nominatim", geocoded_at: null, first_version: 1, last_version: null, ...o });
const data = (incidents: MapIncident[], locations: MapLocation[], o: Partial<MapData> = {}): MapData => ({ incidents, locations, sources: [], links: [], synthetic: 0, ...o });
const all = new Set<Layer>(LAYERS.map(([k]) => k));

test("each place is drawn once, invalid coordinates never, replaced places only as earlier ones", () => {
  const d = data([incident("a", { monitoring: "active" })], [place("1", "a", { conflicts: true }), place("2", "a", { latitude: 91 }), place("3", "a", { latitude: 51.4, is_primary: false, last_version: 1 }), place("4", "a", { last_version: 1 })]);
  expect(pinsFor(d, d.incidents, all).map((p) => [p.location.id, p.role])).toEqual([["1", "incidents"], ["3", "earlier"]]);
  expect(layersOf(d.locations[0], d.incidents[0])).toEqual(["incidents", "conflicts", "monitored"]);
  expect(pinsFor(d, d.incidents, new Set<Layer>(["conflicts"])).map((p) => p.location.id)).toEqual(["1"]);
  expect(pinsFor(d, [], all)).toEqual([]);
});

test("filters use the chosen date and count what they cannot date", () => {
  const d = data([incident("old", { event_at_local: "2026-01-01T00:00:00" }), incident("new"), incident("undated", { event_at_local: null, category: "flood" })], [place("1", "new", { conflicts: true })],
    { sources: [{ investigation_id: "old", source_key: "S1", title: "t", url: "https://a.example", publisher: null, domain: "a.example", published_at: "2026-12-27T01:00:00Z" }] });
  const ids = (f: object) => applyFilters(d, { ...NO_FILTERS, ...f }, NOW).incidents.map((i) => i.id);
  expect(ids({})).toHaveLength(3);
  expect(ids({ days: 7 })).toEqual(["new"]);
  expect(applyFilters(d, { ...NO_FILTERS, days: 7 }, NOW).undated).toBe(1);
  expect(ids({ days: 7, basis: "publication" })).toEqual(["old"]);
  expect(ids({ days: 1, basis: "submission" })).toHaveLength(3);
  expect(ids({ days: "custom", from: "2025-12-30", to: "2026-01-02" })).toEqual(["old"]);
  expect(ids({ category: "flood" })).toEqual(["undated"]);
  expect(ids({ status: "conflicting" })).toEqual(["new"]);
  expect(ids({ until: Date.parse("2026-02-01T00:00:00") })).toEqual(["old"]);
});

test("clusters group by screen distance, and areas are drawn at their real size", () => {
  const d = data([incident("a"), incident("b"), incident("c")], [place("1", "a"), place("2", "b", { latitude: 51.501 }), place("3", "c", { latitude: 60 })]);
  const pins = pinsFor(d, d.incidents, all), project = (z: number) => (p: { latitude: number; longitude: number }) => ({ x: p.longitude * z, y: p.latitude * z });
  expect(cluster(pins, project(100), 44).map((g) => g.length)).toEqual([2, 1]);
  expect(cluster(pins, project(100000), 44)).toHaveLength(3);
  const [lon, lat] = circle({ latitude: 60, longitude: 20 }, 10)[0];
  expect(km({ latitude: 60, longitude: 20 }, { latitude: lat, longitude: lon })).toBeCloseTo(10, 1);
});

test("patterns state their criteria and never turn closeness into a connection", () => {
  const near = ["a", "b", "c"].map((i) => incident(i));
  const d = data(near, near.map((i, n) => place(`${n}`, i.id, { latitude: 51.5 + n / 1000 })), { links: [{ id: "l", investigation_a: "a", investigation_b: "b", status: "possible", distance_km: 0.1, hours_apart: 1, factors: ["0.1 km apart"] }] });
  const p = patterns(d, near, NOW);
  expect(p.map((x) => x.kind)).toEqual(["Observed concentration", "Potential relationship"]);
  expect(p[1].why).toContain("does not show a connection");
  expect(patterns({ ...d, links: [{ ...d.links[0], status: "dismissed" }] }, near, NOW)).toHaveLength(1);
  expect(patterns(data(near, near.map((i, n) => place(`${n}`, i.id, { precision_level: "CITY_LEVEL" }))), near, NOW)).toEqual([]);
  expect(poissonTail(3, 1)).toBeCloseTo(0.0803, 3);
});

test("the detail panel shows both sides of a location conflict with their sources", async () => {
  const d = data([incident("a")], [place("1", "a", { conflicts: true }), place("2", "a", { is_primary: false, conflicts: true, precision_level: "CITY_LEVEL", radius_km: 12, source_keys: ["S2"], latitude: 52 })],
    { sources: ["S1", "S2"].map((k) => ({ investigation_id: "a", source_key: k, title: `Story ${k}`, url: `https://${k}.example`, publisher: null, domain: "x", published_at: null })) });
  render(<IncidentPanel incident={d.incidents[0]} data={d} onClose={() => {}} onSelect={() => {}} onDecide={() => {}} error={null} />);
  expect(screen.getByText("Sources disagree about the place")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Story S1" })).toBeTruthy();
  expect(screen.getByRole("link", { name: "Story S2" })).toBeTruthy();
  expect(screen.getByText(/City only, within about 12 km/)).toBeTruthy();
  expect(screen.getByRole("link", { name: "Open investigation" }).getAttribute("href")).toBe("/investigations/a");
});

const watch: Watch = { session: null, log: [], executions: [], findings: [], totals: { new_sources: 0, duplicates: 0, checks: 0, errors: 0 }, sources: [], unresolved: [], scheduler: { alive: true, last_seen: null }, ineligible: null, search_configured: true,
  intervals: [{ minutes: 15, searches_per_day: 96, available: false }, { minutes: 60, searches_per_day: 24, available: true }, { minutes: 360, searches_per_day: 8, available: true }] };
const session: Watch["session"] = { id: "s", investigation_id: "i1", status: "active", status_reason: null, interval_minutes: 60, scope: ["news"], started_at: "2026-12-27T00:00:00Z", ends_at: "2026-12-28T00:00:00Z", next_run_at: "2026-12-27T13:00:00Z", last_success_at: null, cycles: 0, consecutive_failures: 0 };

test("activation sends the chosen settings, and unavailable intervals cannot be chosen", async () => {
  let now = watch;
  respond = (_, m) => { if (m === "POST") now = { ...watch, session }; return [200, now]; };
  render(<WatchView id="i1" onChange={() => {}} />);
  await screen.findByRole("button", { name: "Activate Watchtower" });
  expect((screen.getByRole("option", { name: /Every 15 minutes/ }) as HTMLOptionElement).disabled).toBe(true);
  await userEvent.selectOptions(screen.getByLabelText(/Check for new/), "60");
  await userEvent.click(screen.getByLabelText(/Public web/));
  await userEvent.click(screen.getByRole("button", { name: "Activate Watchtower" }));
  expect(await screen.findByText(/Watching. Every hour/)).toBeTruthy();
  expect(calls).toEqual([["POST /investigations/i1/watch", { interval_minutes: 60, duration_hours: 72, scope: ["news", "official", "reports"] }]]);
  await userEvent.click(screen.getByRole("button", { name: "Pause" }));
  await waitFor(() => expect(calls.at(-1)).toEqual(["POST /investigations/i1/watch/action", { action: "pause" }]));
});

test("a dead scheduler is never shown as watching quietly", async () => {
  respond = () => [200, { ...watch, session, scheduler: { alive: false, last_seen: "2026-12-26T00:00:00Z" } }];
  render(<WatchView id="i1" onChange={() => {}} />);
  expect((await screen.findByRole("alert")).textContent).toContain("scheduler is not running");
});

test("notifications link to the finding and can be marked read", async () => {
  let read = false;
  respond = (p, m) => { if (m === "POST") read = true; return [200, { unread: read ? 0 : 1, items: [{ id: "n1", investigation_id: "i1", investigation_title: "Depot fire", kind: "location_update", title: "t", body: "Moved", read_at: read ? "x" : null, created_at: "2026-12-27T00:00:00Z", category: "LOCATION_UPDATE", version: 2, sources: [{ key: "S2", title: "Story", url: "https://a.example" }] }] }]; };
  render(<NotificationsPage />);
  expect((await screen.findByRole("link", { name: "Depot fire" })).getAttribute("href")).toBe("/investigations/i1?view=history");
  expect(screen.getByRole("link", { name: "Story" }).getAttribute("href")).toBe("https://a.example");
  await userEvent.click(screen.getByRole("button", { name: "Mark all as read" }));
  await waitFor(() => expect(screen.queryByText("Unread")).toBeNull());
});
