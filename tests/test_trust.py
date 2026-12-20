from __future__ import annotations

from datetime import datetime, timezone

import pytest

from control_plane.governance.trust import (
    build_trust_card,
    compute_freshness,
    evaluate_deploy_gate,
    evaluate_publish_gate,
    filter_trust_cards,
    parse_freshness_sla,
)
from tests.support import valid_asset, valid_trust


NOW = datetime(2026, 12, 19, 12, 0, tzinfo=timezone.utc)


def snapshot(**overrides):
    data = {
        "id": "snap-1",
        "observedAt": "2026-12-19T11:59:00Z",
        "sourceTimestamp": "2026-12-19T11:59:00Z",
        "sourceSystem": "data-platform",
        "lastSuccessfulRun": "2026-12-19T11:58:00Z",
        "qualityStatus": "passing",
        "healthStatus": "healthy",
        "runtimeUpstream": ["raw-trips"],
        "checks": [{"id": "not-null", "status": "passing"}],
    }
    data.update(overrides)
    return data


def test_parse_freshness_sla_supports_durations_and_daily_schedule():
    assert parse_freshness_sla("15 minutes") == ("duration", 900.0)
    assert parse_freshness_sla("2 hours") == ("duration", 7200.0)
    assert parse_freshness_sla("daily 06:00 UTC") == ("daily", (6, 0))
    assert parse_freshness_sla("sometimes") is None


def test_compute_freshness_is_explicit_for_fresh_stale_and_unknown():
    assert (
        compute_freshness(
            "15 minutes", "2026-12-19T11:55:00Z", now=NOW
        )
        == "fresh"
    )
    assert (
        compute_freshness(
            "15 minutes", "2026-12-19T11:40:00Z", now=NOW
        )
        == "stale"
    )
    assert compute_freshness("15 minutes", None, now=NOW) == "unknown"
    assert compute_freshness("unsupported", "2026-12-19T11:59:00Z", now=NOW) == "unknown"
    # Daily 06:00 UTC: a run at 06:30 today is fresh; yesterday's run is stale.
    assert (
        compute_freshness(
            "daily 06:00 UTC", "2026-12-19T06:30:00Z", now=NOW
        )
        == "fresh"
    )
    assert (
        compute_freshness(
            "daily 06:00 UTC", "2026-12-18T06:30:00Z", now=NOW
        )
        == "stale"
    )


def test_build_trust_card_contains_required_trust_fields():
    asset = valid_asset()
    asset["links"] = [
        {"role": "source", "targetAssetId": "raw-trips"},
        {"role": "destination", "targetAssetId": "orders-report"},
    ]
    card = build_trust_card(
        asset,
        project_id="proj-orders",
        snapshot=snapshot(),
        now=NOW,
        provenance={
            "provider": "github",
            "repository": "org/orders",
            "manifestPath": "control-plane/project.yaml",
            "commitSha": "a" * 40,
            "deploymentId": "dep-1",
        },
    )
    required = {
        "assetId",
        "projectId",
        "workspaceId",
        "name",
        "kind",
        "owner",
        "lifecycleStatus",
        "discoverability",
        "classification",
        "contract",
        "schemaVersion",
        "freshnessSla",
        "freshnessStatus",
        "lastSuccessfulRun",
        "qualityStatus",
        "healthStatus",
        "trustStatus",
        "lineage",
        "provenance",
        "access",
        "compatibility",
    }
    assert required <= set(card)
    assert card["assetId"] == "orders-db"
    assert card["projectId"] == "proj-orders"
    assert card["lifecycleStatus"] == "published"
    assert card["freshnessStatus"] == "fresh"
    assert card["qualityStatus"] == "passing"
    assert card["healthStatus"] == "healthy"
    assert card["trustStatus"] == "trusted"
    assert card["lineage"]["declaredLinks"] == [
        "source:raw-trips",
        "destination:orders-report",
    ]
    assert card["lineage"]["runtimeUpstream"] == ["raw-trips"]
    assert card["lineage"]["provenanceFields"] == ["trip_id", "ingested_at"]
    assert card["provenance"]["commitSha"] == "a" * 40
    assert card["access"] == {
        "projectProfile": "viewer",
        "discoverability": "catalog",
    }
    assert card["compatibility"]["schemaCompatibility"] == "backward"


def test_missing_snapshot_is_explicitly_unverified_and_untrusted():
    card = build_trust_card(
        valid_asset(), project_id="proj-orders", snapshot=None, now=NOW
    )
    assert card["freshnessStatus"] == "unknown"
    assert card["qualityStatus"] == "unknown"
    assert card["healthStatus"] == "unknown"
    assert card["lastSuccessfulRun"] is None
    assert card["trustStatus"] == "untrusted"


def test_draft_degraded_and_failing_statuses_are_explicit():
    draft_asset = valid_asset()
    draft_asset["trust"]["status"] = "draft"
    draft_card = build_trust_card(
        draft_asset, project_id="p", snapshot=snapshot(), now=NOW
    )
    assert draft_card["trustStatus"] == "draft"

    degraded_card = build_trust_card(
        valid_asset(),
        project_id="p",
        snapshot=snapshot(healthStatus="degraded"),
        now=NOW,
    )
    assert degraded_card["healthStatus"] == "degraded"
    assert degraded_card["trustStatus"] == "trusted-with-warnings"

    stale_card = build_trust_card(
        valid_asset(),
        project_id="p",
        snapshot=snapshot(lastSuccessfulRun="2026-12-19T10:00:00Z"),
        now=NOW,
    )
    assert stale_card["freshnessStatus"] == "stale"
    assert stale_card["trustStatus"] == "untrusted"

    failing_card = build_trust_card(
        valid_asset(),
        project_id="p",
        snapshot=snapshot(qualityStatus="failing"),
        now=NOW,
    )
    assert failing_card["qualityStatus"] == "failing"
    assert failing_card["trustStatus"] == "untrusted"


def test_publish_and_deploy_gates_fail_closed_on_missing_evidence():
    asset = valid_asset()
    publish = evaluate_publish_gate(asset, None, now=NOW)
    deploy = evaluate_deploy_gate(asset, None, now=NOW)
    assert publish["allowed"] is False
    assert deploy["allowed"] is False
    assert any("unknown" in reason or "unverified" in reason for reason in publish["reasons"])
    assert any("unknown" in reason or "unverified" in reason for reason in deploy["reasons"])


def test_gates_allow_verified_trust_and_respect_deployment_gate():
    asset = valid_asset()
    good = snapshot()
    assert evaluate_publish_gate(asset, good, now=NOW)["allowed"] is True
    assert evaluate_deploy_gate(asset, good, now=NOW)["allowed"] is True

    stale = snapshot(lastSuccessfulRun="2026-12-19T10:00:00Z")
    assert evaluate_publish_gate(asset, stale, now=NOW)["allowed"] is False
    assert evaluate_deploy_gate(asset, stale, now=NOW)["allowed"] is False

    failing = snapshot(qualityStatus="failing")
    block_deploy_asset = valid_asset()
    block_deploy_asset["trust"]["quality"]["deploymentGate"] = "block-deploy"
    publish_on_block_deploy = evaluate_publish_gate(
        block_deploy_asset, failing, now=NOW
    )
    deploy_on_block_deploy = evaluate_deploy_gate(
        block_deploy_asset, failing, now=NOW
    )
    assert publish_on_block_deploy["allowed"] is True
    assert publish_on_block_deploy["warnings"]
    assert deploy_on_block_deploy["allowed"] is False

    block_publish_asset = valid_asset()
    block_publish_asset["trust"]["quality"]["deploymentGate"] = "block-publish"
    assert evaluate_publish_gate(block_publish_asset, failing, now=NOW)["allowed"] is False
    assert evaluate_deploy_gate(block_publish_asset, failing, now=NOW)["allowed"] is True

    warn_asset = valid_asset()
    warn_asset["trust"]["quality"]["deploymentGate"] = "warn-only"
    assert evaluate_publish_gate(warn_asset, failing, now=NOW)["allowed"] is True
    assert evaluate_deploy_gate(warn_asset, failing, now=NOW)["allowed"] is True


def test_publish_gate_rejects_retired_and_incompatible_products():
    retired = valid_asset(trust=valid_trust(status="retired"))
    assert evaluate_publish_gate(retired, snapshot(), now=NOW)["allowed"] is False
    incompatible = valid_asset()
    incompatible["trust"]["compatibility"]["schemaCompatibility"] = "none"
    assert evaluate_publish_gate(incompatible, snapshot(), now=NOW)["allowed"] is False


def test_filter_trust_cards_supports_query_and_status_filters():
    cards = [
        build_trust_card(valid_asset(), project_id="p1", snapshot=snapshot(), now=NOW),
        build_trust_card(
            valid_asset(
                asset_id="other-db",
                name="Other",
                description="Analytics database asset",
                owner="analytics-team",
                contract="CONTRACT-ANALYTICS-DB",
            ),
            project_id="p2",
            snapshot=snapshot(healthStatus="degraded"),
            now=NOW,
        ),
    ]
    assert [c["assetId"] for c in filter_trust_cards(cards, q="orders")] == ["orders-db"]
    assert [c["assetId"] for c in filter_trust_cards(cards, owner="orders-team")] == [
        "orders-db",
    ]
    assert [
        c["assetId"] for c in filter_trust_cards(cards, health_status="degraded")
    ] == ["other-db"]
    assert filter_trust_cards(cards, lifecycle_status="draft") == []


def test_deploy_and_publish_gates_block_deprecated_retired_and_incompatible_products():
    good = snapshot()
    deprecated = valid_asset()
    deprecated["trust"]["status"] = "deprecated"
    assert evaluate_deploy_gate(deprecated, good, now=NOW)["allowed"] is False
    assert evaluate_publish_gate(deprecated, good, now=NOW)["allowed"] is False

    retired = valid_asset()
    retired["trust"]["status"] = "retired"
    assert evaluate_deploy_gate(retired, good, now=NOW)["allowed"] is False
    assert evaluate_publish_gate(retired, good, now=NOW)["allowed"] is False

    draft_incompatible = valid_asset()
    draft_incompatible["trust"]["status"] = "draft"
    draft_incompatible["trust"]["compatibility"]["schemaCompatibility"] = "none"
    assert evaluate_publish_gate(draft_incompatible, good, now=NOW)["allowed"] is False
    assert evaluate_deploy_gate(draft_incompatible, good, now=NOW)["allowed"] is False
