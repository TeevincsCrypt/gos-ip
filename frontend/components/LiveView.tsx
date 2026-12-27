"use client";
import { useState } from "react";
import { message, post } from "@/lib/api";
import { safeUrl, when, words } from "@/lib/labels";
import type { AgentRun, Live } from "@/lib/types";
import { Notice } from "./ui";

const STAGES: [string, string, string][] = [
  ["EVIDENCE_EXTRACTION", "Evidence Agent", "Extract checkable claims"],
  ["SOURCE_RETRIEVAL", "Source Agent", "Find and read independent sources"],
  ["GEO_TEMPORAL_ANALYSIS", "Geo-Temporal Agent", "Check places and times"],
  ["VERIFICATION", "Verification Agent", "Weigh evidence for each claim"],
  ["ADVERSARIAL_REVIEW", "Adversarial Reviewer", "Challenge the findings"],
  ["SYNTHESIS", "Synthesis Agent", "Write the assessment"],
];
const RUN_LABEL = { running: "Working", succeeded: "Done", failed: "Failed", interrupted: "Interrupted" };
const RUN_TONE = { running: "text-signal working", succeeded: "text-support", failed: "text-contra", interrupted: "text-doubt" };

function Run({ run }: { run: AgentRun }) {
  return (
    <li className="panel px-4 py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4">
        <h3 className="font-medium">{run.agent_name}{run.iteration > 0 && <span className="font-normal text-muted"> (round {run.iteration + 1})</span>}</h3>
        <span className={`text-sm ${RUN_TONE[run.status]}`}>{RUN_LABEL[run.status]}</span>
      </div>
      <p className="mt-1 text-sm text-soft">{run.output_summary ?? run.error_message ?? run.input_summary}</p>
      <p className="mt-1.5 text-sm text-muted">
        {[run.duration_ms !== null && `${(run.duration_ms / 1000).toFixed(1)} s`, run.model_name,
          run.prompt_tokens > 0 && `${(run.prompt_tokens + run.completion_tokens).toLocaleString()} tokens`,
          run.retry_count > 0 && `${run.retry_count} ${run.retry_count === 1 ? "retry" : "retries"}`].filter(Boolean).join(", ")}
      </p>
      {run.tool_calls.length > 0 && (
        <details className="mt-2 text-sm">
          <summary className="cursor-pointer text-signal">{run.tool_calls.length} tool {run.tool_calls.length === 1 ? "call" : "calls"}</summary>
          <ul className="mt-2 space-y-2 border-l border-line pl-3">
            {run.tool_calls.map((t, i) => (
              <li key={i} className="break-words"><span className="font-mono text-xs text-muted">{t.tool}</span> <span className="text-soft">{t.input}</span>
                <div className={t.ok ? "text-muted" : "text-contra"}>{t.result}</div></li>
            ))}
          </ul>
        </details>
      )}
    </li>
  );
}

export function LiveView({ live, reload }: { live: Live; reload: () => void }) {
  const { investigation: inv, runs, events, sources } = live;
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const active = ["queued", "running"].includes(inv.status);
  const done = new Set(runs.map((r) => r.stage));
  const pending = active ? STAGES.filter(([s]) => !done.has(s)) : [];

  async function start() {
    setBusy(true);
    setError(null);
    try { await post(`/investigations/${inv.id}/start`); reload(); } catch (e) { setError(message(e)); }
    setBusy(false);
  }

  return (
    <div className="grid gap-8 lg:grid-cols-[1fr_22rem]">
      <section className="min-w-0">
        {active && <p className="mb-4 text-sm" role="status"><span className="text-muted">Current stage: </span>{words(inv.current_stage)}
          {events.at(-1)?.event_type === "rate_limit_wait" && <span className="block text-doubt">{events.at(-1)!.message}</span>}</p>}
        {(inv.status === "failed" || inv.status === "draft") && (
          <div className="mb-4 space-y-2">
            <Notice tone={inv.status === "failed" ? "contra" : "neutral"}>
              <span>{inv.status === "failed" ? `${inv.error_message ?? "The investigation stopped."} Finished stages are saved.` : "This investigation has not been started."}</span>
              <button className="btn-quiet" disabled={busy} onClick={start}>{inv.status === "failed" ? "Resume investigation" : "Start investigation"}</button>
            </Notice>
            {error && <p role="alert" className="text-sm text-contra">{error}</p>}
          </div>
        )}
        <h2 className="sr-only">Agent timeline</h2>
        <ol className="space-y-3">
          {runs.map((r) => <Run key={r.id} run={r} />)}
          {pending.map(([stage, name, task]) => (
            <li key={stage} className="rounded-xl border border-dashed border-line px-4 py-3 text-sm text-muted">{name}: {task.toLowerCase()} (pending)</li>
          ))}
        </ol>
      </section>
      <aside className="space-y-8 text-sm">
        <section>
          <h2 className="mb-3 text-base font-medium">Sources found</h2>
          {sources.length === 0 ? <p className="text-muted">None yet.</p> : (
            <ul className="space-y-3">{sources.map((s) => (
              <li key={s.source_key}>
                <a href={safeUrl(s.url)} target="_blank" rel="noopener noreferrer" className="hover:underline">{s.title}</a>
                <div className="text-muted">{s.source_key}, {s.domain}, {s.source_type}</div>
                {s.dependency_reason && <div className="text-doubt">{s.dependency_reason}. Not independent.</div>}
              </li>))}</ul>
          )}
        </section>
        <section>
          <h2 className="mb-3 text-base font-medium">Event log</h2>
          <ol className="max-h-[28rem] space-y-2 overflow-y-auto">
            {[...events].reverse().map((e) => (
              <li key={e.id} className={e.event_type.includes("fail") || e.event_type.includes("retry") ? "text-contra" : "text-soft"}>{e.message}<div className="text-muted">{when(e.created_at)}</div></li>
            ))}
          </ol>
        </section>
      </aside>
    </div>
  );
}
