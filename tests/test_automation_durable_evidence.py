from datetime import UTC, datetime
from uuid import uuid4

from app.models.automation_evidence import AutomationDiscoveryEvidence
from app.models.automation_run import AutomationRunItem
from app.models.queue import QueueItem
from app.services.automation_evidence import affiliate_url_fingerprint


def test_affiliate_url_fingerprint_is_stable_and_non_reversible():
    url = "https://affiliate.example/item?tracking=preserved"
    fingerprint = affiliate_url_fingerprint(url)

    assert fingerprint == affiliate_url_fingerprint(url)
    assert len(fingerprint) == 64
    assert url not in fingerprint


def test_durable_evidence_models_expose_sanitized_stage_fields():
    evidence = AutomationDiscoveryEvidence(
        run_id=uuid4(),
        provider="aliexpress",
        api_method="aliexpress.affiliate.hotproduct.query",
        policy_sort="orders_desc",
        provider_sort="LAST_VOLUME_DESC",
        mode="hot",
        page=1,
        page_size=20,
        http_status=200,
        provider_status=None,
        raw_product_count=2,
        normalized_product_count=2,
        affiliate_eligible_count=1,
        policy_eligible_count=1,
        selected_count=1,
        rejection_counts={"missing_affiliate_url": 1},
        terminal_outcome="eligible_products_available",
        started_at=datetime.now(UTC),
    )
    run_item = AutomationRunItem(
        run_id=uuid4(),
        product_id=uuid4(),
        selection_rank=1,
        external_product_id="external-1",
        selection_policy="deterministic_recommendation_rank",
        selection_metrics={"recommendation_score": "0.9"},
        affiliate_url_fingerprint=affiliate_url_fingerprint("https://a.example/1"),
        affiliate_url_continuity_status="generated_match",
    )
    queue_item = QueueItem(
        content="synthetic",
        workspace_id=uuid4(),
        automation_owned=True,
        automation_run_item_id=run_item.id,
        affiliate_url_fingerprint=run_item.affiliate_url_fingerprint,
    )

    assert evidence.http_status == 200
    assert evidence.provider_status is None
    assert evidence.rejection_counts == {"missing_affiliate_url": 1}
    assert run_item.affiliate_url_continuity_status == "generated_match"
    assert queue_item.automation_run_item_id == run_item.id
