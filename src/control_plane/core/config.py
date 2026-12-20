"""Configuration for the control-plane API baseline.

All values come from environment variables with local-development defaults.
OIDC and telemetry are fail-closed/fail-open respectively as documented in
docs/domains/delivery/control-plane/architecture/overview.md and docs/planning/control-plane-plan.md.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PROFILES_PATH = (
    Path(__file__).resolve().parents[3] / "config" / "project_profiles.yaml"
)
DEFAULT_OPERATIONS_CONFIG_DIR = (
    Path(__file__).resolve().parents[3] / "config" / "operations"
)


@dataclass(frozen=True)
class Settings:
    service_name: str = "control-plane-api"
    environment: str = "development"
    arch_id: str = "SYS-CONTROL-PLANE.CNT-API"

    oidc_issuer: str = "http://dex:5556"
    oidc_audience: str = "control-plane"
    oidc_jwks_url: str = "http://dex:5556/keys"
    oidc_algorithms: tuple[str, ...] = ("RS256",)
    oidc_groups_claim: str = "groups"
    oidc_leeway_seconds: int = 30
    oidc_client_id: str = "control-plane"
    cors_allowed_origins: tuple[str, ...] = (
        "http://127.0.0.1:8101",
        "http://localhost:8101",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    )

    project_profiles_path: str = str(DEFAULT_PROFILES_PATH)
    audit_log_path: str = ""

    otel_endpoint: str = "http://otel-collector:4318"
    otel_timeout_seconds: float = 1.0

    database_url: str = ""
    flowable_process_api_url: str = "http://flowable:8080/flowable-rest/service"
    flowable_external_api_url: str = "http://flowable:8080/flowable-rest/external-job-api"
    flowable_username: str = ""
    flowable_password: str = ""
    flowable_timeout_seconds: float = 5.0
    git_webhook_secret: str = ""
    git_webhook_secret_previous: str = ""
    operations_config_dir: str = str(DEFAULT_OPERATIONS_CONFIG_DIR)
    worker_heartbeat_stale_seconds: int = 60
    git_provider_timeout_seconds: float = 10.0
    git_github_api_url: str = "https://api.github.com"
    git_gitlab_api_url: str = "https://gitlab.com/api/v4"
    git_generic_api_url: str = ""
    git_forgejo_api_url: str = ""
    git_gitea_api_url: str = ""
    platform_deployment_api_url: str = ""
    platform_deployment_client_id: str = "svc-control-plane"
    platform_deployment_client_secret: str = ""

    secret_broker_url: str = ""
    unity_catalog_url: str = "http://unitycatalog:8080/api/2.1/unity-catalog"
    unity_catalog_iceberg_url: str = ""
    unity_catalog_token_exchange_url: str = ""
    kafka_bootstrap_servers: str = ""
    apicurio_registry_url: str = ""
    grafana_url: str = ""
    grafana_token: str = ""
    grafana_username: str = ""
    grafana_password: str = ""
    metabase_url: str = ""
    metabase_username: str = ""
    metabase_password: str = ""
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_anon_key: str = ""
    dagster_graphql_url: str = ""
    portainer_url: str = ""
    portainer_username: str = ""
    portainer_password: str = ""
    oidc_token_url: str = "http://dex:5556/token"
    deployment_worker_id: str = "control-plane-deployer-worker"
    deployment_worker_subject: str = "control-plane-deployer"
    deployment_worker_groups: tuple[str, ...] = ("product-deployers",)
    deployment_lease_seconds: int = 60
    deployment_max_attempts: int = 3
    deployment_adapter_timeout_seconds: float = 10.0
    deployment_poll_interval_seconds: float = 5.0

    @classmethod
    def from_env(cls) -> "Settings":
        def env(name: str, default: str) -> str:
            value = os.environ.get(name)
            return default if value is None else value

        algorithms = tuple(
            item.strip()
            for item in env("OIDC_ALGORITHMS", "RS256").split(",")
            if item.strip()
        )
        try:
            leeway = int(env("OIDC_LEEWAY_SECONDS", "30"))
        except ValueError:
            leeway = 30
        try:
            otel_timeout = float(env("OTEL_EXPORTER_OTLP_TIMEOUT", "1.0"))
        except ValueError:
            otel_timeout = 1.0
        try:
            flowable_timeout = float(env("FLOWABLE_TIMEOUT_SECONDS", "5.0"))
        except ValueError:
            flowable_timeout = 5.0
        try:
            git_timeout = float(env("GIT_PROVIDER_TIMEOUT_SECONDS", "10.0"))
        except ValueError:
            git_timeout = 10.0
        try:
            deployment_lease = int(env("DEPLOYMENT_LEASE_SECONDS", "60"))
        except ValueError:
            deployment_lease = 60
        try:
            deployment_attempts = int(env("DEPLOYMENT_MAX_ATTEMPTS", "3"))
        except ValueError:
            deployment_attempts = 3
        try:
            deployment_timeout = float(
                env("DEPLOYMENT_ADAPTER_TIMEOUT_SECONDS", "10.0")
            )
        except ValueError:
            deployment_timeout = 10.0
        try:
            deployment_poll = float(
                env("DEPLOYMENT_POLL_INTERVAL_SECONDS", "5.0")
            )
        except ValueError:
            deployment_poll = 5.0
        try:
            heartbeat_stale = int(
                env("WORKER_HEARTBEAT_STALE_SECONDS", "60")
            )
        except ValueError:
            heartbeat_stale = 60
        worker_groups = tuple(
            item.strip()
            for item in env(
                "DEPLOYMENT_WORKER_GROUPS", "product-deployers"
            ).split(",")
            if item.strip()
        )
        cors_origins = tuple(
            item.strip().rstrip("/")
            for item in env(
                "CORS_ALLOWED_ORIGINS",
                "http://127.0.0.1:8101,http://localhost:8101,"
                "http://127.0.0.1:5173,http://localhost:5173",
            ).split(",")
            if item.strip()
        )
        return cls(
            service_name=env("CONTROL_PLANE_SERVICE_NAME", "control-plane-api"),
            environment=env("CONTROL_PLANE_ENVIRONMENT", "development"),
            oidc_issuer=env("OIDC_ISSUER", "http://dex:5556"),
            oidc_audience=env("OIDC_AUDIENCE", "control-plane"),
            oidc_jwks_url=env("OIDC_JWKS_URL", "http://dex:5556/keys"),
            oidc_algorithms=algorithms or ("RS256",),
            oidc_groups_claim=env("OIDC_GROUPS_CLAIM", "groups"),
            oidc_leeway_seconds=leeway,
            oidc_client_id=env("OIDC_CLIENT_ID", "control-plane"),
            cors_allowed_origins=cors_origins or (
                "http://127.0.0.1:8101",
                "http://localhost:8101",
            ),
            project_profiles_path=env(
                "PROJECT_PROFILES_PATH", str(DEFAULT_PROFILES_PATH)
            ),
            audit_log_path=env("AUDIT_LOG_PATH", ""),
            otel_endpoint=env("OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel-collector:4318"),
            otel_timeout_seconds=otel_timeout,
            database_url=env("DATABASE_URL", ""),
            flowable_process_api_url=env(
                "FLOWABLE_PROCESS_API_URL", "http://flowable:8080/flowable-rest/service"
            ),
            flowable_external_api_url=env(
                "FLOWABLE_EXTERNAL_API_URL", "http://flowable:8080/flowable-rest/external-job-api"
            ),
            flowable_username=env("FLOWABLE_USERNAME", ""),
            flowable_password=env("FLOWABLE_PASSWORD", ""),
            flowable_timeout_seconds=flowable_timeout,
            git_webhook_secret=env("GIT_WEBHOOK_SECRET", ""),
            git_webhook_secret_previous=env("GIT_WEBHOOK_SECRET_PREVIOUS", ""),
            operations_config_dir=env(
                "OPERATIONS_CONFIG_DIR", str(DEFAULT_OPERATIONS_CONFIG_DIR)
            ),
            worker_heartbeat_stale_seconds=max(5, heartbeat_stale),
            git_provider_timeout_seconds=git_timeout,
            git_github_api_url=env(
                "GIT_GITHUB_API_URL", "https://api.github.com"
            ),
            git_gitlab_api_url=env(
                "GIT_GITLAB_API_URL", "https://gitlab.com/api/v4"
            ),
            git_generic_api_url=env("GIT_GENERIC_API_URL", ""),
            git_forgejo_api_url=env("GIT_FORGEJO_API_URL", ""),
            git_gitea_api_url=env("GIT_GITEA_API_URL", ""),
            platform_deployment_api_url=env("PLATFORM_DEPLOYMENT_API_URL", ""),
            platform_deployment_client_id=env(
                "PLATFORM_DEPLOYMENT_CLIENT_ID", "svc-control-plane"
            ),
            platform_deployment_client_secret=env(
                "PLATFORM_DEPLOYMENT_CLIENT_SECRET", ""
            ),
            secret_broker_url=env("SECRET_BROKER_URL", ""),
            unity_catalog_url=env(
                "UNITY_CATALOG_URL",
                "http://unitycatalog:8080/api/2.1/unity-catalog",
            ),
            unity_catalog_iceberg_url=env("UNITY_CATALOG_ICEBERG_URL", ""),
            unity_catalog_token_exchange_url=env(
                "UNITY_CATALOG_TOKEN_EXCHANGE_URL", ""
            ),
            kafka_bootstrap_servers=env("KAFKA_BOOTSTRAP_SERVERS", ""),
            apicurio_registry_url=env("APICURIO_REGISTRY_URL", ""),
            grafana_url=env("GRAFANA_URL", ""),
            grafana_token=env("GRAFANA_TOKEN", ""),
            grafana_username=env("GRAFANA_USERNAME", ""),
            grafana_password=env("GRAFANA_PASSWORD", ""),
            metabase_url=env("METABASE_URL", ""),
            metabase_username=env("METABASE_USERNAME", ""),
            metabase_password=env("METABASE_PASSWORD", ""),
            supabase_url=env("SUPABASE_URL", ""),
            supabase_service_role_key=env("SUPABASE_SERVICE_ROLE_KEY", ""),
            supabase_anon_key=env("SUPABASE_ANON_KEY", ""),
            dagster_graphql_url=env("DAGSTER_GRAPHQL_URL", ""),
            portainer_url=env("PORTAINER_URL", ""),
            portainer_username=env("PORTAINER_USERNAME", ""),
            portainer_password=env("PORTAINER_PASSWORD", ""),
            oidc_token_url=env("OIDC_TOKEN_URL", "http://dex:5556/token"),
            deployment_worker_id=env(
                "DEPLOYMENT_WORKER_ID", "control-plane-deployer-worker"
            ),
            deployment_worker_subject=env(
                "DEPLOYMENT_WORKER_SUBJECT", "control-plane-deployer"
            ),
            deployment_worker_groups=worker_groups or ("product-deployers",),
            deployment_lease_seconds=max(1, deployment_lease),
            deployment_max_attempts=max(1, deployment_attempts),
            deployment_adapter_timeout_seconds=max(0.1, deployment_timeout),
            deployment_poll_interval_seconds=max(0.1, deployment_poll),
        )
