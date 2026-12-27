export type ClaimStatus = "CORROBORATED" | "PARTIALLY_CORROBORATED" | "CONFLICTING" | "UNVERIFIED" | "CONTRADICTED" | "INSUFFICIENT_EVIDENCE";
export type Confidence = "HIGH" | "MODERATE" | "LOW" | "INSUFFICIENT";
export type InvestigationStatus = "draft" | "queued" | "running" | "awaiting_review" | "completed" | "rejected" | "failed";

export interface Investigation {
  id: string; title: string; description: string; category: string; reported_location: string | null;
  reported_at: string | null; data_mode: "live" | "synthetic_demo"; status: InvestigationStatus; current_stage: string;
  overall_confidence: Confidence | null; error_message: string | null; review_notes: string | null;
  created_at: string; updated_at: string; completed_at: string | null;
}
export interface ToolCall { tool: string; input: string; ok: boolean; result: string; at: string }
export interface AgentRun {
  id: string; agent_name: string; stage: string; iteration: number; status: "running" | "succeeded" | "failed" | "interrupted";
  input_summary: string | null; output_summary: string | null; model_name: string | null; tool_calls: ToolCall[];
  prompt_tokens: number; completion_tokens: number; started_at: string; duration_ms: number | null; retry_count: number;
  error_message: string | null;
}
export interface InvestigationEvent { id: number; investigation_id: string; event_type: string; message: string; created_at: string; title?: string }
export interface LiveSource { source_key: string; title: string; url: string; domain: string; source_type: string; dependency_reason: string | null }
export interface Live { investigation: Investigation; runs: AgentRun[]; events: InvestigationEvent[]; sources: LiveSource[] }

export interface ReportEvidence { evidence_key: string; source_key: string | null; quote: string | null; description: string; title: string | null; url: string | null }
export interface ReportClaim {
  key: string; text: string; basis: string; sensitive: boolean; status: ClaimStatus; confidence: Confidence; explanation: string;
  confidence_factors: string[]; missing_evidence: string[]; supporting: ReportEvidence[]; contradicting: ReportEvidence[]; context: ReportEvidence[];
}
export interface Place { name: string; latitude: number; longitude: number; status: string; precision: string; source_keys: string[] }
export interface Report {
  synthetic: boolean; generated_at: string; overall_confidence: Confidence; overview: string; claims: ReportClaim[];
  groups: { corroborated: string[]; contradictory: string[]; unverified: string[] };
  geographic: { points?: Place[]; conflict?: boolean; findings?: string[]; note?: string };
  temporal: { times?: { expression: string; normalized_local_time: string | null; source_key: string | null }[]; findings?: string[]; concerns?: string[]; conflict?: boolean };
  sources: { key: string; title: string; publisher: string | null; domain: string; url: string; published_at: string | null; retrieved_at: string; source_type: string; page_retrieved: boolean; independence_group: string; dependency_reason: string | null }[];
  adversarial: { summary: string; challenges: { claim_key: string; challenge: string; reasoning: string; missing_evidence: string; recommendation: string; should_revise: boolean }[]; alternatives: string[]; additional_rounds: number };
  geographic_assessment: string; timeline_assessment: string; source_reliability_assessment: string;
  interpretations: string[]; unresolved_questions: string[]; next_steps: string[]; limitations: string[];
}
export interface Media { id: string; media_type: string; original_filename: string; uploader_description: string | null }
export interface Detail { investigation: Investigation; report: { report_json: Report; report_markdown: string } | null; media: Media[] }

export interface GraphNode { id: string; kind: "incident" | "report" | "claim" | "source" | "media" | "missing" | "challenge" | "place"; label: string; data: Record<string, unknown> }
export interface GraphEdge { id: string; source: string; target: string; relation: string; label: string }
export interface EvidenceGraph { nodes: GraphNode[]; edges: GraphEdge[] }

export interface Dashboard {
  metrics: { total: number; active: number; completed: number; awaiting_review: number; failed: number };
  recent: Investigation[]; activity: InvestigationEvent[];
}
export interface SystemStatus { groq: boolean; search: boolean; search_provider: string | null }
