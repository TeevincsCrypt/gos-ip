"use client";
import dynamic from "next/dynamic";
import { useEffect, useState, type ReactNode } from "react";
import { getBlob, message, post } from "@/lib/api";
import { safeUrl, when, words } from "@/lib/labels";
import type { Detail, Investigation, Media, Report, ReportClaim, ReportEvidence, Version } from "@/lib/types";
import { useLoad } from "@/lib/useLoad";
import { ClaimBadge, ConfidenceMeter, Loading, Notice } from "./ui";

const MapView = dynamic(() => import("./MapView"), { ssr: false });

const Section = ({ title, children }: { title: string; children: ReactNode }) => (
  <section className="border-t border-line pt-6"><h2 className="text-lg font-medium">{title}</h2><div className="mt-3 space-y-3 text-soft">{children}</div></section>
);
const Bullets = ({ items }: { items: string[] }) => <ul className="list-disc space-y-1.5 pl-5">{items.map((x, i) => <li key={i}>{x}</li>)}</ul>;

const community = (e: ReportEvidence) => !e.source_key && /^Community report \d+$/.test(e.title ?? "");

function EvidenceList({ label, items, tone, alone }: { label: string; items: ReportEvidence[]; tone: string; alone: boolean }) {
  if (!items.length) return null;
  return (
    <div className={alone ? "md:col-span-2" : ""}>
      <h4 className={`text-sm font-medium ${tone}`}>{label}</h4>
      <ul className={`mt-2 text-sm ${alone ? "grid gap-x-6 gap-y-3 md:grid-cols-2" : "space-y-3"}`}>
        {items.map((e) => (
          <li key={e.evidence_key} className="min-w-0 text-soft [overflow-wrap:anywhere]">
            {e.quote ? <q>{e.quote}</q> : e.description}{e.quote && community(e) && <span className="block">{e.description}.</span>}
            <div className="text-muted">{e.source_key ? `${e.source_key}, ` : community(e) ? "Anonymous, unverified: " : "Upload, unverified origin: "}{safeUrl(e.url) ? <a className="underline hover:text-text" href={safeUrl(e.url)} target="_blank" rel="noopener noreferrer">{e.title}</a> : e.title}</div>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Claim({ c }: { c: ReportClaim }) {
  const alone = [c.supporting, c.contradicting, c.context].filter((x) => x.length).length === 1;
  return (
    <article id={`claim-${c.key}`} className="panel scroll-mt-6 p-5 sm:p-6">
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1"><ClaimBadge status={c.status} /><ConfidenceMeter level={c.confidence} />
        {c.sensitive && <span className="text-sm text-doubt">Sensitive claim</span>}</div>
      <h3 className="mt-2 text-lg font-medium"><span className="mr-2 font-mono text-sm text-muted">{c.key}</span>{c.text}</h3>
      <p className="mt-2 text-sm text-soft">{c.explanation}</p>
      <div className="mt-4 grid gap-5 md:grid-cols-2">
        <EvidenceList label="Supporting evidence" items={c.supporting} alone={alone} tone="text-support" />
        <EvidenceList label="Contradicting evidence" items={c.contradicting} alone={alone} tone="text-contra" />
        <EvidenceList label="Context, not counted as proof" items={c.context} alone={alone} tone="text-soft" />
      </div>
      <details className="mt-4 text-sm">
        <summary className="cursor-pointer text-signal">How this was rated</summary>
        <div className="mt-2 space-y-2 text-soft"><Bullets items={c.confidence_factors} />
          {c.missing_evidence.length > 0 && <><p>Still missing:</p><Bullets items={c.missing_evidence} /></>}</div>
      </details>
    </article>
  );
}

function Upload({ id, m }: { id: string; m: Media }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!m.media_type.startsWith("image/")) return;
    let made: string | undefined, live = true;
    getBlob(`/investigations/${id}/media/${m.id}`).then((b) => { if (live) setUrl((made = URL.createObjectURL(b))); }, () => {});
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [id, m]);
  return (
    <figure className="text-sm">
      {/* eslint-disable-next-line @next/next/no-img-element -- private blob URL */}
      {url && <img src={url} alt={`Uploaded file ${m.original_filename}`} className="mb-2 max-h-56 rounded-sm border border-line" />}
      <figcaption><span className="text-text">{m.original_filename}</span><div className="text-muted">{m.uploader_description || "No origin given"}. Authenticity not verified.</div></figcaption>
    </figure>
  );
}

export function ReviewPanel({ id, sensitive, onReviewed, update }: { id: string; sensitive: number; onReviewed: () => void; update?: Version }) {
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function decide(decision: "approved" | "rejected") {
    setBusy(true);
    setError(null);
    try { await post(`/investigations/${id}${update ? `/versions/${update.version}` : ""}/review`, { decision, notes }); onReviewed(); } catch (e) { setError(message(e)); setBusy(false); }
  }
  return (
    <section className="rounded-xl border border-doubt/60 bg-card p-5">
      <h2 className="text-lg font-medium">{update ? `Watchtower updated this report. Version ${update.version} needs your review` : "This report needs your review"}</h2>
      {update && <><p className="mt-1 text-sm text-soft">Version {update.version - 1} is unchanged in the History tab. These changes were made automatically:</p><Bullets items={update.changes.map((c) => c.statement)} /></>}
      <p className="mt-1 text-sm text-soft">It is a draft until you decide.{sensitive > 0 && ` It covers ${sensitive} sensitive ${sensitive === 1 ? "claim" : "claims"} about casualties, cause or blame.`} Check the sources first.</p>
      <label className="mt-4 block text-sm">Review notes (optional)<textarea className="field mt-1" rows={2} maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
      {error && <p role="alert" className="mt-2 text-sm text-contra">{error}</p>}
      <div className="mt-4 flex gap-3"><button className="btn-primary" disabled={busy} onClick={() => decide("approved")}>{update ? "Approve update" : "Approve report"}</button><button className="btn-quiet" disabled={busy} onClick={() => decide("rejected")}>{update ? "Reject update" : "Reject report"}</button></div>
    </section>
  );
}

export function ReportView({ id, root = `/investigations/${id}`, onReviewed }: { id: string; root?: string; onReviewed: () => void }) {
  const { data, error, reload } = useLoad<Detail>(root);
  if (error) return <Notice tone="contra">{error}</Notice>;
  if (!data) return <Loading what="the report" />;
  if (!data.report) return <Notice>No report was saved for this investigation.</Notice>;
  const r: Report = data.report.report_json;
  const inv = data.investigation;
  const latest = data.versions?.[0];
  const pending = inv.status === "completed" && latest && latest.version > 1 ? latest : null;
  const approved = data.versions?.find((v) => v.review_decision === "approved");
  return (
    <div className="space-y-8">
      {inv.status === "awaiting_review" && <ReviewPanel id={id} sensitive={r.claims.filter((c) => c.sensitive).length} onReviewed={onReviewed} />}
      {pending && !pending.review_decision && <ReviewPanel id={id} update={pending} sensitive={r.claims.filter((c) => c.sensitive).length} onReviewed={() => { reload(); onReviewed(); }} />}
      {pending?.review_decision === "rejected" && <Notice tone="contra">You rejected version {pending.version}, shown below. {approved ? `The last approved version is ${approved.version}, in the History tab.` : ""}</Notice>}
      {inv.review_notes && <Notice>Reviewer&apos;s notes: {inv.review_notes}</Notice>}
      <ReportBody id={id} r={r} markdown={data.report.report_markdown} inv={inv} media={data.media} />
    </div>
  );
}

/** One version of a report, current or past. */
export function ReportBody({ id, r, markdown, inv, media }: { id: string; r: Report; markdown: string; inv: Investigation; media: Media[] }) {
  const byKey = new Map(r.claims.map((c) => [c.key, c]));
  const groups = [["Corroborated claims", r.groups.corroborated], ["Contradictory findings", r.groups.contradictory], ["Unverified claims", r.groups.unverified]] as const;

  function download() {
    const url = URL.createObjectURL(new Blob([markdown], { type: "text/markdown" }));
    Object.assign(document.createElement("a"), { href: url, download: "gos-ip-report.md" }).click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="grid gap-12 lg:grid-cols-[minmax(0,1fr)_17rem]">
    <div className="min-w-0 space-y-8">
      {r.limitations.length > 0 && <Notice tone="doubt"><div><p className="font-medium">Parts of this investigation did not complete</p><Bullets items={r.limitations} /></div></Notice>}

      <section>
        <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="text-lg font-medium">Incident overview</h2><button className="btn-quiet" onClick={download}>Download as Markdown</button></div>
        <p className="mt-3 text-lg leading-relaxed">{r.overview}</p>
        <div className="mt-3 flex flex-wrap items-center gap-x-3 text-sm text-muted"><ConfidenceMeter level={r.overall_confidence} /><span>across all claims. An internal rating, not a probability.</span></div>
        <details className="mt-4 text-sm"><summary className="cursor-pointer text-signal">Original report, as submitted</summary><blockquote className="mt-2 whitespace-pre-wrap border-l border-line pl-4 text-soft">{inv.description}</blockquote></details>
      </section>

      {groups.map(([title, keys]) => keys.length > 0 && (
        <section key={title}><h2 className="mb-3 text-lg font-medium">{title}</h2><div className="space-y-4">{keys.map((k) => <Claim key={k} c={byKey.get(k)!} />)}</div></section>
      ))}

      <Section title="Where">
        <p>{r.geographic_assessment}</p>
        {r.geographic.points && r.geographic.points.length > 0 && <MapView points={r.geographic.points} synthetic={r.synthetic} />}
        {r.geographic.findings && <Bullets items={r.geographic.findings} />}
        {r.geographic.note && <p className="text-sm text-muted">{r.geographic.note}</p>}
      </Section>
      <Section title="When">
        <p>{r.timeline_assessment}</p>
        <table className="w-full text-left text-sm"><thead className="text-muted"><tr><th className="py-1.5 pr-4 font-normal">Stated by</th><th className="py-1.5 pr-4 font-normal">Wording</th><th className="py-1.5 font-normal">Local time</th></tr></thead>
          <tbody className="divide-y divide-line border-y border-line">{(r.temporal.times ?? []).map((t, i) => (
            <tr key={i}><td className="py-2 pr-4">{t.source_key ?? "Report"}</td><td className="py-2 pr-4">{t.expression}</td><td className="py-2 tabular-nums">{t.normalized_local_time?.replace("T", " ").slice(0, 16) ?? "Too vague"}</td></tr>))}</tbody></table>
        {r.temporal.concerns && r.temporal.concerns.length > 0 && <Bullets items={r.temporal.concerns} />}
      </Section>
      <Section title="Sources">
        <p>{r.source_reliability_assessment}</p>
        <ul className="divide-y divide-line border-y border-line text-sm">{r.sources.map((s) => (
          <li key={s.key} className="py-3 [overflow-wrap:anywhere]"><span className="mr-2 font-mono text-muted">{s.key}</span><a href={safeUrl(s.url)} target="_blank" rel="noopener noreferrer" className="text-text hover:underline">{s.title}</a>
            <div className="text-muted">{s.publisher ?? s.domain}, {words(s.source_type).toLowerCase()}, retrieved {when(s.retrieved_at)}{!s.page_retrieved && ", search excerpt only"}</div>
            {s.dependency_reason && <div className="text-doubt">{s.dependency_reason}. Counted once.</div>}</li>))}</ul>
      </Section>
      <Section title="Adversarial review">
        <p>{r.adversarial.summary}</p>
        {r.adversarial.challenges.map((c, i) => <div key={i} className="border-l border-doubt pl-4 text-sm"><p className="text-text">{c.claim_key}: {c.challenge}</p><p>{c.reasoning}</p><p className="text-muted">{c.recommendation}</p></div>)}
        {r.adversarial.alternatives.length > 0 && <><p>Other possibilities raised:</p><Bullets items={r.adversarial.alternatives} /></>}
      </Section>
      {r.interpretations.length > 0 && <Section title="AI-generated interpretations"><p className="text-sm text-muted">Inferences, not findings.</p><Bullets items={r.interpretations} /></Section>}
      {r.unresolved_questions.length > 0 && <Section title="Open questions"><Bullets items={r.unresolved_questions} /></Section>}
      {r.next_steps.length > 0 && <Section title="Suggested next steps"><Bullets items={r.next_steps} /></Section>}
      {!!r.community?.length && <Section title="Community reports"><p className="text-sm">Sent anonymously and accepted by the investigation&apos;s owner. Not verified, and not counted for or against any claim.</p>
        <ul className="divide-y divide-line border-y border-line text-sm">{r.community.map((c) => <li key={c.number} className="py-3"><p className="font-medium text-text">Community report {c.number}</p><p>{c.summary}</p>
          <p className="text-muted">{[c.basis === "witnessed" ? "Sender says they saw it" : "Passed on from someone else", c.place, c.observed && `${c.observed} local time as given`, c.photos > 0 && `${c.photos} ${c.photos === 1 ? "photo" : "photos"}`, c.videos > 0 && "1 video"].filter(Boolean).join(". ")}</p></li>)}</ul></Section>}
      {media.length > 0 && <Section title="Uploaded files"><div className="flex flex-wrap gap-6">{media.map((m) => <Upload key={m.id} id={id} m={m} />)}</div></Section>}
    </div>
    <nav aria-label="Claims" className="hidden self-start text-sm lg:sticky lg:top-6 lg:block">
      <h2 className="font-medium">Claims at a glance</h2>
      <ul className="mt-3 divide-y divide-line border-y border-line">
        {groups.flatMap(([, keys]) => keys).map((k) => { const c = byKey.get(k)!; return (
          <li key={k}><a href={`#claim-${k}`} className="block py-3 hover:bg-raised"><ClaimBadge status={c.status} /><span className="mt-0.5 block text-soft">{c.text}</span></a></li>); })}
      </ul>
    </nav>
    </div>
  );
}
