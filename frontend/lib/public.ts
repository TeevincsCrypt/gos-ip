import { ApiError } from "./api";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/** Calls for people without an account. Nothing about the visitor is attached. */
export async function open<T>(token: string, form?: FormData): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}/api/contribute/${encodeURIComponent(token)}`, form ? { method: "POST", body: form } : {});
  } catch {
    throw new ApiError("The service can't be reached. Check your connection and try again. What you wrote is still here.", 0);
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(typeof body?.detail === "string" ? body.detail : "The report was not accepted. Check the form and try again.", res.status);
  return body;
}
