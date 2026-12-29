export type AutomationRunStatus =
  | "claimed"
  | "running"
  | "completed"
  | "completed_with_errors"
  | "failed"
  | "missed"
  | "cancelled"
  | "needs_operator_review";

export type ReservationStatus =
  "reserved" | "submitted" | "settled" | "uncertain" | "released";

export type PilotEligibilityMode =
  "verified_free_tier" | "owner_cost_acceptance";
export type PilotLifecycleState =
  | "configured"
  | "armed"
  | "running"
  | "stopping"
  | "closed"
  | "failed"
  | "operator_review";

export interface AutomationRunItem {
  id: string;
  product_id: string | null;
  selection_rank: number;
  status: string;
  generation_state: string;
  generation_started_at: string | null;
  generation_completed_at: string | null;
  queue_item_id: string | null;
  queue_created_at: string | null;
  failure_category: string | null;
}

export interface AutomationRun {
  id: string;
  workspace_id: string;
  policy_id: string;
  policy_revision: number;
  local_date: string;
  scheduled_for: string;
  status: AutomationRunStatus | string;
  started_at: string | null;
  completed_at: string | null;
  selected_count: number;
  generated_count: number;
  queued_count: number;
  skipped_count: number;
  failed_count: number;
  error_category: string | null;
  item_page?: number | null;
  item_page_size?: number | null;
  item_total?: number | null;
  items: AutomationRunItem[];
}

export interface AutomationPilotSlot {
  id: string;
  slot_key: string;
  local_date: string;
  local_time: string;
  scheduled_for: string;
  status: string;
  claimed_at: string | null;
  completed_at: string | null;
  closeout_reason: string | null;
  discovery_request_reserved: boolean;
  ai_attempt_reserved: boolean;
  ai_reserved_tokens: number;
  publication_attempt_reserved: boolean;
}

export interface AutomationPilot {
  id: string;
  workspace_id: string;
  policy_id: string;
  telegram_channel_id: string;
  start_date: string;
  end_date: string;
  timezone: string;
  starts_at: string;
  expires_at: string;
  status: string;
  lifecycle_state: PilotLifecycleState;
  activated_at: string | null;
  closed_at: string | null;
  closeout_reason: string | null;
  eligibility_mode: PilotEligibilityMode;
  cost_authorized_by_id: string | null;
  cost_authorized_at: string | null;
  cost_authorized_limits: Record<string, number> | null;
  cost_authorization_note: string | null;
  max_slots: number;
  max_daily_publications: number;
  max_total_publications: number;
  max_total_runs: number;
  max_discovery_requests: number;
  max_ai_attempts: number;
  max_products_per_slot: number;
  max_ai_tokens_per_attempt: number;
  max_daily_ai_tokens: number;
  max_total_ai_tokens: number;
  duplicate_window_days: number;
  slots: AutomationPilotSlot[];
  accounting: {
    publication_attempts: number;
    confirmed_publications: number | null;
    daily_publication_attempts: Record<string, number>;
    remaining_daily_publications: Record<string, number>;
    remaining_total_publications: number;
    discovery_attempts: number;
    remaining_discovery_requests: number;
    ai_attempts: number;
    remaining_ai_attempts: number;
    reserved_ai_tokens: number;
    settled_ai_tokens: number | null;
    uncertain_ai_tokens: number | null;
    remaining_daily_ai_tokens: Record<string, number>;
    remaining_total_ai_tokens: number;
  };
}

export interface Paginated<T> {
  items: T[];
  page: number;
  page_size: number;
  total: number;
}

export interface AutomationReservation {
  id: string;
  workspace_id: string;
  run_id: string;
  run_item_id: string;
  product_id: string | null;
  provider: string;
  requested_model: string;
  actual_model: string | null;
  workspace_usage_date: string;
  global_usage_date: string;
  status: ReservationStatus;
  reserved_tokens: number;
  actual_input_tokens: number | null;
  actual_output_tokens: number | null;
  actual_total_tokens: number | null;
  usage_complete: boolean;
  submitted_at: string | null;
  settled_at: string | null;
  created_at: string;
  updated_at: string;
  reviewed_by_id: string | null;
  reviewed_at: string | null;
  review_note: string | null;
}

export interface AutomationAuditEvent {
  id: string;
  workspace_id: string;
  actor_id: string;
  action: string;
  target_reservation_id: string;
  occurred_at: string;
  outcome: string;
  reason: string;
  before_status: string;
  after_status: string;
  idempotency_key: string | null;
}

export interface AutomationBudgetUsage {
  requests: number;
  tokens: number;
}

export interface AutomationBudgetSummary {
  workspace_usage_date: string;
  reserved: AutomationBudgetUsage;
  submitted: AutomationBudgetUsage;
  settled: AutomationBudgetUsage;
  uncertain: AutomationBudgetUsage;
  released: AutomationBudgetUsage;
  accounted: AutomationBudgetUsage;
  remaining_workspace_requests: number | null;
  remaining_workspace_tokens: number | null;
  remaining_global_requests: number | null;
  remaining_global_tokens: number | null;
}

export interface TelegramAttempt {
  id: string;
  workspace_id: string;
  queue_id: string;
  attempt_number: number;
  status: string;
  occurred_at: string;
  content_hash: string;
}

export interface PageQuery {
  page?: number;
  page_size?: number;
}

export interface RunQuery extends PageQuery {
  status?: AutomationRunStatus;
  created_from?: string;
  created_to?: string;
  local_date?: string;
}

export interface ReservationQuery extends PageQuery {
  status?: ReservationStatus;
  provider?: "openai" | "gemini";
  model?: string;
  run_id?: string;
  created_from?: string;
  created_to?: string;
}

export interface AuditQuery extends PageQuery {
  action?: "reservation_release" | "reservation_review";
  outcome?: "succeeded";
  target_reservation_id?: string;
  created_from?: string;
  created_to?: string;
}

export interface ReleaseRequest {
  reason: string;
  idempotency_key: string;
}

export interface ReviewRequest {
  note?: string;
  idempotency_key: string;
}

export interface AutomationPilotConfigureRequest {
  policy_id: string;
  telegram_channel_id: string;
  start_date: string;
  eligibility_mode: PilotEligibilityMode;
  cost_authorization_note?: string;
  idempotency_key: string;
}

export interface AutomationPilotActionRequest {
  reason: string;
  idempotency_key: string;
}

export interface AutomationPilotValidation {
  valid: boolean;
  blockers: string[];
  warnings: string[];
  eligibility_mode: PilotEligibilityMode;
  host_execution_controls_ready: boolean;
}
