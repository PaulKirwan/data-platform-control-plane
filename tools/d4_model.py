#!/usr/bin/env python3
"""D4 shared model: loading, validation, filtering, aggregation, hashing.

Used by both tools/d4_compile.py (compiler) and the root linter so that
canonicalization and zoom-level semantics can never diverge between the two
tools (spec specification.md v2.1.0 §3, §4.6; tool contracts
compiler.md §3–§5, linter.md §3–§8).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------- diagnostics

DIAG_CODES = {
    "parse": "D4-E001",
    "schema": "D4-E002",
    "id": "D4-E003",
    "endpoint": "D4-E004",
    "focus": "D4-E005",
    "target": "D4-E006",
    "io": "D4-E007",
    "placeholder": "D4-E008",
    "lint_parse": "D4-L002",
    "lint_placeholder": "D4-L008",
    "lint_dsl_dup": "D4-L009",
    "lint_broken_link": "D4-L044",
    "lint_index_missing": "D4-L045",
    "lint_isolated": "D4-L046",
    "lint_duplicate_in_artifact": "D4-L047",
    "lint_reader": "D4-L062",
    "lint_schema": "D4-L003",
    "lint_dup": "D4-L001",
    "lint_endpoint": "D4-L004",
    "lint_status": "D4-L005",
    "lint_focus": "D4-L006",
    "lint_target": "D4-L007",
    "lint_orphan_node": "D4-L011",
    "lint_orphan_rel": "D4-L012",
    "lint_ghost_node": "D4-L013",
    "lint_ghost_rel": "D4-L014",
    "lint_ticket": "D4-L010",
    "lint_header": "D4-L020",
    "lint_drift": "D4-L021",
    "lint_sidecar_hash": "D4-L022",
    "lint_schema_version": "D4-L023",
    "lint_mtime": "D4-L024",
}


class Diag:
    """One structured diagnostic."""

    def __init__(self, code: str, severity: str, message: str,
                 path: str = "", id: Optional[str] = None):
        self.code = code
        self.severity = severity
        self.message = message
        self.path = path
        self.id = id

    def to_dict(self) -> Dict[str, Any]:
        out = {"code": self.code, "severity": self.severity, "message": self.message}
        if self.path:
            out["path"] = self.path
        if self.id is not None:
            out["id"] = self.id
        return out


class ModelError(Exception):
    """Fatal model error; carries a diagnostic."""

    def __init__(self, diag: Diag):
        super().__init__(diag.message)
        self.diag = diag


# ---------------------------------------------------------------------- regex

ID_PATTERNS = {
    "SYS": re.compile(r"^SYS-[A-Z0-9]+(-[A-Z0-9]+)*$"),
    "CNT": re.compile(r"^SYS-[A-Z0-9-]+\.CNT-[A-Z0-9-]+$"),
    "CMP": re.compile(r"^SYS-[A-Z0-9-]+\.CNT-[A-Z0-9-]+\.CMP-[A-Z0-9-]+$"),
    "EXT": re.compile(r"^EXT-[A-Z0-9]+(-[A-Z0-9]+)*$"),
    "PER": re.compile(r"^PER-[A-Z0-9]+(-[A-Z0-9]+)*$"),
    "REL": re.compile(r"^REL-[A-Z0-9]+(-[A-Z0-9]+)*-[A-Z0-9]+(-[A-Z0-9]+)*-[0-9]{2}$"),
}

VERSION = "2.14.0"
SCHEMA_VERSION = "1.0"
GENERATOR = f"d4-compiler/{VERSION}"
SUPPORTED_TARGETS = ("mermaid", "drawio", "plantuml", "structurizr", "markdown", "architecture-index")

# ----------------------------------------------------------------- YAML load


class _UnusedPlaceholder:  # pragma: no cover - replaced below
    pass


def _build_loader():
    import yaml

    class UniqueKeyLoader(yaml.SafeLoader):
        pass

    def _construct_mapping(loader, node, deep=False):
        keys = set()
        for key_node, _ in node.value:
            key = loader.construct_object(key_node, deep=deep)
            try:
                frozen = json.dumps(key, sort_keys=True, default=str)
            except (TypeError, ValueError):
                frozen = repr(key)
            if frozen in keys:
                raise yaml.constructor.ConstructorError(
                    None, None, f"duplicate key {key!r} in mapping", key_node.start_mark)
            keys.add(frozen)
        return yaml.SafeLoader.construct_mapping(loader, node, deep)

    UniqueKeyLoader.add_constructor(
        yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)
    return yaml, UniqueKeyLoader


yaml, _UniqueKeyLoader = _build_loader()  # type: ignore[assignment]


def load_sidecar_text(text: str, path: str) -> Dict[str, Any]:
    """Parse YAML with duplicate-key detection (D4-E001 / D4-L002)."""
    code = DIAG_CODES["parse"]
    try:
        data = yaml.load(text, Loader=_UniqueKeyLoader)  # type: ignore[has-type]
    except yaml.YAMLError as exc:  # type: ignore[has-type]
        raise ModelError(Diag(code, "error", f"YAML parse error: {exc}", path))
    if not isinstance(data, dict):
        raise ModelError(Diag(code, "error", "sidecar must be a YAML mapping", path))
    return data


PLACEHOLDER_RE = re.compile(r"\{\{[^}]*\}\}")


def placeholder_count(value: Any) -> int:
    """Count unfilled {{...}} placeholders in a parsed sidecar."""
    if isinstance(value, str):
        return len(PLACEHOLDER_RE.findall(value))
    if isinstance(value, dict):
        return sum(placeholder_count(v) for v in value.values())
    if isinstance(value, list):
        return sum(placeholder_count(v) for v in value)
    return 0


def load_sidecar_file(path: str) -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        raise ModelError(Diag(DIAG_CODES["io"], "error", f"cannot read {path}: {exc}", path))
    return load_sidecar_text(text, path)


# ------------------------------------------------------------ schema validate


def validate_schema(model: Dict[str, Any], schema_path: str, path: str,
                    code: str = "D4-E002") -> List[Diag]:
    from jsonschema import Draft202012Validator

    try:
        with open(schema_path, "r", encoding="utf-8") as fh:
            schema = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ModelError(Diag(DIAG_CODES["io"], "error",
                              f"cannot load schema {schema_path}: {exc}", path))
    validator = Draft202012Validator(schema)
    diags: List[Diag] = []
    for err in sorted(validator.iter_errors(model), key=lambda e: (list(e.absolute_path), e.message)):
        where = ".".join(str(p) for p in err.absolute_path) or "<root>"
        diags.append(Diag(code, "error", f"{where}: {err.message}", path))
    return diags


def check_schema_version(model: Dict[str, Any], path: str) -> List[Diag]:
    """Major mismatch MUST fail; minor mismatch SHOULD warn (spec §2.10)."""
    version = model.get("schema_version", "")
    major, minor = version.split(".", 1)
    want_major, want_minor = SCHEMA_VERSION.split(".")
    if major != want_major:
        return [Diag(DIAG_CODES["schema"], "error",
                     f"schema_version {version} has a different MAJOR than {SCHEMA_VERSION}; "
                     "refusing to process", path)]
    diags: List[Diag] = []
    if minor != want_minor:
        diags.append(Diag(DIAG_CODES["schema"], "warning",
                          f"schema_version {version} differs from {SCHEMA_VERSION} by MINOR; "
                          "continuing", path))
    return diags


# ------------------------------------------------------------ apply defaults


def apply_defaults(model: Dict[str, Any]) -> None:
    """status: active, sync: true (spec §3.1 step 1). Mutates in place."""
    sys_model = model.get("system", {})
    for key in ("containers", "externals", "persons", "relationships"):
        for entity in sys_model.get(key, []) or []:
            if key in ("containers", "relationships"):
                entity.setdefault("status", "active")
            if key == "relationships":
                entity.setdefault("sync", True)
            if key == "containers":
                for comp in entity.get("components", []) or []:
                    comp.setdefault("status", "active")


# ----------------------------------------------------------- model validation


def collect_entities(model: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """ID → entity for SYS/CNT/CMP/EXT/PER."""
    sys_model = model.get("system", {})
    out: Dict[str, Dict[str, Any]] = {}
    out[sys_model["id"]] = {"kind": "SYS", "id": sys_model["id"], "name": sys_model["name"]}
    for cnt in sys_model.get("containers", []) or []:
        out[cnt["id"]] = dict(cnt, kind="CNT")
        for cmp_ in cnt.get("components", []) or []:
            out[cmp_["id"]] = dict(cmp_, kind="CMP")
    for ext in sys_model.get("externals", []) or []:
        out[ext["id"]] = dict(ext, kind="EXT")
    for per in sys_model.get("persons", []) or []:
        out[per["id"]] = dict(per, kind="PER")
    return out


def _system_of(node_id: str) -> Optional[str]:
    if node_id.startswith("SYS-") and "." in node_id:
        return node_id.split(".", 1)[0]
    return None


def validate_model(model: Dict[str, Any], path: str,
                   codes: Optional[Dict[str, str]] = None,
                   registry_entities: Optional[Dict[str, Dict[str, Any]]] = None,
                   allow_cross_system: bool = False) -> List[Diag]:
    """Cross-field checks: IDs, endpoints, self-edges, status, focus rules.

    ``codes`` maps check categories to diagnostic codes; defaults are the
    compiler's D4-E* codes. The linter passes its D4-L* codes.

    ``registry_entities`` maps a system ID to its collected entities. When
    supplied, a relationship target in another registered system resolves.
    ``allow_cross_system`` accepts a syntactically valid cross-system target
    without checking it; the per-sidecar compiler uses this because it does not
    load the registry.
    """
    c = {"id": "D4-E003", "endpoint": "D4-E004", "status": "D4-E005",
         "focus": "D4-E005", "target": "D4-E006"}
    if codes:
        c.update(codes)

    diags: List[Diag] = []
    entities = collect_entities(model)
    sys_model = model.get("system", {})

    # duplicate IDs within this sidecar
    seen: Dict[str, str] = {}
    id_sources: List[Tuple[str, str]] = [(sys_model.get("id", ""), "SYS")]
    for cnt in sys_model.get("containers", []) or []:
        id_sources.append((cnt["id"], "CNT"))
        for cmp_ in cnt.get("components", []) or []:
            id_sources.append((cmp_["id"], "CMP"))
    for ext in sys_model.get("externals", []) or []:
        id_sources.append((ext["id"], "EXT"))
    for per in sys_model.get("persons", []) or []:
        id_sources.append((per["id"], "PER"))
    for rel in sys_model.get("relationships", []) or []:
        id_sources.append((rel["id"], "REL"))
    for eid, kind in id_sources:
        if eid in seen:
            diags.append(Diag(c["id"], "error",
                              f"{kind} id {eid!r} is declared twice in this sidecar "
                              f"(also as {seen[eid]})", path, eid))
        else:
            seen[eid] = kind

    # status applicability: containers, components, relationships only (§2.4)
    for key in ("externals", "persons"):
        for entity in sys_model.get(key, []) or []:
            if "status" in entity:
                diags.append(Diag(c["status"], "error",
                                  f"status is not allowed on {key[:-1]} entity {entity['id']} "
                                  "(SYS/EXT/PER carry no status in v1.0)", path, entity["id"]))
    if "status" in sys_model:
        diags.append(Diag(c["status"], "error",
                          "status is not allowed on the system entity", path, sys_model["id"]))

    # relationships: endpoints resolvable, same sidecar/registry, no self-edge,
    # no SYS
    local_system = sys_model.get("id", "")
    for rel in sys_model.get("relationships", []) or []:
        for field in ("source", "target"):
            endpoint = rel.get(field, "")
            if endpoint in entities:
                if entities[endpoint]["kind"] == "SYS":
                    diags.append(Diag(c["endpoint"], "error",
                                      f"relationship {rel.get('id', '?')} {field} "
                                      f"{endpoint!r} is a SYS boundary; SYS MUST NOT "
                                      "be a relationship endpoint",
                                      path, rel.get("id")))
                continue
            target_system = _system_of(endpoint) if field == "target" else None
            if target_system and target_system != local_system:
                if registry_entities is not None:
                    other = registry_entities.get(target_system)
                    if other is None:
                        diags.append(Diag(
                            c["endpoint"], "error",
                            f"relationship {rel.get('id', '?')} target {endpoint!r} "
                            f"belongs to unregistered system {target_system!r}",
                            path, rel.get("id")))
                    elif endpoint not in other:
                        diags.append(Diag(
                            c["endpoint"], "error",
                            f"relationship {rel.get('id', '?')} target {endpoint!r} "
                            f"does not resolve in registered system {target_system!r}",
                            path, rel.get("id")))
                    continue
                if allow_cross_system:
                    continue
            diags.append(Diag(c["endpoint"], "error",
                              f"relationship {rel.get('id', '?')} {field} {endpoint!r} "
                              "does not resolve in this sidecar",
                              path, rel.get("id")))
        if rel.get("source") and rel.get("source") == rel.get("target"):
            diags.append(Diag(c["endpoint"], "error",
                              f"relationship {rel.get('id', '?')} is a self-edge "
                              f"({rel.get('source')})", path, rel.get("id")))

    # render targets: focus rules, duplicate outputs, unsupported formats
    seen_outputs: Dict[str, str] = {}
    for target in sys_model.get("render_targets", []) or []:
        fmt = target.get("format", "")
        level = target.get("zoom_level")
        focus = target.get("focus")
        out_path = target.get("output", "")
        if fmt not in SUPPORTED_TARGETS:
            diags.append(Diag(c["target"], "error",
                              f"render target {out_path!r}: format {fmt!r} is not supported "
                              f"(supported: {', '.join(SUPPORTED_TARGETS)})", path))
        if fmt == "architecture-index" and level != 1:
            diags.append(Diag(c["target"], "error",
                              f"render target {out_path!r}: architecture-index requires "
                              "zoom_level 1", path))
        if out_path in seen_outputs:
            diags.append(Diag(c["target"], "error",
                              f"render target output {out_path!r} is declared twice", path))
        seen_outputs[out_path] = fmt
        if level == 3:
            if not focus:
                diags.append(Diag(c["focus"], "error",
                                  f"render target {out_path!r}: zoom_level 3 requires focus",
                                  path))
            elif focus not in entities or entities[focus]["kind"] != "CNT":
                diags.append(Diag(c["focus"], "error",
                                  f"render target {out_path!r}: focus {focus!r} is not a "
                                  "container in this sidecar", path, focus))
        elif level in (1, 2) and focus:
            diags.append(Diag(c["focus"], "error",
                              f"render target {out_path!r}: focus is forbidden for "
                              "zoom_level 1 and 2", path))
    return diags


# ------------------------------------------------------- zoom-level rendering


def container_of(cmp_id: str) -> str:
    return cmp_id.rsplit(".", 1)[0]


def _rendered_nodes(model: Dict[str, Any], level: int, focus: Optional[str]) -> List[Dict[str, Any]]:
    entities = collect_entities(model)
    sys_model = model.get("system", {})
    sys_id = sys_model["id"]
    rels = sys_model.get("relationships", []) or []

    def map_endpoint(endpoint: str) -> str:
        if level == 1:
            return sys_id if entities.get(endpoint, {}).get("kind") in ("CNT", "CMP") else endpoint
        if level == 2:
            if entities.get(endpoint, {}).get("kind") == "CMP":
                return container_of(endpoint)
            return endpoint
        # level 3
        if entities.get(endpoint, {}).get("kind") == "CMP":
            return endpoint if (focus and endpoint.startswith(focus + ".")) \
                else container_of(endpoint)
        return endpoint

    mapped = [(rel, map_endpoint(rel["source"]), map_endpoint(rel["target"])) for rel in rels]

    nodes: List[Dict[str, Any]] = []
    if level == 1:
        nodes.append(entities[sys_id])
        rendered_exts = set()
        for rel, src, tgt in mapped:
            if src == sys_id or tgt == sys_id:
                for endpoint in (rel["source"], rel["target"]):
                    if entities.get(endpoint, {}).get("kind") == "EXT":
                        rendered_exts.add(endpoint)
        for ext_id in sorted(rendered_exts):
            nodes.append(entities[ext_id])
        rendered_persons = set()
        for rel, src, tgt in mapped:
            for endpoint in (rel["source"], rel["target"]):
                ent = entities.get(endpoint, {})
                if ent.get("kind") == "PER":
                    other = tgt if endpoint == rel["source"] else src
                    if other == sys_id or other in rendered_exts:
                        rendered_persons.add(endpoint)
        for person_id in sorted(rendered_persons):
            nodes.append(entities[person_id])
    elif level == 2:
        nodes.append(entities[sys_id])
        cnt_ids = sorted(c["id"] for c in sys_model.get("containers", []) or [])
        nodes.extend(entities[c] for c in cnt_ids)
        base = {sys_id, *cnt_ids}
        extra: set = set()
        changed = True
        while changed:
            changed = False
            for rel, src, tgt in mapped:
                for endpoint in (rel["source"], rel["target"]):
                    if endpoint in base or endpoint in extra:
                        continue
                    if entities.get(endpoint, {}).get("kind") in ("EXT", "PER"):
                        other = tgt if endpoint == rel["source"] else src
                        if other in base or other in extra:
                            extra.add(endpoint)
                            changed = True
        nodes.extend(entities[e] for e in sorted(extra))
    else:  # level 3
        focus_cnt = entities[focus]
        nodes.append(focus_cnt)
        for cmp_ in focus_cnt.get("components", []) or []:
            nodes.append(entities[cmp_["id"]])
        focus_component_ids = {c["id"] for c in focus_cnt.get("components", []) or []}
        connected = set()
        rendered_now = {n["id"] for n in nodes}
        for rel, src, tgt in mapped:
            original = (rel["source"], rel["target"])
            touches_focus = any(
                e in focus_component_ids or e == focus for e in original)
            if not touches_focus:
                continue
            for endpoint in (src, tgt):
                if endpoint in rendered_now:
                    continue
                ent = entities.get(endpoint, {})
                if ent.get("kind") in ("CNT", "EXT", "PER"):
                    connected.add(endpoint)
        # also add EXT/PER directly connected to focus container or its components
        for endpoint, ent in entities.items():
            if ent.get("kind") in ("EXT", "PER") and endpoint not in connected:
                for rel in rels:
                    a, b = rel["source"], rel["target"]
                    if endpoint in (a, b):
                        other = b if endpoint == a else a
                        if other in focus_component_ids or other == focus:
                            connected.add(endpoint)
        nodes.extend(entities[e] for e in sorted(connected))
    return nodes


def render_view(model: Dict[str, Any], level: int, focus: Optional[str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Filtered model: rendered nodes and aggregated edges (spec §3)."""
    entities = collect_entities(model)
    sys_model = model.get("system", {})
    sys_id = sys_model["id"]
    focus = focus if level == 3 else None
    if level == 3 and (not focus or focus not in entities
                       or entities[focus].get("kind") != "CNT"):
        raise ModelError(Diag(DIAG_CODES["focus"], "error",
                              f"zoom_level 3 requires a container focus (got {focus!r})"))

    nodes = _rendered_nodes(model, level, focus)
    node_ids = [n["id"] for n in nodes]

    def map_endpoint(endpoint: str) -> str:
        kind = entities.get(endpoint, {}).get("kind")
        if level == 1:
            return sys_id if kind in ("CNT", "CMP") else endpoint
        if level == 2:
            return container_of(endpoint) if kind == "CMP" else endpoint
        if kind == "CMP":
            return endpoint if (focus and endpoint.startswith(focus + ".")) \
                else container_of(endpoint)
        return endpoint

    groups: Dict[Tuple[str, str, bool], List[Dict[str, Any]]] = {}
    local_ids = set(entities)
    for rel in sys_model.get("relationships", []) or []:
        # Per-sidecar views render only edges whose endpoints are in this
        # sidecar. Cross-system edges belong to the registry-level system map.
        if rel["source"] not in local_ids or rel["target"] not in local_ids:
            continue
        src, tgt = map_endpoint(rel["source"]), map_endpoint(rel["target"])
        if src == tgt:
            continue
        if level == 3:
            focus_components = {c["id"] for c in entities[focus].get("components", []) or []}
            touches_focus = rel["source"] in focus_components or rel["target"] in focus_components \
                or rel["source"] == focus or rel["target"] == focus
            if not touches_focus:
                both_external = all(
                    entities.get(e, {}).get("kind") in ("EXT", "PER")
                    for e in (rel["source"], rel["target"]))
                if not both_external:
                    continue
        if src not in node_ids or tgt not in node_ids:
            continue
        groups.setdefault((src, tgt, bool(rel["sync"])), []).append(rel)

    edges: List[Dict[str, Any]] = []
    for (src, tgt, sync), constituents in groups.items():
        rel_ids = sorted(r["id"] for r in constituents)
        statuses = {r.get("status", "active") for r in constituents}
        if statuses == {"deprecated"}:
            status = "deprecated"
        elif "planned" in statuses and "active" not in statuses:
            status = "planned"
        else:
            status = "active"
        labels = [r["label"] for r in sorted(constituents, key=lambda r: r["id"])]
        protocols: List[str] = []
        for r in sorted(constituents, key=lambda r: r["id"]):
            proto = r.get("protocol")
            if proto and proto not in protocols:
                protocols.append(proto)
        # Cross-boundary is a property of the underlying relationships (spec §5.7):
        # exactly one EXT-* endpoint and one CNT-*/CMP-* endpoint. Promotion to a
        # SYS↔EXT edge at L1 preserves the crossing.
        cross = any(is_cross_boundary(r["source"], r["target"]) for r in constituents)
        edges.append({
            "source": src,
            "target": tgt,
            "sync": sync,
            "status": status,
            "rel_ids": rel_ids,
            "labels": labels,
            "protocols": protocols,
            "cross_boundary": cross,
        })

    nodes.sort(key=lambda n: n["id"])
    edges.sort(key=lambda e: (e["source"], e["target"], not e["sync"], e["rel_ids"]))
    return nodes, edges


def _is_cross_boundary(src: str, tgt: str) -> bool:
# exact rule: exactly one endpoint EXT-* and the other CNT-*/CMP-*
    def kind(endpoint: str) -> str:
        for name, pattern in ID_PATTERNS.items():
            if name != "REL" and pattern.match(endpoint):
                return name
        return "?"
    kinds = {kind(src), kind(tgt)}
    return ("EXT" in kinds and ("CNT" in kinds or "CMP" in kinds)
            and len(kinds) == 2)


# ------------------------------------------------------------- canonical form


def canonical_json(obj: Any) -> str:
    """Spec §4.6 canonicalization."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sidecar_sha256(model: Dict[str, Any]) -> str:
    return sha256_hex(canonical_json(model))


def filtered_model(model: Dict[str, Any], target: str, level: int,
                   focus: Optional[str]) -> Dict[str, Any]:
    nodes, edges = render_view(model, level, focus)
    slim_nodes = [
        {
            "id": n["id"],
            "kind": n["kind"],
            "name": n.get("name"),
            "type": n.get("type"),
            "tech_stack": n.get("tech_stack", []),
            "standards": n.get("standards", []),
            "status": n.get("status", "active"),
        }
        for n in nodes
    ]
    slim_edges = [
        {"source": e["source"], "target": e["target"], "sync": e["sync"],
         "status": e["status"], "rel_ids": e["rel_ids"]}
        for e in edges
    ]
    return {
        "render_target": {"format": target, "zoom_level": level, "focus": focus},
        "nodes": slim_nodes,
        "edges": slim_edges,
    }


def model_sha256(model: Dict[str, Any], target: str, level: int, focus: Optional[str]) -> str:
    return sha256_hex(canonical_json(filtered_model(model, target, level, focus)))


def provenance_header(model: Dict[str, Any], target: str, level: int,
                      focus: Optional[str],
                      theme: Optional[Dict[str, Any]] = None) -> str:
    focus_field = focus if (level == 3 and focus) else "-"
    theme_fields = ""
    display_field = ""
    if theme is not None:
        from d4_theme import is_default_theme, theme_name, theme_sha256

        if not is_default_theme(theme):
            theme_fields = (
                f" theme-name={theme_name(theme)}"
                f" theme-sha256={theme_sha256(theme)}"
            )
        width = int((theme.get("layout") or {}).get("display_width", 0) or 0)
        if width > 0:
            display_field = f" display-width={width}"
    return (
        f"d4-generated: model-sha256={model_sha256(model, target, level, focus)} "
        f"sidecar-sha256={sidecar_sha256(model)}{theme_fields} "
        f"schema_version={SCHEMA_VERSION} "
        f"level={level} focus={focus_field} target={target} generator={GENERATOR}"
        f"{display_field}"
    )


# ------------------------------------------------------------------- labels


KIND_LABEL = {"SYS": "System", "CNT": "Container", "CMP": "Component"}

EXTERNAL_TYPE_LABEL = {"external_saas": "External SaaS", "external_system": "External System"}


def status_suffix(status: str) -> str:
    if status == "planned":
        return " (planned)"
    if status == "deprecated":
        return " (deprecated)"
    return ""


def node_parts(entity: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Structured label parts per spec §4.2: (role, text) with roles
    boundary | id | title | stereotype | standards. Raw, unescaped text."""
    eid = entity["id"]
    kind = entity.get("kind", "")
    suffix = status_suffix(entity.get("status", "active"))
    if kind == "SYS":
        return [("boundary", f"[{eid}] {entity.get('name', '')}")]
    parts = [("id", f"[{eid}]"), ("title", f"{entity.get('name', '')}{suffix}")]
    if kind == "PER":
        parts.append(("stereotype", f"Person: {entity.get('type', '')}"))
    elif kind == "EXT":
        parts.append(("stereotype",
                      EXTERNAL_TYPE_LABEL.get(entity.get("type", ""), entity.get("type", ""))))
    else:
        tech = entity.get("tech_stack") or []
        tech_part = f"; {', '.join(tech)}" if tech else ""
        parts.append(("stereotype", f"{KIND_LABEL[kind]}: {entity.get('type', '')}{tech_part}"))
    standards = entity.get("standards") or []
    if standards:
        parts.append(("standards", f"Standards: {', '.join(standards)}"))
    return parts


# v2.14 (feedback 058): width advances are expressed in em so per-line font
# sizes and monospace spans are measured accurately. Sans-serif average is
# 6.5 px at 12 px (0.542 em); monospace faces (DejaVu Sans Mono /
# Liberation Mono) are about 0.602 em, rounded to 0.6 em. Line height stays
# at 16 px per 12 px (1.333 em) — deliberately conservative against the
# renderer's 1.2 line-height.
SANS_CHAR_EM = 6.5 / 12.0
MONO_CHAR_EM = 0.6
LABEL_CHAR_WIDTH = 6.5   # px per char at 12 px body (sans)
LABEL_LINE_HEIGHT = 16.0  # px per line at 12 px body


def label_padding(theme: Optional[Dict[str, Any]]) -> float:
    """Per-side node label inset the Draw.io adapter applies (px).

    ``layout.label_align: left`` uses ``layout.node_padding`` (default 8 px,
    matching the adapter's fallback); other themes leave Draw.io's default
    inset (8 px per side). D4-L058 allows ``2 x label_padding`` inner width.
    """
    layout = (theme or {}).get("layout") or {}
    if layout.get("label_align") == "left":
        pad = layout.get("node_padding")
        return float(8 if pad is None else pad)
    return 8.0


def label_char_width(size: float, monospace: bool = False) -> float:
    """Advance width in px for one character at ``size`` px."""
    return float(size) * (MONO_CHAR_EM if monospace else SANS_CHAR_EM)


def anatomy_active(theme: Optional[Dict[str, Any]]) -> bool:
    """True when the theme sets the v2.11 anatomy tokens (id_size, id_text
    or left alignment) that switch Draw.io node labels to styled spans."""
    if not theme:
        return False
    typo = theme.get("typography") or {}
    palette = theme.get("palette") or {}
    layout = theme.get("layout") or {}
    return bool(typo.get("id_size") is not None
                or palette.get("id_text") is not None
                or layout.get("label_align") == "left")


def label_text_lines(entity: Dict[str, Any],
                     theme: Optional[Dict[str, Any]] = None
                     ) -> List[Tuple[str, float, bool]]:
    """Rendered label lines as ``(text, font_size_px, monospace)`` (v2.14).

    Mirrors the Draw.io adapter's plain text and styling — the stereotype is
    bracketed, the standards line is emoji-prefixed, and on anatomy themes
    the boundary/ID lines are rendered in monospace at ``id_size`` (the
    standards line is sans-serif at ``id_size``, the title at ``title_size``,
    the stereotype at body-1). Without anatomy tokens every line is rendered
    in the sans-serif face at body_size.
    """
    typo = (theme or {}).get("typography") or {}
    body = float(typo.get("body_size", 12) or 12)
    anatomy = anatomy_active(theme)
    id_size = float(typo.get("id_size") or typo.get("code_size", 11) or 11)
    title_size = float(typo.get("title_size", body) or body)
    stereotype_size = max(9.0, body - 1.0)
    out: List[Tuple[str, float, bool]] = []
    for role, text in node_parts(entity):
        if role in ("boundary", "id"):
            out.append((text, id_size if anatomy else body, anatomy))
        elif role == "title":
            out.append((text, title_size if anatomy else body, False))
        elif role == "stereotype":
            out.append((f"[{text}]", stereotype_size if anatomy else body,
                        False))
        else:  # standards
            out.append((f"🏷️ {text}", id_size if anatomy else body, False))
    return out


def estimate_label_height(lines: Sequence[Tuple[str, float, bool]],
                          available_width: float) -> Tuple[int, float]:
    """Greedy wrap estimate shared by layout auto-height and D4-L058.

    Each line wraps at its own font size and face (sans-serif 0.542 em,
    monospace 0.6 em per character; line height 16 px per 12 px, i.e.
    1.333 em). Returns ``(wrapped_lines, height)``. A token wider than the
    box counts as one line, matching the renderer.
    """
    total_lines = 0
    total_height = 0.0
    for text, size, monospace in lines:
        scale = float(size) / 12.0
        char_width = label_char_width(size, monospace)
        words = text.split()
        if not words:
            total_lines += 1
            total_height += LABEL_LINE_HEIGHT * scale
            continue
        current = 0.0
        wrapped = 1
        for word in words:
            width = len(word) * char_width
            if current and current + char_width + width <= available_width:
                current += char_width + width
            else:
                if current:
                    wrapped += 1
                current = width
        total_lines += wrapped
        total_height += wrapped * LABEL_LINE_HEIGHT * scale
    return total_lines, total_height


def node_label(entity: Dict[str, Any]) -> str:
    """Plain-text/markdown label per spec §4.2."""
    lines: List[str] = []
    for role, text in node_parts(entity):
        if role == "boundary" or role == "id":
            lines.append(text)
        elif role == "title":
            lines.append(f"**{text}**")
        elif role == "stereotype":
            lines.append(f"[{text}]")
        else:  # standards
            lines.append(f"🏷️ {text}")
    return "\n".join(lines)


def edge_label(edge: Dict[str, Any]) -> str:
    rels = ", ".join(edge["rel_ids"])
    action = "; ".join(edge["labels"])
    parts = [f"[{rels}]"]
    if edge["cross_boundary"]:
        parts.append("🔒")
    parts.append(action)
    label = " ".join(parts)
    if edge["protocols"]:
        label += f" ({'; '.join(edge['protocols'])})"
    return label


def _wrap_words(text: str, max_chars: int, max_lines: int) -> List[str]:
    words = text.split()
    lines: List[str] = []
    current = ""
    index = 0
    while index < len(words):
        word = words[index]
        if not current:
            current = word
            index += 1
        elif len(current) + 1 + len(word) <= max_chars:
            current += " " + word
            index += 1
        else:
            lines.append(current)
            current = ""
            if len(lines) == max_lines:
                break
    if current and len(lines) < max_lines:
        lines.append(current)
        index = len(words)
    if index < len(words) and lines:
        last = lines[-1]
        if len(last) >= max_chars:
            last = last[:max_chars - 1].rstrip()
        lines[-1] = last + "…"
    return lines


def last_ellipsis(line: str, max_chars: int) -> str:
    if len(line) <= max_chars:
        return line
    return line[:max_chars - 1].rstrip() + "…"


def _rel_prefix_lines(rel_ids: Sequence[str], max_chars: int) -> List[str]:
    groups: List[str] = []
    current: List[str] = []
    for rel_id in rel_ids:
        candidate = current + [rel_id]
        text = "[" + ",".join(candidate) + "]"
        if current and len(text) > max_chars:
            groups.append("[" + ",".join(current) + "]")
            current = [rel_id]
        else:
            current = candidate
    if current:
        groups.append("[" + ",".join(current) + "]")
    return groups


def edge_label_lines(edge: Dict[str, Any], max_chars: int = 36,
                     max_lines: int = 3,
                     max_action_chars: int = 72) -> List[str]:
    """Truncated edge label lines shared by every diagram adapter.

    The relationship-ID prefix groups keep every relationship ID visible;
    the action text wraps to `max_lines` and ellipsizes after
    `max_action_chars`. The full label remains available via
    `edge_label` and, where the renderer supports it, a tooltip.
    """
    prefix = _rel_prefix_lines(edge["rel_ids"], max_chars)
    parts: List[str] = []
    if edge["cross_boundary"]:
        parts.append("🔒")
    parts.append("; ".join(edge["labels"]))
    if edge["protocols"]:
        parts.append(f"({'; '.join(edge['protocols'])})")
    suffix = " ".join(part for part in parts if part)
    if max_action_chars and len(suffix) > max_action_chars:
        suffix = suffix[:max_action_chars - 1].rstrip() + "…"
    remaining = max(1, max_lines - len(prefix))
    body = _wrap_words(suffix, max_chars, remaining)
    return prefix + body


def edge_compact_label_lines(edge: Dict[str, Any],
                             max_chars: int = 36) -> List[str]:
    """ID-only edge label for dense placement (v2.9): keeps every
    relationship ID visible with the minimum footprint; the cross-boundary
    lock stays on the first line and the full label stays in the renderer
    tooltip."""
    lines = _rel_prefix_lines(edge["rel_ids"], max_chars)
    if edge["cross_boundary"] and lines:
        lines = list(lines)
        lines[0] = f"{lines[0]} 🔒"
    return lines


def is_cross_boundary(src: str, tgt: str) -> bool:
    """Exactly one EXT-* endpoint and one CNT-*/CMP-* endpoint (spec §4.3)."""
    return _is_cross_boundary(src, tgt)


# ----------------------------------------------------------------- tickets


def ticket_items(model: Dict[str, Any]) -> List[Dict[str, str]]:
    """Ticket generation per spec §5.2 / compiler contract §9."""
    entities = collect_entities(model)
    items: List[Tuple[str, str, Dict[str, Any]]] = []
    sys_model = model.get("system", {})
    for cnt in sys_model.get("containers", []) or []:
        items.append(("CNT", cnt["id"], cnt))
        for cmp_ in cnt.get("components", []) or []:
            items.append(("CMP", cmp_["id"], cmp_))
    for rel in sys_model.get("relationships", []) or []:
        items.append(("REL", rel["id"], rel))
    selected = []
    for kind, eid, entity in items:
        status = entity.get("status", "active")
        if status == "deprecated":
            continue
        if entity.get("plan_refs"):
            continue
        selected.append((kind, eid, entity))
    order = {"CNT": 0, "CMP": 1, "REL": 2}
    selected.sort(key=lambda t: (order[t[0]], t[1]))
    out = []
    for kind, eid, entity in selected:
        status = entity.get("status", "active")
        title = entity["name"] if kind != "REL" else entity["label"]
        type_name = {"CNT": "Epic", "CMP": "Story", "REL": "Integration Task"}[kind]
        description = entity.get("description", "")
        if kind == "REL" and not description:
            parts = [f"{entity.get('label', '')} from {entity.get('source', '')} "
                     f"to {entity.get('target', '')}"]
            if entity.get("protocol"):
                parts.append(f"via {entity['protocol']}")
            parts.append("synchronous" if entity.get("sync", True) else "asynchronous")
            if entity.get("data_classification"):
                parts.append(f"classification: {entity['data_classification']}")
            if entity.get("resilience"):
                parts.append(f"resilience: {entity['resilience']}")
            description = "; ".join(parts)
        ticket_id = "D4-T-" + hashlib.sha256(eid.encode("utf-8")).hexdigest()[:8].upper()
        body = {
            "id": eid,
            "ticket_id": ticket_id,
            "kind": kind,
            "type": type_name,
            "status": status,
            "title": f"[{eid}] Implement {title}",
            "description": description,
            "standards": entity.get("standards", []),
            "test_name": (
                "Test_" + eid.replace("-", "_") + "_Behaviour" if kind == "REL" else None
            ),
            "annotation": f"@arch-id: {eid}" if kind != "REL" else f"@arch-rel: {eid}",
        }
        out.append(body)
    return out
