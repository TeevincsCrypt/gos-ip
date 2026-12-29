import { authHeaders } from "./auth";

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

async function send(path: string, init: RequestInit = {}): Promise<Response> {
  const auth = await authHeaders();
  if (!auth && init.method) throw new ApiError("Sign in to continue.", 401);
  let res: Response;
  try {
    res = await fetch(`${BASE}/api${path}`, { ...init, headers: { ...auth, ...init.headers } });
  } catch {
    throw new ApiError("The investigation service can't be reached. Check your connection and try again.", 0);
  }
  if (!res.ok) {
    const detail = await res.json().then((b) => b.detail, () => null);
    throw new ApiError(typeof detail === "string" ? detail : "The request was not accepted. Check the form and try again.", res.status);
  }
  return res;
}

export const get = async <T,>(path: string): Promise<T> => (await send(path)).json();
export const post = async <T,>(path: string, body?: unknown): Promise<T> =>
  (await send(path, { method: "POST", ...(body instanceof FormData ? { body } : body !== undefined
    ? { body: JSON.stringify(body), headers: { "Content-Type": "application/json" } } : {}) })).json();
export const patch = async <T,>(path: string, body: unknown): Promise<T> =>
  (await send(path, { method: "PATCH", body: JSON.stringify(body), headers: { "Content-Type": "application/json" } })).json();
export const getBlob = async (path: string) => (await send(path)).blob();
export const message = (e: unknown) => (e instanceof Error ? e.message : "Something went wrong.");
