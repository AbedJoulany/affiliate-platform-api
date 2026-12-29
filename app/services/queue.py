import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel
from sqlalchemy import and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.enums import (
    BotPermissionStatus,
    FacebookPageValidationStatus,
    ProductStatus,
    QueueStatus,
)
from app.events.publisher import NullEventPublisher
from app.events.schemas import (
    EVENT_ENVELOPE_VERSION,
    QUEUE_ATTEMPT_FAILED,
    QUEUE_ATTEMPT_STARTED,
    QUEUE_ATTEMPT_SUCCEEDED,
    QUEUE_DELETED,
    QUEUE_STATUS_CHANGED,
    QueueAttemptFailedData,
    QueueAttemptStartedData,
    QueueAttemptSucceededData,
    QueueDeletedData,
    QueueEventEnvelope,
    QueueStatusChangedData,
)
from app.facebook.crypto import FacebookTokenCipher
from app.facebook.publisher import FacebookPublisher, FacebookPublishResult
from app.models.automation_activation import WorkspaceAutomationActivation
from app.models.automation_pilot import AutomationPilot, AutomationPilotSlot
from app.models.automation_run import AutomationRun, AutomationRunItem
from app.models.channel import TelegramChannel
from app.models.facebook_page import FacebookPage
from app.models.product import Product
from app.models.queue import QueueItem, QueuePublishAttempt
from app.repositories.channel import ChannelRepository
from app.repositories.facebook_page import FacebookPageRepository
from app.repositories.product import ProductRepository
from app.repositories.queue import QueuePublishAttemptRepository, QueueRepository
from app.repositories.workspace_settings import WorkspaceSettingsRepository
from app.schemas.queue import (
    PublishQueueResponse,
    QueueCreate,
    QueueListResponse,
    QueuePublishAttemptListResponse,
    QueuePublishAttemptRead,
    QueueRead,
    QueueUpdate,
)
from app.services.automation_evidence import affiliate_url_fingerprint
from app.services.automation_execution_gate import (
    automation_side_effect_permitted,
    pilot_execution_permitted,
)
from app.services.automation_scheduling import (
    SchedulingError,
    candidate_schedule_slots,
    local_date_range_utc_bounds,
    resolve_timezone,
    select_schedule_slots,
)
from app.services.exceptions import (
    ConflictError,
    FacebookPublishError,
    ForbiddenError,
    NotFoundError,
    ServiceError,
    TelegramPublishError,
    ValidationError,
)
from app.services.recommendations import RecommendationService
from app.telegram.publisher import (
    TELEGRAM_MAX_CAPTION_LENGTH,
    TELEGRAM_MAX_MESSAGE_LENGTH,
    TelegramPublisher,
)
from app.telegram.types import InlineUrlButton, TelegramPublishResult

logger = logging.getLogger(__name__)

IDEMPOTENCY_WINDOW = timedelta(hours=24)
# Terminal failure category after all retry paths are exhausted (or the error is
# not Celery-retryable). The matching QueueItem is then moved to QueueStatus.FAILED.
DEAD_LETTER_ERROR_CODE = "dead_letter"
PUBLISHABLE_STATUSES = frozenset({QueueStatus.QUEUED, QueueStatus.SCHEDULED, QueueStatus.PUBLISHED})
DEFAULT_AFFILIATE_BUTTON_TEXT = "اشتري الآن"


def resolve_affiliate_cta_url(
    *,
    button_url: str | None,
    affiliate_url: str | None,
) -> str | None:
    """Resolve the monetization CTA URL for a queue item.

    Explicit ``button_url`` wins. Otherwise use ``product.affiliate_url``.
    Never fall back to ``product.product_url`` — a missing affiliate link
    means no CTA button (manual publish may still send the message).
    """
    if button_url:
        return button_url
    if affiliate_url:
        return affiliate_url
    return None


class SupportsQueueEventPublish(Protocol):
    async def publish(self, event: QueueEventEnvelope) -> object: ...


def _build_queue_event(
    event_name: str,
    queue_id: UUID,
    data: BaseModel,
    workspace_id: UUID | None = None,
) -> QueueEventEnvelope:
    return QueueEventEnvelope(
        event=event_name,
        version=EVENT_ENVELOPE_VERSION,
        id=str(uuid4()),
        occurred_at=datetime.now(UTC),
        workspace_id=str(workspace_id) if workspace_id is not None else None,
        queue_id=queue_id,
        data=data.model_dump(mode="json"),
    )


async def _publish_queue_event(
    events: SupportsQueueEventPublish,
    envelope: QueueEventEnvelope,
) -> None:
    """Publish after a durable domain commit.

    Real-time delivery is an enhancement layer (Phase A.2 design §0/§5): Redis
    failures are logged and must not undo an already-committed domain action.
    Exceptions are never swallowed silently.
    """
    try:
        await events.publish(envelope)
    except Exception:
        logger.exception(
            "Failed to publish queue event %s for queue_id=%s",
            envelope.event,
            envelope.queue_id,
        )


@dataclass(frozen=True)
class _PublishSnapshot:
    """Outbound Telegram payload captured under the claim lock."""

    chat_id: str | None
    provider: str
    destination_id: str | None
    text: str
    image_url: str | None
    button: InlineUrlButton | None
    message_type: str
    parse_mode: str | None
    affiliate_url: str | None
    content_hash: str


@dataclass(frozen=True)
class _PublishClaim:
    item: QueueItem
    attempt: QueuePublishAttempt
    snapshot: _PublishSnapshot


class TelegramPublishingService:
    DEFAULT_BUTTON_TEXT = DEFAULT_AFFILIATE_BUTTON_TEXT

    def __init__(
        self,
        session: AsyncSession,
        events: SupportsQueueEventPublish | None = None,
    ) -> None:
        self.session = session
        self.queue_repo = QueueRepository(session)
        self.attempt_repo = QueuePublishAttemptRepository(session)
        self.publisher = TelegramPublisher()
        self.facebook_publisher = FacebookPublisher()
        self.facebook_pages = FacebookPageRepository(session)
        self.events = events if events is not None else NullEventPublisher()

    async def publish_queue_item(
        self,
        queue_id: UUID,
        *,
        mark_transport_failure_terminal: bool = False,
        allow_ambiguous: bool = False,
    ) -> PublishQueueResponse:
        """Publish through the shared claim/idempotency guard.

        Manual API publish, scheduled/queued Celery batch work, and Celery
        autoretry all enter here, so they share the same lock and guard rules.

        ``mark_transport_failure_terminal`` is set by Celery callers on the final
        task execution (retries exhausted) and by the manual API path (no Celery
        retries). Non-``TelegramPublishError`` failures are always terminal.
        Terminal failures are persisted as dead-letter attempts and the item is
        moved to ``QueueStatus.FAILED`` so the beat loop will not pick it again.
        """
        claim = await self._claim_publish(queue_id, allow_ambiguous=allow_ambiguous)
        item = claim.item
        attempt = claim.attempt
        snapshot = claim.snapshot
        previous_status = item.status
        bounded_telegram = (
            item.automation_owned
            and snapshot.provider == "telegram"
            and get_settings().automation_bounded_mode_enabled
        )

        try:
            if snapshot.provider == "telegram":
                if not item.channel_id or not item.channel or snapshot.chat_id is None:
                    raise ValidationError(
                        "Queue item must have a channel assigned before publishing"
                    )
                self._ensure_channel_can_publish(item.channel)
                result = await self.publisher.publish(
                    chat_id=snapshot.chat_id,
                    text=snapshot.text,
                    image_url=snapshot.image_url,
                    button=snapshot.button,
                    parse_mode=snapshot.parse_mode,
                )
                provider_message_ref = None
            else:
                page = item.facebook_page
                if not page:
                    raise ValidationError(
                        "Queue item must have a Facebook Page assigned before publishing"
                    )
                if page.workspace_id != item.workspace_id:
                    raise ForbiddenError("Facebook Page does not belong to the queue workspace")
                token = self._facebook_token(page)
                self._ensure_facebook_page_can_publish(page)
                result = await self.facebook_publisher.publish(
                    page.facebook_page_id,
                    token,
                    snapshot.text,
                    image_url=snapshot.image_url,
                    affiliate_url=snapshot.affiliate_url,
                )
                provider_message_ref = result.post_id

            await self._mark_attempt_succeeded(attempt, result)

            item.status = QueueStatus.PUBLISHED
            item.published_at = datetime.now(UTC)
            if snapshot.provider == "telegram":
                item.telegram_message_id = result.message_id
            await self.queue_repo.update(item)
            # Commit success before returning so a later sibling failure in a
            # Celery batch cannot roll back a Telegram message that already sent.
            await self.session.commit()

            await _publish_queue_event(
                self.events,
                _build_queue_event(
                    QUEUE_ATTEMPT_SUCCEEDED,
                    item.id,
                    QueueAttemptSucceededData(
                        queue_id=item.id,
                        attempt_number=attempt.attempt_number,
                        provider=snapshot.provider,
                        provider_message_id=(
                            result.message_id
                            if snapshot.provider == "telegram"
                            else provider_message_ref
                        ),
                    ),
                    workspace_id=item.workspace_id,
                ),
            )
            if previous_status != QueueStatus.PUBLISHED:
                await _publish_queue_event(
                    self.events,
                    _build_queue_event(
                        QUEUE_STATUS_CHANGED,
                        item.id,
                        QueueStatusChangedData(
                            queue_id=item.id,
                            status=QueueStatus.PUBLISHED,
                            previous_status=previous_status,
                            scheduled_at=item.scheduled_at,
                            published_at=item.published_at,
                        ),
                        workspace_id=item.workspace_id,
                    ),
                )

            return PublishQueueResponse(
                queue_id=item.id,
                provider=snapshot.provider,
                telegram_message_id=result.message_id if snapshot.provider == "telegram" else None,
                provider_message_ref=provider_message_ref,
                chat_id=result.chat_id if snapshot.provider == "telegram" else None,
                destination_id=snapshot.destination_id,
                message_type=result.message_type,
                published_at=item.published_at,
            )
        except Exception as exc:
            if bounded_telegram and not (
                isinstance(exc, TelegramPublishError)
                and exc.http_status is not None
                and 400 <= exc.http_status < 500
                and exc.http_status != 408
            ):
                # The committed started attempt is the operator-resolution
                # record. Never convert uncertain delivery to a retryable failure.
                raise
            # Celery autoretries only TelegramPublishError. All other failures are
            # terminal immediately. Transport failures become terminal when the
            # caller reports that Celery (or the manual path) has no retries left.
            # Non-ambiguous Facebook errors and non-retryable Telegram 4xx
            # (except 429) are terminal so the beat loop does not recreate
            # failed attempts forever.
            if isinstance(exc, FacebookPublishError) and exc.ambiguous:
                await self._mark_attempt_failed(
                    attempt,
                    exc,
                    terminal=True,
                    ambiguous=True,
                    workspace_id=item.workspace_id,
                    queue_id=item.id,
                )
                await self._mark_item_failed(item, previous_status)
                raise
            terminal = (
                mark_transport_failure_terminal
                or isinstance(exc, FacebookPublishError)
                or not isinstance(exc, (TelegramPublishError, FacebookPublishError))
                or (
                    isinstance(exc, TelegramPublishError)
                    and self._is_non_retryable_telegram_error(exc)
                )
            )
            await self._mark_attempt_failed(
                attempt,
                exc,
                terminal=terminal,
                workspace_id=item.workspace_id,
                queue_id=item.id,
            )
            if terminal:
                await self._mark_item_failed(item, previous_status)
            raise

    async def publish_due_scheduled(
        self,
        *,
        limit: int = 50,
        mark_transport_failure_terminal: bool = False,
    ) -> list[PublishQueueResponse]:
        due_items = await self.queue_repo.list_scheduled_due(
            due_before=datetime.now(UTC),
            limit=limit,
        )
        return await self._publish_items(
            due_items,
            mark_transport_failure_terminal=mark_transport_failure_terminal,
        )

    async def publish_queued_items(
        self,
        *,
        limit: int = 50,
        mark_transport_failure_terminal: bool = False,
    ) -> list[PublishQueueResponse]:
        queued_items = await self.queue_repo.list_queued_ready(limit=limit)
        return await self._publish_items(
            queued_items,
            mark_transport_failure_terminal=mark_transport_failure_terminal,
        )

    async def _publish_items(
        self,
        items: list[QueueItem],
        *,
        mark_transport_failure_terminal: bool = False,
    ) -> list[PublishQueueResponse]:
        results: list[PublishQueueResponse] = []
        for item in items:
            try:
                results.append(
                    await self.publish_queue_item(
                        item.id,
                        mark_transport_failure_terminal=mark_transport_failure_terminal,
                    )
                )
            except (
                ValidationError,
                ForbiddenError,
                ConflictError,
                TelegramPublishError,
                FacebookPublishError,
            ):
                # Persist-and-continue: one item's failure must not block the rest
                # of the due/queued batch for this beat tick. Attempt rows (and
                # dead-letter markers) are written inside publish_queue_item.
                continue
        return results

    async def _check_bounded_publication(self, item: QueueItem) -> None:
        """Serialize the single send across all queue entries of a bounded run."""
        result = await self.session.execute(
            select(AutomationRun, AutomationRunItem)
            .join(AutomationRunItem, AutomationRunItem.run_id == AutomationRun.id)
            .where(
                AutomationRun.workspace_id == item.workspace_id,
                AutomationRunItem.id == item.automation_run_item_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        evidence = result.one_or_none()
        settings = get_settings()
        if evidence is None:
            raise ConflictError("Automation run evidence is missing")
        run, checkpoint = evidence
        if (
            not run.bounded_mode
            and not run.pilot_mode
            and not settings.automation_bounded_mode_enabled
        ):
            return
        pilot_channel_id = None
        if run.pilot_mode:
            pilot_channel_id = await self.session.scalar(
                select(AutomationPilot.telegram_channel_id)
                .join(AutomationPilotSlot, AutomationPilotSlot.pilot_id == AutomationPilot.id)
                .where(
                    AutomationPilotSlot.id == run.pilot_slot_id,
                    AutomationPilot.status == "active",
                )
            )
        if (
            (
                not run.pilot_mode
                and (
                    not run.bounded_mode
                    or not settings.automation_bounded_mode_enabled
                    or item.workspace_id != settings.automation_bounded_workspace_id
                    or item.channel_id != settings.automation_bounded_destination_id
                )
            )
            or (
                run.pilot_mode
                and (
                    not settings.automation_pilot_mode_enabled
                    or pilot_channel_id is None
                    or item.channel_id != pilot_channel_id
                )
            )
            or not settings.automation_workspace_activation_enabled
            or run.status != "running"
            or run.local_date != datetime.now(resolve_timezone("Asia/Jerusalem")).date()
            or item.provider != "telegram"
            or not item.channel_id
            or checkpoint.queue_item_id != item.id
            or checkpoint.product_id != item.product_id
            or checkpoint.selection_rank != 1
            or checkpoint.affiliate_url_snapshot != item.button_url
            or checkpoint.affiliate_url_fingerprint != item.affiliate_url_fingerprint
            or not RecommendationService.has_valid_affiliate_url(item.button_url)
        ):
            raise ConflictError("Bounded publication is outside the approved run")
        # Reject before the durable claim. Never split, truncate or detach the CTA.
        limit = (
            TELEGRAM_MAX_CAPTION_LENGTH
            if self._resolve_image_url(item)
            else TELEGRAM_MAX_MESSAGE_LENGTH
        )
        if not item.content.strip() or len(item.content) > limit:
            raise ConflictError("Bounded content must fit one Telegram message")
        # Every prior attempt consumes the run's send, even after idempotency
        # expiry, a changed content hash or a transport failure.
        attempted = await self.session.scalar(
            select(QueuePublishAttempt.id)
            .join(QueueItem, QueueItem.id == QueuePublishAttempt.queue_id)
            .join(AutomationRunItem, AutomationRunItem.id == QueueItem.automation_run_item_id)
            .where(AutomationRunItem.run_id == run.id)
            .limit(1)
        )
        if attempted is not None:
            raise ConflictError("Bounded run already has a publication attempt")

    async def _claim_publish(
        self, queue_id: UUID, *, allow_ambiguous: bool = False
    ) -> _PublishClaim:
        """Lock the queue item, apply the idempotency guard, and claim a started attempt.

        Suppressed publishes raise ``ConflictError`` without inserting an attempt row.
        An unresolved Telegram ``started`` attempt remains blocking after the bounded
        idempotency window expires. On success, the started attempt is committed so the
        row lock is released before any Telegram network I/O.
        """
        item = await self.queue_repo.get_with_relations_for_update(queue_id)
        if not item:
            raise NotFoundError("Queue item not found")
        if item.automation_owned:
            run_item_id = getattr(item, "automation_run_item_id", None)
            if not run_item_id or not item.affiliate_url_fingerprint:
                if not await automation_side_effect_permitted():
                    raise ConflictError("Automation publishing is stopped")
                raise ConflictError("Automation publishing evidence is incomplete")
            run_item = await self.session.get(AutomationRunItem, run_item_id)
            run = await self.session.get(AutomationRun, run_item.run_id) if run_item else None
            if run is None:
                raise ConflictError("Automation run evidence is missing")
            if run.pilot_mode and run.pilot_slot_id is not None:
                slot = await self.session.get(AutomationPilotSlot, run.pilot_slot_id)
                pilot = await self.session.get(AutomationPilot, slot.pilot_id) if slot else None
                if pilot is None or not await pilot_execution_permitted(
                    pilot, policy_revision=run.policy_revision
                ):
                    raise ConflictError("Pilot publishing is stopped")
            elif not await automation_side_effect_permitted():
                raise ConflictError("Automation publishing is stopped")
            if (
                not item.button_url
                or affiliate_url_fingerprint(item.button_url) != item.affiliate_url_fingerprint
            ):
                raise ConflictError("Automation affiliate URL continuity check failed")
            await self._check_bounded_publication(item)
            if get_settings().automation_workspace_activation_enabled:
                activation = await self.session.scalar(
                    select(WorkspaceAutomationActivation)
                    .join(
                        AutomationRun,
                        and_(
                            AutomationRun.workspace_id
                            == WorkspaceAutomationActivation.workspace_id,
                            AutomationRun.policy_revision
                            == WorkspaceAutomationActivation.policy_revision,
                        ),
                    )
                    .join(AutomationRunItem, AutomationRunItem.run_id == AutomationRun.id)
                    .where(
                        AutomationRunItem.id == item.automation_run_item_id,
                        WorkspaceAutomationActivation.workspace_id == item.workspace_id,
                        WorkspaceAutomationActivation.active.is_(True),
                    )
                    .with_for_update()
                )
                if activation is None:
                    raise ConflictError("Automation activation is inactive or stale")
        if item.status == QueueStatus.PUBLISHED:
            raise ConflictError(
                "Publish already completed for this queue item; "
                "create a new queue item to publish again"
            )

        now = datetime.now(UTC)
        snapshot = self._build_publish_snapshot(item)

        blocking = await self.attempt_repo.active_guard_lookup(
            item.id,
            snapshot.content_hash,
            now=now,
        )
        if blocking is not None:
            if blocking.status == "succeeded":
                # Heal status drift: Telegram already accepted the message but the
                # queue row never reached published (e.g. batch rollback). Keep the
                # idempotency suppress, but surface the true published state.
                if item.status != QueueStatus.PUBLISHED:
                    previous_status = item.status
                    item.status = QueueStatus.PUBLISHED
                    item.published_at = item.published_at or blocking.occurred_at
                    item.telegram_message_id = (
                        item.telegram_message_id or blocking.provider_message_id
                    )
                    await self.queue_repo.update(item)
                    await self.session.commit()
                    await _publish_queue_event(
                        self.events,
                        _build_queue_event(
                            QUEUE_STATUS_CHANGED,
                            item.id,
                            QueueStatusChangedData(
                                queue_id=item.id,
                                status=QueueStatus.PUBLISHED,
                                previous_status=previous_status,
                                scheduled_at=item.scheduled_at,
                                published_at=item.published_at,
                            ),
                            workspace_id=item.workspace_id,
                        ),
                    )
                raise ConflictError(
                    "Publish already completed for this queue item; "
                    "create a new queue item to publish again"
                )
            raise ConflictError(
                "Publish already in progress for this content; wait for the in-flight "
                "attempt to finish or for the idempotency window to expire"
            )

        latest = await self.attempt_repo.latest_attempt(item.id)
        if (
            snapshot.provider == "telegram"
            and latest is not None
            and latest.provider == "telegram"
            and latest.status == "started"
        ):
            raise ConflictError(
                "Telegram delivery is unresolved; verify the previous attempt before retrying"
            )
        if (
            latest is not None
            and latest.provider == "facebook"
            and latest.status in {"started", "ambiguous"}
            and not allow_ambiguous
        ):
            raise ConflictError(
                "Facebook delivery is uncertain or in progress; verify the Page and explicitly "
                "confirm retry"
            )
        attempt_number = 1 if latest is None else latest.attempt_number + 1
        attempt = QueuePublishAttempt(
            queue_id=item.id,
            attempt_number=attempt_number,
            provider=snapshot.provider,
            status="started",
            content_hash=snapshot.content_hash,
            idempotency_expires_at=now + IDEMPOTENCY_WINDOW,
            occurred_at=now,
        )
        attempt = await self.attempt_repo.create_attempt(attempt)
        # Commit releases the QueueItem row lock and makes the started marker durable
        # before Telegram is contacted.
        await self.session.commit()
        await _publish_queue_event(
            self.events,
            _build_queue_event(
                QUEUE_ATTEMPT_STARTED,
                item.id,
                QueueAttemptStartedData(
                    queue_id=item.id,
                    attempt_number=attempt.attempt_number,
                    provider=attempt.provider,
                ),
                workspace_id=item.workspace_id,
            ),
        )
        return _PublishClaim(item=item, attempt=attempt, snapshot=snapshot)

    def _build_publish_snapshot(self, item: QueueItem) -> _PublishSnapshot:
        image_url = self._resolve_image_url(item)
        button = self._resolve_button(item)
        chat_id = item.channel.telegram_channel_id if item.channel else None
        provider = item.provider or "telegram"
        destination_id = (
            chat_id
            if provider == "telegram"
            else item.facebook_page.facebook_page_id
            if item.facebook_page
            else None
        )
        message_type = "photo" if image_url else "text"
        parse_mode = None
        content_hash = self._compute_content_hash(
            provider=provider,
            destination_id=destination_id,
            chat_id=chat_id,
            text=item.content,
            image_url=image_url,
            button=button,
            message_type=message_type,
            parse_mode=parse_mode,
        )
        return _PublishSnapshot(
            provider=provider,
            destination_id=destination_id,
            chat_id=chat_id,
            text=item.content,
            image_url=image_url,
            button=button,
            message_type=message_type,
            parse_mode=parse_mode,
            affiliate_url=item.button_url,
            content_hash=content_hash,
        )

    async def _persist_attempt_outcome(
        self,
        attempt: QueuePublishAttempt,
        *,
        values: dict,
    ) -> QueuePublishAttempt:
        """Write attempt outcome columns without touching ``queue_id``.

        ORM flush of a ``delete-orphan`` child after the claim commit can emit
        ``UPDATE ... SET queue_id=NULL``, which violates NOT NULL. A targeted
        UPDATE keeps the FK stable.
        """
        await self.session.execute(
            update(QueuePublishAttempt).where(QueuePublishAttempt.id == attempt.id).values(**values)
        )
        await self.session.flush()
        await self.session.refresh(attempt)
        return attempt

    async def _mark_attempt_succeeded(
        self,
        attempt: QueuePublishAttempt,
        result: TelegramPublishResult | FacebookPublishResult,
    ) -> QueuePublishAttempt:
        return await self._persist_attempt_outcome(
            attempt,
            values={
                "status": "succeeded",
                "provider_chat_id": (
                    result.chat_id if isinstance(result, TelegramPublishResult) else None
                ),
                "provider_message_id": (
                    result.message_id if isinstance(result, TelegramPublishResult) else None
                ),
                "provider_message_ref": (
                    result.post_id if isinstance(result, FacebookPublishResult) else None
                ),
                "error_code": None,
                "error_message": None,
            },
        )

    async def _mark_item_failed(
        self,
        item: QueueItem,
        previous_status: QueueStatus,
    ) -> None:
        """Move a queue item to the terminal ``failed`` status after a dead-letter."""
        if item.status == QueueStatus.FAILED:
            return
        item.status = QueueStatus.FAILED
        await self.queue_repo.update(item)
        await self.session.commit()
        if previous_status != QueueStatus.FAILED:
            await _publish_queue_event(
                self.events,
                _build_queue_event(
                    QUEUE_STATUS_CHANGED,
                    item.id,
                    QueueStatusChangedData(
                        queue_id=item.id,
                        status=QueueStatus.FAILED,
                        previous_status=previous_status,
                        scheduled_at=item.scheduled_at,
                        published_at=item.published_at,
                    ),
                    workspace_id=item.workspace_id,
                ),
            )

    async def _mark_attempt_failed(
        self,
        attempt: QueuePublishAttempt,
        exc: BaseException,
        *,
        terminal: bool = False,
        ambiguous: bool = False,
        workspace_id: UUID | None = None,
        queue_id: UUID | None = None,
    ) -> QueuePublishAttempt:
        """Persist a failed attempt. QueueItem.status is updated separately when terminal.

        When ``terminal`` is true (retries exhausted or non-retryable error), the
        attempt is marked with ``error_code=dead_letter`` and the caller moves the
        queue item to ``QueueStatus.FAILED``.
        """
        underlying_code = self._error_code_for(exc)
        underlying_message = self._error_message_for(exc)
        if ambiguous:
            error_code = "facebook_ambiguous"
            error_message = f"{underlying_code}: {underlying_message}"
        elif terminal and not isinstance(exc, FacebookPublishError):
            error_code = DEAD_LETTER_ERROR_CODE
            error_message = f"{underlying_code}: {underlying_message}"
        else:
            error_code = underlying_code
            error_message = underlying_message
        event_queue_id = queue_id or attempt.queue_id
        if event_queue_id is None:
            raise RuntimeError("Cannot persist a failed publish attempt without queue_id")
        attempt = await self._persist_attempt_outcome(
            attempt,
            values={
                "status": "ambiguous" if ambiguous else "failed",
                "error_code": error_code,
                "error_message": error_message,
                "provider_chat_id": None,
                "provider_message_id": None,
                "provider_message_ref": None,
            },
        )
        # Persist the failure before the exception propagates and triggers rollback.
        await self.session.commit()
        await _publish_queue_event(
            self.events,
            _build_queue_event(
                QUEUE_ATTEMPT_FAILED,
                event_queue_id,
                QueueAttemptFailedData(
                    queue_id=event_queue_id,
                    attempt_number=attempt.attempt_number,
                    error_code=attempt.error_code or underlying_code,
                    is_terminal=terminal,
                ),
                workspace_id=workspace_id,
            ),
        )
        return attempt

    def _compute_content_hash(
        self,
        *,
        provider: str = "telegram",
        destination_id: str | None = None,
        chat_id: str | None,
        text: str,
        image_url: str | None,
        button: InlineUrlButton | None,
        message_type: str,
        parse_mode: str | None,
    ) -> str:
        payload = {
            "button_text": button.text if button else None,
            "button_url": button.url if button else None,
            "chat_id": chat_id,
            "destination_id": destination_id,
            "image_url": image_url,
            "message_type": message_type,
            "parse_mode": parse_mode,
            "provider": provider,
            "text": text,
        }
        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def _facebook_token(page: FacebookPage) -> str:
        from app.core.config import get_settings
        from app.services.exceptions import ServiceError

        try:
            return FacebookTokenCipher(get_settings().facebook_token_encryption_key).decrypt(
                page.encrypted_access_token
            )
        except Exception as exc:
            raise ServiceError("Facebook credential configuration is unavailable", 503) from exc

    @staticmethod
    def _ensure_facebook_page_can_publish(page: FacebookPage) -> None:
        if not page.is_active:
            raise ValidationError("Facebook Page is inactive")
        if page.validation_status != FacebookPageValidationStatus.VALID:
            raise ValidationError("Facebook Page credentials must be validated before publishing")

    def _error_code_for(self, exc: BaseException) -> str:
        if isinstance(exc, ValidationError):
            return "validation_error"
        if isinstance(exc, ForbiddenError):
            return "forbidden_error"
        if isinstance(exc, ConflictError):
            return "conflict_error"
        if isinstance(exc, TelegramPublishError):
            if exc.http_status == 429 or exc.telegram_error_code == 429:
                return "telegram_429"
            if exc.telegram_error_code is not None:
                return f"telegram_{exc.telegram_error_code}"
            return "transport_error"
        if isinstance(exc, FacebookPublishError):
            if exc.ambiguous:
                return "facebook_ambiguous"
            if exc.http_status is not None:
                return f"facebook_{exc.http_status}"
            return "facebook_publish_error"
        if isinstance(exc, ServiceError):
            return "service_error"
        return "unexpected_error"

    def _is_non_retryable_telegram_error(self, exc: TelegramPublishError) -> bool:
        """True for permanent Telegram client failures that must not be beat-retried."""
        if exc.http_status == 429 or exc.telegram_error_code == 429:
            return False
        if exc.http_status is not None and 400 <= exc.http_status < 500:
            return True
        if isinstance(exc.telegram_error_code, int) and 400 <= exc.telegram_error_code < 500:
            return True
        return False

    def _error_message_for(self, exc: BaseException) -> str:
        if isinstance(exc, ServiceError):
            return exc.message
        return str(exc) or exc.__class__.__name__

    def _ensure_channel_can_publish(self, channel: TelegramChannel) -> None:
        if not channel.is_active:
            raise ValidationError("Telegram channel is inactive")
        if channel.bot_permission_status not in {
            BotPermissionStatus.GRANTED,
            BotPermissionStatus.PARTIAL,
        }:
            raise ForbiddenError("Bot does not have permission to publish to this channel")
        if not channel.can_post_messages:
            raise ForbiddenError("Bot cannot post messages to this channel")

    def _resolve_image_url(self, item: QueueItem) -> str | None:
        if item.image_url:
            return item.image_url
        if item.product:
            return item.product.image_url
        return None

    def _resolve_button(self, item: QueueItem) -> InlineUrlButton | None:
        button_url = resolve_affiliate_cta_url(
            button_url=item.button_url,
            affiliate_url=item.product.affiliate_url if item.product else None,
        )
        if not button_url:
            return None
        button_text = item.button_text or self.DEFAULT_BUTTON_TEXT
        return InlineUrlButton(text=button_text, url=str(button_url))


class QueueService:
    def __init__(
        self,
        session: AsyncSession,
        events: SupportsQueueEventPublish | None = None,
    ) -> None:
        self.session = session
        self.events = events if events is not None else NullEventPublisher()
        self.queue_repo = QueueRepository(session)
        self.attempt_repo = QueuePublishAttemptRepository(session)
        self.channel_repo = ChannelRepository(session)
        self.facebook_page_repo = FacebookPageRepository(session)
        self.product_repo = ProductRepository(session)
        self.settings_repo = WorkspaceSettingsRepository(session)
        self.publishing_service = TelegramPublishingService(session, events=self.events)

    async def create(self, payload: QueueCreate, workspace_id: UUID) -> QueueItem:
        self._validate_status_scheduling(payload.status, payload.scheduled_at)
        if payload.status in PUBLISHABLE_STATUSES:
            # Manual publishable items share the same reservation boundary as
            # automation. This serializes occupancy/product checks without
            # applying the automation daily limit to manual actions.
            await self.queue_repo.acquire_workspace_queue_reservation_lock(
                workspace_id=workspace_id,
            )
            if payload.provider == "telegram":
                destination_id = await self._resolve_create_channel_id(
                    payload.channel_id,
                    workspace_id,
                    payload.status,
                )
            else:
                destination_id = await self._resolve_create_facebook_page_id(
                    payload.facebook_page_id,
                    workspace_id,
                    payload.status,
                )
            if destination_id is not None:
                await self.queue_repo.acquire_destination_capacity_lock(
                    workspace_id=workspace_id,
                    provider=payload.provider,
                    destination_id=destination_id,
                )
        product = await self._load_product(payload.product_id)
        return await self._create_with_product(payload, workspace_id, product)

    async def create_automation_scheduled(
        self,
        payload: QueueCreate,
        workspace_id: UUID,
        *,
        expected_affiliate_url: str,
        timezone_name: str,
        preferred_time_local: time,
        daily_limit: int,
        expected_affiliate_url_fingerprint: str | None = None,
        automation_run_item_id: UUID | None = None,
    ) -> QueueItem:
        """Create one automation-owned scheduled item after final revalidation.

        A destination capacity lock is acquired before the product row is
        locked, then occupancy, product eligibility, and destination state are
        revalidated before slot allocation and insertion. AI generation happens
        outside this method, so no database lock is held while an external
        provider is called.
        """
        if payload.status != QueueStatus.SCHEDULED:
            raise ValidationError("Automation Queue items must be scheduled")
        if payload.product_id is None:
            raise ValidationError("Automation Queue items require a product")
        destination_id = payload.channel_id or payload.facebook_page_id
        if destination_id is None:
            raise ValidationError("Automation Queue items require a destination")

        # Shared lock order: workspace reservation, destination capacity, then
        # product row. Manual publishable Queue mutations use the same workspace
        # boundary, including changes that move an existing item into a reserve.
        await self.queue_repo.acquire_workspace_queue_reservation_lock(
            workspace_id=workspace_id,
        )

        # Hold the destination-capacity lock only for the final revalidation,
        # slot allocation, Queue insert, and the caller's transaction commit.
        # AI generation is completed before this method is called.
        await self.queue_repo.acquire_destination_capacity_lock(
            workspace_id=workspace_id,
            provider=payload.provider,
            destination_id=destination_id,
        )

        product = await self._load_product(payload.product_id)
        if product.status != ProductStatus.ACTIVE:
            raise ValidationError("Product is no longer eligible for automation")
        if not RecommendationService.has_valid_affiliate_url(product.affiliate_url):
            raise ValidationError("Product no longer has a valid affiliate URL")
        if product.affiliate_url != expected_affiliate_url:
            raise ConflictError("Product affiliate URL changed; regenerate before scheduling")
        actual_fingerprint = affiliate_url_fingerprint(product.affiliate_url)
        if (
            expected_affiliate_url_fingerprint is not None
            and actual_fingerprint != expected_affiliate_url_fingerprint
        ):
            raise ConflictError("Product affiliate URL fingerprint changed")

        now = datetime.now(UTC)
        history = await self.queue_repo.product_publishing_history(
            workspace_id,
            [product.id],
            now=now,
            recent_window_start=now - timedelta(days=7),
        )
        if (
            product.id in history.queued_or_scheduled
            or product.id in history.recently_published
            or product.id in history.unresolved_ambiguous
        ):
            raise ConflictError("Product is already reserved or recently published")

        now = datetime.now(UTC)
        candidates = candidate_schedule_slots(
            now_utc=now,
            timezone_name=timezone_name,
            preferred_time_local=preferred_time_local,
            posts_per_day=daily_limit,
        )
        existing = []
        if candidates:
            local_today = now.astimezone(resolve_timezone(timezone_name)).date()
            start_utc, end_utc = local_date_range_utc_bounds(
                local_today,
                max(slot.local_date for slot in candidates),
                timezone_name,
            )
            existing = await self.queue_repo.list_destination_publishing_timestamps(
                workspace_id=workspace_id,
                provider=payload.provider,
                destination_id=destination_id,
                start_utc=start_utc,
                end_utc=end_utc,
            )
        try:
            slot = select_schedule_slots(
                candidates=candidates,
                existing_timestamps=existing,
                timezone_name=timezone_name,
                daily_limit=daily_limit,
                count=1,
            )[0]
        except (SchedulingError, IndexError) as exc:
            raise SchedulingError(
                "No available scheduling slot within the look-ahead window"
            ) from exc

        canonical_payload = payload.model_copy(
            update={
                "scheduled_at": slot.scheduled_at,
                "button_text": payload.button_text or DEFAULT_AFFILIATE_BUTTON_TEXT,
                "button_url": product.affiliate_url,
            }
        )
        return await self._create_with_product(
            canonical_payload,
            workspace_id,
            product,
            automation_owned=True,
            automation_run_item_id=automation_run_item_id,
            affiliate_url_fingerprint=actual_fingerprint,
        )

    async def _create_with_product(
        self,
        payload: QueueCreate,
        workspace_id: UUID,
        product: Product | None,
        *,
        automation_owned: bool = False,
        automation_run_item_id: UUID | None = None,
        affiliate_url_fingerprint: str | None = None,
    ) -> QueueItem:
        channel_id = None
        facebook_page_id = None
        if payload.provider == "telegram":
            channel_id = await self._resolve_create_channel_id(
                payload.channel_id, workspace_id, payload.status
            )
        else:
            facebook_page_id = await self._resolve_create_facebook_page_id(
                payload.facebook_page_id, workspace_id, payload.status
            )
        image_url, button_text, button_url = self._resolve_create_media(payload, product)

        item = QueueItem(
            title=(
                payload.title if payload.title is not None else (product.title if product else None)
            ),
            content=payload.content,
            status=payload.status,
            scheduled_at=payload.scheduled_at,
            provider=payload.provider,
            channel_id=channel_id,
            facebook_page_id=facebook_page_id,
            product_id=payload.product_id,
            workspace_id=workspace_id,
            image_url=image_url,
            button_text=button_text,
            button_url=button_url,
            automation_owned=automation_owned,
            automation_run_item_id=automation_run_item_id,
            affiliate_url_fingerprint=affiliate_url_fingerprint,
        )
        if payload.status == QueueStatus.PUBLISHED:
            item.published_at = datetime.now(UTC)

        return await self.queue_repo.create(item)

    async def get(self, queue_id: UUID, workspace_id: UUID) -> QueueItem:
        item = await self.queue_repo.get_by_id_in_workspace(queue_id, workspace_id)
        if not item:
            raise NotFoundError("Queue item not found")
        return item

    async def get_read(self, queue_id: UUID, workspace_id: UUID) -> QueueRead:
        """Return a queue item with backend-owned attempt summary fields populated."""
        item = await self.get(queue_id, workspace_id)
        return await self._to_queue_read(item)

    async def list_items(
        self,
        workspace_id: UUID,
        *,
        status: QueueStatus | None = None,
        skip: int = 0,
        limit: int = 100,
    ) -> QueueListResponse:
        items, total = await self.queue_repo.list_items(
            workspace_id,
            status=status,
            skip=skip,
            limit=limit,
        )
        # List responses keep attempt summary defaults (None/0) for compatibility and
        # to avoid N+1 lookups; clients use GET /queues/{id}/attempts for history.
        return QueueListResponse(items=items, total=total, skip=skip, limit=limit)

    async def list_publish_attempts(
        self,
        queue_id: UUID,
        workspace_id: UUID,
    ) -> QueuePublishAttemptListResponse:
        await self.get(queue_id, workspace_id)
        attempts = await self.attempt_repo.list_attempts(queue_id)
        return QueuePublishAttemptListResponse(
            queue_id=queue_id,
            items=[QueuePublishAttemptRead.model_validate(attempt) for attempt in attempts],
            total=len(attempts),
        )

    async def _to_queue_read(self, item: QueueItem) -> QueueRead:
        latest = await self.attempt_repo.latest_attempt(item.id)
        last_attempt = (
            QueuePublishAttemptRead.model_validate(latest) if latest is not None else None
        )
        failure_reason = None
        retry_count = 0
        if latest is not None:
            retry_count = latest.attempt_number
            if latest.status in {"failed", "ambiguous"}:
                failure_reason = latest.error_message
        return QueueRead.model_validate(item).model_copy(
            update={
                "last_attempt": last_attempt,
                "failure_reason": failure_reason,
                "retry_count": retry_count,
            }
        )

    async def update(
        self,
        queue_id: UUID,
        payload: QueueUpdate,
        workspace_id: UUID,
    ) -> QueueItem:
        update_data = payload.model_dump(exclude_unset=True)
        reservation_fields = {
            "status",
            "scheduled_at",
            "provider",
            "channel_id",
            "facebook_page_id",
            "product_id",
        }
        if reservation_fields.intersection(update_data):
            # Take the common workspace lock before reading/locking the Queue row
            # so automation cannot observe stale reservation state. Manual
            # edits remain unrestricted by automation's posts_per_day policy.
            await self.queue_repo.acquire_workspace_queue_reservation_lock(
                workspace_id=workspace_id,
            )
            item = await self.queue_repo.get_by_id_in_workspace_for_update(
                queue_id,
                workspace_id,
            )
            if item is None:
                raise NotFoundError("Queue item not found")
        else:
            item = await self.get(queue_id, workspace_id)
        previous_status = item.status

        if "status" in update_data and update_data["status"] == QueueStatus.FAILED:
            raise ValidationError("failed status can only be set by the publisher")

        new_status = update_data.get("status", item.status)
        new_scheduled_at = update_data.get("scheduled_at", item.scheduled_at)
        new_provider = update_data.get("provider", item.provider)

        if "channel_id" in update_data:
            await self._validate_channel(update_data["channel_id"], workspace_id)
        if "facebook_page_id" in update_data:
            await self._validate_facebook_page(update_data["facebook_page_id"], workspace_id)
        if "product_id" in update_data:
            await self._validate_product(update_data["product_id"])

        if new_status == QueueStatus.SCHEDULED and new_scheduled_at is None:
            raise ValidationError("scheduled_at is required when status is scheduled")
        if new_status in PUBLISHABLE_STATUSES:
            if new_provider == "telegram":
                channel_id = update_data.get("channel_id", item.channel_id)
                if channel_id is None:
                    raise ValidationError("Queue item must have a Telegram channel assigned")
            elif new_provider == "facebook":
                page_id = update_data.get("facebook_page_id", item.facebook_page_id)
                if page_id is None:
                    raise ValidationError("Queue item must have a Facebook Page assigned")
                await self._validate_facebook_page(page_id, workspace_id, require_ready=True)
            else:
                raise ValidationError("Unsupported publishing provider")

        if new_status != QueueStatus.FAILED:
            self._validate_status_scheduling(new_status, new_scheduled_at)

        for url_field in ("image_url", "button_url"):
            if url_field in update_data and update_data[url_field] is not None:
                update_data[url_field] = str(update_data[url_field])

        for field, value in update_data.items():
            setattr(item, field, value)
        if item.provider == "telegram":
            item.facebook_page_id = None
        elif item.provider == "facebook":
            item.channel_id = None

        if "status" in update_data:
            if item.status == QueueStatus.SCHEDULED and item.scheduled_at is None:
                item.scheduled_at = new_scheduled_at
            elif item.status != QueueStatus.SCHEDULED and "scheduled_at" not in update_data:
                item.scheduled_at = None

            if item.status == QueueStatus.PUBLISHED:
                item.published_at = datetime.now(UTC)
            elif item.status != QueueStatus.PUBLISHED:
                item.published_at = None
                item.telegram_message_id = None

        updated = await self.queue_repo.update(item)
        if previous_status != updated.status:
            # Commit before emit so the status change is durable (get_db may also
            # commit afterward; an empty follow-up commit is harmless).
            await self.session.commit()
            await _publish_queue_event(
                self.events,
                _build_queue_event(
                    QUEUE_STATUS_CHANGED,
                    updated.id,
                    QueueStatusChangedData(
                        queue_id=updated.id,
                        status=updated.status,
                        previous_status=previous_status,
                        scheduled_at=updated.scheduled_at,
                        published_at=updated.published_at,
                    ),
                    workspace_id=updated.workspace_id,
                ),
            )
        return updated

    async def delete(self, queue_id: UUID, workspace_id: UUID) -> None:
        item = await self.get(queue_id, workspace_id)
        deleted_id = item.id
        deleted_workspace_id = item.workspace_id
        await self.queue_repo.delete(item)
        await self.session.commit()
        await _publish_queue_event(
            self.events,
            _build_queue_event(
                QUEUE_DELETED,
                deleted_id,
                QueueDeletedData(queue_id=deleted_id),
                workspace_id=deleted_workspace_id,
            ),
        )

    async def publish(
        self,
        queue_id: UUID,
        workspace_id: UUID,
        *,
        allow_ambiguous: bool = False,
    ) -> PublishQueueResponse:
        item = await self.get(queue_id, workspace_id)
        if item.provider == "telegram":
            await self._validate_channel(item.channel_id, workspace_id)
        elif item.facebook_page_id is None:
            raise ValidationError("Queue item must have a Facebook Page assigned before publishing")
        # Manual publish has no Celery autoretry, so transport failures are terminal.
        return await self.publishing_service.publish_queue_item(
            queue_id,
            mark_transport_failure_terminal=True,
            allow_ambiguous=allow_ambiguous,
        )

    async def _validate_relations(
        self,
        channel_id: UUID | None,
        product_id: UUID | None,
        workspace_id: UUID,
    ) -> None:
        await self._validate_channel(channel_id, workspace_id)
        await self._validate_product(product_id)

    async def _validate_channel(
        self,
        channel_id: UUID | None,
        workspace_id: UUID,
    ) -> None:
        if channel_id is None:
            return
        channel = await self.channel_repo.get_by_id_in_workspace(channel_id, workspace_id)
        if not channel:
            raise NotFoundError("Channel not found")

    async def _validate_facebook_page(
        self,
        page_id: UUID | None,
        workspace_id: UUID,
        *,
        require_ready: bool = False,
    ) -> None:
        if page_id is None:
            return
        page = await self.facebook_page_repo.get_in_workspace(page_id, workspace_id)
        if not page:
            raise NotFoundError("Facebook Page not found")
        if require_ready and (not page.is_active or page.validation_status.value != "valid"):
            raise ValidationError("Facebook Page must be active and validated before publishing")

    async def _validate_product(self, product_id: UUID | None) -> None:
        if product_id is None:
            return
        product = await self.product_repo.get_by_id(product_id)
        if not product:
            raise NotFoundError("Product not found")

    async def _load_product(self, product_id: UUID | None) -> Product | None:
        if product_id is None:
            return None
        product = await self.product_repo.get_by_id_for_update(product_id)
        if not product:
            raise NotFoundError("Product not found")
        return product

    async def _resolve_create_channel_id(
        self,
        channel_id: UUID | None,
        workspace_id: UUID,
        status: QueueStatus,
    ) -> UUID | None:
        """Resolve the Telegram channel for a new queue item.

        Explicit ``channel_id`` wins. Otherwise the workspace default is used
        when it belongs to this workspace and is active. Publishable statuses
        require a resolvable channel so we never persist an unpublishable item.
        """
        if channel_id is not None:
            channel = await self.channel_repo.get_by_id_in_workspace(channel_id, workspace_id)
            if not channel:
                raise NotFoundError("Channel not found")
            if status in PUBLISHABLE_STATUSES and not channel.is_active:
                raise ValidationError("Telegram channel is inactive")
            return channel.id

        settings = await self.settings_repo.get_by_workspace_id(workspace_id)
        default_id = settings.default_telegram_channel_id if settings is not None else None
        if default_id is None:
            if status in PUBLISHABLE_STATUSES:
                raise ValidationError(
                    "Queue item must have a Telegram channel assigned before it can be queued"
                )
            return None

        channel = await self.channel_repo.get_by_id_in_workspace(default_id, workspace_id)
        if channel is None:
            raise ValidationError("Workspace default Telegram channel is invalid")
        if not channel.is_active:
            raise ValidationError("Workspace default Telegram channel is inactive")
        return channel.id

    async def _resolve_create_facebook_page_id(
        self,
        page_id: UUID | None,
        workspace_id: UUID,
        status: QueueStatus,
    ) -> UUID | None:
        if page_id is None:
            if status in PUBLISHABLE_STATUSES:
                raise ValidationError(
                    "Queue item must have a Facebook Page assigned before it can be queued"
                )
            return None
        await self._validate_facebook_page(
            page_id, workspace_id, require_ready=status in PUBLISHABLE_STATUSES
        )
        return page_id

    def _resolve_create_media(
        self,
        payload: QueueCreate,
        product: Product | None,
    ) -> tuple[str | None, str | None, str | None]:
        image_url = str(payload.image_url) if payload.image_url else None
        if image_url is None and product is not None:
            image_url = product.image_url

        button_url = resolve_affiliate_cta_url(
            button_url=str(payload.button_url) if payload.button_url else None,
            affiliate_url=product.affiliate_url if product is not None else None,
        )
        button_text = payload.button_text
        if button_url and not button_text:
            button_text = DEFAULT_AFFILIATE_BUTTON_TEXT
        if not button_url:
            button_text = None
        return image_url, button_text, button_url

    def _validate_status_scheduling(
        self,
        status: QueueStatus,
        scheduled_at: datetime | None,
    ) -> None:
        if status == QueueStatus.FAILED:
            raise ValidationError("failed status can only be set by the publisher")
        if status == QueueStatus.SCHEDULED:
            if scheduled_at is None:
                raise ValidationError("scheduled_at is required when status is scheduled")
            if scheduled_at.tzinfo is None:
                raise ValidationError("scheduled_at must include timezone information")
