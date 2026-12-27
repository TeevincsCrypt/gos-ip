"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Scene } from "@/components/Scene";
import { Mark, Notice } from "@/components/ui";
import { devAuth, supabase } from "@/lib/auth";

export default function SignIn() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null);

  async function run(mode: "in" | "up" | "guest") {
    if (!supabase) return;
    setBusy(true);
    setNote(null);
    const { data, error } = mode === "guest" ? await supabase.auth.signInAnonymously()
      : mode === "in" ? await supabase.auth.signInWithPassword({ email, password })
      : await supabase.auth.signUp({ email, password });
    setBusy(false);
    if (error) setNote({ text: error.message, bad: true });
    else if (data.session) router.replace("/dashboard");
    else setNote({ text: "Check your email to confirm the account, then sign in.", bad: false });
  }

  return (
    <main className="relative isolate grid min-h-svh place-items-center px-4 py-10">
      <Scene priority position="object-[62%_100%] sm:object-bottom" />
      <div className="panel w-full max-w-md p-6 shadow-xl shadow-pine/10 sm:p-9">
      <Link href="/" className="flex items-center gap-2 text-lg font-medium"><Mark className="size-6" />GOS-IP</Link>
      <h1 className="mt-7 text-3xl font-medium">Sign in</h1>
      <p className="mt-2 text-sm text-soft">Investigations are private to your account.</p>
      {devAuth ? <div className="mt-6"><Notice>Local development mode. <Link className="underline" href="/dashboard">Continue to the dashboard</Link></Notice></div>
        : !supabase ? <div className="mt-6"><Notice tone="contra">Sign-in is not configured on this deployment.</Notice></div> : (
        <form className="mt-6 space-y-4" onSubmit={(e) => { e.preventDefault(); run("in"); }}>
          <label className="block text-sm">Email<input className="field mt-1" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
          <label className="block text-sm">Password<input className="field mt-1" type="password" autoComplete="current-password" minLength={6} required value={password} onChange={(e) => setPassword(e.target.value)} /></label>
          {note && <p role="alert" className={`text-sm ${note.bad ? "text-contra" : "text-support"}`}>{note.text}</p>}
          <div className="flex gap-3">
            <button className="btn-primary flex-1" disabled={busy}>Sign in</button>
            <button type="button" className="btn-quiet flex-1" disabled={busy || !email || password.length < 6} onClick={() => run("up")}>Create account</button>
          </div>
          <button type="button" className="btn-quiet w-full" disabled={busy} onClick={() => run("guest")}>Continue as guest</button>
          <p className="text-sm text-muted">Guest investigations stay in this browser and are lost when you sign out.</p>
        </form>)}
      </div>
    </main>
  );
}
