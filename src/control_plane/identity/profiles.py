"""Versioned project profiles and OIDC security-group bindings.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-RBAC
# @arch-rel: REL-API-API-04

A project profile is a versioned collection of permissions. OIDC security
groups are bound to profiles in `config/project_profiles.yaml`; neither users
nor service principals receive direct per-user grants. This module is the
single server-side source of the profile catalog.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Iterable, Mapping

import yaml

from ..core.config import DEFAULT_PROFILES_PATH


ALL_PERMISSIONS = frozenset({
    "asset.read",
    "asset.write",
    "asset.publish",
    "asset.deploy",
    "catalog.read",
    "trust.read",
    "deployment.read",
    "deployment.plan",
    "deployment.apply",
    "deployment.approve",
    "deployment.rollback",
    "database.write",
    "audit.read",
    "profile.manage",
    "principal.manage",
    "operations.read",
    "operations.manage",
})


class ProfileConfigError(ValueError):
    """Raised when the project-profile configuration is invalid."""


@dataclass(frozen=True)
class ProjectProfile:
    name: str
    version: str
    description: str
    permissions: frozenset[str]

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "description": self.description,
            "permissions": sorted(self.permissions),
        }


@dataclass(frozen=True)
class ProfileRegistry:
    version: str
    profiles: Mapping[str, ProjectProfile]
    group_bindings: Mapping[str, tuple[str, ...]]

    def profiles_for_groups(
        self, groups: Iterable[str]
    ) -> tuple[ProjectProfile, ...]:
        names: set[str] = set()
        for group in groups:
            names.update(self.group_bindings.get(group, ()))
        return tuple(self.profiles[name] for name in sorted(names))

    def permissions_for_groups(self, groups: Iterable[str]) -> frozenset[str]:
        permissions: set[str] = set()
        for profile in self.profiles_for_groups(groups):
            permissions.update(profile.permissions)
        return frozenset(permissions)

    def profile_versions(self, profiles: Iterable[ProjectProfile]) -> dict[str, str]:
        return {profile.name: profile.version for profile in profiles}


def load_profile_registry(
    path: str | Path | None = None,
) -> ProfileRegistry:
    """Load and validate project profiles from YAML."""
    config_path = Path(path) if path is not None else DEFAULT_PROFILES_PATH
    try:
        raw = config_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ProfileConfigError(
            f"cannot read project profiles {config_path}: {exc}"
        ) from exc
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise ProfileConfigError(
            f"cannot parse project profiles {config_path}: {exc}"
        ) from exc
    if not isinstance(data, dict):
        raise ProfileConfigError(f"{config_path} must contain a mapping")
    unknown_top = set(data) - {"version", "profiles", "group_bindings"}
    if unknown_top:
        raise ProfileConfigError(
            f"{config_path} has unknown top-level key(s): "
            f"{', '.join(sorted(unknown_top))}"
        )
    version = data.get("version")
    if not isinstance(version, str) or not version:
        raise ProfileConfigError(f"{config_path} requires a version string")

    raw_profiles = data.get("profiles")
    if not isinstance(raw_profiles, dict) or not raw_profiles:
        raise ProfileConfigError(f"{config_path} requires a profiles mapping")
    profiles: dict[str, ProjectProfile] = {}
    for name, entry in raw_profiles.items():
        if not isinstance(name, str) or not name:
            raise ProfileConfigError(f"{config_path} has an invalid profile name")
        if not isinstance(entry, dict):
            raise ProfileConfigError(
                f"{config_path} profile {name!r} must be a mapping"
            )
        unknown = set(entry) - {"version", "description", "permissions"}
        if unknown:
            raise ProfileConfigError(
                f"{config_path} profile {name!r} has unknown key(s): "
                f"{', '.join(sorted(unknown))}"
            )
        profile_version = entry.get("version")
        if not isinstance(profile_version, str) or not profile_version:
            raise ProfileConfigError(
                f"{config_path} profile {name!r} requires a version"
            )
        description = entry.get("description", "")
        if not isinstance(description, str):
            raise ProfileConfigError(
                f"{config_path} profile {name!r} description must be a string"
            )
        permissions = entry.get("permissions")
        if not isinstance(permissions, list) or not all(
            isinstance(item, str) for item in permissions
        ):
            raise ProfileConfigError(
                f"{config_path} profile {name!r} permissions must be a list of strings"
            )
        unknown_permissions = set(permissions) - ALL_PERMISSIONS
        if unknown_permissions:
            raise ProfileConfigError(
                f"{config_path} profile {name!r} has unknown permission(s): "
                f"{', '.join(sorted(unknown_permissions))}"
            )
        profiles[name] = ProjectProfile(
            name=name,
            version=profile_version,
            description=description,
            permissions=frozenset(permissions),
        )

    raw_bindings = data.get("group_bindings") or {}
    if not isinstance(raw_bindings, dict):
        raise ProfileConfigError(f"{config_path} group_bindings must be a mapping")
    bindings: dict[str, tuple[str, ...]] = {}
    for group, profile_names in raw_bindings.items():
        if not isinstance(group, str) or not group:
            raise ProfileConfigError(f"{config_path} has an invalid group name")
        if not isinstance(profile_names, list) or not all(
            isinstance(item, str) for item in profile_names
        ):
            raise ProfileConfigError(
                f"{config_path} group {group!r} bindings must be a list of profile names"
            )
        missing = set(profile_names) - set(profiles)
        if missing:
            raise ProfileConfigError(
                f"{config_path} group {group!r} references unknown profile(s): "
                f"{', '.join(sorted(missing))}"
            )
        bindings[group] = tuple(sorted(set(profile_names)))

    return ProfileRegistry(
        version=version,
        profiles=MappingProxyType(profiles),
        group_bindings=MappingProxyType(bindings),
    )
