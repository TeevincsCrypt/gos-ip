import type { ReactNode } from "react";
import { claimStatus, confidenceLabel, runStatus, toneText, type Tone } from "@/lib/labels";
import type { ClaimStatus, Confidence, InvestigationStatus } from "@/lib/types";

export function Mark({ className = "" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden>
      <path d="M12 12 4 5M12 12l8-4M12 12l-3 8" />
      <circle cx="4" cy="5" r="2" /><circle cx="20" cy="8" r="2" /><circle cx="9" cy="20" r="2" />
      <circle cx="12" cy="12" r="3.2" fill="currentColor" />
    </svg>
  );
}

/** Shape carries the meaning as well as colour. */
function Glyph({ tone, partial }: { tone: Tone; partial?: boolean }) {
  return (
    <svg viewBox="0 0 12 12" className="size-3 shrink-0" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden>
      {tone === "support" ? (partial ? <><circle cx="6" cy="6" r="4.6" strokeWidth="1.4" /><path d="M6 1.4a4.6 4.6 0 0 0 0 9.2z" fill="currentColor" stroke="none" /></> : <path d="M1.5 6.5 4.5 9.5 10.5 2.5" />)
        : tone === "contra" ? <path d="M2 2l8 8M10 2l-8 8" /> : tone === "doubt" ? <path d="M1 7.5c2-4 3.5-4 5-1.5s3 2.500 5-1.500" /> : <circle cx="6" cy="6" r="3" />}
    </svg>
  );
}

export function ClaimBadge({ status }: { status: ClaimStatus }) {
  const s = claimStatus[status];
  return <span className={`inline-flex items-center gap-1.5 text-sm font-medium ${toneText[s.tone]}`}><Glyph tone={s.tone} partial={status === "PARTIALLY_CORROBORATED"} />{s.label}</span>;
}

/** `updated`: the newest version was written by Watchtower and nobody has reviewed it, so "Approved" would mislead. */
export function RunBadge({ status, updated }: { status: InvestigationStatus; updated?: boolean | null }) {
  const s = updated ? { label: "Update needs review", tone: "doubt" as const } : runStatus[status];
  return <span className={`inline-flex items-center gap-1.5 whitespace-nowrap text-sm ${toneText[s.tone]}`}><Glyph tone={s.tone} />{s.label}</span>;
}

const LEVELS: Confidence[] = ["LOW", "MODERATE", "HIGH"];
export function ConfidenceMeter({ level }: { level: Confidence }) {
  const n = LEVELS.indexOf(level) + 1;
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap text-sm text-soft">
      <span className="flex gap-0.5" aria-hidden>{LEVELS.map((l, i) => <span key={l} className={`h-3 w-1.5 ${i < n ? "bg-soft" : "bg-line"}`} />)}</span>
      {confidenceLabel[level]} confidence
    </span>
  );
}

export const Notice = ({ tone = "neutral", children }: { tone?: Tone; children: ReactNode }) => (
  <div role={tone === "contra" ? "alert" : undefined} className={`panel flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm ${toneText[tone]}`}>{children}</div>
);
export const SyntheticNotice = () => <Notice tone="doubt">Synthetic demonstration data. The incident, places and sources are fictional.</Notice>;
export const Loading = ({ what }: { what: string }) => <p className="working py-10 text-sm text-muted" role="status">Loading {what}…</p>;
