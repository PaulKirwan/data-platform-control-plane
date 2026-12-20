"""Shared test factories for valid control-plane domain documents."""
from __future__ import annotations

import copy
from typing import Any


def valid_trust(**overrides: Any) -> dict[str, Any]:
    trust: dict[str, Any] = {
        "status": "published",
        "discoverability": "catalog",
        "quality": {
            "checks": [
                {
                    "id": "not-null",
                    "description": "key columns are populated",
                    "severity": "error",
                    "threshold": "99%",
                }
            ],
            "quarantineTarget": "quarantine.orders",
            "deploymentGate": "block-deploy",
        },
        "lineage": {
            "mode": "both",
            "sourceSystem": "openlineage",
            "provenanceFields": ["trip_id", "ingested_at"],
        },
        "compatibility": {
            "schemaCompatibility": "backward",
            "deprecationPolicy": "90 days notice and consumer notification",
            "breakingChangeApproval": "project-owner-and-platform-approver",
        },
        "observability": {
            "healthChecks": ["serving-api /health"],
            "freshnessMetric": "pipeline.orders.last_success_timestamp",
            "alertRoute": "platform-alerts",
            "lineageEventStream": "openlineage/orders",
        },
        "support": {
            "contact": "orders-team@example.test",
            "runbook": "docs/runbooks/orders.md",
        },
    }
    return _merge(trust, overrides)


def valid_asset(
    *,
    asset_id: str = "orders-db",
    workspace_id: str = "production",
    **overrides: Any,
) -> dict[str, Any]:
    asset: dict[str, Any] = {
        "id": asset_id,
        "name": "Orders Database",
        "description": "Governed orders database asset",
        "kind": "database",
        "workspaceId": workspace_id,
        "owner": "orders-team",
        "classification": "internal",
        "freshnessSla": "15 minutes",
        "schemaVersion": "1.0.0",
        "contract": "CONTRACT-ORDERS-DB",
        "projectProfile": "viewer",
        "servicePrincipal": "product-orders-runtime",
        "configuration": {
            "catalog": "unity",
            "schema": "orders",
            "table": "orders",
        },
        "links": [],
        "trust": valid_trust(),
    }
    result = _merge(asset, overrides)
    if "configuration" in overrides:
        result["configuration"] = copy.deepcopy(overrides["configuration"])
    return result


def valid_manifest(**overrides: Any) -> dict[str, Any]:
    manifest: dict[str, Any] = {
        "apiVersion": "control-plane.data-platform/v1alpha1",
        "kind": "Project",
        "metadata": {
            "name": "orders-product",
            "owner": "orders-team",
            "description": "Orders product project",
            "labels": {"domain": "retail"},
        },
        "spec": {
            "projectProfile": "viewer",
            "servicePrincipals": [
                {
                    "name": "product-orders-runtime",
                    "purpose": "runtime",
                    "projectProfile": "runtime",
                },
                {
                    "name": "product-orders-deploy",
                    "purpose": "deploy",
                    "projectProfile": "deployer",
                },
            ],
            "workspaces": [
                {
                    "name": "production",
                    "environment": "production",
                    "assets": [
                        valid_asset(
                            asset_id="raw-trips",
                            workspace_id="production",
                            configuration={
                                "catalog": "unity",
                                "schema": "orders",
                                "table": "raw_trips",
                            },
                        ),
                        valid_asset(
                            asset_id="orders-db",
                            workspace_id="production",
                            links=[
                                {
                                    "role": "source",
                                    "targetAssetId": "raw-trips",
                                    "protocol": "iceberg-rest",
                                    "dataClassification": "internal",
                                }
                            ],
                        ),
                    ],
                }
            ],
        },
    }
    return _merge(manifest, overrides)


def _merge(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result

def valid_stream_asset(
    *,
    asset_id: str = "orders-stream",
    workspace_id: str = "production",
    **overrides: Any,
) -> dict[str, Any]:
    asset = valid_asset(asset_id=asset_id, workspace_id=workspace_id)
    asset.update(
        {
            "name": "Orders Stream",
            "description": "Governed orders stream asset",
            "kind": "stream",
            "contract": "CONTRACT-ORDERS-STREAM",
            "configuration": {
                "topic": "orders-events",
                "retention": "7 days",
                "partitions": 6,
                "cleanupPolicy": "delete",
                "schemaSubject": "orders-events-value",
                "schemaCompatibility": "BACKWARD",
            },
        }
    )
    asset = _merge(asset, overrides)
    if "configuration" in overrides:
        asset["configuration"] = copy.deepcopy(overrides["configuration"])
    return asset

def valid_logging_asset(
    *,
    asset_id: str = "orders-logging",
    workspace_id: str = "production",
    **overrides: Any,
) -> dict[str, Any]:
    asset = valid_asset(asset_id=asset_id, workspace_id=workspace_id)
    asset.update(
        {
            "name": "Orders Logging",
            "description": "Governed orders logging asset",
            "kind": "logging",
            "contract": "CONTRACT-ORDERS-LOGGING",
            "configuration": {
                "dataset": "platform.audit",
                "retention": "30 days",
                "redactionPolicy": "standard",
            },
        }
    )
    asset = _merge(asset, overrides)
    if "configuration" in overrides:
        asset["configuration"] = copy.deepcopy(overrides["configuration"])
    return asset

def valid_report_asset(
    *,
    asset_id: str = "orders-report",
    workspace_id: str = "production",
    **overrides: Any,
) -> dict[str, Any]:
    asset = valid_asset(asset_id=asset_id, workspace_id=workspace_id)
    asset.update(
        {
            "name": "Orders Report",
            "description": "Governed orders report asset",
            "kind": "report",
            "contract": "CONTRACT-ORDERS-REPORT",
            "configuration": {
                "semanticModel": "orders",
                "refreshSchedule": "0 6 * * *",
                "format": "dashboard",
            },
        }
    )
    asset = _merge(asset, overrides)
    if "configuration" in overrides:
        asset["configuration"] = copy.deepcopy(overrides["configuration"])
    return asset
