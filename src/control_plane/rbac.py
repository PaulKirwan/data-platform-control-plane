"""Server-side project-profile permission evaluation.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-RBAC
# @arch-rel: REL-API-API-04

Permissions come only from OIDC security-group bindings to versioned project
profiles. Both human users and product service principals go through exactly
the same evaluation path.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .identity import AuthError, Principal
from .profiles import ProjectProfile, ProfileRegistry


@dataclass(frozen=True)
class AuthorizationDecision:
    principal_subject: str
    principal_kind: str
    permission: str
    allowed: bool
    profiles: tuple[ProjectProfile, ...]
    profile_versions: Mapping[str, str]

    def as_dict(self) -> dict[str, Any]:
        return {
            "principal": {
                "subject": self.principal_subject,
                "kind": self.principal_kind,
            },
            "permission": self.permission,
            "allowed": self.allowed,
            "profiles": [profile.as_dict() for profile in self.profiles],
            "profile_versions": dict(self.profile_versions),
        }


class PermissionDenied(AuthError):
    def __init__(self, principal: Principal, decision: AuthorizationDecision) -> None:
        super().__init__(
            403,
            f"permission {decision.permission!r} is not granted by the "
            "principal's security groups and project profiles",
            "forbidden",
        )
        self.principal = principal
        self.decision = decision


class Authorizer:
    def __init__(self, registry: ProfileRegistry) -> None:
        self.registry = registry

    def profiles_for(self, principal: Principal) -> tuple[ProjectProfile, ...]:
        return self.registry.profiles_for_groups(principal.groups)

    def permissions_for(self, principal: Principal) -> frozenset[str]:
        return self.registry.permissions_for_groups(principal.groups)

    def decision(self, principal: Principal, permission: str) -> AuthorizationDecision:
        profiles = self.profiles_for(principal)
        allowed = permission in self.registry.permissions_for_groups(principal.groups)
        return AuthorizationDecision(
            principal_subject=principal.subject,
            principal_kind=principal.kind,
            permission=permission,
            allowed=allowed,
            profiles=profiles,
            profile_versions=self.registry.profile_versions(profiles),
        )

    def require(self, principal: Principal, permission: str) -> AuthorizationDecision:
        decision = self.decision(principal, permission)
        if not decision.allowed:
            raise PermissionDenied(principal, decision)
        return decision
