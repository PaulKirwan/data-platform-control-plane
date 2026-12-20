from __future__ import annotations

import copy
from pathlib import Path

import pytest

from control_plane.operations.slo import (
    OperationsConfigError,
    load_operations_config,
    validate_operations_config,
)


def test_operations_config_schema_slo_alert_and_runbook_coverage():
    config = load_operations_config()
    assert config["version"] == "1.0"
    assert config["owner"]["team"] == "data-platform-team"
    services = {item["service"] for item in config["slos"]}
    assert {
        "control-plane-api",
        "control-plane-deployer",
        "postgresql",
        "flowable",
        "oidc-idp",
        "deployment-adapters",
    } <= services
    slo_ids = {item["id"] for item in config["slos"]}
    assert {item["sloId"] for item in config["alerts"]} <= slo_ids
    assert all(item["alertRoute"] == "platform-alerts" for item in config["slos"])
    assert all(item["route"] == "platform-alerts" for item in config["alerts"])
    for item in [*config["slos"], *config["alerts"]]:
        assert Path(item["runbook"]).is_file(), item["runbook"]
    assert any(item["target"] == 100.0 for item in config["slos"])


def test_operations_config_rejects_missing_service_unknown_alert_and_missing_runbook(
    tmp_path,
):
    config = load_operations_config()
    invalid = copy.deepcopy(config)
    invalid["slos"] = [
        item for item in invalid["slos"] if item["service"] != "flowable"
    ]
    invalid["alerts"].append(
        {
            **invalid["alerts"][0],
            "id": "unknown-slo-alert",
            "sloId": "does-not-exist",
        }
    )
    with pytest.raises(OperationsConfigError, match="flowable|unknown"):
        validate_operations_config(invalid, base_dir=Path.cwd())
    missing_runbook = copy.deepcopy(config)
    missing_runbook["alerts"][0]["runbook"] = "docs/domains/delivery/control-plane/operations/runbooks/missing.md"
    with pytest.raises(OperationsConfigError, match="runbook"):
        validate_operations_config(missing_runbook, base_dir=Path.cwd())
    duplicate = copy.deepcopy(config)
    duplicate["alerts"].append(copy.deepcopy(duplicate["alerts"][0]))
    with pytest.raises(OperationsConfigError, match="duplicate"):
        validate_operations_config(duplicate, base_dir=Path.cwd())
    config_path = tmp_path / "operations.yaml"
    config_path.write_text("version: '1.0'\nslos: []\nalerts: []\n")
    with pytest.raises(OperationsConfigError):
        load_operations_config(tmp_path)
