import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { CommunityView } from "@/components/CommunityView";
import { ContributeForm } from "@/components/ContributeForm";
import { layersOf } from "@/lib/geo";
import type { Community, Contribution, MapIncident, MapLocation } from "@/lib/types";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), useParams: () => ({ token: "tok" }) }));
vi.mock("@/lib/auth", () => ({ authHeaders: async () => ({ "X-Dev-User": "t" }), supabase: null, devAuth: true }));

let calls: { path: string; init?: RequestInit }[];
let respond: (path: string, method: string) => [number, unknown];
beforeEach(() => {
  calls = [];
  window.scrollTo = vi.fn();
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("/api")[1];
    calls.push({ path, init });
    const [status, body] = respond(path, init?.method ?? "GET");
    return new Response(JSON.stringify(body), { status });
  }));
});

const form = { title: "Fire at the depot", note: "Were you there?", max_mb: 40, max_photos: 3, max_seconds: 60 };
const item = (o: Partial<Contribution> = {}): Contribution => ({ id: "c1", number: 1, status: "pending", basis: "witnessed", statement: "I saw smoke over the depot.", place_text: null, place_name: null, precision_level: null, observed_date: null, observed_time: null, error_message: null, version: null, created_at: "2026-12-28T08:00:00Z", decided_at: null, files: [], analysis: null, ...o });
const community = (o: Partial<Community> = {}): Community => ({ link: null, items: [], ineligible: null, update_pending: false, scheduler: { alive: true, last_seen: null }, ...o });

test("a visitor sends a report without signing in, and file names are not sent", async () => {
  respond = (_, m) => (m === "POST" ? [201, { ok: true }] : [200, form]);
  render(<ContributeForm />);
  await screen.findByRole("heading", { name: "Fire at the depot" });
  await userEvent.type(screen.getByLabelText(/What do you know/), "I saw smoke over the depot at eight.");
  await userEvent.click(screen.getByLabelText(/I saw it/));
  await userEvent.upload(screen.getByLabelText(/Photos or a short video/), new File(["x"], "Jane Doe home.jpg", { type: "image/jpeg" }));
  await userEvent.click(screen.getByRole("button", { name: "Send report" }));
  await screen.findByText("Your report was sent");
  const sent = calls.at(-1)!, body = sent.init!.body as FormData;
  expect(sent.init!.headers).toBeUndefined();
  expect((body.getAll("files") as File[]).map((f) => f.name)).toEqual(["file-1"]);
  expect(body.get("basis")).toBe("witnessed");
});

test("a refused report keeps what was typed, and a closed link says so", async () => {
  respond = (_, m) => (m === "POST" ? [429, { detail: "Please try again tomorrow." }] : [200, form]);
  const { unmount } = render(<ContributeForm />);
  const box = await screen.findByLabelText(/What do you know/);
  await userEvent.type(box, "I saw smoke over the depot at eight.");
  await userEvent.click(screen.getByLabelText(/Someone else told me/));
  await userEvent.click(screen.getByRole("button", { name: "Send report" }));
  expect(await screen.findByText("Please try again tomorrow.")).toBeTruthy();
  expect((box as HTMLTextAreaElement).value).toContain("smoke");
  unmount();
  respond = () => [404, { detail: "This link is closed or does not exist" }];
  render(<ContributeForm />);
  expect(await screen.findByRole("alert")).toHaveProperty("textContent", "This link is closed or does not exist");
});

test("the owner creates a link and decides on a report", async () => {
  let state = community();
  respond = (path, m) => {
    if (m === "POST" && path.endsWith("/link")) state = community({ link: { token: "abc", title: "Fire", note: "", created_at: "2026-12-28T08:00:00Z" }, items: [item()] });
    if (m === "POST" && path.endsWith("/decision")) state = { ...state, items: [item({ status: "queued" })] };
    return [200, state];
  };
  render(<CommunityView id="i" title="Fire" onChange={() => {}} />);
  await userEvent.click(await screen.findByRole("button", { name: "Create link" }));
  expect((await screen.findByLabelText("Link to share") as HTMLInputElement).value).toBe(`${window.location.origin}/contribute/abc`);
  await userEvent.click(screen.getByRole("button", { name: "Accept" }));
  await waitFor(() => expect(screen.getByText("Accepted, next in line to be read")).toBeTruthy());
  expect(JSON.parse(calls.find((c) => c.path.endsWith("/decision"))!.init!.body as string)).toEqual({ decision: "accept" });
});

test("an unreviewed Watchtower update blocks accepting, not declining", async () => {
  respond = () => [200, community({ items: [item()], update_pending: true })];
  render(<CommunityView id="i" title="Fire" onChange={() => {}} />);
  expect(await screen.findByRole("button", { name: "Accept" })).toHaveProperty("disabled", true);
  expect(screen.getByRole("button", { name: "Decline" })).toHaveProperty("disabled", false);
});

test("community places are only ever in their own layer", () => {
  const l = { origin: "community", last_version: null, is_primary: true, conflicts: true, source_keys: [], stated_by_report: false } as unknown as MapLocation;
  expect(layersOf(l, { monitoring: "active" } as MapIncident)).toEqual(["community"]);
});
