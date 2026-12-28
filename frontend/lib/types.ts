export type ClaimStatus = "CORROBORATED" | "PARTIALLY_CORROBORATED" | "CONFLICTING" | "UNVERIFIED" | "CONTRADICTED" | "INSUFFICIENT_EVIDENCE";
export type Confidence = "HIGH" | "MODERATE" | "LOW" | "INSUFFICIENT";
export type InvestigationStatus = "draft" | "queued" | "running" | "awaiting_review" | "completed" | "rejected" | "failed";

export interface Investigation {
  id: string; title: string; description: string; category: string; reported_location: string | null;
  reported_at: string | null; data_mode: "live" | "synthetic_demo"; status: InvestigationStatus; current_stage: string;
  overall_confidence: Confidence | null; error_message: string | null; review_notes: string | null;
  created_at: string; updated_at: string; completed_at: string | null;
  current_version?: number; monitoring?: "active" | "paused" | null; update_pending?: boolean | null;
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
export interface Place { name: string; latitude: number; longitude: number; status: string; precision: string; source_keys: string[]; radius_km?: number; level?: Precision }
export interface Report {
  synthetic: boolean; generated_at: string; overall_confidence: Confidence; overview: string; claims: ReportClaim[];
  groups: { corroborated: string[]; contradictory: string[]; unverified: string[] };
  geographic: { points?: Place[]; conflict?: boolean; findings?: string[]; note?: string };
  temporal: { times?: { expression: string; normalized_local_time: string | null; source_key: string | null }[]; findings?: string[]; concerns?: string[]; conflict?: boolean };
  sources: { key: string; title: string; publisher: string | null; domain: string; url: string; published_at: string | null; retrieved_at: string; source_type: string; page_retrieved: boolean; independence_group: string; dependency_reason: string | null }[];
  adversarial: { summary: string; challenges: { claim_key: string; challenge: string; reasoning: string; missing_evidence: string; recommendation: string; should_revise: boolean }[]; alternatives: string[]; additional_rounds: number };
  community?: CommunityEntry[];
  geographic_assessment: string; timeline_assessment: string; source_reliability_assessment: string;
  interpretations: string[]; unresolved_questions: string[]; next_steps: string[]; limitations: string[];
}
export interface Media { id: string; media_type: string; original_filename: string; uploader_description: string | null }
export interface Detail { investigation: Investigation; report: { report_json: Report; report_markdown: string } | null; media: Media[]; versions?: Version[] }

export interface GraphNode { id: string; kind: "incident" | "report" | "claim" | "source" | "media" | "missing" | "challenge" | "place"; label: string; data: Record<string, unknown> }
export interface GraphEdge { id: string; source: string; target: string; relation: string; label: string }
export interface EvidenceGraph { nodes: GraphNode[]; edges: GraphEdge[] }

export interface Dashboard {
  metrics: { total: number; active: number; completed: number; awaiting_review: number; failed: number };
  recent: Investigation[]; activity: InvestigationEvent[];
}
export interface SystemStatus { groq: boolean; search: boolean; search_provider: string | null }

export type Precision = "EXACT_LOCATION" | "APPROXIMATE_LOCATION" | "AREA_LEVEL" | "CITY_LEVEL" | "REGION_LEVEL" | "AMBIGUOUS";
export type FindingCategory = "NEW_INFORMATION" | "CORROBORATION" | "CONTRADICTION" | "CORRECTION" | "LOCATION_UPDATE" | "TIMELINE_UPDATE" | "DEVELOPMENT" | "COMMUNITY_REPORT";
export interface Change { category: FindingCategory; statement: string; claim_key: string | null; source_keys: string[]; quote: string | null; before: Record<string, unknown> | null; after: Record<string, unknown> | null; factors: string[] }
export interface Version { version: number; reason: string; changes: Change[]; overall_confidence: Confidence; review_decision: "approved" | "rejected" | null; review_notes: string | null; reviewed_at: string | null; created_at: string }
export interface VersionDetail extends Version { report_json: Report; report_markdown: string }

export type Scope = "news" | "official" | "web" | "reports";
export interface Scheduler { alive: boolean; last_seen: string | null }
export interface Session {
  id: string; investigation_id: string; status: "active" | "paused" | "stopped" | "expired"; status_reason: string | null; interval_minutes: number; scope: Scope[];
  started_at: string; ends_at: string; next_run_at: string | null; last_success_at: string | null; cycles: number; consecutive_failures: number; lease_until?: string | null;
}
export interface Execution {
  id: string; scheduled_for: string; status: "running" | "updated" | "no_change" | "deferred" | "failed"; attempts: number; queries: string[]; results_found: number;
  duplicates: number; irrelevant: number; new_sources: number; findings: number; searches: number; ai_calls: number; summary: string | null; error_message: string | null; started_at: string; completed_at: string | null;
}
export interface Finding extends Change { id: string; execution_id: string; version: number | null; material: boolean; created_at: string }
export interface Watch {
  session: Session | null; log: { id: number; execution_id: string | null; level: "info" | "change" | "warning" | "error"; message: string; created_at: string }[];
  executions: Execution[]; findings: Finding[]; totals: { new_sources: number; duplicates: number; checks: number; errors: number };
  sources: { source_key: string; title: string; url: string; domain: string; publisher: string | null; published_at: string | null; source_type: string }[];
  unresolved: { claim_key: string; claim_text: string }[]; scheduler: Scheduler; ineligible: string | null; search_configured: boolean;
  intervals: { minutes: number; searches_per_day: number; available: boolean }[];
}
export interface WatchRow extends Session { title: string; reported_location: string | null; current_version: number; running: boolean | null; developments: number; new_sources: number; last_summary: string | null }
export interface Overview { sessions: WatchRow[]; scheduler: Scheduler; usage: { searches: number; search_limit: number; ai_calls: number; ai_limit: number } }

export interface Notification {
  id: string; investigation_id: string | null; investigation_title: string | null; kind: string; title: string; body: string; read_at: string | null; created_at: string;
  category: FindingCategory | null; version: number | null; sources: { key: string; title: string; url: string }[];
}

export interface CommunityEntry { number: number; contribution_id: string; summary: string; basis: "witnessed" | "received"; about_incident: "yes" | "uncertain" | "no"; place: string | null; observed: string | null; photos: number; videos: number; links: CommunityLink[] }
export interface CommunityLink { claim_key: string; stance: "agrees" | "disagrees" | "related"; quote: string; origin: "statement" | "speech" | "picture" }
export interface PublicForm { title: string; note: string; max_mb: number; max_photos: number; max_seconds: number }
export interface ContributionFile {
  id: string; kind: "image" | "video"; media_type: string; duration_s: number | null; embedded_date: string | null; also_in: number | null;
  extracted: { visual_description?: string; transcript?: string; language?: string | null; has_sound?: boolean; picture_error?: string; sound_error?: string };
}
export interface Contribution {
  id: string; number: number; status: "pending" | "queued" | "processing" | "added" | "declined" | "failed"; basis: "witnessed" | "received"; statement: string; place_text: string | null; place_name: string | null;
  precision_level: Precision | null; observed_date: string | null; observed_time: string | null; error_message: string | null; version: number | null; created_at: string; decided_at: string | null; files: ContributionFile[];
  analysis: { summary: string; accuses: boolean; about_incident: "yes" | "uncertain" | "no"; links: CommunityLink[]; search_queries: string[]; place_note?: string | null } | null;
}
export interface Community { link: { token: string; title: string; note: string; created_at: string } | null; items: Contribution[]; ineligible: string | null; update_pending: boolean; scheduler: Scheduler }

export interface MapIncident {
  id: string; title: string; category: string; status: InvestigationStatus; overall_confidence: Confidence | null; reported_location: string | null;
  event_at_local: string | null; event_basis: "sources" | "report" | null; event_has_hour: boolean | null; created_at: string; updated_at: string; current_version: number;
  summary: string | null; uploads: number; community_reports?: number; supporting_sources: number; contradicting_sources: number; monitoring: "active" | "paused" | null; update_pending?: boolean | null;
  last_check: { at: string; summary: string } | null;
}
export interface MapLocation {
  id: string; investigation_id: string; original_text: string; normalized_name: string | null; latitude: number; longitude: number; precision_level: Precision; radius_km: number;
  place_type: string | null; origin: "extracted" | "supplied" | "community"; stated_by_report: boolean; source_keys: string[]; independent_groups: number;
  verification: "stated_by_several" | "stated_by_one" | "report_only" | "community"; conflicts: boolean; is_primary: boolean; geocoder: string; geocoded_at: string | null; first_version: number; last_version: number | null;
}
export interface IncidentLink { id: string; investigation_a: string; investigation_b: string; status: "possible" | "confirmed" | "dismissed"; distance_km: number; hours_apart: number; factors: string[] }
export interface MapData {
  incidents: MapIncident[]; locations: MapLocation[]; links: IncidentLink[]; synthetic: number;
  sources: { investigation_id: string; source_key: string; title: string; url: string; publisher: string | null; domain: string; published_at: string | null }[];
}
