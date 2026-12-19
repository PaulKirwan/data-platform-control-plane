"""D4 v1.1 project configuration (`d4.config.yaml`).

The config file supplies default source, test, and IaC roots so a project does
not have to repeat every root on every linter invocation. It is intentionally
limited to paths and defaults; it does not carry model semantics.

Shape:

    config_version: "1.0"
    docs_dir: docs
    theme: ./themes/acme.yaml
    src: [src, apps]
    tests: [tests]
    iac: [iac, compose]
    sidecars:
      - path: system.arch.yaml
        src: [src, apps]
        tests: [tests]
        iac: [iac, compose]

Precedence: explicit CLI roots > sidecar entry > top-level roots. Relative paths
are resolved against the config file's directory.
"""

from __future__ import annotations

import fnmatch
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Optional

import yaml

CONFIG_FILENAME = "d4.config.yaml"
CONFIG_VERSION = "1.0"
DEFAULT_DOCS_DIR = "docs"
ROOT_KEYS = ("src", "tests", "iac")
TOP_LEVEL_KEYS = {
    "config_version", "docs_dir", *ROOT_KEYS, "sidecars", "theme",
}
SIDECAR_KEYS = {"path", *ROOT_KEYS}


class ConfigError(Exception):
    """A malformed or unusable D4 config file."""


@dataclass(frozen=True)
class D4Config:
    path: Path
    roots: dict[str, list[str]]
    sidecar_roots: dict[str, dict[str, list[str]]]
    theme: Optional[str] = None
    docs_dir: str = DEFAULT_DOCS_DIR

    def roots_for(self, sidecar_path: str, category: str) -> list[str]:
        """Return configured roots for one sidecar/category, with fallback."""
        if category not in ROOT_KEYS:
            raise ConfigError(f"unknown root category: {category}")
        resolved = os.path.normpath(str(Path(sidecar_path).resolve()))
        sidecar = self.sidecar_roots.get(resolved, {})
        return sidecar.get(category, self.roots.get(category, []))


def _string_list(value: Any, label: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ConfigError(f"{label} must be a list of strings")
    return [item for item in value if item]


def _resolve_roots(values: list[str], base: Path) -> list[str]:
    resolved: list[str] = []
    for value in values:
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = base / path
        resolved.append(str(path.resolve()))
    return resolved


def _normalise_sidecar(path_value: str, base: Path) -> str:
    path = Path(path_value).expanduser()
    if not path.is_absolute():
        path = base / path
    return os.path.normpath(str(path.resolve()))


def load_config(path: str | Path) -> D4Config:
    config_path = Path(path).expanduser().resolve()
    if not config_path.is_file():
        raise ConfigError(f"config file not found: {config_path}")
    try:
        data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"cannot read {config_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{config_path} must contain a mapping")

    unknown = sorted(set(data) - TOP_LEVEL_KEYS)
    if unknown:
        raise ConfigError(
            f"{config_path} has unknown key(s): {', '.join(unknown)}"
        )

    version = data.get("config_version")
    if not isinstance(version, str) or not version:
        raise ConfigError(f"{config_path} must declare config_version")
    if version.split(".", 1)[0] != CONFIG_VERSION.split(".", 1)[0]:
        raise ConfigError(
            f"{config_path} has config_version {version!r}; "
            f"this tool supports {CONFIG_VERSION}"
        )

    base = config_path.parent
    docs_value = data.get("docs_dir", DEFAULT_DOCS_DIR)
    if not isinstance(docs_value, str) or not docs_value:
        raise ConfigError(f"{config_path}: docs_dir must be a non-empty path")
    docs_path = Path(docs_value).expanduser()
    if docs_path.is_absolute():
        raise ConfigError(f"{config_path}: docs_dir must be relative")
    docs_resolved = (base / docs_path).resolve()
    if not docs_resolved.is_relative_to(base.resolve()):
        raise ConfigError(f"{config_path}: docs_dir must stay inside the project")
    docs_dir = os.path.relpath(docs_resolved, base.resolve())

    theme_value = data.get("theme")
    theme: Optional[str] = None
    if theme_value is not None:
        if not isinstance(theme_value, str) or not theme_value:
            raise ConfigError(f"{config_path}: theme must be a non-empty path")
        theme_path = Path(theme_value).expanduser()
        if not theme_path.is_absolute():
            theme_path = base / theme_path
        theme = str(theme_path.resolve())

    roots = {
        key: _resolve_roots(_string_list(data.get(key), key), base)
        for key in ROOT_KEYS
    }

    sidecar_roots: dict[str, dict[str, list[str]]] = {}
    raw_sidecars = data.get("sidecars") or []
    if not isinstance(raw_sidecars, list):
        raise ConfigError(f"{config_path}: sidecars must be a list")
    for index, entry in enumerate(raw_sidecars):
        if not isinstance(entry, dict):
            raise ConfigError(
                f"{config_path}: sidecars[{index}] must be a mapping"
            )
        unknown = sorted(set(entry) - SIDECAR_KEYS)
        if unknown:
            raise ConfigError(
                f"{config_path}: sidecars[{index}] has unknown key(s): "
                f"{', '.join(unknown)}"
            )
        raw_path = entry.get("path")
        if not isinstance(raw_path, str) or not raw_path:
            raise ConfigError(
                f"{config_path}: sidecars[{index}] must declare path"
            )
        key = _normalise_sidecar(raw_path, base)
        if key in sidecar_roots:
            raise ConfigError(
                f"{config_path}: duplicate sidecar entry for {raw_path!r}"
            )
        sidecar_roots[key] = {
            category: _resolve_roots(
                _string_list(entry.get(category), f"sidecars[{index}].{category}"),
                base,
            )
            for category in ROOT_KEYS
            if category in entry
        }

    return D4Config(config_path, roots, sidecar_roots, theme, docs_dir)


def discover_config(sidecar_paths: Iterable[str]) -> Optional[Path]:
    """Find a single d4.config.yaml next to the supplied sidecars."""
    candidates = {
        Path(path).resolve().parent / CONFIG_FILENAME
        for path in sidecar_paths
    }
    existing = sorted(path for path in candidates if path.is_file())
    if not existing:
        return None
    if len(existing) > 1:
        joined = ", ".join(str(path) for path in existing)
        raise ConfigError(
            "multiple d4.config.yaml files found; pass --config explicitly: "
            + joined
        )
    return existing[0]


def resolve_roots(
    cli_roots: list[str],
    config: Optional[D4Config],
    category: str,
    sidecar_paths: Iterable[str],
) -> list[str]:
    """Resolve roots with CLI > sidecar entry > top-level precedence."""
    if cli_roots:
        return list(cli_roots)
    if config is None:
        return []
    paths = list(sidecar_paths)
    merged: list[str] = []
    for path in paths:
        merged.extend(config.roots_for(path, category))
    # Deduplicate while preserving order.
    return list(dict.fromkeys(merged))


def resolve_output_path(sidecar_path: str, output: str,
                        docs_dir: str = DEFAULT_DOCS_DIR,
                        project_root: Optional[str] = None) -> str:
    """Resolve a render-target output path.

    Outputs containing ``{docs}`` resolve against the project root using
    ``docs_dir``; other outputs keep the v1.0 sidecar-relative behavior.
    """
    if "{docs}" in output:
        root = Path(project_root).resolve() if project_root else (
            Path(sidecar_path).resolve().parent
        )
        relative = output.replace("{docs}", docs_dir)
        return os.path.normpath(str((root / relative).resolve()))
    return os.path.normpath(
        str((Path(sidecar_path).resolve().parent / output).resolve())
    )
