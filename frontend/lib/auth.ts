import { createClient, type SupabaseClient } from "@supabase/supabase-js";

export const devAuth = process.env.NEXT_PUBLIC_DEV_AUTH === "1";
const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
export const supabase: SupabaseClient | null = !devAuth && url && key ? createClient(url, key) : null;

export async function authHeaders(): Promise<Record<string, string> | null> {
  if (devAuth) return { "X-Dev-User": "demo@local" };
  const session = (await supabase?.auth.getSession())?.data.session;
  return session ? { Authorization: `Bearer ${session.access_token}` } : null;
}
