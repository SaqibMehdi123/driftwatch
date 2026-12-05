// API response types mirroring the FastAPI backend (/api/v1).

export type DimensionName =
  | "correctness"
  | "effectiveness"
  | "security"
  | "discoverability"
  | "efficiency";

export type Verdict = "none" | "minor" | "major";
export type BadgeState = "pass" | "warn" | "fail" | "unknown";

export interface OrgInfo {
  id: string;
  name: string;
  slug: string;
  plan: string;
  created_at: string;
}

export interface UserInfo {
  id: string;
  email: string;
  name: string;
  created_at: string | null;
  last_login_at: string | null;
}

/** GET /api/v1/auth/me — current session identity. */
export interface MeInfo {
  user: UserInfo | null; // null when authenticated with a raw API key
  org: OrgInfo | null;
  token_id: string;
}

export interface TokenRow {
  id: string;
  name: string;
  scopes: string;
  created_at: string;
  last_used_at: string | null;
  current: boolean;
}

export interface TokenCreateResult {
  id: string;
  name: string;
  scopes: string;
  api_token: string;
  note: string;
}

/** POST /auth/register | /auth/login response. */
export interface AuthResult {
  user: UserInfo;
  org: OrgInfo;
  api_token: string;
}

export interface SkillRow {
  id: string;
  name: string;
  path: string;
  source_ref: string;
  active: boolean;
  created_at: string;
  updated_at: string;
  has_evals: boolean;
  manifest_summary?: string;
  source_type?: string;
}

export interface SuiteCase {
  id: string;
  name?: string;
  prompt: string;
  expected?: string | Record<string, unknown>;
  weight?: number;
  judged?: boolean;
  timeout_s?: number;
  tags?: string[];
}

export interface SuiteRow {
  id: string;
  skill_id: string;
  version: number;
  status: string;
  created_at: string;
  approved_at: string | null;
  case_count: number;
  cases?: SuiteCase[];
}

export interface ApproveResult {
  suite_id: string;
  status: string;
  approved_at: string;
  baseline_run: { id: string; status: string };
  next: string;
}

export type RunKind = "baseline" | "manual" | "update" | "canary" | "pr_check";
export type RunStatus = "queued" | "running" | "succeeded" | "failed";

export interface RunRow {
  id: string;
  skill_id: string;
  kind: RunKind;
  status: RunStatus;
  trigger: string;
  model_id: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface RunDetail extends RunRow {
  stats: Record<string, unknown> | null;
  error: string | null;
  dimensions: Partial<Record<DimensionName, number>> | null;
}

export interface RunCase {
  case_id: string;
  passed: boolean;
  passed_without_skill: boolean | null;
  duration_ms: number;
  excerpt: string;
}

export interface DimensionDelta {
  baseline: number | null;
  current: number | null;
  delta: number | null;
}

export interface DriftDimensions {
  deltas: Partial<Record<DimensionName, DimensionDelta>>;
  worst: { dimension: string | null; drop_points: number };
  stats?: Record<string, unknown>;
  flaky_cases?: string[];
}

export interface DriftRow {
  id: string;
  skill_id: string;
  run_id: string;
  verdict: Verdict;
  significant: boolean;
  strikes: number;
  dimensions: DriftDimensions;
  created_at: string;
}

export interface MatrixModel {
  model_id: string;
  verdict: Verdict;
  badge: BadgeState;
  run_id: string;
  checked_at: number;
  drop_points: number | null;
}

export interface MatrixSkill {
  skill_id: string;
  skill_name: string;
  has_baseline: boolean;
  baseline_dimensions: Partial<Record<DimensionName, number>>;
  models: MatrixModel[];
}

export interface MatrixResponse {
  skills: MatrixSkill[];
}

export interface ReleaseRow {
  id: string;
  provider: string;
  model_id: string;
  version: string;
  released_at: string;
}

export interface TriggerRow {
  id: string;
  status: string;
  sla_due_at: string;
  model_release_id: string;
  created_at: string;
  fired_at: string | null;
}

export interface ReportListRow {
  id: string;
  skill_id: string;
  run_id: string;
  kind: string;
  badge_state: BadgeState;
  created_at: string;
  signature: string;
}

export interface ReportFailingCase {
  case_id: string;
  flake_suspected: boolean;
  output_excerpt: string;
}

export interface ReportDetail {
  id: string;
  skill_id: string;
  run_id: string;
  kind: string;
  badge_state: BadgeState;
  signature: string;
  created_at: string;
  payload: {
    kind: string;
    skill: { id: string; name: string; path: string; source_ref: string };
    run: {
      id: string;
      kind: string;
      trigger: string;
      model_id: string;
      model_release_id: string | null;
    };
    baseline: {
      id: string | null;
      model_id: string;
      dimensions: Partial<Record<DimensionName, number>>;
    };
    dimensions: Partial<Record<DimensionName, DimensionDelta>>;
    worst: { dimension: string | null; drop_points: number };
    verdict: Verdict;
    significant: boolean;
    strikes: number;
    failing_cases: ReportFailingCase[];
    flake_suspected_count: number;
    generated_at: number;
    signature: string;
  };
}

export interface WebhookRow {
  id: string;
  url: string;
  events: string[];
  active: boolean;
}

export interface WebhookCreateResult extends WebhookRow {
  secret: string;
  note: string;
}

export interface HealthInfo {
  status: string;
  version: string;
  env: string;
}
