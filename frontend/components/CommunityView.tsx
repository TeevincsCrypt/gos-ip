"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { getBlob, message, post } from "@/lib/api";
import { PRECISION } from "@/lib/geo";
import { when } from "@/lib/labels";
import type { Community, Contribution, ContributionFile } from "@/lib/types";
import { useLoad } from "@/lib/useLoad";
import { Loading, Notice } from "./ui";
import { SchedulerNotice } from "./WatchView";

const STATUS: Record<Contribution["status"], [string, string]> = {
  pending: ["Waiting for your decision", "text-doubt"], queued: ["Accepted, next in line to be read", "text-soft working"], processing: ["The agents are reading it", "text-soft working"],
  added: ["Added to the report", "text-support"], declined: ["Declined, files deleted", "text-muted"], failed: ["Could not be read", "text-contra"],
};
const STANCE = { agrees: "Agrees with", disagrees: "Disagrees with", related: "Related to" };
const ORIGIN = { statement: "the account", speech: "the transcript", picture: "the AI description" };
const cost = (c: Contribution) => 1 + c.files.reduce((n, f) => n + (f.kind === "video" ? 2 : 1), 0);

export function CommunityView({ id, title, onChange }: { id: string; title: string; onChange: () => void }) {
  const { data: d, error, reload } = useLoad<Community>(`/investigations/${id}/community`, (x) => (x.items.some((c) => c.status === "queued" || c.status === "processing") ? 3000 : x.link ? 20_000 : null));
  const [failed, setFailed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const added = d?.items.filter((c) => c.status === "added").length;
  const before = useRef(added);
  useEffect(() => { if (before.current !== undefined && added !== before.current) onChange(); before.current = added; }, [added, onChange]);
  if (!d) return error ? <Notice tone="contra">{error}</Notice> : <Loading what="community evidence" />;
  async function act(path: string, body?: unknown) {
    setBusy(true); setFailed(null);
    try { await post(`/investigations/${id}/community${path}`, body); reload(); } catch (e) { setFailed(message(e)); }
    setBusy(false);
  }
  const waiting = d.items.filter((c) => c.status === "pending"), rest = d.items.filter((c) => c.status !== "pending");
  const entry = (c: Contribution) => <Entry key={c.id} id={id} c={c} busy={busy} blocked={d.update_pending} onDecide={(decision) => act(`/${c.id}/decision`, { decision })} />;
  return (
    <div className="max-w-4xl space-y-8">
      {error && <Notice tone="contra">{error}</Notice>}
      {rest.some((c) => c.status === "queued") && <SchedulerNotice scheduler={d.scheduler} />}
      <section className="panel p-5 sm:p-6">
        {d.link ? <OpenLink link={d.link} busy={busy} onClose={() => act("/link/close")} onReplace={() => act("/link", { title: d.link!.title, note: d.link!.note })} />
          : d.ineligible ? <><h2 className="text-xl font-medium">Community evidence is not available yet</h2><p className="mt-1 text-sm text-soft">{d.ineligible}</p></>
          : <NewLink title={title} busy={busy} onOpen={(body) => act("/link", body)} />}
        {failed && <p role="alert" className="mt-3 text-sm text-contra">{failed}</p>}
      </section>
      {d.update_pending && waiting.length > 0 && <Notice tone="doubt"><span>Watchtower updated this report. Review that update before you accept more evidence.</span><Link className="btn-quiet" href={`/investigations/${id}?view=report`}>Review update</Link></Notice>}
      {waiting.length > 0 && <section><h2 className="text-lg font-medium">Waiting for you ({waiting.length})</h2><p className="mt-1 text-sm text-soft">Nobody has checked these. They change nothing until you accept them.</p>
        <ul className="mt-3 space-y-4">{waiting.map(entry)}</ul></section>}
      {rest.length > 0 && <section><h2 className="text-lg font-medium">Decided</h2><ul className="mt-3 space-y-4">{rest.map(entry)}</ul></section>}
      {!d.items.length && d.link && <p className="text-sm text-muted">No reports yet. You get a notification when one arrives.</p>}
    </div>
  );
}

function NewLink({ title, busy, onOpen }: { title: string; busy: boolean; onOpen: (b: { title: string; note: string }) => void }) {
  const [t, setT] = useState(title.slice(0, 120));
  const [note, setNote] = useState("");
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); onOpen({ title: t, note }); }}>
      <div><h2 className="text-xl font-medium">Ask people for evidence</h2>
        <p className="mt-1 text-sm text-soft">Create a link and share it. Anyone who has it can send an account, photos or a short video, without signing in. You read each report first and decide whether to use it. Community reports are labelled as unverified and can never make a claim corroborated.</p></div>
      <label className="block text-sm">Title people see<input className="field mt-1" required minLength={3} maxLength={120} value={t} onChange={(e) => setT(e.target.value)} /></label>
      <label className="block text-sm">What are you looking for? <span className="text-muted">(optional)</span><textarea className="field mt-1 min-h-20" maxLength={600} value={note} onChange={(e) => setNote(e.target.value)} placeholder="For example: were you near the station between 17:30 and 18:30?" /></label>
      <p className="text-sm text-muted">These two texts are all that people with the link see. Your report and your name stay private.</p>
      <button className="btn-primary" disabled={busy}>Create link</button>
    </form>
  );
}

function OpenLink({ link, busy, onClose, onReplace }: { link: NonNullable<Community["link"]>; busy: boolean; onClose: () => void; onReplace: () => void }) {
  const url = `${window.location.origin}/contribute/${link.token}`;
  const [copied, setCopied] = useState<boolean | null>(null);
  return (
    <>
      <h2 className="text-xl font-medium">People can send evidence</h2>
      <p className="mt-1 text-sm text-soft">Shown as &quot;{link.title}&quot;. Open since {when(link.created_at)}.</p>
      <label className="mt-4 block text-sm">Link to share<input readOnly className="field mt-1 font-mono" value={url} onFocus={(e) => e.target.select()} /></label>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button className="btn-primary" onClick={() => navigator.clipboard.writeText(url).then(() => setCopied(true), () => setCopied(false))}>{copied ? "Copied" : "Copy link"}</button>
        <a className="btn-quiet" href={url} target="_blank" rel="noopener noreferrer">See the form</a>
        <button className="btn-quiet" disabled={busy} onClick={onReplace}>Replace with a new link</button><button className="btn-quiet" disabled={busy} onClick={onClose}>Close link</button></div>
      {copied === false && <p role="alert" className="mt-2 text-sm text-contra">The browser did not allow copying. Select the link and copy it yourself.</p>}
      <p className="mt-3 text-sm text-muted">After closing or replacing, the old link stops working at once.</p>
    </>
  );
}

function Entry({ id, c, busy, blocked, onDecide }: { id: string; c: Contribution; busy: boolean; blocked: boolean; onDecide: (d: "accept" | "decline") => void }) {
  const [label, tone] = STATUS[c.status], a = c.analysis, n = cost(c), open = c.status === "pending" || c.status === "failed";
  const observed = [c.observed_date, c.observed_time?.slice(0, 5)].filter(Boolean).join(" ");
  return (
    <li className="panel p-5 text-sm [overflow-wrap:anywhere]">
      <div className="flex flex-wrap items-baseline justify-between gap-2"><h3 className="text-base font-medium">Community report {c.number}</h3><span className="text-muted">Sent {when(c.created_at)}</span></div>
      <p className={tone}>{label}{c.status === "added" && ` in version ${c.version}`}{c.error_message && `: ${c.error_message}`}</p>
      <p className="mt-3 whitespace-pre-wrap text-text">{c.statement}</p>
      <dl className="mt-3 grid grid-cols-[6.5rem_1fr] gap-y-1">{([
        ["Sender", c.basis === "witnessed" ? "Anonymous, says they saw it" : "Anonymous, passed on from someone else"], ["Place given", c.place_text ?? "None"],
        ...(c.place_text && a ? [["On the map", c.place_name ? `${c.place_name} (${PRECISION[c.precision_level!].toLowerCase()})` : a.place_note ?? "Not placed"]] : []), ["Time given", observed || "None"],
      ] as [string, string][]).map(([k, v]) => <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd>{v}</dd></div>)}</dl>
      {c.files.length > 0 && <div className="mt-4 grid gap-4 sm:grid-cols-2">{c.files.map((f) => <Media key={f.id} path={`/investigations/${id}/community/${c.id}/files/${f.id}`} f={f} />)}</div>}
      {a && <div className="mt-4 border-t border-line pt-4 text-soft"><h4 className="font-medium text-text">What the Community Agent read</h4><p className="mt-1">{a.summary}</p>
        {a.about_incident !== "yes" && <p className="mt-1 text-doubt">{a.about_incident === "no" ? "It does not seem to be about this incident." : "It may not be about this incident."}</p>}
        {a.accuses && <p className="mt-1 text-doubt">The sender says who is to blame. That part is kept out of the report.</p>}
        {a.links.length > 0 && <ul className="mt-2 space-y-1.5">{a.links.map((l) => <li key={l.claim_key}>{STANCE[l.stance]} <Link className="text-signal underline" href={`/investigations/${id}?view=report#claim-${l.claim_key}`}>{l.claim_key}</Link>: <q>{l.quote}</q> <span className="text-muted">(from {ORIGIN[l.origin]})</span></li>)}</ul>}
        <p className="mt-2 text-muted">Not counted for or against any claim.{a.search_queries.length > 0 && ` If Watchtower runs, it searches independent sources for: ${a.search_queries.join("; ")}.`}</p></div>}
      {open && <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line pt-4">
        <button className="btn-primary" disabled={busy || blocked} onClick={() => onDecide("accept")}>{c.status === "failed" ? "Try again" : "Accept"}</button><button className="btn-quiet" disabled={busy} onClick={() => onDecide("decline")}>{c.files.length ? "Decline and delete files" : "Decline"}</button>
        <span className="text-muted">Accepting uses up to {n} AI {n === 1 ? "request" : "requests"} of the daily allowance.</span></div>}
    </li>
  );
}

function Media({ path, f }: { path: string; f: ContributionFile }) {
  const [url, setUrl] = useState<string | null>(null);
  const [video, setVideo] = useState<string | null>(null);
  const [state, setState] = useState<"" | "loading" | "failed">("");
  useEffect(() => {
    let made: string | undefined, live = true;
    getBlob(f.kind === "video" ? `${path}?stills=true` : path).then((b) => { if (live) setUrl(made = URL.createObjectURL(b)); }, () => live && setState("failed"));
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [path, f.kind]);
  useEffect(() => () => { if (video) URL.revokeObjectURL(video); }, [video]);
  const x = f.extracted;
  async function play() { setState("loading"); try { setVideo(URL.createObjectURL(await getBlob(path))); setState(""); } catch { setState("failed"); } }
  return (
    <figure className={f.kind === "video" ? "sm:col-span-2" : ""}>
      {video ? <video src={video} controls className="max-h-96 w-full rounded-sm bg-text" />
        // eslint-disable-next-line @next/next/no-img-element
        : url && <img src={url} alt={x.visual_description ?? (f.kind === "video" ? "Three still frames from the video" : "Photo sent by the community")} className="max-h-72 w-full rounded-sm border border-line bg-raised object-contain" />}
      <figcaption className="mt-2 space-y-1 text-soft">
        <p>{f.kind === "video" ? `Video, ${Math.round(f.duration_s ?? 0)} seconds. ` : "Photo. "}{f.kind === "video" && !video && <button className="text-signal underline" disabled={state === "loading"} onClick={play}>{state === "loading" ? "Loading" : "Play video"}</button>}</p>
        {state === "failed" && <p role="alert" className="text-contra">The file could not be loaded.</p>}
        {f.also_in && <p className="text-doubt">The same file was sent in community report {f.also_in}.</p>}
        {f.embedded_date && <p>Date inside the file: {f.embedded_date}. Easy to change, so not proof.</p>}
        {x.visual_description && <p>AI description: {x.visual_description}</p>}
        {x.transcript ? <p>AI transcript{x.language && ` (${x.language})`}: <q>{x.transcript}</q></p> : x.transcript === "" && <p>{x.has_sound ? "No clear speech was heard." : "The video has no sound."}</p>}
        {(x.picture_error || x.sound_error) && <p className="text-doubt">{[x.picture_error, x.sound_error].filter(Boolean).join(". ")}</p>}
      </figcaption>
    </figure>
  );
}
