from __future__ import annotations

from control_plane.delivery.deployer.worker import run_once
from control_plane.identity.oidc import Principal


class FakeEngine:
    def __init__(self) -> None:
        self.runs = 0
        self.handler_called = False

    def run_next_job(self, *, worker_principal, worker_id):
        self.runs += 1
        return None if self.runs > 1 else {"status": "planned"}

    def external_task_handler(self, *, worker_principal, worker_id):
        engine = self

        def handler(job):
            engine.handler_called = True
            return {"applied": True}

        return handler


class FakeWorkflow:
    def __init__(self) -> None:
        self.calls = 0

    def process_external_tasks(self, **kwargs):
        self.calls += 1
        kwargs["handler"]({"deploymentId": "dep-1"})
        return [{"status": "completed"}] if self.calls == 1 else []


def test_worker_run_once_drains_jobs_and_external_tasks():
    engine = FakeEngine()
    workflow = FakeWorkflow()
    principal = Principal(
        subject="deployer-worker",
        kind="service_principal",
        display_name="deployer-worker",
        groups=frozenset({"product-deployers"}),
        audiences=frozenset({"control-plane"}),
    )
    result = run_once(engine, workflow, principal, "worker-1")
    assert result == {"jobs": 1, "externalTasks": 1}
    assert engine.handler_called is True


def test_worker_services_wire_workflow_service_into_engine():
    from control_plane.core.config import Settings
    from control_plane.delivery.deployer.worker import build_worker_services

    settings = Settings(
        database_url="postgresql://test:test@127.0.0.1:1/test",
        otel_endpoint="",
        flowable_process_api_url="http://flowable.test/process-api",
        flowable_external_api_url="http://flowable.test/external-api",
        unity_catalog_url="http://uc.test",
        oidc_token_url="http://dex.test/token",
    )
    engine, workflow, principal, worker_id = build_worker_services(settings)
    assert workflow is not None
    assert engine.workflow_service is workflow
    assert principal.subject == settings.deployment_worker_subject
    assert worker_id == settings.deployment_worker_id

def test_worker_services_build_stream_adapter_when_configured():
    from control_plane.core.config import Settings
    from control_plane.delivery.deployer.adapters.stream import KafkaApicurioAdapter
    from control_plane.delivery.deployer.worker import build_worker_services

    settings = Settings(
        database_url="postgresql://test:test@127.0.0.1:1/test",
        otel_endpoint="",
        flowable_process_api_url="",
        flowable_external_api_url="",
        unity_catalog_url="http://uc.test",
        oidc_token_url="http://dex.test/token",
        kafka_bootstrap_servers="kafka.test:9092",
        apicurio_registry_url="http://registry.test",
    )
    engine, _workflow, _principal, _worker_id = build_worker_services(settings)
    stream_adapter = engine.adapters.get("stream")
    assert isinstance(stream_adapter, KafkaApicurioAdapter)

def test_worker_services_build_logging_adapter_when_configured():
    from control_plane.core.config import Settings
    from control_plane.delivery.deployer.adapters.logging import LoggingGrafanaAdapter
    from control_plane.delivery.deployer.worker import build_worker_services

    settings = Settings(
        database_url="postgresql://test:test@127.0.0.1:1/test",
        otel_endpoint="",
        flowable_process_api_url="",
        flowable_external_api_url="",
        unity_catalog_url="http://uc.test",
        oidc_token_url="http://dex.test/token",
        kafka_bootstrap_servers="kafka.test:9092",
        grafana_url="http://grafana.test",
        grafana_username="admin",
        grafana_password="secret-grafana-password",
    )
    engine, _workflow, _principal, _worker_id = build_worker_services(settings)
    logging_adapter = engine.adapters.get("logging")
    assert isinstance(logging_adapter, LoggingGrafanaAdapter)

def test_worker_services_build_report_adapter_when_configured():
    from control_plane.core.config import Settings
    from control_plane.delivery.deployer.adapters.report import ReportBiAdapter
    from control_plane.delivery.deployer.worker import build_worker_services

    settings = Settings(
        database_url="postgresql://test:test@127.0.0.1:1/test",
        otel_endpoint="",
        flowable_process_api_url="",
        flowable_external_api_url="",
        unity_catalog_url="http://uc.test",
        oidc_token_url="http://dex.test/token",
        kafka_bootstrap_servers="kafka.test:9092",
        grafana_url="http://grafana.test",
        grafana_username="admin",
        grafana_password="secret-grafana-password",
        metabase_url="http://metabase.test",
        metabase_username="admin@data-platform.local",
        metabase_password="secret-metabase-password",
    )
    engine, _workflow, _principal, _worker_id = build_worker_services(settings)
    report_adapter = engine.adapters.get("report")
    assert isinstance(report_adapter, ReportBiAdapter)

def test_worker_services_build_remaining_adapters_when_configured():
    from control_plane.core.config import Settings
    from control_plane.delivery.deployer.adapters.agent_tool import AgentToolAdapter
    from control_plane.delivery.deployer.adapters.component import ComponentAdapter
    from control_plane.delivery.deployer.adapters.pipeline import PipelineAdapter
    from control_plane.delivery.deployer.adapters.web import WebInterfaceAdapter
    from control_plane.delivery.deployer.worker import build_worker_services

    settings = Settings(
        database_url="postgresql://test:test@127.0.0.1:1/test",
        otel_endpoint="",
        flowable_process_api_url="",
        flowable_external_api_url="",
        unity_catalog_url="http://uc.test",
        oidc_token_url="http://dex.test/token",
        supabase_url="http://supabase.test",
        supabase_service_role_key="test-service-key",
        supabase_anon_key="test-anon-key",
        dagster_graphql_url="http://dagster.test/graphql",
        portainer_url="http://portainer.test",
        portainer_username="admin",
        portainer_password="secret-portainer-password",
    )
    engine, _workflow, _principal, _worker_id = build_worker_services(settings)
    assert isinstance(engine.adapters.get("web_interface"), WebInterfaceAdapter)
    assert isinstance(engine.adapters.get("pipeline"), PipelineAdapter)
    assert isinstance(engine.adapters.get("component"), ComponentAdapter)
    assert isinstance(engine.adapters.get("agent_tool"), AgentToolAdapter)


def test_record_worker_heartbeat_uses_safe_metadata_and_never_raises():
    from control_plane import __version__
    from control_plane.core.config import Settings
    from control_plane.delivery.deployer.worker import record_worker_heartbeat

    calls = []

    class Repo:
        def record_worker_heartbeat(self, worker_id, *, service, environment, metadata):
            calls.append((worker_id, service, environment, metadata))

    class Engine:
        repository = Repo()

    settings = Settings(service_name="control-plane-deployer", environment="test")
    record_worker_heartbeat(Engine(), settings, "worker-1")
    assert calls == [
        (
            "worker-1",
            "control-plane-deployer",
            "test",
            {"version": __version__},
        )
    ]

    class FailingRepo:
        def record_worker_heartbeat(self, *args, **kwargs):
            raise RuntimeError("database unavailable password=do-not-print")

    class FailingEngine:
        repository = FailingRepo()

    record_worker_heartbeat(FailingEngine(), settings, "worker-1")
