import type { ClaimStatus, Confidence, InvestigationStatus } from "./types";

export type Tone = "support" | "doubt" | "contra" | "neutral";
export const toneText: Record<Tone, string> = { support: "text-support", doubt: "text-doubt", contra: "text-contra", neutral: "text-soft" };
export const toneColor: Record<Tone, string> = { support: "#74b590", doubt: "#d9a954", contra: "#dc7c72", neutral: "#8b9bb0" };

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
