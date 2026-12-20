from __future__ import annotations

import pytest

from control_plane.governance.contracts.validator import ContractValidationError, ContractValidator
from tests.support import valid_asset, valid_manifest


@pytest.fixture()
def validator() -> ContractValidator:
    return ContractValidator()


def test_valid_asset_and_manifest_pass(validator):
    validator.validate_asset(valid_asset())
    validator.validate_project_manifest(valid_manifest())


def test_missing_required_trust_field_is_rejected_with_field_path(validator):
    asset = valid_asset()
    del asset["trust"]["quality"]
    with pytest.raises(ContractValidationError) as exc:
        validator.validate_asset(asset)
    details = exc.value.details
    assert details
    assert any("trust" in item["path"] or "trust" in item["message"] for item in details)


def test_invalid_trust_quality_shape_is_rejected(validator):
    asset = valid_asset()
    asset["trust"]["quality"]["checks"] = []
    asset["trust"]["quality"]["deploymentGate"] = "allow-everything"
    with pytest.raises(ContractValidationError) as exc:
        validator.validate_asset(asset)
    paths = {item["path"] for item in exc.value.details}
    assert any(path.startswith("trust.quality") for path in paths)


def test_published_asset_requires_backward_or_full_compatibility(validator):
    asset = valid_asset()
    asset["trust"]["compatibility"]["schemaCompatibility"] = "none"
    with pytest.raises(ContractValidationError) as exc:
        validator.validate_asset(asset)
    assert any(
        item["path"] == "trust.compatibility.schemaCompatibility"
        for item in exc.value.details
    )


def test_manifest_rejects_secret_like_inline_values(validator):
    manifest = valid_manifest()
    manifest["spec"]["workspaces"][0]["assets"][0]["configuration"][
        "client_secret"
    ] = "super-secret-value"
    with pytest.raises(ContractValidationError) as exc:
        validator.validate_project_manifest(manifest)
    assert any(
        "client_secret" in item["path"] for item in exc.value.details
    )


def test_manifest_credential_reference_is_allowed(validator):
    manifest = valid_manifest()
    manifest["spec"]["workspaces"][0]["assets"][0]["configuration"][
        "client_secret_ref"
    ] = "secret://control-plane/git-token"
    validator.validate_project_manifest(manifest)


def test_manifest_rejects_unknown_fields(validator):
    manifest = valid_manifest()
    manifest["spec"]["unexpected"] = True
    with pytest.raises(ContractValidationError) as exc:
        validator.validate_project_manifest(manifest)
    assert exc.value.details


def test_manifest_graph_validation_rejects_dangling_links_and_duplicates(validator):
    manifest = valid_manifest()
    assets = manifest["spec"]["workspaces"][0]["assets"]
    assets[0]["links"] = [{"role": "source", "targetAssetId": "missing-asset"}]
    with pytest.raises(ContractValidationError) as exc:
        validator.validate_project_manifest(manifest)
    assert any(
        "targetAssetId" in item["path"] for item in exc.value.details
    )

    duplicate = valid_manifest()
    dup_assets = duplicate["spec"]["workspaces"][0]["assets"]
    dup_assets[1]["id"] = dup_assets[0]["id"]
    with pytest.raises(ContractValidationError) as duplicate_exc:
        validator.validate_project_manifest(duplicate)
    assert any("id" in item["path"] for item in duplicate_exc.value.details)


def test_manifest_asset_workspace_must_match_declared_workspace(validator):
    manifest = valid_manifest()
    manifest["spec"]["workspaces"][0]["assets"][0]["workspaceId"] = "other"
    with pytest.raises(ContractValidationError) as exc:
        validator.validate_project_manifest(manifest)
    assert any("workspaceId" in item["path"] for item in exc.value.details)
