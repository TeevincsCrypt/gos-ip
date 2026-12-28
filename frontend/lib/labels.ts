import type { ClaimStatus, Confidence, InvestigationStatus } from "./types";

export type Tone = "support" | "doubt" | "contra" | "neutral";
export const toneText: Record<Tone, string> = { support: "text-support", doubt: "text-doubt", contra: "text-contra", neutral: "text-soft" };
export const toneColor: Record<Tone, string> = { support: "#2c6a3b", doubt: "#87560a", contra: "#a5382a", neutral: "#626b5b" };

export const claimStatus: Record<ClaimStatus, { label: string; tone: Tone }> = {
  CORROBORATED: { label: "Corroborated", tone: "support" },
  PARTIALLY_CORROBORATED: { label: "Partially corroborated", tone: "support" },
  CONFLICTING: { label: "Conflicting", tone: "doubt" },
  CONTRADICTED: { label: "Contradicted", tone: "contra" },
  UNVERIFIED: { label: "Unverified", tone: "doubt" },
  INSUFFICIENT_EVIDENCE: { label: "Insufficient evidence", tone: "doubt" },
};
export const confidenceLabel: Record<Confidence, string> = { HIGH: "High", MODERATE: "Moderate", LOW: "Low", INSUFFICIENT: "Insufficient" };
export const runStatus: Record<InvestigationStatus, { label: string; tone: Tone }> = {
  draft: { label: "Not started", tone: "neutral" }, queued: { label: "Queued", tone: "neutral" },
  running: { label: "Investigating", tone: "neutral" }, awaiting_review: { label: "Needs review", tone: "doubt" },
  completed: { label: "Approved", tone: "support" }, rejected: { label: "Rejected", tone: "contra" },
  failed: { label: "Stopped", tone: "contra" },
};

export const when = (iso: string) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
export const safeUrl = (u: unknown) => (typeof u === "string" && /^https?:\/\//.test(u) ? u : undefined);
export const words = (s: string) => { const t = s.replace(/_/g, " ").toLowerCase(); return t.charAt(0).toUpperCase() + t.slice(1); };

export const every = (m: number) => (m < 60 ? `Every ${m} minutes` : m === 60 ? "Every hour" : m === 1440 ? "Every day" : `Every ${m / 60} hours`);
export const ago = (iso: string, now = Date.now()) => {
  const s = (now - Date.parse(iso)) / 1000, a = Math.abs(s);
  const [n, u] = a < 60 ? [0, ""] : a < 3600 ? [Math.round(a / 60), "min"] : a < 172800 ? [Math.round(a / 3600), "h"] : [Math.round(a / 86400), "days"];
  return !u ? (s < 0 ? "now" : "just now") : s < 0 ? `in ${n} ${u}` : `${n} ${u} ago`;
};
export const changeTone: Record<string, Tone> = { COMMUNITY_REPORT: "doubt", CONTRADICTION: "contra", CORRECTION: "doubt", LOCATION_UPDATE: "doubt", TIMELINE_UPDATE: "doubt", CORROBORATION: "support" };
export const due = (iso: string) => (Date.parse(iso) <= Date.now() ? "Due now" : ago(iso));
