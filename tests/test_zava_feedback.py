from __future__ import annotations

from typing import Any, Mapping

import pytest

from control_plane.secrets.broker import validate_secret_reference
from tests.support import valid_asset, valid_pipeline_asset
from tests.test_api_stage2 import auth, make_client


class FakeSourceProbe:
    def __init__(self, *, tables: list[dict[str, str]] | None = None) -> None:
        self.tables = tables or [
            {"schema": "retail", "table": "customers"},
            {"schema": "retail", "table": "orders"},
        ]
        self.validated: list[dict[str, Any]] = []
        self.error: Exception | None = None

    def validate(self, connection: Mapping[str, Any]) -> None:
        self.validated.append(dict(connection))
        if self.error is not None:
            raise self.error

    def discover_tables(self, connection: Mapping[str, Any]) -> list[dict[str, str]]:
        if self.error is not None:
            raise self.error
        return list(self.tables)


class FakeIngestionRunner:
    def __init__(self, run_id: str = "dagster-run-1") -> None:
        self.run_id = run_id
        self.jobs: list[str] = []
        self.error: Exception | None = None
        self.statuses: dict[str, str | None] = {}
        self.status_error: Exception | None = None

    def trigger(self, job: str) -> str:
        self.jobs.append(job)
        if self.error is not None:
            raise self.error
        return self.run_id

    def run_status(self, run_id: str) -> str | None:
        if self.status_error is not None:
            raise self.status_error
        return self.statuses.get(run_id)


def _tokens(token_factory):
    return {
        "builder": token_factory(subject="alice", kind="user", groups=["product-builders"]),
        "viewer": token_factory(subject="vic", kind="user", groups=["platform-viewers"]),
        "deployer": token_factory(subject="bob", kind="user", groups=["product-deployers"]),
        "admin": token_factory(subject="admin", kind="user", groups=["platform-admins"]),
    }


def test_project_description_profile_update_and_cross_profile_visibility(
    jwks, repo, token_factory
):
    tokens = _tokens(token_factory)
    client, store = make_client(jwks, repo)

    created = client.post(
        "/api/v1/projects",
        headers=auth(tokens["builder"]),
        json={
            "name": "zava-retail-analytics",
            "owner": "zava-analytics",
            "description": "Retail analytics platform for Zava DIY.",
            "projectProfile": "builder",
        },
    )
    assert created.status_code == 201, created.text
    project = created.json()
    assert project["description"] == "Retail analytics platform for Zava DIY."
    assert project["projectProfile"] == "builder"
    # Builder-only project visibility hides the project from viewer/deployer.
    assert client.get("/api/v1/projects", headers=auth(tokens["viewer"])).json() == []
    assert client.get("/api/v1/projects", headers=auth(tokens["deployer"])).json() == []
    assert client.put(
        f"/api/v1/projects/{project['id']}",
        headers=auth(tokens["viewer"]),
        json={"name": project["name"], "owner": project["owner"], "projectProfile": "viewer"},
    ).status_code == 403

    updated = client.put(
        f"/api/v1/projects/{project['id']}",
        headers=auth(tokens["builder"]),
        json={
            "name": project["name"],
            "owner": "zava-analytics",
            "description": "Retail analytics platform — shared product team.",
            "projectProfile": "viewer",
        },
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["description"] == "Retail analytics platform — shared product team."
    assert body["projectProfile"] == "viewer"
    assert body["version"] == project["version"] + 1
    assert [p["id"] for p in client.get("/api/v1/projects", headers=auth(tokens["viewer"])).json()] == [
        project["id"]
    ]
    assert [p["id"] for p in client.get("/api/v1/projects", headers=auth(tokens["deployer"])).json()] == [
        project["id"]
    ]
    event = [e for e in store.list_recent() if e["action"] == "project.updated"][-1]
    assert event["resource"] == {"type": "project", "id": project["id"]}
    assert event["metadata"]["projectProfile"] == "viewer"


def test_asset_layer_source_ref_persisted_and_trust_card_exposes_declarations(
    jwks, repo, token_factory
):
    tokens = _tokens(token_factory)
    client, _store = make_client(jwks, repo)
    project = client.post(
        "/api/v1/projects",
        headers=auth(tokens["builder"]),
        json={"name": "zava-assets", "owner": "zava", "projectProfile": "viewer"},
    ).json()
    workspace = client.post(
        f"/api/v1/projects/{project['id']}/workspaces",
        headers=auth(tokens["builder"]),
        json={"name": "dev", "environment": "development", "logicalIsolation": True},
    ).json()
    asset = valid_asset(
        asset_id="zava-bronze",
        workspace_id=workspace["id"],
        layer="bronze",
        description="Zava Bronze lakehouse",
        trust={
            "status": "draft",
            "discoverability": "catalog",
            "quality": {
                "checks": [
                    {
                        "id": "not-null",
                        "description": "keys populated",
                        "severity": "error",
                    }
                ],
                "quarantineTarget": "platform.quarantine.zava_bronze",
                "deploymentGate": "block-deploy",
            },
            "lineage": {"mode": "declared-links", "sourceSystem": "zava-postgres"},
            "compatibility": {
                "schemaCompatibility": "backward",
                "deprecationPolicy": "90 days notice",
                "breakingChangeApproval": "project-owner",
            },
            "observability": {
                "healthChecks": ["serving-api /health"],
                "freshnessMetric": "zava.bronze.last_success",
                "alertRoute": "platform-alerts",
            },
            "support": {
                "contact": "zava-analytics@example.test",
                "runbook": "docs/runbooks/zava.md",
            },
        },
        configuration={
            "catalog": "platform",
            "schema": "zava_bronze",
            "table": "raw",
            "format": "iceberg",
            "connection_ref": "secret://control-plane/zava/postgres",
        },
    )
    created = client.post(
        f"/api/v1/workspaces/{workspace['id']}/assets",
        headers=auth(tokens["builder"]),
        json=asset,
    )
    assert created.status_code == 201, created.text
    record = created.json()
    assert record["layer"] == "bronze"
    assert record["configuration"]["connection_ref"] == "secret://control-plane/zava/postgres"
    assert record["trust"]["lineage"]["sourceSystem"] == "zava-postgres"

    card = client.get("/api/v1/catalog/assets/zava-bronze", headers=auth(tokens["viewer"]))
    assert card.status_code == 200, card.text
    card_body = card.json()
    assert card_body["layer"] == "bronze"
    assert card_body["lineage"]["sourceSystem"] == "zava-postgres"
    assert card_body["quality"]["deploymentGate"] == "block-deploy"

    bad_layer = valid_asset(asset_id="bad-layer", workspace_id=workspace["id"], layer="platinum")
    rejected = client.post(
        f"/api/v1/workspaces/{workspace['id']}/assets",
        headers=auth(tokens["builder"]),
        json=bad_layer,
    )
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "contract_validation_failed"

    bad_ref = valid_asset(
        asset_id="plain-ref",
        workspace_id=workspace["id"],
        configuration={
            "catalog": "platform",
            "schema": "zava_bronze",
            "table": "raw",
            "connection_ref": "postgres://user:password@host/db",
        },
    )
    rejected_ref = client.post(
        f"/api/v1/workspaces/{workspace['id']}/assets",
        headers=auth(tokens["builder"]),
        json=bad_ref,
    )
    assert rejected_ref.status_code == 422
    assert rejected_ref.json()["error"]["code"] == "contract_validation_failed"


def test_asset_update_rejects_server_fields_and_accepts_clean_link_update(
    jwks, repo, token_factory
):
    tokens = _tokens(token_factory)
    client, _store = make_client(jwks, repo)
    project = client.post(
        "/api/v1/projects",
        headers=auth(tokens["builder"]),
        json={"name": "zava-links", "owner": "zava", "projectProfile": "viewer"},
    ).json()
    workspace = client.post(
        f"/api/v1/projects/{project['id']}/workspaces",
        headers=auth(tokens["builder"]),
        json={"name": "dev", "environment": "development", "logicalIsolation": True},
    ).json()
    bronze = valid_asset(asset_id="zava-bronze", workspace_id=workspace["id"])
    silver = valid_asset(
        asset_id="zava-silver",
        workspace_id=workspace["id"],
        configuration={"catalog": "platform", "schema": "zava_silver", "table": "layer"},
    )
    for item in (bronze, silver):
        assert (
            client.post(
                f"/api/v1/workspaces/{workspace['id']}/assets",
                headers=auth(tokens["builder"]),
                json=item,
            ).status_code
            == 201
        )
    fetched = client.get(
        f"/api/v1/workspaces/{workspace['id']}/assets", headers=auth(tokens["builder"])
    ).json()
    silver_record = next(item for item in fetched if item["id"] == "zava-silver")
    dirty = dict(silver_record)
    dirty["links"] = [
        {
            "role": "source",
            "targetAssetId": "zava-bronze",
            "protocol": "iceberg-rest",
            "dataClassification": "internal",
        }
    ]
    assert (
        client.put(
            "/api/v1/assets/zava-silver",
            headers={**auth(tokens["builder"]), "If-Match": f'"{silver_record["version"]}"'},
            json=dirty,
        ).status_code
        == 422
    )
    clean = {
        key: silver_record[key]
        for key in (
            "id",
            "name",
            "description",
            "kind",
            "workspaceId",
            "owner",
            "classification",
            "freshnessSla",
            "schemaVersion",
            "contract",
            "projectProfile",
            "servicePrincipal",
            "configuration",
            "trust",
        )
        if key in silver_record
    }
    clean["links"] = dirty["links"]
    updated = client.put(
        "/api/v1/assets/zava-silver",
        headers={**auth(tokens["builder"]), "If-Match": f'"{silver_record["version"]}"'},
        json=clean,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["links"][0]["targetAssetId"] == "zava-bronze"


def test_source_connection_secret_ref_validation_discovery_and_fail_closed(
    jwks, repo, token_factory
):
    tokens = _tokens(token_factory)
    probe = FakeSourceProbe()
    client, store = make_client(jwks, repo, source_probe=probe)
    project = client.post(
        "/api/v1/projects",
        headers=auth(tokens["builder"]),
        json={"name": "zava-source", "owner": "zava", "projectProfile": "viewer"},
    ).json()
    workspace = client.post(
        f"/api/v1/projects/{project['id']}/workspaces",
        headers=auth(tokens["builder"]),
        json={"name": "dev", "environment": "development", "logicalIsolation": True},
    ).json()
    payload = {
        "name": "zava-postgres",
        "engine": "postgresql",
        "host": "127.0.0.1",
        "port": 15433,
        "database": "zava",
        "schema": "retail",
        "username": "postgres",
        "secretRef": "secret://control-plane/zava/postgres",
    }
    assert client.post(
        f"/api/v1/workspaces/{workspace['id']}/source-connections",
        json=payload,
    ).status_code == 401
    assert client.post(
        f"/api/v1/workspaces/{workspace['id']}/source-connections",
        headers=auth(tokens["viewer"]),
        json=payload,
    ).status_code == 403
    bad = {**payload, "secretRef": "postgres://user:password@host/db"}
    rejected = client.post(
        f"/api/v1/workspaces/{workspace['id']}/source-connections",
        headers=auth(tokens["builder"]),
        json=bad,
    )
    assert rejected.status_code == 422
    created = client.post(
        f"/api/v1/workspaces/{workspace['id']}/source-connections",
        headers=auth(tokens["builder"]),
        json=payload,
    )
    assert created.status_code == 201, created.text
    connection = created.json()
    assert connection["status"] == "unvalidated"
    assert connection["discoveredTables"] == []
    assert connection["secretRef"] == "secret://control-plane/zava/postgres"
    assert client.get(
        f"/api/v1/workspaces/{workspace['id']}/source-connections",
        headers=auth(tokens["viewer"]),
    ).status_code == 200

    validated = client.post(
        f"/api/v1/source-connections/{connection['id']}/validate",
        headers=auth(tokens["builder"]),
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["status"] == "validated"
    assert validated.json()["validatedAt"]
    assert probe.validated and probe.validated[0]["name"] == "zava-postgres"

    discovered = client.post(
        f"/api/v1/source-connections/{connection['id']}/discover",
        headers=auth(tokens["builder"]),
    )
    assert discovered.status_code == 200, discovered.text
    assert [item["table"] for item in discovered.json()["discoveredTables"]] == [
        "customers",
        "orders",
    ]
    actions = [e["action"] for e in store.list_recent()]
    assert "source_connection.created" in actions
    assert "source_connection.validated" in actions
    assert "source_connection.tables_discovered" in actions

    probe.error = RuntimeError("password=hunter2 connection refused")
    failed = client.post(
        f"/api/v1/source-connections/{connection['id']}/validate",
        headers=auth(tokens["builder"]),
    )
    assert failed.status_code == 422
    assert failed.json()["error"]["code"] == "source_connection_invalid"
    assert "hunter2" not in failed.text
    assert all("hunter2" not in str(event) for event in store.list_recent())
    listed = client.get(
        f"/api/v1/workspaces/{workspace['id']}/source-connections",
        headers=auth(tokens["viewer"]),
    ).json()
    assert listed[0]["status"] == "failed"
    assert "hunter2" not in str(listed)


def test_pipeline_ingestion_run_trigger_rbac_failure_and_history(
    jwks, repo, token_factory
):
    tokens = _tokens(token_factory)
    runner = FakeIngestionRunner()
    client, store = make_client(jwks, repo, ingestion_runner=runner)
    project = client.post(
        "/api/v1/projects",
        headers=auth(tokens["builder"]),
        json={"name": "zava-ingest", "owner": "zava", "projectProfile": "viewer"},
    ).json()
    workspace = client.post(
        f"/api/v1/projects/{project['id']}/workspaces",
        headers=auth(tokens["builder"]),
        json={"name": "dev", "environment": "development", "logicalIsolation": True},
    ).json()
    pipeline = valid_pipeline_asset(
        asset_id="zava-ingestion",
        workspace_id=workspace["id"],
        configuration={
            "orchestrator": "dagster",
            "job": "reconcile_job",
            "schedule": "0 6 * * *",
            "engine": "spark",
            "inputs": ["platform.zava_bronze.raw"],
            "outputs": ["platform.zava_silver.raw"],
        },
    )
    database = valid_asset(asset_id="zava-bronze", workspace_id=workspace["id"])
    for item in (pipeline, database):
        assert (
            client.post(
                f"/api/v1/workspaces/{workspace['id']}/assets",
                headers=auth(tokens["builder"]),
                json=item,
            ).status_code
            == 201
        )
    url = f"/api/v1/workspaces/{workspace['id']}/assets/zava-ingestion/ingestion-runs"
    assert client.post(url, json={}).status_code == 401
    assert client.post(url, headers=auth(tokens["viewer"]), json={}).status_code == 403
    not_pipeline = f"/api/v1/workspaces/{workspace['id']}/assets/zava-bronze/ingestion-runs"
    invalid = client.post(
        not_pipeline, headers=auth(tokens["builder"]), json={"rationale": "load"}
    )
    assert invalid.status_code == 422
    triggered = client.post(
        url,
        headers=auth(tokens["builder"]),
        json={"rationale": "Ingest Zava source tables into Bronze"},
    )
    assert triggered.status_code == 201, triggered.text
    run = triggered.json()
    assert run["assetId"] == "zava-ingestion"
    assert run["job"] == "reconcile_job"
    assert run["dagsterRunId"] == "dagster-run-1"
    assert run["status"] == "triggered"
    assert run["triggeredBy"] == "alice"
    assert runner.jobs == ["reconcile_job"]
    history = client.get(url, headers=auth(tokens["viewer"]))
    assert history.status_code == 200
    assert [item["id"] for item in history.json()] == [run["id"]]
    actions = [e["action"] for e in store.list_recent()]
    assert "ingestion.run_triggered" in actions

    runner.error = RuntimeError("dagster unavailable token=topsecret")
    failed = client.post(
        url, headers=auth(tokens["builder"]), json={"rationale": "retry"}
    )
    assert failed.status_code == 502
    assert failed.json()["error"]["code"] == "ingestion_trigger_failed"
    assert "topsecret" not in failed.text
    failed_runs = [item for item in client.get(url, headers=auth(tokens["viewer"])).json() if item["status"] == "failed"]
    assert len(failed_runs) == 1
    assert all("topsecret" not in str(event) for event in store.list_recent())


def test_secret_reference_validation_rejects_unsafe_paths():
    assert validate_secret_reference("secret://control-plane/zava/postgres") == (
        "secret://control-plane/zava/postgres"
    )
    from control_plane.core.errors import ValidationError

    for bad in ("plain", "secret://../escape", "secret://", "secret://./x", "secret://a/../b"):
        with pytest.raises(ValidationError):
            validate_secret_reference(bad)


def test_http_dagster_runner_discovers_job_and_launches_run():
    import json

    import httpx

    from control_plane.core.errors import DomainError
    from control_plane.delivery.platform.ingestion import HttpDagsterIngestionRunner

    calls: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        calls.append(payload)
        if "repositoriesOrError" in payload["query"]:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "repositoriesOrError": {
                            "__typename": "RepositoryConnection",
                            "nodes": [
                                {
                                    "name": "__repository__",
                                    "location": {"name": "definitions.py"},
                                    "jobs": [{"name": "reconcile_job"}],
                                }
                            ],
                        }
                    }
                },
            )
        assert payload["variables"]["executionParams"]["selector"] == {
            "repositoryLocationName": "definitions.py",
            "repositoryName": "__repository__",
            "pipelineName": "reconcile_job",
        }
        return httpx.Response(
            200,
            json={
                "data": {
                    "launchRun": {
                        "__typename": "LaunchRunSuccess",
                        "run": {"runId": "run-abc-123"},
                    }
                }
            },
        )

    runner = HttpDagsterIngestionRunner(
        base_url="http://dagster.test/graphql",
        transport=httpx.MockTransport(handler),
    )
    assert runner.trigger("reconcile_job") == "run-abc-123"
    assert len(calls) == 2

    def missing_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": {
                    "repositoriesOrError": {
                        "__typename": "RepositoryConnection",
                        "nodes": [
                            {
                                "name": "__repository__",
                                "location": {"name": "definitions.py"},
                                "jobs": [{"name": "other_job"}],
                            }
                        ],
                    }
                }
            },
        )

    missing_runner = HttpDagsterIngestionRunner(
        base_url="http://dagster.test/graphql",
        transport=httpx.MockTransport(missing_handler),
    )
    with pytest.raises(DomainError) as exc:
        missing_runner.trigger("reconcile_job")
    assert exc.value.status_code == 422
    assert exc.value.code == "pipeline_job_not_found"

def test_transformation_runs_trigger_rbac_failure_and_history(
    jwks, repo, token_factory
):
    tokens = _tokens(token_factory)
    runner = FakeIngestionRunner(run_id="dagster-transform-run-1")
    client, store = make_client(jwks, repo, ingestion_runner=runner)
    project = client.post(
        "/api/v1/projects",
        headers=auth(tokens["builder"]),
        json={"name": "zava-transform", "owner": "zava", "projectProfile": "viewer"},
    ).json()
    workspace = client.post(
        f"/api/v1/projects/{project['id']}/workspaces",
        headers=auth(tokens["builder"]),
        json={"name": "dev", "environment": "development", "logicalIsolation": True},
    ).json()
    url = f"/api/v1/workspaces/{workspace['id']}/transformations"
    assert client.get(url).status_code == 401
    assert client.get(url, headers=auth(tokens["viewer"])).status_code == 200
    invalid = client.post(
        url, headers=auth(tokens["builder"]), json={"target": "bronze"}
    )
    assert invalid.status_code == 422
    denied = client.post(
        url, headers=auth(tokens["viewer"]), json={"target": "silver"}
    )
    assert denied.status_code == 403

    triggered = client.post(
        url,
        headers=auth(tokens["builder"]),
        json={"target": "silver", "rationale": "Build Silver"},
    )
    assert triggered.status_code == 201, triggered.text
    run = triggered.json()
    assert run["target"] == "silver"
    assert run["job"] == "zava_silver_transformation"
    assert run["dagsterRunId"] == "dagster-transform-run-1"
    assert run["status"] == "triggered"
    assert run["triggeredBy"] == "alice"
    assert runner.jobs == ["zava_silver_transformation"]
    gold = client.post(
        url,
        headers=auth(tokens["builder"]),
        json={"target": "gold", "rationale": "Build Gold"},
    )
    assert gold.status_code == 201, gold.text
    assert gold.json()["job"] == "zava_gold_transformation"
    history = client.get(url, headers=auth(tokens["viewer"]))
    assert history.status_code == 200
    assert [(item["target"], item["status"]) for item in history.json()] == [
        ("gold", "triggered"),
        ("silver", "triggered"),
    ]
    actions = [e["action"] for e in store.list_recent()]
    assert "transformation.run_triggered" in actions

    runner.error = RuntimeError("dagster unavailable token=topsecret")
    failed = client.post(
        url,
        headers=auth(tokens["builder"]),
        json={"target": "gold", "rationale": "Retry Gold"},
    )
    assert failed.status_code == 502
    assert failed.json()["error"]["code"] == "transformation_trigger_failed"
    assert "topsecret" not in failed.text
    listed = client.get(url, headers=auth(tokens["viewer"])).json()
    assert listed[0]["status"] == "failed"
    assert "topsecret" not in str(listed)
    assert all("topsecret" not in str(event) for event in store.list_recent())


def test_report_definition_validation_endpoint_rbac_gold_guard_and_preview(
    jwks, repo, token_factory
):
    tokens = _tokens(token_factory)
    client, store = make_client(jwks, repo)
    project = client.post(
        "/api/v1/projects",
        headers=auth(tokens["builder"]),
        json={"name": "zava-reports", "owner": "zava", "projectProfile": "viewer"},
    ).json()
    workspace = client.post(
        f"/api/v1/projects/{project['id']}/workspaces",
        headers=auth(tokens["builder"]),
        json={"name": "dev", "environment": "development", "logicalIsolation": True},
    ).json()
    url = f"/api/v1/workspaces/{workspace['id']}/reports/validate"
    assert client.post(url, json={"configuration": {}}).status_code == 401
    assert (
        client.post(
            url,
            headers=auth(tokens["viewer"]),
            json={"configuration": {}},
        ).status_code
        == 403
    )
    payload = {
        "name": "Zava Executive Sales",
        "configuration": {
            "semanticModel": "zava_sales",
            "dataset": "platform.zava_gold.fact_sales",
            "refreshSchedule": "0 6 * * *",
            "format": "dashboard",
            "audience": "executives",
            "metrics": ["net_sales", "gross_profit"],
            "dimensions": ["store_name"],
            "filters": ["store=West", "category"],
            "panels": [
                {"title": "Net sales", "visual": "stat", "metric": "net_sales"},
                {
                    "title": "Sales by store",
                    "visual": "bar",
                    "metric": "net_sales",
                    "dimension": "store_name",
                },
            ],
        },
    }
    validated = client.post(url, headers=auth(tokens["builder"]), json=payload)
    assert validated.status_code == 200, validated.text
    body = validated.json()
    assert body["valid"] is True
    assert body["format"] == "dashboard"
    assert body["dataset"] == "platform.zava_gold.fact_sales"
    assert body["panelCount"] == 2
    assert len(body["queryPreview"]) == 2
    assert "MEASURE(zava_sales.net_sales)" in body["queryPreview"][0]["query"]
    assert "transformation" not in validated.text.lower()
    actions = [event["action"] for event in store.list_recent()]
    assert "report.definition_validated" in actions

    bronze = {
        **payload,
        "configuration": {
            **payload["configuration"],
            "dataset": "platform.zava_bronze.orders",
        },
    }
    rejected = client.post(url, headers=auth(tokens["builder"]), json=bronze)
    assert rejected.status_code == 422
    assert rejected.json()["error"]["code"] == "validation_error"
    assert "gold" in rejected.text.lower()

    missing = client.post(
        url,
        headers=auth(tokens["builder"]),
        json={"configuration": {"refreshSchedule": "0 6 * * *"}},
    )
    assert missing.status_code == 422
    assert "semanticModel" in missing.text


def test_run_history_reconciles_dagster_status_and_fails_open(
    jwks, repo, token_factory
):
    tokens = _tokens(token_factory)
    runner = FakeIngestionRunner(run_id="dagster-ing-run-1")
    client, store = make_client(jwks, repo, ingestion_runner=runner)
    project = client.post(
        "/api/v1/projects",
        headers=auth(tokens["builder"]),
        json={"name": "zava-run-status", "owner": "zava", "projectProfile": "viewer"},
    ).json()
    workspace = client.post(
        f"/api/v1/projects/{project['id']}/workspaces",
        headers=auth(tokens["builder"]),
        json={"name": "dev", "environment": "development", "logicalIsolation": True},
    ).json()
    workspace_id = workspace["id"]
    pipeline = valid_pipeline_asset(
        asset_id="zava-pipeline", workspace_id=workspace_id
    )
    assert (
        client.post(
            f"/api/v1/workspaces/{workspace_id}/assets",
            headers=auth(tokens["builder"]),
            json=pipeline,
        ).status_code
        == 201
    )
    ingest_url = (
        f"/api/v1/workspaces/{workspace_id}/assets/zava-pipeline/ingestion-runs"
    )
    assert (
        client.post(
            ingest_url,
            headers=auth(tokens["builder"]),
            json={"rationale": "Load Bronze"},
        ).status_code
        == 201
    )
    runner.statuses["dagster-ing-run-1"] = "success"
    listed = client.get(ingest_url, headers=auth(tokens["viewer"]))
    assert listed.status_code == 200, listed.text
    assert listed.json()[0]["status"] == "success"
    persisted = repo.list_ingestion_runs(workspace_id, "zava-pipeline")[0]
    assert persisted["status"] == "success"
    version_after_success = persisted["version"]
    assert client.get(ingest_url, headers=auth(tokens["viewer"])).json()[0]["version"] == version_after_success

    runner.statuses["dagster-ing-run-1"] = "failed"
    assert (
        client.post(
            ingest_url,
            headers=auth(tokens["builder"]),
            json={"rationale": "Retry Bronze"},
        ).status_code
        == 201
    )
    failed = client.get(ingest_url, headers=auth(tokens["viewer"]))
    assert failed.status_code == 200, failed.text
    assert failed.json()[0]["status"] == "failed"
    assert failed.json()[0]["error"] == "Dagster run failed"
    assert "dagster-ing-run-1" not in failed.json()[0]["error"]

    runner.status_error = RuntimeError("dagster unavailable token=topsecret")
    still = client.get(ingest_url, headers=auth(tokens["viewer"]))
    assert still.status_code == 200
    assert still.json()[0]["status"] == "failed"
    assert "topsecret" not in still.text
    assert all("topsecret" not in str(event) for event in store.list_recent())

    transform_runner = FakeIngestionRunner(run_id="dagster-trf-run-1")
    transform_client, _store = make_client(
        jwks, repo, ingestion_runner=transform_runner
    )
    trf_url = f"/api/v1/workspaces/{workspace_id}/transformations"
    assert (
        transform_client.post(
            trf_url,
            headers=auth(tokens["builder"]),
            json={"target": "gold", "rationale": "Build Gold"},
        ).status_code
        == 201
    )
    transform_runner.statuses["dagster-trf-run-1"] = "running"
    running = transform_client.get(trf_url, headers=auth(tokens["viewer"]))
    assert running.json()[0]["status"] == "running"
    transform_runner.statuses["dagster-trf-run-1"] = "success"
    assert (
        transform_client.get(trf_url, headers=auth(tokens["viewer"])).json()[0][
            "status"
        ]
        == "success"
    )


def test_http_dagster_runner_queries_and_normalizes_run_status():
    import json

    import httpx

    from control_plane.delivery.platform.ingestion import HttpDagsterIngestionRunner

    queries: list[dict[str, Any]] = []
    dagster_status = {"value": "SUCCESS"}

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode("utf-8"))
        queries.append(payload)
        if "runOrError" in payload["query"]:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "runOrError": {
                            "__typename": "Run",
                            "runId": payload["variables"]["runId"],
                            "status": dagster_status["value"],
                        }
                    }
                },
            )
        return httpx.Response(200, json={"errors": [{"message": "unexpected"}]})

    runner = HttpDagsterIngestionRunner(
        base_url="http://dagster.test/graphql",
        transport=httpx.MockTransport(handler),
    )
    assert runner.run_status("run-abc-123") == "success"
    assert queries[0]["variables"] == {"runId": "run-abc-123"}
    dagster_status["value"] = "STARTED"
    assert runner.run_status("run-abc-123") == "running"
    dagster_status["value"] = "FAILURE"
    assert runner.run_status("run-abc-123") == "failed"
    dagster_status["value"] = "CANCELED"
    assert runner.run_status("run-abc-123") == "failed"
    dagster_status["value"] = "QUEUED"
    assert runner.run_status("run-abc-123") == "triggered"
