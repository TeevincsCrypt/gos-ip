"use client";
import { useState } from "react";
import { confidenceLabel, when } from "@/lib/labels";
import type { Detail, VersionDetail } from "@/lib/types";
import { useLoad } from "@/lib/useLoad";
import { ReportBody } from "./ReportView";
import { Loading, Notice } from "./ui";
import { ChangeItem } from "./WatchView";

const REVIEW = { approved: "Approved", rejected: "Rejected" };

export function HistoryView({ id, root = `/investigations/${id}` }: { id: string; root?: string }) {
  const { data, error } = useLoad<Detail>(root);
  const [open, setOpen] = useState<number | null>(null);
  if (!data) return error ? <Notice tone="contra">{error}</Notice> : <Loading what="the version history" />;
  if (open !== null) return <OldVersion id={id} root={root} n={open} detail={data} onClose={() => setOpen(null)} />;
  const sources = new Map(data.report?.report_json.sources.map((s) => [s.key, s]));
  return (
    <div className="max-w-3xl">
      <p className="text-sm text-soft">Every version is kept exactly as it was written. Watchtower adds a new version only when something important changes. A community report that you accept also makes a new version.</p>
      <ol className="mt-5 divide-y divide-line border-y border-line">{(data.versions ?? []).map((v, i) => (
        <li key={v.version} className="py-5">
          <div className="flex flex-wrap items-baseline justify-between gap-2"><h2 className="text-lg font-medium">Version {v.version}{i === 0 && " (current)"}</h2><span className="text-sm text-muted">{when(v.created_at)}</span></div>
          <p className="text-sm text-soft">{confidenceLabel[v.overall_confidence]} confidence. {v.review_decision ? <span className={v.review_decision === "approved" ? "text-support" : "text-contra"}>{REVIEW[v.review_decision]}{v.reviewed_at && ` ${when(v.reviewed_at)}`}</span> : <span className="text-doubt">Not reviewed</span>}{v.review_notes && `. "${v.review_notes}"`}</p>
          {v.changes.length ? <ul className="mt-3 space-y-4 text-sm">{v.changes.map((c, k) => <li key={k} className="border-l border-line pl-4"><ChangeItem c={c} sources={sources} /></li>)}</ul> : <p className="mt-1 text-sm">{v.reason}</p>}
          <button className="btn-quiet mt-4" onClick={() => setOpen(v.version)}>Read version {v.version}</button>
        </li>))}</ol>
    </div>
  );
}

function OldVersion({ id, root, n, detail, onClose }: { id: string; root: string; n: number; detail: Detail; onClose: () => void }) {
  const { data, error } = useLoad<VersionDetail>(`${root}/versions/${n}`);
  if (!data) return error ? <Notice tone="contra">{error}</Notice> : <Loading what={`version ${n}`} />;
  return <div className="space-y-6"><Notice><span>Version {n}, saved {when(data.created_at)}. {n === detail.investigation.current_version ? "This is the current version." : "A later version exists."}</span><button className="btn-quiet" onClick={onClose}>Back to all versions</button></Notice>
    <ReportBody id={id} r={data.report_json} markdown={data.report_markdown} inv={detail.investigation} media={detail.media} /></div>;
}
