export type WorkMode = "remote" | "hybrid" | "onsite" | "any" | "unspecified";
export type DatePosted = "today" | "3days" | "week" | "month" | "all";
export type ConfidenceTier = "High" | "Medium" | "Low";
export type HiringOutlook = "Favourable" | "Competitive" | "Hard to fill";
export type SalaryPeriod = "annual" | "monthly" | "weekly" | "daily" | "hourly" | "unknown";

export interface RunRequest {
  role: string;
  location: string;
  seniority: string;
  work_mode: WorkMode;
  preferred_currency: string | null;
  require_plan_approval: boolean;
  demo_cache_key?: string | null;
  user_id: string;
}

export interface SearchPlan {
  title_variants: string[];
  country_code: string;
  local_currency: string;
  location_query: string;
  date_posted: DatePosted;
  target_count: number;
  work_from_home: boolean;
  rationale: string;
  resolved_role: string;
  resolved_location: string;
  resolved_seniority: string;
  resolved_work_mode: WorkMode;
}

export interface JobPosting {
  id: string;
  title: string;
  location: string;
  company: string;
  created_at: string | null;
  is_remote: boolean | null;
  employment_types: string[];
  salary_min: number | null;
  salary_max: number | null;
  salary_period: SalaryPeriod;
  salary_string: string | null;
  currency: string | null;
  country: string | null;
  currency_inferred: boolean;
  publisher: string | null;
  highlights: Record<string, string[]>;
  benefits: string[];
  description: string;
  url: string | null;
}

export interface NamedCount {
  name: string;
  count: number;
}

export interface RecencyCounts {
  days_0_7: number;
  days_8_14: number;
  days_15_30: number;
  older_than_30d: number;
  unknown: number;
}

export interface ComputedStats {
  total_fetched: number;
  relevant_count: number;
  recency: RecencyCounts;
  top_employers: NamedCount[];
  publishers: NamedCount[];
  disclosed_count: number;
  disclosure_rate: number;
  median: number | null;
  p25: number | null;
  p75: number | null;
  currency_inferred: boolean;
  outliers_dropped: number;
  top_skills: NamedCount[];
  top_benefits: NamedCount[];
  volume_confidence: ConfidenceTier;
  pay_confidence: ConfidenceTier;
  target_currency: string;
  assumptions: string[];
}

export interface BriefInsight {
  claim: string;
  basis: "volume" | "pay";
  confidence: ConfidenceTier;
  evidence_count: number;
}

export interface BriefRecommendations {
  suggested_job_title: string;
  salary_band: string;
  top_skills: string[];
  recommended_channels: string[];
  top_benefits: string[];
}

export interface BriefJson {
  role: string;
  location: string;
  summary: string;
  hiring_outlook: HiringOutlook;
  hiring_outlook_reason: string;
  insights: BriefInsight[];
  recommendations: BriefRecommendations;
  run_notes: string[];
}

export interface ClarificationInterrupt {
  type: "clarification";
  questions: string[];
}

export interface PlanApprovalInterrupt {
  type: "plan_approval";
  plan: SearchPlan;
}

export type InterruptPayload = ClarificationInterrupt | PlanApprovalInterrupt;

export interface SseNodeEvent {
  event: "node";
  node: string;
}

export interface SseFinalInterrupted {
  thread_id: string;
  status: "interrupted";
  interrupt: InterruptPayload;
  trace: string[];
}

export interface SseFinalCompleted {
  thread_id: string;
  status: "completed";
  brief_json: BriefJson | null;
  brief_markdown: string | null;
  computed_stats: ComputedStats | null;
  trace: string[];
}

export interface SseFinalError {
  thread_id: string;
  status: "error";
  error: string;
}

export type SseEvent =
  | SseNodeEvent
  | SseFinalInterrupted
  | SseFinalCompleted
  | SseFinalError;

export interface GetRunResponse {
  thread_id: string;
  status: "interrupted" | "completed";
  interrupt: InterruptPayload | null;
  next: string[];
  brief_json: BriefJson | null;
  brief_markdown: string | null;
  computed_stats: ComputedStats | null;
  postings: JobPosting[];
  api_warnings: string[];
  run_notes: string[];
}

export interface DemoPreset {
  id: string;
  label: string;
  tag: string;
  request: Omit<RunRequest, "user_id" | "require_plan_approval">;
}
