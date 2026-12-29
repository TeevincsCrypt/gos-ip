import { afterEach, expect, it, vi } from "vitest";

vi.mock("@/lib/auth", () => ({ authHeaders: async () => null, devAuth: false, supabase: null }));
import { get, post } from "@/lib/api";

afterEach(() => vi.unstubAllGlobals());

it("reads without a session, so the public example works, but never sends changes", async () => {
  const fetched = vi.fn(async () => new Response("{}", { status: 200, headers: { "content-type": "application/json" } }));
  vi.stubGlobal("fetch", fetched);
  await get("/example");
  expect(fetched).toHaveBeenCalledTimes(1);
  await expect(post("/investigations/1/start")).rejects.toMatchObject({ status: 401 });
  expect(fetched).toHaveBeenCalledTimes(1);
});
