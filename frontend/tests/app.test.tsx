import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, test, vi } from "vitest";
import { focus, layout } from "@/components/GraphView";
import { LiveView } from "@/components/LiveView";
import { NewInvestigationForm } from "@/components/NewInvestigationForm";
import { ReviewPanel } from "@/components/ReportView";
import { safeUrl } from "@/lib/labels";
import type { AgentRun, Investigation } from "@/lib/types";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: push }) }));
vi.mock("@/lib/auth", () => ({ authHeaders: async () => ({ "X-Dev-User": "t" }), supabase: null, devAuth: true }));

const calls: string[] = [];
let respond: (path: string) => [number, unknown];
beforeEach(() => {
  calls.length = 0;
  push.mockReset();
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("/api")[1];
    calls.push(`${init?.method ?? "GET"} ${path}`);
    const [status, body] = respond(path);
    return new Response(JSON.stringify(body), { status });
  }));
});

const inv: Investigation = { id: "i1", title: "Fire", description: "d", category: "fire", reported_location: null, reported_at: null, data_mode: "live", status: "running", current_stage: "VERIFICATION", overall_confidence: null, error_message: null, review_notes: null, created_at: "2026-12-27T00:00:00Z", updated_at: "2026-12-27T00:00:00Z", completed_at: null };
const run: AgentRun = { id: "r1", agent_name: "Source Agent", stage: "SOURCE_RETRIEVAL", iteration: 1, status: "succeeded", input_summary: "", output_summary: "3 new sources", model_name: "m", tool_calls: [{ tool: "fetch_page", input: "https://a.example", ok: false, result: "HTTP 403", at: "" }], prompt_tokens: 900, completion_tokens: 100, started_at: "", duration_ms: 1500, retry_count: 1, error_message: null };

test("submits a report with its upload, then starts it; a failed upload does not create a second draft", async () => {
  let failUpload = true;
  respond = (p) => p === "/status" ? [200, { groq: true, search: false }] : p === "/investigations" ? [201, { id: "i1" }]
    : p.endsWith("/media") && failUpload ? [502, { detail: "The file could not be stored. Try again." }] : [200, {}];
  render(<NewInvestigationForm />);
  expect(await screen.findByText(/Web search is not configured/)).toBeTruthy();
  await userEvent.type(screen.getByLabelText("Incident title"), "Depot fire");
  await userEvent.type(screen.getByLabelText(/What was reported/), "Smoke was seen rising from the depot.");
  await userEvent.upload(screen.getByLabelText(/Photos and documents/), new File(["x"], "n.txt", { type: "text/plain" }));
  await userEvent.click(screen.getByRole("button", { name: "Start investigation" }));
  expect((await screen.findByRole("alert")).textContent).toContain("could not be stored");
  failUpload = false;
  await userEvent.click(screen.getByRole("button", { name: "Start investigation" }));
  await waitFor(() => expect(push).toHaveBeenCalledWith("/investigations/i1"));
  expect(calls.filter((c) => c === "POST /investigations")).toHaveLength(1);
  expect(calls.at(-1)).toBe("POST /investigations/i1/start");
});

test("timeline shows recorded runs, failed tool calls and pending stages", () => {
  render(<LiveView live={{ investigation: inv, runs: [run], events: [], sources: [] }} reload={() => {}} />);
  expect(screen.getByText("3 new sources")).toBeTruthy();
  expect(screen.getByText("(round 2)")).toBeTruthy();
  expect(screen.getByText("HTTP 403")).toBeTruthy();
  expect(screen.getByText(/1 retry/)).toBeTruthy();
  expect(screen.getByText(/Synthesis Agent: write the assessment \(pending\)/)).toBeTruthy();
});

test("a stopped investigation can be resumed", async () => {
  respond = () => [202, { ok: true }];
  const reload = vi.fn();
  render(<LiveView live={{ investigation: { ...inv, status: "failed", error_message: "Groq rate limit." }, runs: [], events: [], sources: [] }} reload={reload} />);
  await userEvent.click(screen.getByRole("button", { name: "Resume investigation" }));
  await waitFor(() => expect(reload).toHaveBeenCalled());
  expect(calls).toEqual(["POST /investigations/i1/start"]);
});

test("review errors are shown and do not count as reviewed", async () => {
  respond = () => [409, { detail: "This report is not awaiting review" }];
  const done = vi.fn();
  render(<ReviewPanel id="i1" sensitive={2} onReviewed={done} />);
  await userEvent.click(screen.getByRole("button", { name: "Approve report" }));
  expect((await screen.findByRole("alert")).textContent).toContain("not awaiting review");
  expect(done).not.toHaveBeenCalled();
});

test("graph layout keeps every record and labels relations", () => {
  const g = layout({ nodes: [{ id: "C1", kind: "claim", label: "a", data: { status: "CONFLICTING" } }, { id: "S1", kind: "source", label: "b", data: {} }, { id: "S2", kind: "source", label: "c", data: {} }],
    edges: [{ id: "1", source: "C1", target: "S1", relation: "supports", label: "q" }, { id: "2", source: "C1", target: "S2", relation: "contradicts", label: "q" }, { id: "3", source: "S2", target: "S1", relation: "duplicates", label: "" }] });
  expect(g.nodes).toHaveLength(3);
  expect(focus(g, "C1").edges.map((e) => e.label)).toEqual(["supports", "contradicts", undefined]);
  expect(g.nodes[1].position).not.toEqual(g.nodes[2].position);
});

test("only web links are rendered as source links", () => {
  expect(safeUrl("javascript:alert(1)")).toBeUndefined();
  expect(safeUrl("https://a.example")).toBe("https://a.example");
});
