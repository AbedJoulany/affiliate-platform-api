export interface DashboardOverview {
  products: {
    total: number;
    by_status: Record<"draft" | "active" | "inactive" | "archived", number>;
  };
  queue: {
    total: number;
    by_status: Record<
      "draft" | "queued" | "scheduled" | "published" | "failed",
      number
    >;
  };
  channels: {
    total: number;
    active: number;
    inactive: number;
  };
  recent_activity: ReadonlyArray<{
    resource_type: "product" | "queue";
    resource_id: string;
    title: string;
    status: string;
    occurred_at: string;
  }>;
  system_status: {
    status: "operational";
    database: "up";
    generated_at: string;
  };
  reporting: {
    timezone: string;
    day_start_utc: string;
    day_end_utc: string;
    generated_at: string;
  };
  publishing: {
    published_today: number;
    failed_today: number;
    ambiguous_unresolved: number;
    by_provider: {
      telegram: {
        published: number;
        failed: number;
      };
      facebook: {
        published: number;
        failed: number;
      };
    };
  };
  attention_items: ReadonlyArray<{
    queue_id: string;
    title: string;
    provider: "telegram" | "facebook";
    issue: "failed" | "ambiguous";
    error_code: string | null;
    message: string | null;
    occurred_at: string;
  }>;
  destination_readiness: {
    telegram: {
      total: number;
      active: number;
      permission_granted: number;
    };
    facebook: {
      total: number;
      active: number;
      validated: number;
      publishing_permission_verified: boolean;
    };
  };
  automation: {
    status: "not_configured";
    last_run_at: string | null;
    observability?: DashboardAutomationSummary | null;
  };
  health?: DashboardHealth | null;
}

export interface DashboardBudgetSummary {
  status: "configured" | "exhausted" | "unavailable";
  workspace_usage_date: string | null;
  accounted_requests: number | null;
  accounted_tokens: number | null;
  remaining_workspace_requests: number | null;
  remaining_workspace_tokens: number | null;
}

export interface DashboardOperationalAlert {
  alert_type:
    | "stale_run"
    | "ai_budget_exhausted"
    | "ai_uncertain_reservations"
    | "telegram_unresolved_attempt"
    | "publishing_ambiguous";
  severity: "warning" | "critical";
  target_id: string | null;
  provider: "telegram" | "facebook" | null;
  status: string;
  occurred_at: string;
  age_seconds: number | null;
  count?: number | null;
  message: string;
}

export interface DashboardAutomationSummary {
  latest_run_id: string | null;
  latest_run_status: string | null;
  latest_run_created_at: string | null;
  latest_run_started_at: string | null;
  latest_run_completed_at: string | null;
  latest_run_duration_seconds: number | null;
  latest_run_stale: boolean;
  discovered_count: number | null;
  selected_count: number | null;
  generated_count: number | null;
  queued_count: number | null;
  published_count: number | null;
  skipped_count: number | null;
  failed_count: number | null;
  failure_category: string | null;
  uncertain_reservation_count: number;
  unresolved_telegram_attempt_count: number;
  budget: DashboardBudgetSummary;
  alerts: ReadonlyArray<DashboardOperationalAlert>;
}

export interface DashboardHealthIndicator {
  status: "healthy" | "unhealthy" | "stale" | "unavailable";
  last_observed_at: string | null;
  age_seconds: number | null;
}

export interface DashboardHealth {
  worker: DashboardHealthIndicator;
  scheduler: DashboardHealthIndicator;
  events: {
    scope: "process";
    consumer: DashboardHealthIndicator;
    last_activity: DashboardHealthIndicator;
    metrics_fresh_at: string | null;
    reconnect_count: number | null;
    invalid_json_count: number | null;
    invalid_schema_count: number | null;
    broadcaster_delivery_failure_count: number | null;
    last_broadcaster_failure_at: string | null;
  };
}
