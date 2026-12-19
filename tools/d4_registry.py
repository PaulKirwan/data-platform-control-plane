"""D4 v1.1 cross-sidecar registry (`d4.registry.yaml`).

A registry maps system IDs to independently owned sidecars. It is optional for
single-system repositories and required when a sidecar declares a relationship
to a node in another registered system.

Shape:

    registry_version: "1.0"
    systems:
      - id: SYS-PAY
        sidecar: systems/pay/system.arch.yaml
        version: "1.0.0"
      - id: SYS-BILLING
        sidecar: systems/billing/system.arch.yaml
        version: "1.4.0"

Paths resolve relative to the registry file. The registry never fetches remote
sidecars; CI materialises local paths before linting.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Optional

import yaml

from d4_model import ID_PATTERNS

REGISTRY_FILENAME = "d4.registry.yaml"
REGISTRY_VERSION = "1.0"
TOP_LEVEL_KEYS = {"registry_version", "systems"}
SYSTEM_KEYS = {"id", "sidecar", "version", "ref"}


class RegistryError(Exception):
    """A malformed or unusable D4 registry file."""


@dataclass(frozen=True)
class RegistryEntry:
    system_id: str
    sidecar: Path
    version: Optional[str] = None
    ref: Optional[str] = None


@dataclass(frozen=True)
class D4Registry:
    path: Path
    systems: dict[str, RegistryEntry]

    def sidecars(self) -> list[Path]:
        return [entry.sidecar for entry in self.systems.values()]


def _optional_string(value: Any, label: str) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        raise RegistryError(f"{label} must be a non-empty string")
    return value


def load_registry(path: str | Path) -> D4Registry:
    registry_path = Path(path).expanduser().resolve()
    if not registry_path.is_file():
        raise RegistryError(f"registry file not found: {registry_path}")
    try:
        data = yaml.safe_load(registry_path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise RegistryError(f"cannot read {registry_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise RegistryError(f"{registry_path} must contain a mapping")

    unknown = sorted(set(data) - TOP_LEVEL_KEYS)
    if unknown:
        raise RegistryError(
            f"{registry_path} has unknown key(s): {', '.join(unknown)}"
        )

    version = data.get("registry_version")
    if not isinstance(version, str) or not version:
        raise RegistryError(f"{registry_path} must declare registry_version")
    if version.split(".", 1)[0] != REGISTRY_VERSION.split(".", 1)[0]:
        raise RegistryError(
            f"{registry_path} has registry_version {version!r}; "
            f"this tool supports {REGISTRY_VERSION}"
        )

    raw_systems = data.get("systems")
    if not isinstance(raw_systems, list) or not raw_systems:
        raise RegistryError(f"{registry_path}: systems must be a non-empty list")

    base = registry_path.parent
    systems: dict[str, RegistryEntry] = {}
    seen_paths: dict[Path, str] = {}
    for index, entry in enumerate(raw_systems):
        if not isinstance(entry, dict):
            raise RegistryError(
                f"{registry_path}: systems[{index}] must be a mapping"
            )
        unknown = sorted(set(entry) - SYSTEM_KEYS)
        if unknown:
            raise RegistryError(
                f"{registry_path}: systems[{index}] has unknown key(s): "
                f"{', '.join(unknown)}"
            )
        system_id = entry.get("id")
        if not isinstance(system_id, str) or not ID_PATTERNS["SYS"].match(system_id):
            raise RegistryError(
                f"{registry_path}: systems[{index}].id must be a SYS-* ID"
            )
        if system_id in systems:
            raise RegistryError(
                f"{registry_path}: duplicate system id {system_id!r}"
            )
        raw_sidecar = entry.get("sidecar")
        if not isinstance(raw_sidecar, str) or not raw_sidecar:
            raise RegistryError(
                f"{registry_path}: systems[{index}] must declare sidecar"
            )
        sidecar = Path(raw_sidecar).expanduser()
        if not sidecar.is_absolute():
            sidecar = base / sidecar
        sidecar = sidecar.resolve()
        if not sidecar.is_file():
            raise RegistryError(
                f"{registry_path}: sidecar not found for {system_id}: {sidecar}"
            )
        if sidecar in seen_paths:
            raise RegistryError(
                f"{registry_path}: duplicate sidecar for {system_id} and "
                f"{seen_paths[sidecar]}: {sidecar}"
            )
        version_value = _optional_string(
            entry.get("version"), f"systems[{index}].version"
        )
        ref_value = _optional_string(entry.get("ref"), f"systems[{index}].ref")
        systems[system_id] = RegistryEntry(
            system_id=system_id,
            sidecar=sidecar,
            version=version_value,
            ref=ref_value,
        )
        seen_paths[sidecar] = system_id

    return D4Registry(registry_path, systems)


def discover_registry(sidecar_paths: Iterable[str]) -> Optional[Path]:
    """Find a single d4.registry.yaml next to the supplied sidecars."""
    candidates = {
        Path(path).resolve().parent / REGISTRY_FILENAME
        for path in sidecar_paths
    }
    existing = sorted(path for path in candidates if path.is_file())
    if not existing:
        return None
    if len(existing) > 1:
        joined = ", ".join(str(path) for path in existing)
        raise RegistryError(
            "multiple d4.registry.yaml files found; pass --registry explicitly: "
            + joined
        )
    return existing[0]


def system_of(node_id: str) -> Optional[str]:
    """Return the SYS-* prefix of a fully qualified node ID, if any."""
    if node_id.startswith("SYS-") and "." in node_id:
        return node_id.split(".", 1)[0]
    return None
