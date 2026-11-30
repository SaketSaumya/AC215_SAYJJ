// Shapes returned by coordinator-service (src/coordinator-service/atlas_coordinator/api/views.py and the routers).
// Request, provisioning, planning and execution shapes follow shared/contracts; policy, evidence and analysis follow
// the coordinator's DRAFT messages, so most of their fields are optional and may change as owners publish contracts.

export type Phase =
  | 'UNDERSTANDING'
  | 'NEEDS_INPUT'
  | 'VALIDATING'
  | 'AWAITING_APPROVAL'
  | 'PREPARING'
  | 'EXECUTING'
  | 'CLEANING_UP'
  | 'PROCESSING'
  | 'ANALYZING'
  | 'EVALUATING'
  | 'REPORTING'
  | 'DONE';

export type Status = 'ACTIVE' | 'FINISHED' | 'FAILED' | 'CANCELLED';
export type Health = 'green' | 'amber' | 'red';
export type StopReason =
  | 'OBJECTIVE_REACHED'
  | 'BUDGET_EXHAUSTED'
  | 'NO_FEASIBLE_EXPERIMENT'
  | 'INSUFFICIENT_INFORMATION'
  | 'CANCELLED'
  | 'FAILURE'
  | 'REQUEST_REJECTED';

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

// --- shared/contracts/atlas_contracts/campaign.py -------------------------------------------------------------

export type TargetType = 'docker_image' | 'endpoint' | 'git_repo';

export interface Target {
  type: TargetType;
  url?: string | null;
  image?: string | null;
  upload?: { kind: 'image_tar' | 'dockerfile_zip'; path: string; sha256?: string | null } | null;
  git?: { url: string; ref?: string | null } | null; // built from source (docker_image); ref = branch, tag or commit
  port?: number | null;
  health_path?: string | null;
  env?: Record<string, string>;
}

// User flow (objective flow_verification): a journey across API calls. See atlas_contracts.campaign.UserFlow.
export type FlowCheckOp = 'exists' | 'equals' | 'not_empty' | 'contains';

export interface FlowStep {
  name: string;
  method: string;
  path: string;
  headers?: Record<string, string>;
  body?: unknown;
  expect?: {
    status?: number | null;
    checks?: { path: string; op: FlowCheckOp; value?: unknown }[];
    max_latency_ms?: number | null;
  };
  extract?: Record<string, string>; // variable name -> JSON path
}

export interface UserFlow {
  name: string;
  inputs: { name: string; value: string; secret?: boolean }[]; // secret values come back masked
  steps: FlowStep[];
  run: { users: number; journeys_per_user: number; pass_threshold: number; max_duration_sec: number };
}

export interface FlowStepResult {
  index: number;
  name: string;
  method: string;
  path: string;
  ok: number;
  failed: number;
  failures: { reason: string; count: number; sample: string | null }[];
  p50_ms: number | null;
  p95_ms: number | null;
}

export interface FlowResult {
  name: string;
  journeys: number;
  planned_journeys: number;
  completed: number;
  completion_rate: number | null;
  pass_threshold: number;
  verdict: 'PASS' | 'FAIL';
  summary: string;
  steps: FlowStepResult[];
}

// Flow Drafting (atlas_contracts.flow_draft): ATLAS drafts or repairs a flow from a description and an API document.
export interface FlowFailure { step_index: number; reason: string; sample?: string | null }

export interface FlowDraftBody {
  description: string;
  api_document: string;
  api_document_name?: string;
  inputs: { name: string; secret: boolean }[]; // names only: values never leave the browser for the agent
  current_flow?: UserFlow; // repair: the flow that was tried, with input values blank
  failure?: FlowFailure;
}

export interface FlowDraftResult {
  status: 'DRAFTED' | 'FAILED';
  flow: UserFlow | null;
  added_inputs: string[];
  step_notes: string[];
  notes: string[];
  reason: string | null;
}

export interface CampaignSpec {
  target: Target;
  objective: { type: 'capacity_estimation' | 'performance_characterization' | 'flow_verification' | string };
  flow?: UserFlow | null;
  slo: { p95_latency_ms?: number | null; p99_latency_ms?: number | null; max_error_rate?: number | null };
  workload: {
    method: string;
    path: string;
    headers?: Record<string, string>;
    body?: unknown;
    target_rps?: number | null;
  };
  constraints: {
    budget: { max_experiments?: number | null; max_total_runtime_sec?: number | null; max_cost_usd?: number | null };
    execution: {
      max_rps?: number | null;
      max_concurrency?: number | null;
      max_experiment_duration_sec?: number | null;
    };
  };
  notes?: string;
}

// --- shared/contracts/atlas_contracts/request.py --------------------------------------------------------------

export interface ValidationIssue {
  field?: string | null;
  code: string;
  message: string;
}

export interface Validation {
  request_id: string;
  status: 'ACCEPTED' | 'BLOCKED' | 'REJECTED';
  specs: CampaignSpec[];
  issues: ValidationIssue[];
}

export interface RequestDraft {
  session_id: string;
  target: Partial<Target>;
  specs: Record<string, unknown>[];
  total_budget_usd?: number | null;
  field_sources: Record<string, string>;
  missing_fields: string[];
  questions: string[];
  round: number;
}

// --- campaigns (views.py) -------------------------------------------------------------------------------------

export interface CapacityEstimate {
  lower_rps: number | null;
  upper_rps: number | null;
  point_rps: number | null;
  relative_width: number | null;
  valid_experiments: number;
  experiment_ids: string[];
}

export interface Estimate {
  capacity: CapacityEstimate;
}

export interface StopDecision {
  iteration: number;
  decision: 'CONTINUE' | 'STOP';
  reason?: StopReason | null;
  explanation: string;
  estimate?: Estimate;
}

export interface RoundState {
  iteration: number;
  attempt: number;
  planning: string; // PLANNING | POLICY_CHECK | DEFERRED | AUTHORIZED | STOPPED | FAILED
  provisioning: string; // GENERATING | VALIDATING | DEPLOYING | READY | FAILED | CANCELLED
  experiment_id?: string | null;
  authorized_plan?: AuthorizedPlan | null;
  run_id?: string | null;
  service?: ServiceResources;
  deployment_id?: string;
  provision_attempt?: number;
  service_endpoint?: string | null;
  host_endpoint?: string | null;
  run_submitted?: boolean;
  run_result?: RunResult | null;
  started_at?: string;
  joined_at?: string | null;
}

export interface ServiceResources {
  cpu?: number;
  memory_mb?: number;
  [key: string]: unknown;
}

export interface CampaignSummary {
  id: string;
  title: string;
  status: Status;
  phase: Phase;
  stop_reason: StopReason | null;
  objective: string | null;
  target: string | null;
  endpoint: string | null; // "METHOD /path": capacities are comparable only for the same request
  session_id: string;
  campaign_index: number;
  related_campaign_ids: string[];
  experiments: number;
  headline: string | null;
  health: Health;
  created_at: string;
  finished_at: string | null;
}

export interface CampaignDetail extends CampaignSummary {
  upload_id?: string | null;
  iteration: number;
  spec_version: number | null;
  approved_spec_version: number | null;
  validation: Validation | null;
  specs: CampaignSpec[];
  total_budget_usd: number | null;
  field_sources: Record<string, string>;
  spec: CampaignSpec | Record<string, never>;
  pending_questions: string[];
  current_service: ServiceResources;
  remaining_budget: { experiments?: number; runtime_seconds?: number; cost_usd?: number };
  round: RoundState | null;
  estimate: Estimate;
  last_stop_decision: StopDecision | null;
  stop_requested: boolean;
  last_error: string | null;
  last_event_seq: number;
}

export interface AtlasEvent {
  seq: number;
  campaign_id: string;
  ts: string;
  type: string;
  level: 'info' | 'warning' | 'error' | string;
  message: string;
  data: Record<string, unknown>;
}

export interface EventPage {
  items: AtlasEvent[];
  last_seq: number;
}

export interface ReportExperiment {
  experiment_id: string;
  iteration: number;
  offered_rps: number | null;
  quality: string | null;
  slo_passed: boolean;
  slo_failed: boolean;
}

export interface Report {
  campaign_id: string;
  status: Status;
  stop_reason: StopReason | null;
  objective: { type: string } | null;
  estimate: Estimate;
  uncertainty: string[];
  limits: string[];
  findings: string[];
  hypotheses: string[];
  experiments: ReportExperiment[];
  remaining_budget: CampaignDetail['remaining_budget'];
  defaults_applied: string[];
  notes: string;
  flow?: FlowResult | null; // flow_verification campaigns
  generated_at: string;
}

// --- clarification (Remi) -------------------------------------------------------------------------------------

export interface ChatMessage {
  role: 'user' | 'agent' | 'system';
  content: string;
  data: { spec?: Record<string, unknown> | null; structured_only?: boolean; questions?: string[]; [k: string]: unknown };
  created_at: string;
}

export interface SpecVersion {
  version: number;
  specs: CampaignSpec[];
  total_budget_usd: number | null;
  field_sources: Record<string, string>;
  validation: Validation | null;
  approved_at: string | null;
  approved_by: string | null;
}

// --- experiments (Lareina: shared/contracts/atlas_contracts/experiment.py, planning.py, execution.py) ----------

export interface LoadProfile {
  executor: 'constant-arrival-rate';
  rate_rps: number; // whole numbers
  duration_seconds: number;
  warmup_seconds: number;
  pre_allocated_vus: number;
  max_vus: number;
}

export interface ExperimentSpec {
  load: LoadProfile;
  hypothesis: string;
}

export interface AuthorizedPlan {
  experiment_id?: string;
  run_id?: string;
  experiment_spec?: ExperimentSpec;
  authorization?: { decision_id?: string; policy_version?: string; deadline_seconds?: number };
}

/** The coordinator's run summary: Lareina's ExecutionRecord without the echoed request (or a cancellation). */
export interface RunResult {
  run_id: string;
  status: 'SUBMITTED' | 'RUNNING' | 'SUCCEEDED' | 'FAILED' | 'TIMED_OUT' | 'CANCELLED' | string;
  created_at?: string;
  started_at?: string | null;
  finished_at?: string | null;
  container_id?: string | null;
  result?: {
    exit_code?: number | null;
    artifacts?: { script?: string | null; summary?: string | null; raw_metrics?: string | null; stdout?: string | null; stderr?: string | null };
    aborted_by?: string | null;
  } | null;
  reason?: string | null;
  requested_at?: string;
}

/** PlanningResult: ProposeResult | StopResult | PlanningFailedResult, plus the round it belongs to. */
export interface PlanningResult {
  iteration: number;
  type: 'PROPOSE' | 'STOP' | 'FAILED';
  proposal?: ExperimentSpec;
  justification?: { rationale: string };
  reason?: string; // STOP: OBJECTIVE_REACHED | BUDGET_EXHAUSTED | ...; FAILED: TIMEOUT | MODEL_ERROR | ...
  message?: string;
  critique?: { verdict: 'PASS' | 'REVISE' | 'REJECT'; issues: string[]; suggestions: string[] } | null;
}

/** PlanningContext.history entry (atlas_contracts.planning.ExperimentSummary), read from the evidence store. */
export interface ExperimentSummary {
  experiment_id: string;
  iteration: number;
  status: 'PROPOSED' | 'AUTHORIZED' | 'RUNNING' | 'FINISHED' | 'FAILED' | 'REJECTED' | 'CANCELLED';
  proposal: ExperimentSpec;
  rejection: string | null;
  quality: 'VALID' | 'PARTIAL' | 'INVALID' | null;
  offered_rps: number | null;
  achieved_rps: number | null;
  p95_latency_ms: number | null;
  error_rate: number | null;
  slo_results: { slo: string; limit: number; observed: number; status: 'PASS' | 'FAIL' }[];
  slo_passed: boolean | null;
  findings: string[];
  recommendations: string[];
}

export interface Experiment {
  id: string;
  iteration: number;
  status: string; // PROPOSED | AUTHORIZED | RUNNING | FINISHED | FAILED | CANCELLED
  spec: ExperimentSpec;
  justification?: { rationale?: string; [k: string]: unknown } | null;
  policy_decisions: PolicyDecision[];
  run_ids: string[];
  runs: RunResult[];
  evidence?: Evidence | null;
  feedback?: Feedback | null;
  analysis?: Record<string, unknown> | null;
}

// --- analysis + policy (Yuanke, DRAFT) ------------------------------------------------------------------------

export interface SloResult {
  slo: string;
  limit: number;
  observed: number | null; // Missing measurements yield NOT_EVALUATED, not zero.
  status: 'PASS' | 'FAIL' | string;
}

export interface Evidence {
  experiment_id: string;
  run_id: string;
  execution_status?: string;
  quality?: { status: string; issues?: unknown[]; retryable?: boolean };
  slo_results?: SloResult[];
  offered_rps?: number;
  achieved_rps?: number;
  metrics?: { name: string; type: string; value: number; unit: string }[];
  service?: ServiceResources;
  flow?: FlowResult; // flow_verification campaigns
}

export interface Feedback {
  findings?: string[];
  hypotheses?: string[];
  recommendations?: string[];
}

export interface FeedbackItem {
  experiment_id: string;
  iteration: number;
  feedback?: Feedback;
  referenced_experiment_ids?: string[];
  uncertainties?: string[];
  status?: 'SUCCEEDED' | 'FAILED' | 'SKIPPED';
  mode?: 'gemini' | 'rules' | 'stub';
  reason?: string | null;
}

export interface PolicyDecision {
  experiment_id?: string;
  iteration?: number;
  attempt: number;
  status: 'APPROVED' | 'REJECTED' | 'DEFERRED' | string;
  reason?: string | null;
  violations?: string[] | null;
  retry_after_seconds?: number | null;
  authorized_plan?: AuthorizedPlan | null;
}

// --- provisioning (Akul) --------------------------------------------------------------------------------------

export interface TargetEntry {
  id: string;
  name: string;
  approved: boolean;
  target: Target;
}

export interface WorkerResult {
  campaign_id: string;
  deployment_id: string;
  status: 'DEPLOYING' | 'READY' | 'FAILED' | 'DELETED' | string;
  project_name?: string;
  service_name?: string;
  container_ids?: string[];
  service_endpoint?: string | null;
  host_endpoint?: string | null;
  reason?: string | null;
}

export interface Deployment {
  iteration: number;
  attempt: number;
  deployment_id: string;
  status: string;
  service: ServiceResources;
  service_endpoint: string | null;
  host_endpoint: string | null;
  worker: WorkerResult | null;
  cleaned: boolean;
  proposal: { compose_yaml?: string; service_name?: string; status?: string; reason?: string | null } | null;
}

// --- platform (Saumya) ----------------------------------------------------------------------------------------

export interface User {
  id: string;
  email: string;
  role: 'user' | 'admin' | string;
}

// Running-endpoint allowlist (admin API, kept and enforced by the harness).
export interface AllowlistEntry {
  origin: string;
  source: 'config' | 'admin';  // config: ATLAS_ALLOWED_ENDPOINTS, changed only there
  note: string;
  added_by?: string | null;
  added_at?: string | null;
}

export interface EndpointAllowlist {
  editable: boolean;  // false where the list is managed in the deployment's configuration only
  items: AllowlistEntry[];
}

export interface Readiness {
  status: string;
  stubbed_services: string[];
  workflow: boolean;
  auth_mode?: AuthMode;
}

// Sign-in the coordinator expects (ATLAS_AUTH_MODE): development headers or Google ID token + session cookie.
export type AuthMode = 'dev' | 'google';

export interface AuthConfig {
  mode: AuthMode;
  google_client_id: string | null; // the OAuth client's ID; public
}
