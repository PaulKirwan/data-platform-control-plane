from __future__ import annotations

import json
from pathlib import Path

import pytest

from control_plane.governance.contracts.validator import ContractValidationError, ContractValidator
from tests.support import valid_asset

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "kinds"
KINDS = (
    "database",
    "stream",
    "logging",
    "report",
    "web_interface",
    "pipeline",
    "component",
    "agent_tool",
)
INVALID_PATHS = {
    "database": "configuration",
    "stream": "configuration.partitions",
    "logging": "configuration.retention",
    "report": "configuration",
    "web_interface": "configuration.route",
    "pipeline": "configuration.orchestrator",
    "component": "configuration.runtime",
    "agent_tool": "configuration.readOnly",
}


@pytest.fixture()
def validator() -> ContractValidator:
    return ContractValidator()


@pytest.mark.parametrize("kind", KINDS)
def test_valid_kind_fixture_passes_contract_validation(validator, kind):
    asset = json.loads((FIXTURES / f"{kind}.valid.json").read_text())
    assert asset["kind"] == kind
    validator.validate_asset(asset)


@pytest.mark.parametrize("kind", KINDS)
def test_invalid_kind_fixture_rejected_with_field_path(validator, kind):
    asset = json.loads((FIXTURES / f"{kind}.invalid.json").read_text())
    with pytest.raises(ContractValidationError) as exc:
        validator.validate_asset(asset)
    assert exc.value.status_code == 422
    assert exc.value.code == "contract_validation_failed"
    paths = [item["path"] for item in exc.value.details]
    assert any(path.startswith(INVALID_PATHS[kind]) for path in paths), paths


def test_kind_mismatch_and_unknown_configuration_fields_are_rejected(validator):
    stream = json.loads((FIXTURES / "stream.valid.json").read_text())
    stream["configuration"] = {"catalog": "unity", "schema": "orders", "table": "orders"}
    with pytest.raises(ContractValidationError) as exc:
        validator.validate_asset(stream)
    assert any(item["path"].startswith("configuration") for item in exc.value.details)

    database = json.loads((FIXTURES / "database.valid.json").read_text())
    database["configuration"]["unexpected"] = "value"
    with pytest.raises(ContractValidationError) as unknown:
        validator.validate_asset(database)
    assert any(item["path"].startswith("configuration") for item in unknown.value.details)


def test_semantic_asset_validation_rejects_bad_sla_contract_and_identity(validator):
    for field, value in (
        ("freshnessSla", "sometimes"),
        ("contract", "not-a-contract-id"),
        ("projectProfile", "Bad Profile"),
        ("servicePrincipal", "Bad Principal"),
        ("owner", "Bad Team"),
    ):
        asset = valid_asset(**{field: value})
        with pytest.raises(ContractValidationError) as exc:
            validator.validate_asset(asset)
        assert any(field in item["path"] for item in exc.value.details), (field, exc.value.details)


def test_validate_manifest_profiles_rejects_unknown_profiles(validator):
    from control_plane.governance.trust import build_trust_card  # noqa: F401
    from tests.support import valid_manifest

    manifest = valid_manifest()
    manifest["spec"]["projectProfile"] = "missing-profile"
    manifest["spec"]["servicePrincipals"][0]["projectProfile"] = "missing-profile"
    manifest["spec"]["workspaces"][0]["assets"][0]["projectProfile"] = "missing-profile"
    with pytest.raises(ContractValidationError) as exc:
        validator.validate_manifest_profiles(
            manifest, {"viewer", "builder", "runtime", "deployer", "approver", "platform-admin"}
        )
    paths = {item["path"] for item in exc.value.details}
    assert any(path.startswith("spec.projectProfile") for path in paths)
    assert any(path.startswith("spec.servicePrincipals") for path in paths)
    assert any(path.startswith("spec.workspaces") for path in paths)

def test_stream_contract_accepts_optional_payload_schema_and_rejects_non_object(validator):
    stream = json.loads((FIXTURES / "stream.valid.json").read_text())
    stream["configuration"]["schema"] = {
        "type": "object",
        "required": ["order_id"],
        "properties": {"order_id": {"type": "string"}},
    }
    validator.validate_asset(stream)
    stream["configuration"]["schema"] = "not-an-object"
    with pytest.raises(ContractValidationError) as exc:
        validator.validate_asset(stream)
    assert any(item["path"].startswith("configuration.schema") for item in exc.value.details)

def test_report_contract_accepts_optional_query_string(validator):
    report = json.loads((FIXTURES / "report.valid.json").read_text())
    report["configuration"]["format"] = "question"
    report["configuration"]["query"] = "SELECT 1 AS probe"
    validator.validate_asset(report)
    report["configuration"]["query"] = 123
    with pytest.raises(ContractValidationError) as exc:
        validator.validate_asset(report)
    assert any(item["path"].startswith("configuration.query") for item in exc.value.details)


def test_report_contract_accepts_structured_dashboard_definition(validator):
    report = json.loads((FIXTURES / "report.valid.json").read_text())
    report["configuration"].update(
        {
            "dataset": "platform.zava_gold.fact_sales",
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
                    "filters": ["store=West"],
                },
            ],
        }
    )
    validator.validate_asset(report)
    report["configuration"]["panels"] = [{"visual": "stat", "metric": "net_sales"}]
    with pytest.raises(ContractValidationError) as exc:
        validator.validate_asset(report)
    assert any(item["path"].startswith("configuration.panels") for item in exc.value.details)
    report["configuration"]["panels"] = [{"title": "Bad", "visual": "unknown"}]
    with pytest.raises(ContractValidationError):
        validator.validate_asset(report)
    report["configuration"]["panels"] = []
    report["configuration"]["metrics"] = ["net_sales; DROP"]
    with pytest.raises(ContractValidationError) as exc:
        validator.validate_asset(report)
    assert any(item["path"].startswith("configuration.metrics") for item in exc.value.details)
