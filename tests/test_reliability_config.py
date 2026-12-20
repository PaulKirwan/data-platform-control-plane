from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_shared_dockerfile_has_no_api_healthcheck_for_worker_image():
    dockerfile = (ROOT / "Dockerfile").read_text()
    assert "HEALTHCHECK" not in dockerfile
    compose = yaml.safe_load((ROOT / "iac/compose.yaml").read_text())
    services = compose["services"]
    assert "healthcheck" in services["api"]
    assert "healthcheck" in services["ui"]
    assert "healthcheck" in services["flowable"]
    assert "healthcheck" not in services["deployer"]


def test_ci_runs_ui_tests_build_and_compose_config():
    workflow = (ROOT / ".github/workflows/d4.yml").read_text()
    assert "actions/setup-node" in workflow
    assert "npm ci" in workflow
    assert "npm test" in workflow
    assert "npm run build" in workflow
    assert "docker compose -f iac/compose.yaml config -q" in workflow

def test_compose_wires_stream_adapter_endpoints_to_deployer():
    compose = yaml.safe_load((ROOT / "iac/compose.yaml").read_text())
    deployer_env = compose["services"]["deployer"]["environment"]
    assert "KAFKA_BOOTSTRAP_SERVERS" in deployer_env
    assert "APICURIO_REGISTRY_URL" in deployer_env

def test_compose_wires_grafana_logging_settings_to_deployer():
    compose = yaml.safe_load((ROOT / "iac/compose.yaml").read_text())
    deployer_env = compose["services"]["deployer"]["environment"]
    assert "GRAFANA_URL" in deployer_env
    assert "GRAFANA_USERNAME" in deployer_env
    assert "GRAFANA_PASSWORD" in deployer_env

def test_compose_wires_metabase_report_settings_to_deployer():
    compose = yaml.safe_load((ROOT / "iac/compose.yaml").read_text())
    deployer_env = compose["services"]["deployer"]["environment"]
    assert "METABASE_URL" in deployer_env
    assert "METABASE_USERNAME" in deployer_env
    assert "METABASE_PASSWORD" in deployer_env

def test_compose_wires_remaining_adapter_platform_settings():
    compose = yaml.safe_load((ROOT / "iac/compose.yaml").read_text())
    deployer_env = compose["services"]["deployer"]["environment"]
    for key in (
        "SUPABASE_URL",
        "SUPABASE_SERVICE_ROLE_KEY",
        "SUPABASE_ANON_KEY",
        "DAGSTER_GRAPHQL_URL",
        "PORTAINER_URL",
        "PORTAINER_USERNAME",
        "PORTAINER_PASSWORD",
    ):
        assert key in deployer_env
