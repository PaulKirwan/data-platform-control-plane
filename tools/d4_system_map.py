"""Registry-level D4 system map.

Cross-system relationships are validated by the linter but intentionally omitted
from per-sidecar L1/L2/L3 views. This module builds and renders the optional
registry-level system map.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Tuple

from d4_model import GENERATOR
from d4_registry import D4Registry, system_of
from d4_theme import (
    DEFAULT_THEME,
    is_default_theme,
    theme_name,
    theme_sha256,
)

GOVERNANCE_COLOR = "#7C3AED"


def registry_sha256(registry: D4Registry) -> str:
    """Hash the registry content without absolute checkout paths."""
    base = registry.path.parent
    systems = []
    for entry in sorted(registry.systems.values(), key=lambda item: item.system_id):
        try:
            sidecar = str(entry.sidecar.relative_to(base))
        except ValueError:
            sidecar = entry.sidecar.name
        systems.append({
            "id": entry.system_id,
            "sidecar": sidecar.replace("\\", "/"),
            "version": entry.version,
            "ref": entry.ref,
        })
    canonical = json.dumps(
        systems, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_system_map(registry: D4Registry,
                     models: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    systems = []
    for system_id in sorted(registry.systems):
        model = models.get(system_id, {})
        systems.append({
            "id": system_id,
            "name": model.get("system", {}).get("name", system_id),
        })

    edges: Dict[Tuple[str, str, bool], Dict[str, Any]] = {}
    for system_id, model in models.items():
        for rel in model.get("system", {}).get("relationships", []) or []:
            target_system = system_of(rel.get("target", ""))
            if not target_system or target_system == system_id:
                continue
            if target_system not in registry.systems:
                continue
            sync = bool(rel.get("sync", True))
            key = (system_id, target_system, sync)
            bucket = edges.setdefault(key, {
                "source": system_id,
                "target": target_system,
                "sync": sync,
                "rel_ids": [],
                "labels": [],
            })
            bucket["rel_ids"].append(f"{system_id}/{rel['id']}")
            label = rel.get("label")
            if label:
                bucket["labels"].append(label)

    ordered_edges = []
    for key in sorted(edges, key=lambda item: (item[0], item[1], not item[2])):
        bucket = edges[key]
        bucket["rel_ids"] = sorted(set(bucket["rel_ids"]))
        bucket["labels"] = sorted(set(bucket["labels"]))
        ordered_edges.append(bucket)
    return {"systems": systems, "edges": ordered_edges}


def _alias(system_id: str) -> str:
    return "s_" + re.sub(r"[^A-Za-z0-9_]", "_", system_id)


def _esc(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def system_map_header(registry: D4Registry, map_data: Dict[str, Any],
                      theme: Optional[Dict[str, Any]] = None) -> str:
    theme = theme or DEFAULT_THEME
    theme_fields = ""
    if not is_default_theme(theme):
        theme_fields = (
            f" theme-name={theme_name(theme)} theme-sha256={theme_sha256(theme)}"
        )
    return (
        f"d4-generated: registry-sha256={registry_sha256(registry)}"
        f"{theme_fields} systems={len(map_data['systems'])}"
        f" edges={len(map_data['edges'])} target=system-map "
        f"generator={GENERATOR}"
    )


def render_system_map_mermaid(registry: D4Registry, map_data: Dict[str, Any],
                              theme: Optional[Dict[str, Any]] = None) -> str:
    theme = theme or DEFAULT_THEME
    boundary = theme["palette"]["system_boundary"]
    header = system_map_header(registry, map_data, theme)
    lines = [
        f"%% {header}",
        "flowchart LR",
        f"  classDef system fill:{boundary['fill']},stroke:{boundary['stroke']},"
        f"stroke-width:2px,color:{boundary['text']}",
    ]
    for system in map_data["systems"]:
        lines.append(
            f'  {_alias(system["id"])}["[{system["id"]}] '
            f'{_esc(system["name"])}"]:::system'
        )
    index = 0
    for edge in map_data["edges"]:
        arrow = "-->" if edge["sync"] else "-.->"
        label = "[" + ", ".join(edge["rel_ids"]) + "]"
        if edge["labels"]:
            label += " " + "; ".join(edge["labels"])
        lines.append(
            f'  {_alias(edge["source"])} {arrow}|"{_esc(label)}"| '
            f'{_alias(edge["target"])}'
        )
        lines.append(
            f"  linkStyle {index} stroke:{GOVERNANCE_COLOR},stroke-width:2px,"
            f"color:{GOVERNANCE_COLOR}"
        )
        index += 1
    return "\n".join(lines) + "\n"
