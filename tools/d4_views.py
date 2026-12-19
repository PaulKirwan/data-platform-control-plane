"""D4 named view configuration (`d4.views.yaml`)."""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import jsonschema
import yaml

from d4_config import DEFAULT_DOCS_DIR, resolve_output_path

VIEW_VERSION = "1.0"
VIEW_FILENAME = "d4.views.yaml"
SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schema" / "d4-views.schema.json"


class ViewError(Exception):
    """A malformed or unusable D4 view file."""


@dataclass(frozen=True)
class ViewSpec:
    id: str
    name: str
    sidecar: Path
    level: int
    format: str
    output: str
    focus: Optional[str]
    include: dict[str, Any]
    exclude: dict[str, Any]
    budget: dict[str, Any]


@dataclass(frozen=True)
class ViewsFile:
    path: Path
    views: dict[str, ViewSpec]

    def for_sidecar(self, sidecar: Path) -> list[ViewSpec]:
        resolved = sidecar.resolve()
        return [
            view for view in self.views.values()
            if view.sidecar == resolved
        ]


def _load_schema() -> dict[str, Any]:
    if not SCHEMA_PATH.is_file():
        raise ViewError(f"view schema not found: {SCHEMA_PATH}")
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def load_views(path: str | Path) -> ViewsFile:
    view_path = Path(path).expanduser().resolve()
    if not view_path.is_file():
        raise ViewError(f"view file not found: {view_path}")
    try:
        data = yaml.safe_load(view_path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise ViewError(f"cannot read {view_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ViewError(f"{view_path} must contain a mapping")
    try:
        jsonschema.validate(data, _load_schema())
    except jsonschema.SchemaError as exc:
        raise ViewError(f"invalid view schema: {exc.message}") from exc
    except jsonschema.ValidationError as exc:
        location = ".".join(str(part) for part in exc.absolute_path)
        where = f" at {location}" if location else ""
        raise ViewError(f"{view_path}: {exc.message}{where}") from exc

    version = str(data.get("view_version", ""))
    if version.split(".", 1)[0] != VIEW_VERSION.split(".", 1)[0]:
        raise ViewError(
            f"{view_path}: view_version {version!r}; expected {VIEW_VERSION}"
        )

    base = view_path.parent
    views: dict[str, ViewSpec] = {}
    for index, entry in enumerate(data.get("views", [])):
        view_id = entry["id"]
        if view_id in views:
            raise ViewError(f"{view_path}: duplicate view id {view_id!r}")
        sidecar = Path(entry["sidecar"]).expanduser()
        if not sidecar.is_absolute():
            sidecar = base / sidecar
        views[view_id] = ViewSpec(
            id=view_id,
            name=entry.get("name", view_id),
            sidecar=sidecar.resolve(),
            level=int(entry["level"]),
            format=entry["format"],
            output=entry["output"],
            focus=entry.get("focus"),
            include=entry.get("include") or {},
            exclude=entry.get("exclude") or {},
            budget=entry.get("budget") or {},
        )
    return ViewsFile(view_path, views)


def discover_views(paths: list[str]) -> Optional[Path]:
    candidates = {
        Path(path).resolve().parent / VIEW_FILENAME for path in paths
    }
    existing = sorted(path for path in candidates if path.is_file())
    if not existing:
        return None
    if len(existing) > 1:
        joined = ", ".join(str(path) for path in existing)
        raise ViewError(
            "multiple d4.views.yaml files found; pass --views explicitly: "
            + joined
        )
    return existing[0]


def _classification_matches(value: str, wanted: list[str]) -> bool:
    if not wanted:
        return True
    return any(value == item or value.startswith(item + ":") for item in wanted)


def _filter_matches(rel: dict[str, Any], filters: dict[str, Any]) -> bool:
    if not filters:
        return True
    ids = filters.get("ids") or []
    if ids and rel.get("id") not in ids:
        return False
    protocols = filters.get("protocols") or []
    if protocols and rel.get("protocol") not in protocols:
        return False
    classifications = filters.get("classifications") or []
    if classifications and not _classification_matches(
        rel.get("data_classification", ""), classifications
    ):
        return False
    statuses = filters.get("statuses") or []
    if statuses and rel.get("status", "active") not in statuses:
        return False
    return True


def filter_model(model: dict[str, Any], view: ViewSpec) -> dict[str, Any]:
    """Return a copy of the model filtered to the view's relationships."""
    filtered = copy.deepcopy(model)
    system = filtered.get("system", {})
    relationships = []
    for rel in system.get("relationships", []) or []:
        if view.include and not _filter_matches(rel, view.include):
            continue
        if view.exclude and _filter_matches(rel, view.exclude):
            continue
        relationships.append(rel)
    system["relationships"] = relationships

    endpoints: set[str] = set()
    for rel in relationships:
        endpoints.add(rel.get("source", ""))
        endpoints.add(rel.get("target", ""))

    containers = []
    for container in system.get("containers", []) or []:
        components = [
            comp for comp in container.get("components", []) or []
            if comp.get("id") in endpoints
            or (view.level == 3 and container.get("id") == view.focus)
        ]
        keep = (
            container.get("id") in endpoints
            or bool(components)
            or (view.level == 3 and container.get("id") == view.focus)
        )
        if keep:
            container = copy.deepcopy(container)
            container["components"] = components
            containers.append(container)
    system["containers"] = containers
    system["externals"] = [
        ext for ext in system.get("externals", []) or []
        if ext.get("id") in endpoints
    ]
    system["persons"] = [
        person for person in system.get("persons", []) or []
        if person.get("id") in endpoints
    ]
    return filtered


def view_output_path(view: ViewSpec, docs_dir: str = DEFAULT_DOCS_DIR,
                     project_root: Optional[str] = None) -> str:
    return resolve_output_path(
        str(view.sidecar), view.output, docs_dir, project_root
    )
