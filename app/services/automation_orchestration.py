from __future__ import annotations

import json
import logging
from dataclasses import asdict
from datetime import UTC, date, datetime, time, timedelta
from inspect import signature
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.aliexpress.client import AliExpressAffiliateClient
from app.aliexpress.exceptions import AliExpressAPIError
from app.aliexpress.types import AliExpressAPISort, DiscoveryMode, ProductSortOption
from app.core.config import get_settings
from app.core.enums import ProductStatus
from app.models.automation_activation import WorkspaceAutomationActivation
from app.models.automation_evidence import AutomationDiscoveryEvidence
from app.models.automation_pilot import AutomationPilot, AutomationPilotSlot
from app.models.automation_policy import AutomationPolicy
from app.models.automation_run import AutomationRun, AutomationRunItem
from app.repositories.automation_policy import AutomationPolicyRepository
from app.repositories.automation_run import AutomationRunRepository
from app.repositories.product import ProductRepository
from app.repositories.workspace_settings import WorkspaceSettingsRepository
from app.schemas.automation_content import AutomationContentPreviewRequest
from app.schemas.automation_policy import AutomationDestinationRead
from app.schemas.discovery import ProductDiscoveryQuery
from app.services.automation_ai_budget import AutomationAIBudgetService
from app.services.automation_content import AutomationContentGenerationService
from app.services.automation_evidence import affiliate_url_fingerprint
from app.services.automation_execution_gate import (
    AutomationExecutionStopped,
    AutomationRunOwnershipLost,
    automation_execution_available,
    automation_execution_permitted,
    pilot_execution_permitted,
    revoke_pilot_execution,
)
from app.services.automation_pilot import (
    PILOT_DISPATCH_GRACE_MINUTES,
    PILOT_TIMEZONE,
    AutomationPilotService,
)
from app.services.automation_pilot_lifecycle import owner_cost_authorization_is_valid
from app.services.automation_queue import AutomationQueueService
from app.services.automation_scheduling import SchedulingError, resolve_local_time, resolve_timezone
from app.services.exceptions import ServiceError
from app.services.product_discovery import ProductDiscoveryService
from app.services.product_importer import ProductImporter

MAX_PRODUCTS_PER_RUN = 2
MAX_DISPATCH_LATENESS = timedelta(minutes=5)
RUN_LEASE = timedelta(minutes=10)
logger = logging.getLogger(__name__)


def bounded_policy_matches(policy: AutomationPolicy, timezone_name: str) -> bool:
    return (
        timezone_name == "Asia/Jerusalem"
        and policy.frequency == "daily"
        and policy.preferred_time_local == time(18, 0)
        and policy.products_per_run == 1
        and policy.posts_per_day == 1
        and policy.ai_provider == "gemini"
        and policy.content_language == "ar"
        and policy.provider == "telegram"
    )


def pilot_policy_matches(policy: AutomationPolicy, timezone_name: str) -> bool:
    """Require the exact inactive-by-default D3 policy before pilot work."""
    return (
        timezone_name == PILOT_TIMEZONE
        and policy.frequency == "daily"
        and policy.preferred_time_local == time(6, 0)
        and policy.products_per_run == 1
        and policy.posts_per_day == 8
        and policy.ai_provider == "gemini"
        and policy.content_language == "ar"
        and policy.provider == "telegram"
    )


def daily_slot(
    now_utc: datetime,
    timezone_name: str,
    preferred_time: time,
) -> tuple[date, datetime]:
    """Resolve today's policy slot; timezone conversion is DST deterministic."""
    if now_utc.tzinfo is None:
        raise SchedulingError("Dispatcher timestamp must include timezone information")
    timezone = resolve_timezone(timezone_name)
    local_now = now_utc.astimezone(timezone)
    local_slot = datetime.combine(local_now.date(), preferred_time)
    resolved = resolve_local_time(local_slot, timezone).astimezone(UTC)
    return local_now.date(), resolved


class AutomationOrchestrationService:
    """Internal durable-run coordinator; the dispatcher remains gated off."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.policies = AutomationPolicyRepository(session)
        self.settings = WorkspaceSettingsRepository(session)
        self.runs = AutomationRunRepository(session)
        self.queue = AutomationQueueService(session)

    @staticmethod
    def _lease_duration() -> timedelta:
        settings = get_settings()
        if settings.automation_bounded_mode_enabled:
            return timedelta(seconds=settings.automation_bounded_execution_timeout_seconds)
        return RUN_LEASE

    async def dispatch_due(self, *, now_utc: datetime | None = None) -> dict[str, int | str]:
        # The host safety ceiling is checked before any repository access. A
        # pilot uses its own scoped latch; legacy automation still uses the
        # historical global latch below.
        if not automation_execution_available():
            return {"status": "disabled", "claimed": 0, "missed": 0}
        moment = now_utc or datetime.now(UTC)
        if getattr(get_settings(), "automation_pilot_mode_enabled", False):
            return await self._dispatch_pilot(now_utc=moment)
        if not await automation_execution_permitted(True):
            return {"status": "disabled", "claimed": 0, "missed": 0}
        return await self._dispatch_enabled(now_utc=moment)

    async def _dispatch_pilot(self, *, now_utc: datetime) -> dict[str, int | str]:
        settings = get_settings()
        pilot_id = getattr(settings, "automation_pilot_id", None)
        if pilot_id is None:
            return {"status": "pilot_configuration_invalid", "claimed": 0, "missed": 0}
        if not settings.automation_pilot_ai_monitored_budget_enabled:
            return {
                "status": "pilot_ai_monitored_budget_unavailable",
                "claimed": 0,
                "missed": 0,
            }
        # A pilot must fail closed unless every external path is configured for
        # one request. This check is intentionally separate from the global
        # execution gate and never changes it.
        if (
            not settings.automation_bounded_mode_enabled
            or settings.aliexpress_max_retries != 0
            or settings.telegram_max_retries != 0
            or settings.ai_max_attempts != 1
        ):
            return {"status": "pilot_retry_configuration_invalid", "claimed": 0, "missed": 0}
        pilot_service = AutomationPilotService(self.session)
        pilot = await pilot_service.get_active(pilot_id, for_update=True)
        if pilot is None:
            return {"status": "pilot_inactive", "claimed": 0, "missed": 0}
        if pilot.lifecycle_state not in {"armed", "running"}:
            return {"status": "pilot_not_armed", "claimed": 0, "missed": 0}
        if pilot.eligibility_mode == "owner_cost_acceptance":
            if not owner_cost_authorization_is_valid(pilot):
                return {
                    "status": "pilot_owner_cost_authorization_invalid",
                    "claimed": 0,
                    "missed": 0,
                }
        elif pilot.eligibility_mode == "verified_free_tier":
            if (
                not settings.automation_pilot_ai_free_tier_verified
                or not str(settings.automation_pilot_ai_free_tier_evidence_ref or "").strip()
            ):
                return {
                    "status": "pilot_ai_free_tier_evidence_unavailable",
                    "claimed": 0,
                    "missed": 0,
                }
        else:
            return {"status": "pilot_eligibility_invalid", "claimed": 0, "missed": 0}
        policy = await self.policies.get_active_for_claim(pilot.workspace_id, pilot.policy_id)
        if policy is None:
            await self.session.rollback()
            return {"status": "pilot_policy_not_authorized", "claimed": 0, "missed": 0}
        if not await pilot_execution_permitted(
            pilot, policy_revision=policy.revision, now=now_utc
        ):
            return {"status": "pilot_execution_latch_missing", "claimed": 0, "missed": 0}
        now_utc = now_utc.astimezone(UTC)
        if await pilot_service.close_expired(
            pilot, now=now_utc, revoke_execution=revoke_pilot_execution
        ):
            await self.session.commit()
            return {"status": "pilot_closed", "claimed": 0, "missed": 0}
        owner = f"pilot-dispatcher:{uuid4()}"
        slot = await pilot_service.claim_due_slot(
            pilot.id,
            now=now_utc,
            recovery_minutes=PILOT_DISPATCH_GRACE_MINUTES,
            revoke_execution=revoke_pilot_execution,
        )
        if slot is None:
            await self.session.commit()
            return {"status": "pilot_idle", "claimed": 0, "missed": 0}
        run = await self.runs.claim_daily_run(
            workspace_id=policy.workspace_id,
            policy_id=policy.id,
            policy_revision=policy.revision,
            local_date=slot.local_date,
            scheduled_for=slot.scheduled_for,
            lease_owner=owner,
            lease_expires_at=now_utc + self._lease_duration(),
            initial_status="claimed",
            bounded_mode=True,
            pilot_mode=True,
            pilot_slot_id=slot.id,
        )
        if run is None:
            slot.status = "failed"
            slot.closeout_reason = "duplicate_slot_run"
            slot.completed_at = now_utc
            await self.session.commit()
            return {"status": "pilot_duplicate_slot", "claimed": 0, "missed": 0}
        await self.session.commit()
        await self.execute_claimed_run(run.id, lease_owner=owner)
        return {"status": "pilot_dispatched", "claimed": 1, "missed": 0}

    async def _dispatch_enabled(self, *, now_utc: datetime) -> dict[str, int | str]:
        now_utc = now_utc.astimezone(UTC)
        settings = get_settings()
        lease_duration = self._lease_duration()
        resumable = await self._recover_expired(now_utc)
        for run_id in resumable:
            owner = f"recovery:{uuid4()}"
            if await self.runs.resume_expired_claim(
                run_id,
                now=now_utc,
                lease_owner=owner,
                lease_expires_at=now_utc + lease_duration,
            ):
                await self.session.commit()
                await self.execute_claimed_run(run_id, lease_owner=owner)
        policies = await self.policies.list_enabled(limit=100)
        if settings.automation_bounded_mode_enabled:
            recurring_mode = getattr(settings, "automation_bounded_recurring_mode_enabled", False)
            if not getattr(settings, "automation_bounded_workspace_id", None) or (
                not recurring_mode and not getattr(settings, "automation_bounded_cycle_date", None)
            ):
                return {"status": "bounded_configuration_invalid", "claimed": 0, "missed": 0}
            policies = [
                candidate
                for candidate in policies
                if candidate[1] == settings.automation_bounded_workspace_id
            ]
        claimed = missed = 0
        for policy_id, workspace_id in policies:
            # Re-read and lock activation together with the policy immediately
            # before computing and claiming the daily slot.  The initial list
            # is only a bounded candidate scan and is never authorization.
            policy = await self.policies.get_active_for_claim(
                workspace_id,
                policy_id,
            )
            if policy is None:
                await self.session.rollback()
                continue
            settings_row = await self.settings.get_by_workspace_id(policy.workspace_id)
            timezone_name = settings_row.timezone if settings_row else "UTC"
            if settings.automation_bounded_mode_enabled and (
                settings.automation_bounded_recovery_window_minutes != 120
                or not bounded_policy_matches(policy, timezone_name)
            ):
                await self.session.rollback()
                continue
            try:
                local_date, scheduled_for = daily_slot(
                    now_utc, timezone_name, policy.preferred_time_local
                )
            except SchedulingError:
                continue
            if (
                settings.automation_bounded_mode_enabled
                and not getattr(settings, "automation_bounded_recurring_mode_enabled", False)
                and local_date != settings.automation_bounded_cycle_date
            ):
                continue
            if now_utc < scheduled_for:
                continue
            lateness = (
                timedelta(minutes=settings.automation_bounded_recovery_window_minutes)
                if settings.automation_bounded_mode_enabled
                else MAX_DISPATCH_LATENESS
            )
            is_missed = now_utc - scheduled_for > lateness
            owner = f"dispatcher:{uuid4()}"
            run = await self.runs.claim_daily_run(
                workspace_id=policy.workspace_id,
                policy_id=policy.id,
                policy_revision=policy.revision,
                local_date=local_date,
                scheduled_for=scheduled_for,
                lease_owner=None if is_missed else owner,
                lease_expires_at=now_utc if is_missed else now_utc + lease_duration,
                initial_status="missed" if is_missed else "claimed",
                bounded_mode=settings.automation_bounded_mode_enabled,
            )
            if run is None:
                continue
            if is_missed:
                run.completed_at = now_utc
                run.error_category = "missed_schedule"
                run.error_summary = "Daily execution window was missed; no catch-up was run"
                missed += 1
                await self.session.commit()
                continue
            claimed += 1
            await self.session.commit()
            await self.execute_claimed_run(run.id, lease_owner=owner)
        return {"status": "dispatched", "claimed": claimed, "missed": missed}

    async def execute_claimed_run(
        self,
        run_id: UUID,
        *,
        lease_owner: str,
    ) -> dict[str, str]:
        # A second gate protects direct/internal callers as well as Celery.
        if not automation_execution_available():
            return {"status": "disabled"}
        run = await self.runs.start_owned_run(
            run_id,
            lease_owner=lease_owner,
            now=datetime.now(UTC),
            lease_duration=self._lease_duration(),
        )
        if run is None:
            await self.session.rollback()
            existing = await self.runs.get(run_id)
            if existing is None:
                return {"status": "not_found"}
            if existing.status == "running":
                return {"status": "already_running"}
            if existing.status in {"claimed", "running"}:
                return {"status": "ownership_lost"}
            return {"status": existing.status}

        if run.pilot_mode and run.pilot_slot_id is not None:
            pilot_slot = await self.session.get(AutomationPilotSlot, run.pilot_slot_id)
            if pilot_slot is not None:
                pilot_slot.status = "running"
                await self.session.flush()

        try:
            await self._assert_execution_permitted(run)
            policy, destination, timezone_name = await self._preflight_for_run(
                run,
                for_update=True,
            )
            settings = get_settings()
            if settings.automation_bounded_mode_enabled:
                if (
                    run.workspace_id != settings.automation_bounded_workspace_id
                    or settings.automation_bounded_destination_id is None
                    or destination.provider != "telegram"
                    or destination.channel_id != settings.automation_bounded_destination_id
                ):
                    raise AutomationExecutionStopped("Bounded automation target is not authorized")
            await self.session.commit()
            await self._execute_pipeline(
                run,
                policy,
                destination,
                timezone_name,
                lease_owner,
            )
            await self.session.refresh(run, attribute_names=["status"])
        except AutomationRunOwnershipLost:
            await self.session.rollback()
            return {"status": "ownership_lost"}
        except AutomationExecutionStopped as exc:
            await self.session.rollback()
            current = await self._lock_owned_run(run_id, lease_owner)
            if current is None:
                await self.session.rollback()
                return {"status": "ownership_lost"}
            current.status = "cancelled"
            current.completed_at = datetime.now(UTC)
            current.lease_owner = None
            current.lease_expires_at = None
            current.error_category = "execution_stopped"
            current.error_summary = str(exc)[:240]
            if current.pilot_mode:
                pilot_id = await self._pilot_id_for_run(current)
                if pilot_id is not None:
                    await AutomationPilotService(self.session).close_for_reason(
                        pilot_id,
                        now=datetime.now(UTC),
                        reason="execution_gate_or_emergency_stop",
                        revoke_execution=revoke_pilot_execution,
                    )
            await self.session.commit()
            return {"status": "cancelled"}
        except Exception:
            await self.session.rollback()
            failed_run = await self._lock_owned_run(run_id, lease_owner)
            if failed_run is not None:
                items = await self.runs.items_for_run(run_id)
                has_uncertain_generation = any(
                    item.generation_state in {"started", "uncertain"} for item in items
                )
                failed_run.status = (
                    "needs_operator_review" if has_uncertain_generation else "failed"
                )
                failed_run.completed_at = datetime.now(UTC)
                failed_run.error_category = (
                    "generation_outcome_uncertain"
                    if has_uncertain_generation
                    else "orchestration_failed"
                )
                failed_run.error_summary = (
                    "AI outcome may be uncertain; automatic regeneration is blocked"
                    if has_uncertain_generation
                    else "Run stopped after a safe internal processing error"
                )
                if has_uncertain_generation:
                    for item in items:
                        if item.generation_state == "started":
                            item.status = "uncertain"
                            item.generation_state = "uncertain"
                            item.failure_category = "worker_error_during_generation"
                            item.failure_summary = (
                                "AI request may have started; operator review is required"
                            )
                if failed_run.pilot_mode:
                    pilot_id = await self._pilot_id_for_run(failed_run)
                    if pilot_id is not None:
                        await AutomationPilotService(self.session).close_for_reason(
                            pilot_id,
                            now=datetime.now(UTC),
                            reason="run_failed_or_uncertain",
                            revoke_execution=revoke_pilot_execution,
                        )
                await self.session.commit()
                return {"status": failed_run.status}
            await self.session.rollback()
            return {"status": "ownership_lost"}
        return {"status": run.status}

    async def _lock_owned_run(
        self,
        run_id: UUID,
        lease_owner: str,
    ) -> AutomationRun | None:
        return await self.runs.lock_and_renew_owned_run(
            run_id,
            lease_owner=lease_owner,
            now=datetime.now(UTC),
            lease_duration=self._lease_duration(),
        )

    async def _require_owned_run(self, run_id: UUID, lease_owner: str) -> AutomationRun:
        run = await self._lock_owned_run(run_id, lease_owner)
        if run is None:
            raise AutomationRunOwnershipLost("Automation run lease is no longer owned")
        return run

    async def _assert_execution_permitted(self, run: AutomationRun | None = None) -> None:
        if not automation_execution_available():
            raise AutomationExecutionStopped("Automation execution is stopped")
        if run is not None and run.pilot_mode and run.pilot_slot_id is not None:
            slot = await self.session.get(AutomationPilotSlot, run.pilot_slot_id)
            pilot = await self.session.get(AutomationPilot, slot.pilot_id) if slot else None
            if pilot is None or not await pilot_execution_permitted(
                pilot, policy_revision=run.policy_revision
            ):
                raise AutomationExecutionStopped("Pilot execution is stopped")
            return
        if not await automation_execution_permitted(True):
            raise AutomationExecutionStopped("Automation execution is stopped")

    async def _pilot_id_for_run(self, run: AutomationRun) -> UUID | None:
        if run.pilot_slot_id is None:
            return None
        slot = await self.session.get(AutomationPilotSlot, run.pilot_slot_id)
        return slot.pilot_id if slot is not None else None

    async def _preflight_for_run(
        self,
        run: AutomationRun,
        *,
        for_update: bool,
    ):
        try:
            result = await self.queue._preflight(
                run.workspace_id,
                run.policy_revision,
                require_enabled=True,
                for_update=for_update,
            )
            policy, destination, timezone_name = result
            settings = get_settings()
            if not run.pilot_mode and run.bounded_mode != settings.automation_bounded_mode_enabled:
                raise AutomationExecutionStopped("Automation mode changed")
            if run.pilot_mode:
                if (
                    not getattr(settings, "automation_pilot_mode_enabled", False)
                ):
                    raise AutomationExecutionStopped("Pilot mode is disabled")
                slot = None
                if run.pilot_slot_id is not None:
                    slot = await self.session.get(AutomationPilotSlot, run.pilot_slot_id)
                pilot = await self.session.get(AutomationPilot, slot.pilot_id) if slot else None
                if pilot is None or pilot.status != "active" or slot is None:
                    raise AutomationExecutionStopped("Pilot is inactive or slot is unauthorized")
                if pilot.lifecycle_state not in {"armed", "running"}:
                    raise AutomationExecutionStopped("Pilot is not armed")
                if pilot.eligibility_mode == "owner_cost_acceptance":
                    if not owner_cost_authorization_is_valid(pilot):
                        raise AutomationExecutionStopped(
                            "Pilot owner cost authorization is invalid"
                        )
                elif pilot.eligibility_mode == "verified_free_tier":
                    if (
                        not settings.automation_pilot_ai_free_tier_verified
                        or not str(
                            settings.automation_pilot_ai_free_tier_evidence_ref or ""
                        ).strip()
                    ):
                        raise AutomationExecutionStopped("Pilot free-tier evidence is unavailable")
                else:
                    raise AutomationExecutionStopped("Pilot eligibility is invalid")
                if (
                    destination.provider != "telegram"
                    or destination.channel_id != pilot.telegram_channel_id
                ):
                    raise AutomationExecutionStopped("Pilot destination is unauthorized")
                if not pilot_policy_matches(policy, timezone_name):
                    raise AutomationExecutionStopped("Pilot policy is not authorized")
                if not await pilot_execution_permitted(
                    pilot, policy_revision=run.policy_revision
                ):
                    raise AutomationExecutionStopped("Pilot execution latch is missing or stale")
                starts_at = pilot.starts_at
                expires_at = pilot.expires_at
                if starts_at.tzinfo is None:
                    starts_at = starts_at.replace(tzinfo=UTC)
                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=UTC)
                scheduled_for = run.scheduled_for
                if scheduled_for.tzinfo is None:
                    scheduled_for = scheduled_for.replace(tzinfo=UTC)
                now_utc = datetime.now(UTC)
                if now_utc >= expires_at.astimezone(UTC):
                    raise AutomationExecutionStopped("Pilot window has expired")
                if not (
                    run.local_date == pilot.start_date
                    and starts_at.astimezone(UTC)
                    <= scheduled_for.astimezone(UTC)
                    < expires_at.astimezone(UTC)
                ):
                    raise AutomationExecutionStopped("Pilot run is outside its execution window")
            elif run.bounded_mode:
                policy, destination, timezone_name = result
                if (
                    run.workspace_id != settings.automation_bounded_workspace_id
                    or settings.automation_bounded_destination_id is None
                    or settings.automation_bounded_recovery_window_minutes != 120
                    or not bounded_policy_matches(policy, timezone_name)
                    or (
                        not getattr(settings, "automation_bounded_recurring_mode_enabled", False)
                        and run.local_date != settings.automation_bounded_cycle_date
                    )
                    or destination.provider != "telegram"
                    or destination.channel_id != settings.automation_bounded_destination_id
                ):
                    raise AutomationExecutionStopped("Bounded automation target is not authorized")
            if settings.automation_workspace_activation_enabled:
                activation = await self.session.scalar(
                    select(WorkspaceAutomationActivation)
                    .where(
                        WorkspaceAutomationActivation.workspace_id == run.workspace_id,
                        WorkspaceAutomationActivation.active.is_(True),
                        WorkspaceAutomationActivation.policy_revision == run.policy_revision,
                    )
                    .with_for_update()
                )
                if activation is None:
                    raise AutomationExecutionStopped(
                        "Workspace activation is inactive or policy revision is stale"
                    )
            return result
        except (ServiceError, SchedulingError) as exc:
            raise AutomationExecutionStopped(
                "Saved automation policy or destination is no longer eligible"
            ) from exc

    async def _execute_pipeline(
        self,
        run: AutomationRun,
        policy: AutomationPolicy,
        destination: AutomationDestinationRead,
        timezone_name: str,
        lease_owner: str,
    ) -> None:
        run = await self._require_owned_run(run.id, lease_owner)
        run_id = run.id
        workspace_id = run.workspace_id
        policy_revision = run.policy_revision
        products_per_run = policy.products_per_run
        now = datetime.now(UTC)
        run.status = "running"
        run.started_at = run.started_at or now
        run.heartbeat_at = now
        await self.session.commit()

        async def record_selection(selections: list) -> None:
            owned_run = await self._require_owned_run(run_id, lease_owner)
            if owned_run.bounded_mode and len(selections) > 1:
                raise AutomationExecutionStopped("Bounded selection limit exceeded")
            for selection in selections:
                existing = await self.runs.get_item(run_id, selection.product_id)
                if existing is None:
                    existing = await self.runs.create_item(
                        run_id=run_id,
                        product_id=selection.product_id,
                        selection_rank=selection.rank,
                    )
                product = await ProductRepository(self.session).get_by_id(selection.product_id)
                if product is not None:
                    existing.external_product_id = product.aliexpress_product_id
                    existing.selection_policy = "deterministic_recommendation_rank"
                    existing.selection_metrics = {
                        "recommendation_score": str(
                            getattr(selection, "recommendation_score", "unknown")
                        ),
                    }
                    existing.selected_at = datetime.now(UTC)
                    if product.affiliate_url:
                        existing.affiliate_url_fingerprint = affiliate_url_fingerprint(
                            product.affiliate_url
                        )
                        existing.affiliate_url_continuity_status = "selected"
            owned_run.selected_count = len(selections)
            evidence = await self.session.scalar(
                select(AutomationDiscoveryEvidence).where(
                    AutomationDiscoveryEvidence.run_id == run_id
                )
            )
            if evidence is not None:
                evidence.selected_count = len(selections)
            owned_run.heartbeat_at = datetime.now(UTC)
            await self.session.commit()

        async def record_generation_started(product_id: UUID) -> None:
            owned_run = await self._require_owned_run(run_id, lease_owner)
            await self._preflight_for_run(owned_run, for_update=True)
            await self._assert_execution_permitted(run)
            item = await self.runs.get_item(run_id, product_id)
            if item is None or item.generation_state != "not_started":
                raise RuntimeError("Selected product checkpoint is missing")
            if owned_run.pilot_mode:
                await AutomationPilotService(self.session).reserve_ai(
                    owned_run.pilot_slot_id, tokens=6000
                )
            item.status = "generating"
            item.generation_state = "started"
            item.generation_started_at = datetime.now(UTC)
            owned_run.heartbeat_at = datetime.now(UTC)
            await self.session.commit()

        async def record_before_provider_submission(product_id: UUID) -> None:
            owned_run = await self._require_owned_run(run_id, lease_owner)
            await self._preflight_for_run(owned_run, for_update=True)
            await self._assert_execution_permitted(run)
            item = await self.runs.get_item(run_id, product_id)
            if item is None or item.generation_state != "started":
                raise RuntimeError("Generation checkpoint is no longer eligible")
            owned_run.heartbeat_at = datetime.now(UTC)
            await self.session.commit()

        async def record_generation_succeeded(generated) -> None:
            owned_run = await self._require_owned_run(run_id, lease_owner)
            item = await self.runs.get_item(run_id, generated.product_id)
            if item is None:
                raise RuntimeError("Selected product checkpoint is missing")
            item.status = "generated"
            item.generation_state = "succeeded"
            item.generation_completed_at = datetime.now(UTC)
            item.generated_content = generated.content
            item.affiliate_url_snapshot = generated.affiliate_url
            if item.product_id is not None:
                product = await ProductRepository(self.session).get_by_id(item.product_id)
                if (
                    product is None
                    or not generated.affiliate_url
                    or product.affiliate_url != generated.affiliate_url
                ):
                    item.status = "failed"
                    item.generation_state = "failed"
                    item.affiliate_url_continuity_status = "mismatch"
                    item.failure_category = "affiliate_url_continuity_mismatch"
                    item.failure_summary = "Generated affiliate URL did not match the product URL"
                    await self.session.commit()
                    raise RuntimeError("Affiliate URL continuity check failed")
                item.affiliate_url_fingerprint = affiliate_url_fingerprint(generated.affiliate_url)
                item.affiliate_url_continuity_status = "generated_match"
            owned_run.heartbeat_at = datetime.now(UTC)
            await self.session.commit()

        existing_items = await self.runs.items_for_run(run_id)
        candidate_product_ids: list[UUID] | None = None
        if run.bounded_mode:
            if len(existing_items) > 1:
                raise AutomationExecutionStopped("Bounded run has multiple checkpoints")
            candidate_product_ids = [
                item.product_id for item in existing_items if item.product_id is not None
            ]
            if run.discovery_request_count == 0:
                if run.pilot_mode:
                    await AutomationPilotService(self.session).reserve_discovery(run.pilot_slot_id)
                run.discovery_request_count = 1
                await self.session.commit()
                await self._assert_execution_permitted(run)
                discovery_started_at = datetime.now(UTC)
                discovery = ProductDiscoveryService(
                    AliExpressAffiliateClient(), ProductImporter(self.session), bounded=True
                )
                try:
                    discovery_result = await discovery.discover(
                        ProductDiscoveryQuery(
                            mode=DiscoveryMode.HOT,
                            sort=ProductSortOption.ORDERS_DESC,
                            page=1,
                            page_size=get_settings().automation_bounded_discovery_page_size,
                            persist=True,
                            keywords=policy.keywords,
                        )
                    )
                except AliExpressAPIError as exc:
                    self.session.add(
                        AutomationDiscoveryEvidence(
                            run_id=run_id,
                            provider="aliexpress",
                            api_method="unknown",
                            policy_sort=ProductSortOption.ORDERS_DESC.value,
                            provider_sort=AliExpressAPISort.LAST_VOLUME_DESC.value,
                            mode=DiscoveryMode.HOT.value,
                            page=1,
                            page_size=get_settings().automation_bounded_discovery_page_size,
                            http_status=exc.http_status,
                            provider_status=str(exc.code) if exc.code is not None else None,
                            rejection_counts={},
                            terminal_outcome="provider_error",
                            failure_category="provider_or_transport_error",
                            started_at=discovery_started_at,
                            completed_at=datetime.now(UTC),
                        )
                    )
                    await self.session.commit()
                    raise
                except (TypeError, ValueError):
                    self.session.add(
                        AutomationDiscoveryEvidence(
                            run_id=run_id,
                            provider="aliexpress",
                            api_method="unknown",
                            policy_sort=ProductSortOption.ORDERS_DESC.value,
                            provider_sort=AliExpressAPISort.LAST_VOLUME_DESC.value,
                            mode=DiscoveryMode.HOT.value,
                            page=1,
                            page_size=get_settings().automation_bounded_discovery_page_size,
                            rejection_counts={},
                            terminal_outcome="parsing_or_normalization_error",
                            failure_category="parsing_or_normalization_error",
                            started_at=discovery_started_at,
                            completed_at=datetime.now(UTC),
                        )
                    )
                    await self.session.commit()
                    raise
                candidate_product_ids = []
                rejection_counts = {
                    "missing_affiliate_url": 0,
                    "not_persisted_or_not_found": 0,
                }
                products = ProductRepository(self.session)
                for discovered in discovery_result.products:
                    product = await products.get_by_aliexpress_product_id(
                        discovered.aliexpress_product_id
                    )
                    if product is None:
                        rejection_counts["not_persisted_or_not_found"] += 1
                    elif not product.affiliate_url:
                        rejection_counts["missing_affiliate_url"] += 1
                    else:
                        product.status = ProductStatus.ACTIVE
                        candidate_product_ids.append(product.id)
                await self.session.commit()
                diagnostics = discovery_result.diagnostics
                diagnostics.policy_eligible_count = len(candidate_product_ids)
                diagnostics.rejection_counts = rejection_counts
                diagnostics.terminal_outcome = (
                    "no_eligible_product"
                    if not candidate_product_ids
                    else "eligible_products_available"
                )
                self.session.add(
                    AutomationDiscoveryEvidence(
                        run_id=run_id,
                        provider="aliexpress",
                        api_method=diagnostics.api_method,
                        policy_sort=diagnostics.sort,
                        provider_sort=AliExpressAPISort.LAST_VOLUME_DESC.value,
                        mode=diagnostics.mode,
                        page=diagnostics.page,
                        page_size=diagnostics.page_size,
                        http_status=diagnostics.http_status,
                        provider_status=(
                            str(diagnostics.provider_status)
                            if diagnostics.provider_status is not None
                            else None
                        ),
                        raw_product_count=diagnostics.raw_product_count,
                        normalized_product_count=diagnostics.normalized_product_count,
                        affiliate_eligible_count=diagnostics.affiliate_eligible_count,
                        policy_eligible_count=diagnostics.policy_eligible_count,
                        selected_count=0,
                        rejection_counts=rejection_counts,
                        terminal_outcome=diagnostics.terminal_outcome,
                        failure_category=diagnostics.failure_category,
                        started_at=run.started_at or datetime.now(UTC),
                        completed_at=datetime.now(UTC),
                    )
                )
                logger.info(
                    "SANITIZED_DISCOVERY_DIAGNOSTIC %s",
                    json.dumps(asdict(diagnostics), sort_keys=True),
                )
            elif not candidate_product_ids:
                run = await self._require_owned_run(run_id, lease_owner)
                run.status = "needs_operator_review"
                run.completed_at = datetime.now(UTC)
                run.lease_owner = None
                run.lease_expires_at = None
                run.error_category = "discovery_outcome_uncertain"
                run.error_summary = "Discovery may have completed; automatic rediscovery is blocked"
                await self.session.commit()
                return
        if any(item.generation_state in {"started", "uncertain"} for item in existing_items):
            run = await self._require_owned_run(run_id, lease_owner)
            await AutomationAIBudgetService(self.session).recover_interrupted_run(run_id)
            run = await self._require_owned_run(run_id, lease_owner)
            run.status = "needs_operator_review"
            run.completed_at = datetime.now(UTC)
            run.lease_owner = None
            run.lease_expires_at = None
            run.error_category = "generation_outcome_uncertain"
            run.error_summary = (
                "A previous AI request may have completed; automatic regeneration is blocked"
            )
            await self.session.commit()
            return

        persisted_generated = any(
            item.status == "generated" and item.generated_content for item in existing_items
        )
        generation_already_attempted = any(
            item.generation_state in {"succeeded", "failed"} for item in existing_items
        )
        if not persisted_generated and not generation_already_attempted:
            preview = AutomationContentGenerationService(self.session).preview_for_run
            preview_kwargs = {
                "on_selected": record_selection,
                "on_generation_started": record_generation_started,
                "on_before_provider_submission": record_before_provider_submission,
                "on_generation_succeeded": record_generation_succeeded,
            }
            if "run_lease_owner" in signature(preview).parameters:
                preview_kwargs["run_lease_owner"] = lease_owner
            request_args = (
                workspace_id,
                AutomationContentPreviewRequest(
                    expected_policy_revision=policy_revision,
                    max_products=(
                        1 if run.bounded_mode else min(products_per_run, MAX_PRODUCTS_PER_RUN)
                    ),
                    acknowledge_ai_cost=True,
                    idempotency_key=f"run:{run_id}",
                ),
                run_id,
            )
            if candidate_product_ids is not None:
                preview_kwargs["candidate_product_ids"] = candidate_product_ids
            if run.pilot_mode:
                preview_kwargs["pilot_token_limit"] = 6000
            content = await preview(*request_args, **preview_kwargs)
            run = await self._require_owned_run(run_id, lease_owner)
            quota_stopped = run.pilot_mode and any(
                result.error_category in {"provider_rate_limited", "provider_quota_exhausted"}
                for result in content.results
            )
            estimated_overrun = run.pilot_mode and any(
                "estimated budget exceeded" in warning.lower() for warning in content.warnings
            )
            if quota_stopped or estimated_overrun:
                close_reason = (
                    "provider_quota_exhausted"
                    if quota_stopped
                    else "ai_estimated_budget_exceeded"
                )
                pilot_id = await self._pilot_id_for_run(run)
                if pilot_id is None:
                    raise AutomationExecutionStopped("Pilot slot identity is missing")
                await AutomationPilotService(self.session).close_for_reason(
                    pilot_id,
                    now=datetime.now(UTC),
                    reason=close_reason,
                    revoke_execution=revoke_pilot_execution,
                )
                run.error_category = close_reason
                run.error_summary = (
                    "Pilot AI stopped safely; subsequent requests are blocked"
                )
                await self.session.commit()
            for generated in content.results:
                item = await self.runs.get_item(run_id, generated.product_id)
                if item is None:
                    continue
                if generated.status == "generated":
                    # Successes were durably checkpointed before the next
                    # provider call; do not defer their only persistence here.
                    continue
                item.generation_completed_at = datetime.now(UTC)
                if generated.status in {"failed_timeout", "failed_provider"}:
                    item.status = "uncertain"
                    item.generation_state = "uncertain"
                    item.failure_category = generated.error_category or "provider_outcome_uncertain"
                    item.failure_summary = (
                        "AI outcome may be uncertain; automatic regeneration is blocked"
                    )
                elif generated.status.startswith("skipped"):
                    item.status = "skipped"
                    item.generation_state = "not_started"
                    item.failure_category = generated.error_category
                else:
                    item.status = "failed"
                    item.generation_state = "failed"
                    item.failure_category = generated.error_category
                    item.failure_summary = "Content generation or validation failed"
            await self.session.commit()
        elif generation_already_attempted:
            # A crash after a completed product must not replay the discovery
            # batch and spend on products whose generation had not started.
            run = await self._require_owned_run(run_id, lease_owner)
            for item in existing_items:
                if item.status == "selected" and item.generation_state == "not_started":
                    item.status = "skipped"
                    item.failure_category = "recovery_generation_not_repeated"
                    item.failure_summary = (
                        "Unstarted product generation was not repeated during recovery"
                    )
            await self.session.commit()

        # A persisted generation can resume at Queue creation. A started or
        # uncertain generation is never automatically submitted to AI again.
        items = await self.runs.items_for_run(run_id)
        for run_item in items:
            if run_item.status != "generated" or not run_item.generated_content:
                continue
            if run_item.product_id is None:
                run = await self._require_owned_run(run_id, lease_owner)
                run_item.status = "skipped"
                run_item.failure_category = "product_deleted"
                run_item.failure_summary = "Product was removed before Queue creation"
                await self.session.commit()
                continue
            result = self._content_result(run_item)

            # Re-read policy/destination immediately before every Queue write.
            run = await self._require_owned_run(run_id, lease_owner)
            policy, destination, timezone_name = await self._preflight_for_run(
                run,
                for_update=True,
            )
            await self._assert_execution_permitted(run)

            async def persist_queue(queue_item, target=run_item) -> None:
                await self._assert_execution_permitted(run)
                await self._require_owned_run(run_id, lease_owner)
                target.status = "queued"
                target.queue_item_id = queue_item.id
                target.queue_created_at = datetime.now(UTC)
                target.failure_category = None
                target.failure_summary = None
                await self.session.flush()

            queue_result = await self.queue._create_one(
                workspace_id=run.workspace_id,
                policy=policy,
                destination=destination,
                item=result,
                timezone_name=timezone_name,
                before_commit=persist_queue,
                automation_run_item_id=run_item.id,
            )
            if queue_result.status != "scheduled":
                run = await self._require_owned_run(run_id, lease_owner)
                run_item = await self.runs.get_item(run_id, run_item.product_id)
                if run_item is None:
                    continue
                run_item.status = (
                    "skipped" if queue_result.status.startswith("skipped") else "failed"
                )
                run_item.failure_category = queue_result.error_category
                run_item.failure_summary = "Queue scheduling did not complete"
                await self.session.commit()
            elif run.bounded_mode:
                await self._assert_execution_permitted(run)
                await self._require_owned_run(run_id, lease_owner)
                if run.pilot_mode:
                    await AutomationPilotService(self.session).reserve_publication(
                        run.pilot_slot_id
                    )
                    await self.session.commit()
                await self.queue.queue_service.publishing_service.publish_queue_item(
                    queue_result.queue_item_id,
                    mark_transport_failure_terminal=True,
                )

        run = await self._require_owned_run(run_id, lease_owner)
        items = await self.runs.items_for_run(run_id)
        # Stop checks apply before any remaining automation work. If a provider
        # outcome is uncertain, preserve the operator-review state regardless
        # of a later policy/stop change; no further AI or Queue work follows.
        if not any(item.generation_state == "uncertain" for item in items):
            await self._preflight_for_run(run, for_update=True)
            await self._assert_execution_permitted(run)
        run.generated_count = sum(item.generation_state == "succeeded" for item in items)
        run.queued_count = sum(item.status == "queued" for item in items)
        run.skipped_count = sum(item.status == "skipped" for item in items)
        run.failed_count = sum(item.status in {"failed", "uncertain"} for item in items)
        run.completed_at = datetime.now(UTC)
        run.lease_expires_at = None
        run.lease_owner = None
        if any(item.generation_state == "uncertain" for item in items):
            run.status = "needs_operator_review"
        elif run.failed_count or run.skipped_count:
            run.status = "completed_with_errors"
        else:
            run.status = "completed"
        if run.pilot_mode:
            pilot_slot_status = (
                "uncertain"
                if any(item.generation_state == "uncertain" for item in items)
                else ("completed" if run.status == "completed" else "failed")
            )
            await AutomationPilotService(self.session).finish_slot(
                run.pilot_slot_id,
                status=pilot_slot_status,
                now=datetime.now(UTC),
                reason=None if run.status == "completed" else run.status,
                revoke_execution=revoke_pilot_execution,
            )
        await self.session.commit()

    @staticmethod
    def _content_result(item: AutomationRunItem):
        from app.schemas.automation_content import AutomationContentProductResult

        return AutomationContentProductResult(
            product_id=item.product_id,
            selection_rank=item.selection_rank,
            recommendation_score=None,
            status="generated",
            content=item.generated_content,
            affiliate_url=item.affiliate_url_snapshot,
            requires_human_review=True,
        )

    async def _recover_expired(self, now_utc: datetime) -> list[UUID]:
        expired = await self.runs.expired_runs(now=now_utc)
        settings = get_settings()
        if settings.automation_bounded_mode_enabled:
            expired = [
                run
                for run in expired
                if run.workspace_id == settings.automation_bounded_workspace_id
            ]
        resumable: list[UUID] = []
        for run in expired:
            expired_lease_at = run.lease_expires_at
            if expired_lease_at is not None and expired_lease_at.tzinfo is None:
                expired_lease_at = expired_lease_at.replace(tzinfo=UTC)
            items = await self.runs.items_for_run(run.id)
            uncertain = [
                item for item in items if item.generation_state in {"started", "uncertain"}
            ]
            if uncertain:
                await AutomationAIBudgetService(self.session).recover_interrupted_run(
                    run.id,
                    commit=False,
                )
                for item in uncertain:
                    item.status = "uncertain"
                    item.generation_state = "uncertain"
                    item.failure_category = item.failure_category or "worker_lost_during_generation"
                    item.failure_summary = (
                        "Worker lease expired during a possibly billable AI request"
                    )
                run.status = "needs_operator_review"
                run.error_category = "generation_outcome_uncertain"
                run.error_summary = "AI outcome requires operator review; it will not be retried"
                run.completed_at = now_utc
                run.lease_owner = None
                run.lease_expires_at = None
            elif (
                expired_lease_at is not None and now_utc - expired_lease_at > MAX_DISPATCH_LATENESS
            ):
                run.status = "missed"
                run.error_category = "recovery_window_expired"
                run.error_summary = "Run recovery window expired; no catch-up execution was started"
                run.completed_at = now_utc
                run.lease_owner = None
                run.lease_expires_at = None
            elif any(item.status == "generated" and item.generated_content for item in items):
                # This bounded queue-only recovery path reuses persisted content
                # and never calls AI again.
                run.status = "claimed"
                run.lease_owner = ""
                run.lease_expires_at = now_utc
                resumable.append(run.id)
            else:
                # No provider call was durably started; retrying the run is safe.
                run.status = "claimed"
                run.lease_owner = ""
                run.lease_expires_at = now_utc
                resumable.append(run.id)
            run.heartbeat_at = now_utc
        if expired:
            await self.session.commit()
        return resumable
