from __future__ import annotations

from pathlib import Path

import pytest

from control_plane.core.config import DEFAULT_PROFILES_PATH
from control_plane.identity.oidc import Principal
from control_plane.identity.profiles import ProfileConfigError, load_profile_registry
from control_plane.identity.rbac import Authorizer, PermissionDenied


def principal(groups, kind="user", subject="user-1") -> Principal:
    return Principal(
        subject=subject,
        kind=kind,
        display_name=subject,
        groups=frozenset(groups),
        audiences=frozenset({"control-plane"}),
    )


def test_default_project_profiles_are_versioned_and_loaded():
    registry = load_profile_registry(DEFAULT_PROFILES_PATH)
    assert registry.version == "1.0"
    assert {"viewer", "builder", "runtime", "deployer", "approver", "platform-admin"} <= set(
        registry.profiles
    )
    assert registry.profiles["builder"].version == "1.0"
    assert "asset.write" in registry.profiles["builder"].permissions
    assert registry.group_bindings["product-builders"] == ("builder",)


# Test_REL_API_API_04 — resolve effective permissions for users and service principals.
def test_REL_API_API_04_ResolveEffectivePermissionsFromSecurityGroups():
    authorizer = Authorizer(load_profile_registry(DEFAULT_PROFILES_PATH))
    builder = principal(["product-builders", "platform-viewers"])
    assert authorizer.permissions_for(builder) == frozenset(
        {"asset.read", "catalog.read", "trust.read", "asset.write", "asset.publish"}
    )
    service_principal = principal(
        ["product-runtimes"], kind="service_principal", subject="product-demo-runtime"
    )
    assert "database.write" in authorizer.permissions_for(service_principal)
    assert "asset.write" not in authorizer.permissions_for(service_principal)


def test_unknown_groups_have_no_permissions():
    authorizer = Authorizer(load_profile_registry(DEFAULT_PROFILES_PATH))
    unknown = principal(["unknown-group"])
    assert authorizer.permissions_for(unknown) == frozenset()
    decision = authorizer.decision(unknown, "asset.read")
    assert decision.allowed is False
    assert decision.profiles == ()


def test_require_raises_permission_denied_with_decision():
    authorizer = Authorizer(load_profile_registry(DEFAULT_PROFILES_PATH))
    viewer = principal(["platform-viewers"], subject="viewer")
    with pytest.raises(PermissionDenied) as denied:
        authorizer.require(viewer, "asset.write")
    assert denied.value.status_code == 403
    assert denied.value.principal.subject == "viewer"
    assert denied.value.decision.permission == "asset.write"
    assert denied.value.decision.allowed is False
    assert denied.value.decision.profile_versions == {"viewer": "1.0"}


def test_approver_can_read_audit_but_builder_cannot():
    authorizer = Authorizer(load_profile_registry(DEFAULT_PROFILES_PATH))
    approver = authorizer.require(
        principal(["platform-approvers"]), "audit.read"
    )
    assert approver.allowed is True
    with pytest.raises(PermissionDenied):
        authorizer.require(principal(["product-builders"]), "audit.read")


def test_invalid_profile_configuration_is_rejected(tmp_path: Path):
    path = tmp_path / "profiles.yaml"
    path.write_text(
        """
version: "1.0"
profiles:
  broken:
    version: "1.0"
    permissions: [not.a.real.permission]
group_bindings: {}
""",
        encoding="utf-8",
    )
    with pytest.raises(ProfileConfigError, match="unknown permission"):
        load_profile_registry(path)

    path.write_text(
        """
version: "1.0"
profiles:
  viewer:
    version: "1.0"
    permissions: [asset.read]
group_bindings:
  group-a: [missing-profile]
""",
        encoding="utf-8",
    )
    with pytest.raises(ProfileConfigError, match="unknown profile"):
        load_profile_registry(path)
