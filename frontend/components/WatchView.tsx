"use client";
import { useState } from "react";
import Link from "next/link";
import { message, patch, post } from "@/lib/api";
import { ago, changeTone, claimStatus, confidenceLabel, due, every, safeUrl, toneText, when, words } from "@/lib/labels";
import type { Change, ClaimStatus, Confidence, Execution, Finding, Scheduler, Scope, Session, Watch } from "@/lib/types";
import { useLoad } from "@/lib/useLoad";
import { Loading, Notice } from "./ui";

const SCOPES: [Scope, string, string][] = [
  ["news", "News", "Recent reporting"], ["official", "Official sources", "Authorities and emergency services"],
  ["web", "Public web", "Any other public page"], ["reports", "New GOS-IP reports", "Your own later reports, close in place and time"],
];
const DURATIONS: [number | null, string][] = [[24, "24 hours"], [72, "72 hours"], [168, "7 days"], [720, "30 days"], [null, "Until stopped (90 days at most)"]];
const EXECUTION: Record<Execution["status"], string> = { running: "Running now", updated: "Investigation updated", no_change: "No material change", deferred: "Postponed", failed: "Failed" };

export function SchedulerNotice({ scheduler }: { scheduler: Scheduler }) {
  if (scheduler.alive) return null;
  return <Notice tone="contra">The background scheduler is not running{scheduler.last_seen ? `. It last reported ${ago(scheduler.last_seen)}` : ""}. No checks happen until the server is back. Your settings and history are safe.</Notice>;
}

function Settings({ w, current, onDone, onCancel, id }: { w: Watch; id: string; current?: Session; onDone: () => void; onCancel?: () => void }) {
  const usable = w.intervals.filter((i) => i.available);
  const [interval, setInterval] = useState(current?.interval_minutes ?? (usable.find((i) => i.minutes === 360) ?? usable[0])?.minutes ?? 1440);
  const [duration, setDuration] = useState<number | null>(() => { const h = current ? Math.round((Date.parse(current.ends_at) - Date.parse(current.started_at)) / 3600_000) : 72; return DURATIONS.some(([d]) => d === h) ? h : null; });
  const [scope, setScope] = useState<Scope[]>(current?.scope ?? (w.search_configured ? ["news", "official", "web", "reports"] : ["reports"]));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function submit() {
    setBusy(true); setError(null);
    try { await (current ? patch : post)(`/investigations/${id}/watch`, { interval_minutes: interval, duration_hours: duration, scope }); onDone(); } catch (e) { setError(message(e)); setBusy(false); }
  }
  return (
    <form className="mt-5 space-y-5" onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block text-sm">Check for new information<select className="field mt-1" value={interval} onChange={(e) => setInterval(Number(e.target.value))}>{w.intervals.map((i) => (
          <option key={i.minutes} value={i.minutes} disabled={!i.available && i.minutes !== current?.interval_minutes}>{every(i.minutes)}{i.available ? "" : " (no search allowance left)"}</option>))}</select></label>
        <label className="block text-sm">Keep watching for<select className="field mt-1" value={duration ?? ""} onChange={(e) => setDuration(e.target.value ? Number(e.target.value) : null)}>{DURATIONS.map(([d, l]) => <option key={l} value={d ?? ""}>{l}</option>)}</select></label>
      </div>
      <fieldset><legend className="text-sm">Look in</legend><div className="mt-2 grid gap-2 text-sm sm:grid-cols-2">{SCOPES.map(([key, label, hint]) => (
        <label key={key} className="flex items-start gap-2.5"><input type="checkbox" className="mt-1 accent-pine" disabled={key !== "reports" && !w.search_configured} checked={scope.includes(key)} onChange={() => setScope((s) => (s.includes(key) ? s.filter((x) => x !== key) : [...s, key]))} />
          <span>{label}<span className="block text-muted">{hint}</span></span></label>))}</div>
        {!w.search_configured && <p className="mt-2 text-sm text-doubt">Web search is not configured on this server, so only new GOS-IP reports can be watched.</p>}</fieldset>
      {error && <p role="alert" className="text-sm text-contra">{error}</p>}
      <div className="flex flex-wrap gap-3"><button className="btn-primary" disabled={busy || !scope.length}>{current ? "Save settings" : "Activate Watchtower"}</button>{onCancel && <button type="button" className="btn-quiet" onClick={onCancel}>Cancel</button>}</div>
    </form>
  );
}

const value = (o: Change["before"]): string | null => {
  if (!o) return null;
  if (o.status) return `${claimStatus[o.status as ClaimStatus].label}, ${confidenceLabel[o.confidence as Confidence].toLowerCase()} confidence`;
  return (o.name ?? o.time ?? null) as string | null;
};

export function ChangeItem({ c, sources }: { c: Change; sources: Map<string, { title: string; url: string }> }) {
  const from = value(c.before), to = value(c.after);
  return (
    <div className="[overflow-wrap:anywhere]">
      <p className={`nav ${toneText[changeTone[c.category] ?? "neutral"]}`}>{words(c.category)}{c.claim_key && ` on ${c.claim_key}`}</p>
      <p className="mt-1 text-text">{c.statement}</p>
      {c.quote && <p className="mt-1 text-soft"><q>{c.quote}</q></p>}
      {(from || to) && <p className="mt-1 text-soft">{from ? `Before: ${from}. ` : ""}{to ? `Now: ${to}.` : ""}</p>}
      <p className="mt-1 text-muted">{c.source_keys.map((k, i) => { const s = sources.get(k); return <span key={k}>{i > 0 && "; "}{k}{s && <>, <a className="underline hover:text-text" href={safeUrl(s.url)} target="_blank" rel="noopener noreferrer">{s.title}</a></>}</span>; })}</p>
      <details className="mt-1"><summary className="cursor-pointer text-signal">Why it was rated this way</summary><ul className="mt-1 list-disc pl-5 text-soft">{c.factors.map((f) => <li key={f}>{f}</li>)}</ul></details>
    </div>
  );
}

export function WatchView({ id, onChange }: { id: string; onChange: () => void }) {
  const { data: w, error, reload } = useLoad<Watch>(`/investigations/${id}/watch`, (d) => (d.executions[0]?.status === "running" ? 4000 : d.session?.status === "active" ? 20_000 : null));
  const [editing, setEditing] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (!w) return error ? <Notice tone="contra">{error}</Notice> : <Loading what="monitoring" />;
  const s = w.session, open = s && (s.status === "active" || s.status === "paused");
  const refresh = () => { setEditing(false); reload(); onChange(); };
  async function act(action: string) {
    setBusy(true); setFailed(null);
    try { await post(`/investigations/${id}/watch/action`, { action }); refresh(); } catch (e) { setFailed(message(e)); }
    setBusy(false);
  }
  const sources = new Map(w.sources.map((x) => [x.source_key, x]));
  const running = w.executions[0]?.status === "running" ? w.executions[0] : null;
  const material = w.findings.filter((f) => f.material), minor = w.findings.filter((f) => !f.material);

  return (
    <div className="space-y-8">
      {error && <Notice tone="contra">{error}</Notice>}
      {open && <SchedulerNotice scheduler={w.scheduler} />}
      <section className="panel p-5 sm:p-6">
        {open ? (
          <>
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div><h2 className="text-xl font-medium">{s.status === "paused" ? "Monitoring is paused" : running ? "Checking for new information" : `Watching. ${every(s.interval_minutes)}`}</h2>
                <p className="mt-1 text-sm text-soft">{s.status_reason ?? `Looking in ${s.scope.map((x) => SCOPES.find(([k]) => k === x)![1].toLowerCase().replace("gos-ip", "GOS-IP")).join(", ")}, until ${when(s.ends_at)}.`}</p></div>
              <div className="flex flex-wrap gap-2">
                {s.status === "active" ? <><button className="btn-quiet" disabled={busy || !!running} onClick={() => act("check_now")}>Check now</button><button className="btn-quiet" disabled={busy} onClick={() => act("pause")}>Pause</button></> : <button className="btn-primary" disabled={busy} onClick={() => act("resume")}>Resume</button>}
                <button className="btn-quiet" onClick={() => setEditing(!editing)}>Change settings</button><button className="btn-quiet" disabled={busy} onClick={() => act("stop")}>Stop</button>
              </div>
            </div>
            {failed && <p role="alert" className="mt-3 text-sm text-contra">{failed}</p>}
            <dl className="mt-5 grid grid-cols-2 gap-4 border-t border-line pt-4 text-sm sm:grid-cols-4">{([
              ["Last successful check", s.last_success_at ? ago(s.last_success_at) : "None yet"], ["Next check", s.status === "paused" ? "Paused" : running ? "After this one" : s.next_run_at ? due(s.next_run_at) : "None"],
              ["Completed checks", s.cycles], ["New sources", w.totals.new_sources], ["Material findings", material.length], ["Repeats ignored", w.totals.duplicates], ["Claims in conflict", w.unresolved.length], ["Failed checks", w.totals.errors],
            ] as [string, string | number][]).map(([k, v]) => <div key={k}><dt className="text-muted">{k}</dt><dd className="mt-0.5 text-lg tabular-nums">{v}</dd></div>)}</dl>
            {editing && <Settings id={id} w={w} current={s} onDone={refresh} onCancel={() => setEditing(false)} />}
          </>
        ) : w.ineligible ? (
          <><h2 className="text-xl font-medium">Watchtower is not available for this investigation</h2><p className="mt-1 text-sm text-soft">{w.ineligible}</p></>
        ) : (
          <><h2 className="text-xl font-medium">{s ? "Watch this incident again" : "Keep watching this incident"}</h2>
            <p className="mt-1 max-w-2xl text-sm text-soft">{s?.status_reason && `${s.status_reason}. `}Watchtower searches for new information on a schedule, on the server, whether or not this page is open. It updates the report only when something important changes, and keeps every earlier version.</p>
            {!w.scheduler.alive && <div className="mt-4"><SchedulerNotice scheduler={w.scheduler} /></div>}
            <Settings id={id} w={w} onDone={refresh} /></>
        )}
      </section>

      {w.unresolved.length > 0 && w.executions.length > 0 && <section><h2 className="text-lg font-medium">Claims in conflict</h2><ul className="mt-2 divide-y divide-line border-y border-line text-sm">{w.unresolved.map((c) => (
        <li key={c.claim_key} className="py-2.5"><Link className="hover:underline" href={`/investigations/${id}?view=report#claim-${c.claim_key}`}><span className="mr-2 font-mono text-muted">{c.claim_key}</span>{c.claim_text}</Link></li>))}</ul></section>}

      {w.executions.length > 0 && (
        <div className="grid gap-10 lg:grid-cols-2">
          <section className="min-w-0"><h2 className="text-lg font-medium">What changed</h2>
            {material.length ? <FindingList items={material} sources={sources} /> : <p className="mt-2 text-sm text-soft">No important change found so far.</p>}
            {minor.length > 0 && <details className="mt-4 text-sm"><summary className="cursor-pointer text-signal">{minor.length} minor {minor.length === 1 ? "finding" : "findings"}, recorded without changing the report</summary><FindingList items={minor} sources={sources} /></details>}</section>
          <section className="min-w-0"><h2 className="text-lg font-medium">Activity</h2>
            <ol className="mt-2 divide-y divide-line border-y border-line text-sm">{w.executions.map((e) => <Check key={e.id} e={e} log={w.log.filter((l) => l.execution_id === e.id).reverse()} />)}</ol>
            <h3 className="mt-6 text-sm font-medium">Settings and events</h3>
            <ul className="mt-1 space-y-1 text-sm text-soft">{w.log.filter((l) => !l.execution_id).map((l) => <li key={l.id}>{l.message} <span className="text-muted">{when(l.created_at)}</span></li>)}</ul></section>
        </div>)}
      {open && !w.executions.length && <p className="text-sm text-muted" role="status">{w.scheduler.alive ? "The first check starts within a few seconds." : "No check has run yet."}</p>}
    </div>
  );
}

const FindingList = ({ items, sources }: { items: Finding[]; sources: Map<string, { title: string; url: string }> }) => (
  <ul className="mt-2 divide-y divide-line border-y border-line text-sm">{items.map((f) => <li key={f.id} className="py-4"><ChangeItem c={f} sources={sources} /><p className="mt-1 text-muted">{when(f.created_at)}{f.version && `, version ${f.version}`}</p></li>)}</ul>
);

function Check({ e, log }: { e: Execution; log: Watch["log"] }) {
  const tone = e.status === "failed" ? "text-contra" : e.status === "deferred" ? "text-doubt" : e.status === "updated" ? "text-support" : "text-text";
  return (
    <li className="py-3"><details open={e.status === "running"}>
      <summary className="cursor-pointer"><span className={`font-medium ${tone} ${e.status === "running" ? "working" : ""}`}>{EXECUTION[e.status]}</span> <span className="text-muted">{when(e.started_at)}</span>
        <span className="block pl-4 text-soft">{e.error_message ?? e.summary ?? "In progress"}</span></summary>
      <div className="mt-2 space-y-1 pl-4 text-soft [overflow-wrap:anywhere]">
        {log.map((l) => <p key={l.id} className={l.level === "error" ? "text-contra" : l.level === "warning" ? "text-doubt" : ""}><span className="font-mono text-xs text-muted">{new Date(l.created_at).toLocaleTimeString(undefined, { timeStyle: "medium" })}</span> {l.message}</p>)}
        {e.queries.length > 0 && <p>Searched for: {e.queries.map((q) => `"${q}"`).join(", ")}</p>}
        <p className="text-muted">{e.searches} {e.searches === 1 ? "search" : "searches"}, {e.ai_calls} AI {e.ai_calls === 1 ? "call" : "calls"}{e.attempts > 1 && `, ${e.attempts} attempts`}</p>
      </div></details></li>
  );
}
