"""JSON Schema and manifest contract validation.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-CONTRACTS
# @arch-rel: REL-API-API-01

Validates asset definitions (base schema plus kind-specific configuration
schemas under contracts/kinds/), product trust declarations and Git-hosted
project manifests. Validation failures expose machine-readable field paths
and never coerce missing trust data to healthy. The validator also enforces
graph-level manifest invariants (unique assets, same-workspace links,
declared service principals), profile references and rejects inline secret
material in manifests; credentials must be secret-store references only.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable, Mapping

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from ..core.errors import DomainError
from ..domain.trust import parse_freshness_sla

DEFAULT_CONTRACTS_DIR = Path(__file__).resolve().parents[3] / "contracts"

SENSITIVE_KEY_PARTS = (
    "token",
    "secret",
    "password",
    "passwd",
    "private_key",
    "privatekey",
    "api_key",
    "apikey",
    "credential",
    "client_secret",
    "cookie",
)

ALLOWED_SUBJECT_KEY_SUFFIXES = ("_ref", "-ref", "ref")


class ContractValidationError(DomainError):
    def __init__(self, details: list[dict[str, str]], detail: str | None = None) -> None:
        first = details[0] if details else {"path": "", "message": "invalid document"}
        message = detail or f"contract validation failed at {first['path'] or '$'}: {first['message']}"
        super().__init__(
            422,
            "contract_validation_failed",
            message,
            details=details,
        )
        self.details = details


def _format_path(parts: Iterable[Any]) -> str:
    result = ""
    for part in parts:
        if isinstance(part, int):
            result += f"[{part}]"
        elif result:
            result += f".{part}"
        else:
            result = str(part)
    return result


def _is_secret_like_value(value: str) -> bool:
    lowered = value.strip().lower()
    if lowered.startswith("bearer "):
        return True
    if "-----begin " in lowered and "private key-----" in lowered:
        return True
    if lowered.startswith(("ghp_", "gho_", "github_pat_", "sk-")):
        return True
    return False


def find_secret_like_fields(
    value: Any, path: str = ""
) -> list[dict[str, str]]:
    """Find inline secret-looking keys/values that violate the no-secrets rule."""
    findings: list[dict[str, str]] = []
    if isinstance(value, Mapping):
        for raw_key, item in value.items():
            key = str(raw_key)
            child_path = f"{path}.{key}" if path else key
            lowered = key.lower()
            is_ref = lowered.endswith(ALLOWED_SUBJECT_KEY_SUFFIXES)
            if (
                any(part in lowered for part in SENSITIVE_KEY_PARTS)
                and not is_ref
            ):
                findings.append(
                    {
                        "path": child_path,
                        "message": (
                            "inline secret-like field is not allowed; use a "
                            "secret-store reference ending in _ref"
                        ),
                    }
                )
                continue
            findings.extend(find_secret_like_fields(item, child_path))
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            findings.extend(
                find_secret_like_fields(item, f"{path}[{index}]")
            )
    elif isinstance(value, str) and _is_secret_like_value(value):
        findings.append(
            {
                "path": path or "$",
                "message": "inline credential or token value is not allowed",
            }
        )
    return findings


class ContractValidator:
    def __init__(self, contracts_dir: str | Path | None = None) -> None:
        self.contracts_dir = (
            Path(contracts_dir) if contracts_dir is not None else DEFAULT_CONTRACTS_DIR
        )
        self.asset_schema = self._load_schema("asset.schema.json")
        self.trust_schema = self._load_schema("product-trust.schema.json")
        self.manifest_schema = self._load_schema("project-manifest.schema.json")
        kind_dir = self.contracts_dir / "kinds"
        self._kind_schemas: dict[str, dict[str, Any]] = {}
        if kind_dir.is_dir():
            for path in sorted(kind_dir.glob("*.schema.json")):
                kind = path.name[: -len(".schema.json")]
                self._kind_schemas[kind] = self._load_schema(
                    str(Path("kinds") / path.name)
                )
        resources = []
        for schema in (
            self.asset_schema,
            self.trust_schema,
            self.manifest_schema,
            *self._kind_schemas.values(),
        ):
            schema_id = schema.get("$id")
            if schema_id:
                resources.append((schema_id, Resource.from_contents(schema)))
        self.registry = Registry().with_resources(resources)
        self._asset_validator = Draft202012Validator(
            self.asset_schema, registry=self.registry
        )
        self._manifest_validator = Draft202012Validator(
            self.manifest_schema, registry=self.registry
        )
        self._trust_validator = Draft202012Validator(
            self.trust_schema, registry=self.registry
        )
        self._kind_validators = {
            kind: Draft202012Validator(schema, registry=self.registry)
            for kind, schema in self._kind_schemas.items()
        }

    def _load_schema(self, name: str) -> dict[str, Any]:
        import json

        path = self.contracts_dir / name
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise RuntimeError(f"cannot load contract schema {path}: {exc}") from exc
        if not isinstance(data, dict):
            raise RuntimeError(f"contract schema {path} must be a JSON object")
        return data

    @staticmethod
    def _schema_errors(
        validator: Draft202012Validator, document: Any
    ) -> list[dict[str, str]]:
        errors: list[dict[str, str]] = []
        for error in sorted(
            validator.iter_errors(document),
            key=lambda item: (_format_path(item.absolute_path), item.message),
        ):
            errors.append(
                {
                    "path": _format_path(error.absolute_path),
                    "message": error.message,
                }
            )
        return errors

    def _raise_if_errors(
        self,
        details: list[dict[str, str]],
        *,
        message: str = "contract validation failed",
    ) -> None:
        if details:
            raise ContractValidationError(details, message)

    def validate_product_trust(self, trust: Any, *, path: str = "trust") -> None:
        errors = self._schema_errors(self._trust_validator, trust)
        if errors:
            for item in errors:
                item["path"] = f"{path}.{item['path']}" if item["path"] else path
            raise ContractValidationError(errors)
        self._raise_if_secret_free(trust, path)

    def _raise_if_secret_free(self, document: Any, path: str) -> None:
        findings = find_secret_like_fields(document, path)
        if findings:
            raise ContractValidationError(findings)

    def _kind_errors(self, asset: Mapping[str, Any]) -> list[dict[str, str]]:
        kind = asset.get("kind")
        validator = self._kind_validators.get(kind)
        if validator is None:
            return [
                {
                    "path": "kind",
                    "message": f"no contract schema is registered for asset kind {kind!r}",
                }
            ]
        return self._schema_errors(validator, asset)

    @staticmethod
    def _semantic_errors(asset: Mapping[str, Any]) -> list[dict[str, str]]:
        errors: list[dict[str, str]] = []
        if parse_freshness_sla(asset.get("freshnessSla")) is None:
            errors.append(
                {
                    "path": "freshnessSla",
                    "message": (
                        "freshnessSla must be a duration such as '15 minutes' "
                        "or a schedule such as 'daily 06:00 UTC'"
                    ),
                }
            )
        trust = asset.get("trust") or {}
        lifecycle = trust.get("status")
        compatibility = (trust.get("compatibility") or {}).get(
            "schemaCompatibility"
        )
        if lifecycle in ("published", "deprecated") and compatibility == "none":
            errors.append(
                {
                    "path": "trust.compatibility.schemaCompatibility",
                    "message": (
                        "published or deprecated products require backward "
                        "or full schema compatibility"
                    ),
                }
            )
        return errors

    def validate_asset(self, asset: Any) -> None:
        errors = self._schema_errors(self._asset_validator, asset)
        if errors:
            raise ContractValidationError(errors)
        if not isinstance(asset, Mapping):
            raise ContractValidationError(
                [{"path": "", "message": "asset must be a JSON object"}]
            )
        errors = self._kind_errors(asset)
        if errors:
            raise ContractValidationError(errors)
        semantic = self._semantic_errors(asset)
        if semantic:
            raise ContractValidationError(semantic)
        self._raise_if_secret_free(asset, "")

    def validate_project_manifest(self, manifest: Any) -> None:
        errors = self._schema_errors(self._manifest_validator, manifest)
        if errors:
            raise ContractValidationError(errors)
        self._raise_if_secret_free(manifest, "")
        if not isinstance(manifest, dict):
            return
        spec = manifest.get("spec") or {}
        workspaces = spec.get("workspaces") or []
        declared_principals = {
            item.get("name")
            for item in (spec.get("servicePrincipals") or [])
            if isinstance(item, dict)
        }
        seen_assets: dict[str, str] = {}
        manifest_errors: list[dict[str, str]] = []
        for ws_index, workspace in enumerate(workspaces):
            ws_path = f"spec.workspaces[{ws_index}]"
            workspace_name = workspace.get("name")
            assets = workspace.get("assets") or []
            asset_ids = {
                asset.get("id")
                for asset in assets
                if isinstance(asset, dict)
            }
            for asset_index, asset in enumerate(assets):
                asset_path = f"{ws_path}.assets[{asset_index}]"
                if not isinstance(asset, dict):
                    continue
                asset_id = asset.get("id")
                if asset.get("workspaceId") != workspace_name:
                    manifest_errors.append(
                        {
                            "path": f"{asset_path}.workspaceId",
                            "message": (
                                "asset workspaceId must equal the enclosing "
                                f"workspace name {workspace_name!r}"
                            ),
                        }
                    )
                if asset_id in seen_assets:
                    manifest_errors.append(
                        {
                            "path": f"{asset_path}.id",
                            "message": (
                                f"duplicate asset id {asset_id!r}; first declared "
                                f"at {seen_assets[asset_id]}"
                            ),
                        }
                    )
                else:
                    seen_assets[str(asset_id)] = f"{asset_path}.id"
                if (
                    declared_principals
                    and asset.get("servicePrincipal") not in declared_principals
                ):
                    manifest_errors.append(
                        {
                            "path": f"{asset_path}.servicePrincipal",
                            "message": (
                                "asset servicePrincipal must be declared in "
                                "spec.servicePrincipals"
                            ),
                        }
                    )
                for item in self._kind_errors(asset):
                    manifest_errors.append(
                        {
                            "path": (
                                f"{asset_path}.{item['path']}"
                                if item["path"]
                                else asset_path
                            ),
                            "message": item["message"],
                        }
                    )
                for item in self._semantic_errors(asset):
                    manifest_errors.append(
                        {
                            "path": f"{asset_path}.{item['path']}",
                            "message": item["message"],
                        }
                    )
                links = asset.get("links") or []
                for link_index, link in enumerate(links):
                    if not isinstance(link, dict):
                        continue
                    target = link.get("targetAssetId")
                    if target not in asset_ids:
                        manifest_errors.append(
                            {
                                "path": f"{asset_path}.links[{link_index}].targetAssetId",
                                "message": (
                                    f"link target {target!r} is not declared in "
                                    f"workspace {workspace_name!r}"
                                ),
                            }
                        )
                    if target == asset_id:
                        manifest_errors.append(
                            {
                                "path": f"{asset_path}.links[{link_index}].targetAssetId",
                                "message": "asset link cannot target itself",
                            }
                        )
        self._raise_if_errors(manifest_errors)

    def validate_manifest_profiles(
        self, manifest: Any, known_profiles: Iterable[str]
    ) -> None:
        if not isinstance(manifest, Mapping):
            return
        known = set(known_profiles)
        spec = manifest.get("spec") or {}
        errors: list[dict[str, str]] = []
        project_profile = spec.get("projectProfile")
        if project_profile not in known:
            errors.append(
                {
                    "path": "spec.projectProfile",
                    "message": (
                        f"projectProfile {project_profile!r} is not a known "
                        "project profile"
                    ),
                }
            )
        for index, principal in enumerate(spec.get("servicePrincipals") or []):
            if not isinstance(principal, Mapping):
                continue
            profile = principal.get("projectProfile")
            if profile not in known:
                errors.append(
                    {
                        "path": f"spec.servicePrincipals[{index}].projectProfile",
                        "message": (
                            f"projectProfile {profile!r} is not a known project profile"
                        ),
                    }
                )
        for ws_index, workspace in enumerate(spec.get("workspaces") or []):
            if not isinstance(workspace, Mapping):
                continue
            for asset_index, asset in enumerate(workspace.get("assets") or []):
                if not isinstance(asset, Mapping):
                    continue
                profile = asset.get("projectProfile")
                if profile not in known:
                    errors.append(
                        {
                            "path": (
                                f"spec.workspaces[{ws_index}].assets"
                                f"[{asset_index}].projectProfile"
                            ),
                            "message": (
                                f"projectProfile {profile!r} is not a known "
                                "project profile"
                            ),
                        }
                    )
        self._raise_if_errors(errors)
