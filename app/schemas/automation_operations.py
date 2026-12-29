from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

PageSize = Field(default=25, ge=1, le=100)
PilotEligibilityMode = Literal["verified_free_tier", "owner_cost_acceptance"]
PilotLifecycleState = Literal[
    "configured",
    "armed",
    "running",
    "stopping",
    "closed",
    "failed",
    "operator_review",
]
AutomationRunStatus = Literal[
    "claimed",
    "running",
    "completed",
    "completed_with_errors",
    "failed",
    "missed",
    "cancelled",
    "needs_operator_review",
]


class AutomationRunItemRead(BaseModel):
    id: UUID
    product_id: UUID | None
    selection_rank: int
    status: str
    generation_state: str
    generation_started_at: datetime | None
    generation_completed_at: datetime | None
    queue_item_id: UUID | None
    queue_created_at: datetime | None
    failure_category: str | None
    external_product_id: str | None = None
    selection_policy: str | None = None
    selection_metrics: dict | None = None
    selected_at: datetime | None = None
    affiliate_url_fingerprint: str | None = None
    affiliate_url_continuity_status: str | None = None


class AutomationDiscoveryEvidenceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    run_id: UUID
    provider: str
    api_method: str
    policy_sort: str
    provider_sort: str | None
    mode: str
    page: int
    page_size: int
    http_status: int | None
    provider_status: str | None
    raw_product_count: int | None
    normalized_product_count: int | None
    affiliate_eligible_count: int | None
    policy_eligible_count: int | None
    selected_count: int | None
    rejection_counts: dict
    terminal_outcome: str
    failure_category: str | None
    started_at: datetime
    completed_at: datetime | None


class AutomationRunRead(BaseModel):
    id: UUID
    workspace_id: UUID
    policy_id: UUID
    policy_revision: int
    local_date: date
    scheduled_for: datetime
    status: str
    started_at: datetime | None
    completed_at: datetime | None
    selected_count: int
    generated_count: int
    queued_count: int
    skipped_count: int
    failed_count: int
    error_category: str | None
    item_page: int | None = None
    item_page_size: int | None = None
    item_total: int | None = None
    items: list[AutomationRunItemRead] = Field(default_factory=list)
    discovery_evidence: AutomationDiscoveryEvidenceRead | None = None


class AutomationRunListResponse(BaseModel):
    items: list[AutomationRunRead]
    page: int
    page_size: int
    total: int


class AutomationPilotSlotRead(BaseModel):
    id: UUID
    slot_key: str
    local_date: date
    local_time: str
    scheduled_for: datetime
    status: str
    claimed_at: datetime | None
    completed_at: datetime | None
    closeout_reason: str | None
    discovery_request_reserved: bool
    ai_attempt_reserved: bool
    ai_reserved_tokens: int
    publication_attempt_reserved: bool


class AutomationPilotAccountingRead(BaseModel):
    publication_attempts: int
    confirmed_publications: int | None
    daily_publication_attempts: dict[str, int]
    remaining_daily_publications: dict[str, int]
    remaining_total_publications: int
    discovery_attempts: int
    remaining_discovery_requests: int
    ai_attempts: int
    remaining_ai_attempts: int
    reserved_ai_tokens: int
    settled_ai_tokens: int | None
    uncertain_ai_tokens: int | None
    remaining_daily_ai_tokens: dict[str, int]
    remaining_total_ai_tokens: int


class AutomationPilotRead(BaseModel):
    id: UUID
    workspace_id: UUID
    policy_id: UUID
    telegram_channel_id: UUID
    start_date: date
    end_date: date
    timezone: str
    starts_at: datetime
    expires_at: datetime
    status: str
    lifecycle_state: PilotLifecycleState
    activated_at: datetime | None
    closed_at: datetime | None
    closeout_reason: str | None
    eligibility_mode: PilotEligibilityMode
    cost_authorized_by_id: UUID | None
    cost_authorized_at: datetime | None
    cost_authorized_limits: dict | None
    cost_authorization_note: str | None
    max_slots: int
    max_daily_publications: int
    max_total_publications: int
    max_total_runs: int
    max_discovery_requests: int
    max_ai_attempts: int
    max_products_per_slot: int
    max_ai_tokens_per_attempt: int
    max_daily_ai_tokens: int
    max_total_ai_tokens: int
    duplicate_window_days: int
    slots: list[AutomationPilotSlotRead] = Field(default_factory=list)
    accounting: AutomationPilotAccountingRead


class AutomationPilotConfigureRequest(BaseModel):
    policy_id: UUID
    telegram_channel_id: UUID
    start_date: date
    eligibility_mode: PilotEligibilityMode
    cost_authorization_note: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class AutomationPilotActionRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class AutomationPilotValidationRead(BaseModel):
    valid: bool
    blockers: list[str]
    warnings: list[str]
    eligibility_mode: PilotEligibilityMode
    host_execution_controls_ready: bool


class AutomationReservationRead(BaseModel):
    id: UUID
    workspace_id: UUID
    run_id: UUID
    run_item_id: UUID
    product_id: UUID | None
    provider: str
    requested_model: str
    actual_model: str | None
    workspace_usage_date: date
    global_usage_date: date
    status: Literal["reserved", "submitted", "settled", "uncertain", "released"]
    reserved_tokens: int
    actual_input_tokens: int | None
    actual_output_tokens: int | None
    actual_total_tokens: int | None
    usage_complete: bool
    submitted_at: datetime | None
    settled_at: datetime | None
    created_at: datetime
    updated_at: datetime
    reviewed_by_id: UUID | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None


class AutomationReservationListResponse(BaseModel):
    items: list[AutomationReservationRead]
    page: int
    page_size: int
    total: int


class AutomationReservationActionRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class AutomationReservationReviewRequest(BaseModel):
    note: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class AutomationAuditEventQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=25, ge=1, le=100)
    action: Literal["reservation_release", "reservation_review"] | None = None
    outcome: Literal["succeeded"] | None = None
    target_reservation_id: UUID | None = None
    created_from: datetime | None = None
    created_to: datetime | None = None


class AutomationAuditEventRead(BaseModel):
    id: UUID
    workspace_id: UUID
    actor_id: UUID
    action: str
    target_reservation_id: UUID
    occurred_at: datetime
    outcome: str
    reason: str
    before_status: str
    after_status: str
    idempotency_key: str | None


class AutomationAuditEventListResponse(BaseModel):
    items: list[AutomationAuditEventRead]
    page: int
    page_size: int
    total: int


class AutomationRunDetailResponse(AutomationRunRead):
    pass


class AutomationBudgetUsage(BaseModel):
    requests: int
    tokens: int


class AutomationBudgetSummary(BaseModel):
    workspace_usage_date: date
    reserved: AutomationBudgetUsage
    submitted: AutomationBudgetUsage
    settled: AutomationBudgetUsage
    uncertain: AutomationBudgetUsage
    released: AutomationBudgetUsage
    accounted: AutomationBudgetUsage
    remaining_workspace_requests: int | None
    remaining_workspace_tokens: int | None
    remaining_global_requests: int | None
    remaining_global_tokens: int | None


class AutomationRunQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=25, ge=1, le=100)
    status: AutomationRunStatus | None = None
    created_from: datetime | None = None
    created_to: datetime | None = None
    local_date: date | None = None

class AutomationReservationQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=25, ge=1, le=100)
    status: Literal["reserved", "submitted", "settled", "uncertain", "released"] | None = None
    provider: Literal["openai", "gemini"] | None = None
    model: str | None = Field(default=None, min_length=1, max_length=128)
    run_id: UUID | None = None
    created_from: datetime | None = None
    created_to: datetime | None = None
