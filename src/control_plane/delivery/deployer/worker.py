# @arch-rel: REL-DEPLOYER-DEPLOYER-01
"""Deployer worker loop processing durable jobs and Flowable external tasks.

# @arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-JOBS
# @arch-rel: REL-DEPLOYER-DB-01, REL-DEPLOYER-DEPLOYER-01

The worker claims PostgreSQL deployment jobs with leases, runs plan/apply/
rollback through the DeploymentEngine and completes Flowable deployment-apply
external tasks via the same engine. It never logs credentials or tokens.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any, Sequence

from ... import __version__
from ...core.config import Settings
from ...identity.oidc import Principal
from ...identity.profiles import load_profile_registry
from ...identity.rbac import Authorizer
from ...observability.audit import (
    AuditRecorder,
    MemoryAuditStore,
    PostgresAuditStore,
)
from ...observability.telemetry import OTLPEmitter
from ...persistence.repository import PostgresRepository
from ...governance.workflow.flowable import FlowableClient
from ...governance.workflow.service import WorkflowService
from .adapters.database import UnityCatalogAdapter
from .adapters.agent_tool import AgentToolAdapter
from .adapters.component import ComponentAdapter
from .adapters.logging import LoggingGrafanaAdapter
from .adapters.pipeline import PipelineAdapter
from .adapters.report import ReportBiAdapter
from .adapters.stream import KafkaApicurioAdapter
from .adapters.web import WebInterfaceAdapter
from .engine import DeploymentEngine
from .planner import DeterministicPlanner
from .policy import DeploymentPolicy
from .spbroker import HttpServicePrincipalBroker


def worker_principal(settings: Settings) -> Principal:
    return Principal(
        subject=settings.deployment_worker_subject,
        kind="service_principal",
        display_name=settings.deployment_worker_subject,
        groups=frozenset(settings.deployment_worker_groups),
        audiences=frozenset({"control-plane"}),
    )


def run_once(
    engine: DeploymentEngine,
    workflow_service: WorkflowService | None,
    principal: Principal,
    worker_id: str,
) -> dict[str, int]:
    jobs = 0
    while True:
        result = engine.run_next_job(
            worker_principal=principal, worker_id=worker_id
        )
        if result is None:
            break
        jobs += 1
    external_tasks = 0
    if workflow_service is not None:
        handler = engine.external_task_handler(
            worker_principal=principal, worker_id=worker_id
        )
        while True:
            results = workflow_service.process_external_tasks(
                worker_principal=principal,
                executed_as=principal,
                topic="deployment-apply",
                worker_id=worker_id,
                handler=handler,
                max_tasks=10,
            )
            if not results:
                break
            external_tasks += len(results)
            if len(results) < 10:
                break
    return {"jobs": jobs, "externalTasks": external_tasks}


def record_worker_heartbeat(engine: Any, settings: Settings, worker_id: str) -> None:
    repository = getattr(engine, "repository", None)
    recorder = getattr(repository, "record_worker_heartbeat", None)
    if not callable(recorder):
        return
    try:
        recorder(
            worker_id,
            service=settings.service_name,
            environment=settings.environment,
            metadata={"version": __version__},
        )
    except Exception as exc:  # noqa: BLE001 - heartbeat failure must not kill worker
        print(
            f"deployer heartbeat error: {exc.__class__.__name__}",
            file=sys.stderr,
        )


def build_worker_services(settings: Settings):
    repository = PostgresRepository(settings.database_url)
    emitter = OTLPEmitter(
        service=settings.service_name,
        arch_id="SYS-CONTROL-PLANE.CNT-DEPLOYER",
        endpoint=settings.otel_endpoint,
        timeout=settings.otel_timeout_seconds,
    )
    audit_store = (
        PostgresAuditStore(settings.database_url)
        if settings.database_url
        else MemoryAuditStore()
    )
    audit = AuditRecorder(
        audit_store,
        service=settings.service_name,
        environment=settings.environment,
        telemetry=emitter,
    )
    registry = load_profile_registry(settings.project_profiles_path)
    authorizer = Authorizer(registry)
    secret_broker = None
    if settings.secret_broker_url:
        from ...secrets.broker import (
            HttpSecretBrokerClient,
            OidcClientCredentialsTokenSource,
        )

        token_source = OidcClientCredentialsTokenSource(
            token_url=settings.oidc_token_url,
            client_id=settings.platform_deployment_client_id,
            client_secret=settings.platform_deployment_client_secret,
            timeout=settings.deployment_adapter_timeout_seconds,
        )
        secret_broker = HttpSecretBrokerClient(
            base_url=settings.secret_broker_url,
            timeout=settings.deployment_adapter_timeout_seconds,
            auth_token=token_source.token,
        )
    database_adapter = UnityCatalogAdapter(
        base_url=settings.unity_catalog_url,
        iceberg_url=settings.unity_catalog_iceberg_url or None,
        token_exchange_url=settings.unity_catalog_token_exchange_url,
        timeout=settings.deployment_adapter_timeout_seconds,
    )
    adapters: dict[str, Any] = {"database": database_adapter}
    if settings.kafka_bootstrap_servers and settings.apicurio_registry_url:
        adapters["stream"] = KafkaApicurioAdapter(
            kafka_bootstrap_servers=settings.kafka_bootstrap_servers,
            registry_url=settings.apicurio_registry_url,
            timeout=settings.deployment_adapter_timeout_seconds,
        )
    if settings.kafka_bootstrap_servers and settings.grafana_url:
        adapters["logging"] = LoggingGrafanaAdapter(
            kafka_bootstrap_servers=settings.kafka_bootstrap_servers,
            grafana_url=settings.grafana_url,
            grafana_token=settings.grafana_token,
            username=settings.grafana_username,
            password=settings.grafana_password,
            timeout=settings.deployment_adapter_timeout_seconds,
        )
    if settings.grafana_url and settings.metabase_url:
        adapters["report"] = ReportBiAdapter(
            grafana_url=settings.grafana_url,
            metabase_url=settings.metabase_url,
            grafana_token=settings.grafana_token,
            grafana_username=settings.grafana_username,
            grafana_password=settings.grafana_password,
            metabase_username=settings.metabase_username,
            metabase_password=settings.metabase_password,
            timeout=settings.deployment_adapter_timeout_seconds,
        )
    if settings.supabase_url and settings.supabase_service_role_key:
        adapters["web_interface"] = WebInterfaceAdapter(
            supabase_url=settings.supabase_url,
            service_role_key=settings.supabase_service_role_key,
            anon_key=settings.supabase_anon_key,
            timeout=settings.deployment_adapter_timeout_seconds,
        )
        adapters["agent_tool"] = AgentToolAdapter(
            supabase_url=settings.supabase_url,
            service_role_key=settings.supabase_service_role_key,
            anon_key=settings.supabase_anon_key,
            timeout=settings.deployment_adapter_timeout_seconds,
        )
        if settings.dagster_graphql_url:
            adapters["pipeline"] = PipelineAdapter(
                supabase_url=settings.supabase_url,
                service_role_key=settings.supabase_service_role_key,
                anon_key=settings.supabase_anon_key,
                dagster_graphql_url=settings.dagster_graphql_url,
                timeout=settings.deployment_adapter_timeout_seconds,
            )
    if settings.portainer_url:
        adapters["component"] = ComponentAdapter(
            portainer_url=settings.portainer_url,
            username=settings.portainer_username,
            password=settings.portainer_password,
            timeout=settings.deployment_adapter_timeout_seconds,
        )
    engine = DeploymentEngine(
        repository,
        planner=DeterministicPlanner(),
        policy=DeploymentPolicy(),
        adapter=database_adapter,
        adapters=adapters,
        broker=HttpServicePrincipalBroker(
            token_url=settings.oidc_token_url,
            timeout=settings.deployment_adapter_timeout_seconds,
            secret_broker=secret_broker,
        ),
        audit=audit,
        telemetry=emitter,
        lease_seconds=settings.deployment_lease_seconds,
        max_attempts=settings.deployment_max_attempts,
    )
    workflow_service = None
    if settings.flowable_process_api_url and settings.flowable_external_api_url:
        flowable = FlowableClient(
            process_api_url=settings.flowable_process_api_url,
            external_api_url=settings.flowable_external_api_url,
            username=settings.flowable_username,
            password=settings.flowable_password,
            timeout=settings.flowable_timeout_seconds,
        )
        workflow_service = WorkflowService(
            repository,
            flowable,
            audit,
            authorizer=authorizer,
            service=settings.service_name,
            environment=settings.environment,
        )
        engine.workflow_service = workflow_service
    return engine, workflow_service, worker_principal(settings), settings.deployment_worker_id


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--interval", type=float, default=None)
    args = parser.parse_args(argv)
    settings = Settings.from_env()
    if not settings.database_url:
        print("DATABASE_URL is required", file=sys.stderr)
        return 2
    engine, workflow_service, principal, worker_id = build_worker_services(settings)
    interval = (
        args.interval
        if args.interval is not None
        else settings.deployment_poll_interval_seconds
    )
    if args.once:
        result = run_once(engine, workflow_service, principal, worker_id)
        record_worker_heartbeat(engine, settings, worker_id)
        print(json.dumps(result, sort_keys=True))
        return 0
    while True:
        try:
            run_once(engine, workflow_service, principal, worker_id)
        except KeyboardInterrupt:
            return 0
        except Exception as exc:  # noqa: BLE001 - keep worker alive, no secrets
            print(
                f"deployer worker error: {exc.__class__.__name__}",
                file=sys.stderr,
            )
        record_worker_heartbeat(engine, settings, worker_id)
        time.sleep(max(0.1, interval))


if __name__ == "__main__":
    raise SystemExit(main())
