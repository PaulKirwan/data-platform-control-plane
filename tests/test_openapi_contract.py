from __future__ import annotations

from pathlib import Path

import yaml

OPENAPI_PATH = Path(__file__).resolve().parents[1] / "contracts" / "control-plane.openapi.yaml"


def test_openapi_contract_covers_stage2_routes_and_webhook_security():
    document = yaml.safe_load(OPENAPI_PATH.read_text(encoding="utf-8"))
    assert document["openapi"] == "3.1.0"
    assert document["info"]["version"] == "1.2.8"
    paths = document["paths"]
    assert "/api/v1/trust/snapshots" in paths
    assert "post" in paths["/api/v1/trust/snapshots"]
    assert "put" in paths["/api/v1/assets/{assetId}"]
    assert "get" in paths["/api/v1/assets/{assetId}"]
    assert "post" in paths["/api/v1/workflows/definitions"]
    assert paths["/api/v1/git/webhooks/{provider}"]["post"]["security"] == []
    assert "post" in paths["/api/v1/auth/oidc/token"]
    assert paths["/api/v1/auth/oidc/token"]["post"]["security"] == []
    assert "delete" in paths["/api/v1/projects/{projectId}"]
    assert "get" in paths["/api/v1/projects/{projectId}/service-principals"]
    assert "post" in paths["/api/v1/projects/{projectId}/service-principals"]
    assert "get" in paths["/api/v1/workspaces/{workspaceId}/deployments"]
    assert "get" in paths["/api/v1/deployments/{deploymentId}/approvals"]
    assert "get" in paths["/api/v1/workflows/instances"]
    assert "get" in paths["/api/v1/workflows/instances/{processInstanceId}"]
    assert "post" in paths["/api/v1/workflows/tasks/{taskId}/claim"]
    assert "post" in paths["/api/v1/workflows/tasks/{taskId}/unclaim"]
    assert "get" in paths["/api/v1/deployment-targets"]
    assert "post" in paths["/api/v1/deployment-targets"]
    assert "post" in paths["/api/v1/deployment-targets/{targetId}/smoke"]
    assert "put" in paths["/api/v1/workspaces/{workspaceId}/target"]
    assert "post" in paths["/api/v1/cross-workspace-links"]
    assert "post" in paths["/api/v1/cross-workspace-links/{requestId}/approve"]
    assert "get" in paths["/ready"]
    assert "get" in paths["/api/v1/operations/status"]
    assert "post" in paths["/api/v1/operations/break-glass"]
    assert "post" in paths["/api/v1/operations/break-glass/{actionId}/close"]
    assert "post" in paths["/api/v1/operations/rotations"]
    assert "post" in paths["/api/v1/operations/drills"]
    assert "get" in paths["/api/v1/projects/{projectId}"]
    assert "put" in paths["/api/v1/projects/{projectId}/repository"]
    assert "post" in paths["/api/v1/projects/{projectId}/proposals"]
    assert "get" in paths["/api/v1/projects/{projectId}/proposals/{proposalId}"]
    assert "post" in paths["/api/v1/projects/{projectId}/versions"]
    assert "post" in paths["/api/v1/projects/{projectId}/promotions"]
    assert "post" in paths["/api/v1/projects/{projectId}/promotions/{promotionId}/approve"]
    assert "post" in paths["/api/v1/projects/{projectId}/promotions/{promotionId}/reject"]
    schemas = document["components"]["schemas"]
    assert {"version", "createdAt", "updatedAt"} <= set(schemas["Project"]["properties"])
    assert {"version", "createdAt", "updatedAt"} <= set(schemas["Workspace"]["properties"])
    assert {"version", "projectId", "provenance", "links", "createdAt", "updatedAt"} <= set(
        schemas["Asset"]["properties"]
    )
    assert "TrustSnapshot" in schemas
    assert "TrustSnapshotCreate" in schemas
    assert "WorkflowDefinition" in schemas
    assert "DeploymentPlan" in schemas
    assert "BpmnDefinitionDeployment" in schemas
    task_props = schemas["WorkflowTask"]["properties"]
    assert {"candidateProfiles", "deploymentId", "workspaceId", "rationaleRequired"} <= set(task_props)
    assert "ref" in schemas["ProjectSync"]["properties"]
    assert "updatedAt" in schemas["ProjectSync"]["properties"]
    assert "put" in paths["/api/v1/projects/{projectId}"]
    assert "get" in paths["/api/v1/workspaces/{workspaceId}/source-connections"]
    assert "post" in paths["/api/v1/workspaces/{workspaceId}/source-connections"]
    assert "post" in paths["/api/v1/source-connections/{connectionId}/validate"]
    assert "post" in paths["/api/v1/source-connections/{connectionId}/discover"]
    assert "get" in paths["/api/v1/workspaces/{workspaceId}/assets/{assetId}/ingestion-runs"]
    assert "post" in paths["/api/v1/workspaces/{workspaceId}/assets/{assetId}/ingestion-runs"]
    assert "layer" in schemas["Asset"]["properties"]
    assert "layer" in schemas["ProductTrustCard"]["properties"]
    assert "quality" in schemas["ProductTrustCard"]["properties"]
    assert {"sourceSystem", "mode"} <= set(schemas["ProductTrustCard"]["properties"]["lineage"]["properties"])
    assert "SourceConnection" in schemas
    assert "IngestionRun" in schemas
    assert "get" in paths["/api/v1/workspaces/{workspaceId}/transformations"]
    assert "post" in paths["/api/v1/workspaces/{workspaceId}/transformations"]
    assert {"TransformationRun", "TransformationRunCreate"} <= set(schemas)
    assert "triggered, running, success, failed" in OPENAPI_PATH.read_text()
    assert "post" in paths["/api/v1/workspaces/{workspaceId}/reports/validate"]
    assert {"ReportValidationRequest", "ReportValidation"} <= set(schemas)
