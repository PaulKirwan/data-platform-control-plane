"""Durable control-plane bootstrap: migrations, profile registry, BPMN definitions.

# @arch-id: SYS-CONTROL-PLANE.CNT-API
# @arch-rel: REL-API-DB-01
# @arch-rel: REL-API-WORKFLOW-01

Usage:
    DATABASE_URL=postgresql://... python3 -m control_plane.core.bootstrap

Applies pending PostgreSQL migrations, synchronizes the versioned profile
registry and deploys any bundled BPMN workflow definitions that are not yet
recorded. Workflow deployment retries transient Flowable startup/outage errors
and never prints credentials or tokens.
"""
from __future__ import annotations

import json
import sys
import time
from typing import Any, Callable, Mapping, Sequence

import psycopg
from psycopg.rows import dict_row

from .config import Settings
from .errors import ServiceUnavailableError
from ..identity.oidc import Principal
from ..identity.profiles import ProfileRegistry, load_profile_registry
from ..identity.rbac import Authorizer
from ..observability.audit import (
    AuditRecorder,
    MemoryAuditStore,
    PostgresAuditStore,
)
from ..persistence.migrations import apply_migrations
from ..persistence.repository import PostgresRepository
from ..governance.workflow.bpmn import bundled_workflow_definitions
from ..governance.workflow.flowable import FlowableClient
from ..governance.workflow.service import WorkflowService


def bootstrap_principal() -> Principal:
    return Principal(
        subject="control-plane-bootstrap",
        kind="service_principal",
        display_name="control-plane-bootstrap",
        groups=frozenset({"platform-approvers"}),
        audiences=frozenset({"control-plane"}),
    )


def migrate_database(dsn: str) -> list[str]:
    if not dsn:
        raise ValueError("DATABASE_URL is required")
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        applied = apply_migrations(conn)
        conn.commit()
    return applied


def ensure_bundled_workflows(
    repository: Any,
    workflow_service: WorkflowService,
    principal: Principal,
    *,
    retries: int = 3,
    sleeper: Callable[[float], Any] = time.sleep,
    retry_delay: float = 1.0,
    correlation_id: str = "bootstrap-workflows",
) -> list[dict[str, Any]]:
    existing = {
        str(row.get("processKey"))
        for row in repository.list_workflow_definitions()
        if isinstance(row, Mapping)
    }
    deployed: list[dict[str, Any]] = []
    for process_key, definition in bundled_workflow_definitions().items():
        if process_key in existing:
            continue
        attempt = 0
        while True:
            try:
                deployed.append(
                    workflow_service.deploy_definition(
                        principal,
                        process_key=process_key,
                        resource_name=definition["resourceName"],
                        bpmn_xml=definition["xml"],
                        correlation_id=correlation_id,
                    )
                )
                break
            except ServiceUnavailableError:
                if attempt >= retries:
                    raise
                attempt += 1
                sleeper(retry_delay)
    return deployed


def build_workflow_service(
    repository: Any,
    settings: Settings,
    flowable_client: FlowableClient,
    registry: ProfileRegistry,
) -> WorkflowService:
    audit_store = (
        PostgresAuditStore(settings.database_url)
        if settings.database_url
        else MemoryAuditStore()
    )
    audit = AuditRecorder(
        audit_store,
        service=settings.service_name,
        environment=settings.environment,
    )
    return WorkflowService(
        repository,
        flowable_client,
        audit,
        authorizer=Authorizer(registry),
        service=settings.service_name,
        environment=settings.environment,
    )


def bootstrap(
    settings: Settings,
    *,
    repository: Any | None = None,
    flowable_client: FlowableClient | None = None,
    retries: int = 10,
    retry_delay: float = 2.0,
    sleeper: Callable[[float], Any] = time.sleep,
) -> dict[str, Any]:
    applied: list[str] = []
    if repository is None:
        if not settings.database_url:
            raise ValueError("DATABASE_URL is required")
        applied = migrate_database(settings.database_url)
        repository = PostgresRepository(settings.database_url)
    registry = load_profile_registry(settings.project_profiles_path)
    repository.sync_profile_registry(registry)
    deployed: list[dict[str, Any]] = []
    skipped: list[str] = []
    if flowable_client is None and settings.flowable_process_api_url and settings.flowable_external_api_url:
        flowable_client = FlowableClient(
            process_api_url=settings.flowable_process_api_url,
            external_api_url=settings.flowable_external_api_url,
            username=settings.flowable_username,
            password=settings.flowable_password,
            timeout=settings.flowable_timeout_seconds,
        )
    if flowable_client is not None:
        existing = {
            str(row.get("processKey"))
            for row in repository.list_workflow_definitions()
            if isinstance(row, Mapping)
        }
        skipped = sorted(
            key
            for key in bundled_workflow_definitions()
            if key in existing
        )
        service = build_workflow_service(
            repository, settings, flowable_client, registry
        )
        deployed = ensure_bundled_workflows(
            repository,
            service,
            bootstrap_principal(),
            retries=retries,
            sleeper=sleeper,
            retry_delay=retry_delay,
        )
    return {
        "migrations": applied,
        "profileRegistry": registry.version,
        "workflowsDeployed": [item["processKey"] for item in deployed],
        "workflowsSkipped": skipped,
    }


def main(argv: Sequence[str] | None = None) -> int:
    settings = Settings.from_env()
    if not settings.database_url:
        print("DATABASE_URL is required", file=sys.stderr)
        return 2
    try:
        summary = bootstrap(settings)
    except Exception as exc:  # noqa: BLE001 - CLI reports class without secrets
        print(
            f"BOOTSTRAP-FAILED error={exc.__class__.__name__}",
            file=sys.stderr,
        )
        return 1
    print("BOOTSTRAP-OK " + json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
