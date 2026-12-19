#!/usr/bin/env python3
"""D4 preflight doctor.

Diagnoses configuration, roots, annotations, themes, and artifacts before the
full linter run. Advisory only; it never edits the model or source.

Usage:
    python3 tools/d4_doctor.py --arch system.arch.yaml
    python3 tools/d4_doctor.py --arch system.arch.yaml --json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import d4_linter  # noqa: E402
from d4_config import (  # noqa: E402
    DEFAULT_DOCS_DIR,
    ConfigError,
    discover_config,
    load_config,
    resolve_output_path,
    resolve_roots,
)
from d4_model import (  # noqa: E402
    ModelError,
    apply_defaults,
    check_schema_version,
    load_sidecar_file,
    validate_schema,
)
from d4_theme import ThemeError, load_resolved_theme, theme_name  # noqa: E402


def file_count(paths: list[str]) -> int:
    count = 0
    for root in paths:
        if not os.path.isdir(root):
            continue
        count += len(d4_linter.walk_files([root]))
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="d4_doctor.py",
        description="Preflight D4 configuration, roots, annotations, themes, and artifacts.",
    )
    parser.add_argument("--arch", action="append", required=True,
                        help="sidecar path or glob (repeatable)")
    parser.add_argument("--config", default=None,
                        help="path to d4.config.yaml (default: next to sidecar)")
    parser.add_argument("--no-config", action="store_true",
                        help="ignore an auto-discovered d4.config.yaml")
    parser.add_argument("--theme", default=None,
                        help="path to a theme; overrides the config theme")
    parser.add_argument("--src", action="append", default=[],
                        help="source root (repeatable)")
    parser.add_argument("--tests", action="append", default=[],
                        help="test root (repeatable)")
    parser.add_argument("--iac", action="append", default=[],
                        help="IaC root (repeatable)")
    parser.add_argument("--schema", default=None,
                        help="JSON Schema path")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    arch_paths = d4_linter.resolve_arch_args(args.arch)
    if not arch_paths:
        print("error: --arch matched no sidecar files", file=sys.stderr)
        return 2

    if args.config and args.no_config:
        print("error: --config and --no-config are mutually exclusive",
              file=sys.stderr)
        return 2
    try:
        config_path = args.config
        if config_path is None and not args.no_config:
            config_path = discover_config(arch_paths)
        config = load_config(config_path) if config_path else None
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    try:
        theme = load_resolved_theme(config.theme if config else None, args.theme)
    except ThemeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    docs_dir = config.docs_dir if config else DEFAULT_DOCS_DIR
    project_root = str(config.path.parent) if config else None
    src_roots = resolve_roots(args.src, config, "src", arch_paths)
    test_roots = resolve_roots(args.tests, config, "tests", arch_paths)
    iac_roots = resolve_roots(args.iac, config, "iac", arch_paths)

    issues: list[str] = []
    hints: list[str] = []
    sidecars: list[tuple[str, dict[str, Any]]] = []
    schema_path = args.schema or d4_linter.DEFAULT_SCHEMA
    if not os.path.isabs(schema_path):
        candidate = ROOT / schema_path
        if candidate.exists():
            schema_path = str(candidate)

    for path in arch_paths:
        try:
            model = load_sidecar_file(path)
        except ModelError as exc:
            print(f"error: {exc.diag.message}", file=sys.stderr)
            return 2
        try:
            schema_diags = validate_schema(model, schema_path, path)
        except ModelError as exc:
            print(f"error: {exc.diag.message}", file=sys.stderr)
            return 2
        schema_errors = [d for d in schema_diags if d.severity == "error"]
        if schema_errors:
            issues.extend(f"{d.path}: {d.code} {d.message}" for d in schema_errors)
        issues.extend(
            f"{path}: {d.code} {d.message}"
            for d in check_schema_version(model, path)
            if d.severity == "error"
        )
        apply_defaults(model)
        sidecars.append((path, model))

    if issues:
        # A schema/version error makes later counts unreliable; report and stop.
        return report(issues, hints, sidecars, config, docs_dir, theme,
                      src_roots, test_roots, iac_roots, args.json, fatal=True)

    declared_rels: set[str] = set()
    active_nodes: list[tuple[str, str]] = []
    active_rels: list[tuple[str, str]] = []
    for _, model in sidecars:
        system_id = model.get("system", {}).get("id", "")
        sys_model = model.get("system", {})
        for cnt in sys_model.get("containers", []) or []:
            if cnt.get("status", "active") == "active":
                active_nodes.append((system_id, cnt["id"]))
            for cmp_ in cnt.get("components", []) or []:
                if cmp_.get("status", "active") == "active":
                    active_nodes.append((system_id, cmp_["id"]))
        for rel in sys_model.get("relationships", []) or []:
            declared_rels.add(rel["id"])
            if rel.get("status", "active") == "active":
                active_rels.append((system_id, rel["id"]))

    annotated_nodes = d4_linter.scan_annotations(src_roots, iac_roots)
    annotated_rels = d4_linter.scan_rel_annotations(
        src_roots, test_roots, declared_rels
    )
    missing_nodes = [
        (system_id, node) for system_id, node in active_nodes
        if node not in annotated_nodes
        and f"{system_id}/{node}" not in annotated_nodes
    ]
    missing_rels = [
        (system_id, rel) for system_id, rel in active_rels
        if rel not in annotated_rels
        and f"{system_id}/{rel}" not in annotated_rels
    ]

    for label, roots in (("src", src_roots), ("tests", test_roots),
                         ("iac", iac_roots)):
        for root in roots:
            if not os.path.isdir(root):
                issues.append(f"{label} root not found: {root}")
            elif file_count([root]) == 0:
                hints.append(f"{label} root has no readable files: {root}")
    if active_nodes and not src_roots and not iac_roots:
        issues.append(
            "active containers/components need annotations, but no --src or "
            "--iac root is configured"
        )
    if active_rels and not src_roots and not test_roots:
        issues.append(
            "active relationships need annotations, but no --src or --tests "
            "root is configured"
        )
    if (active_nodes or active_rels) and not annotated_nodes and not annotated_rels:
        hints.append(
            "no annotations were found under the configured roots; check that "
            "every source/IaC root is listed (for example apps/ and compose/)"
        )
    for _system_id, node in missing_nodes[:5]:
        issues.append(f"active entity has no annotation: {node}")
    for _system_id, rel in missing_rels[:5]:
        issues.append(f"active relationship has no annotation: {rel}")
    if len(missing_nodes) > 5:
        hints.append(f"{len(missing_nodes) - 5} more missing node annotations")
    if len(missing_rels) > 5:
        hints.append(f"{len(missing_rels) - 5} more missing relationship annotations")

    missing_artifacts = 0
    for path, model in sidecars:
        for target in model.get("system", {}).get("render_targets", []) or []:
            output = target.get("output")
            if not output:
                continue
            artifact = resolve_output_path(
                path, output, docs_dir, project_root
            )
            if not os.path.exists(artifact):
                missing_artifacts += 1
                issues.append(f"render artifact missing: {output} (run compile-all)")
    if missing_artifacts == 0 and sidecars:
        hints.append("all declared render artifacts are present")

    return report(issues, hints, sidecars, config, docs_dir, theme,
                  src_roots, test_roots, iac_roots, args.json)


def report(issues: list[str], hints: list[str],
           sidecars: list[tuple[str, dict[str, Any]]],
           config, docs_dir: str, theme: dict[str, Any],
           src_roots: list[str], test_roots: list[str], iac_roots: list[str],
           as_json: bool, fatal: bool = False) -> int:
    active_nodes = 0
    active_rels = 0
    for _, model in sidecars:
        sys_model = model.get("system", {})
        for cnt in sys_model.get("containers", []) or []:
            if cnt.get("status", "active") == "active":
                active_nodes += 1
            active_nodes += sum(
                1 for cmp_ in cnt.get("components", []) or []
                if cmp_.get("status", "active") == "active"
            )
        active_rels += sum(
            1 for rel in sys_model.get("relationships", []) or []
            if rel.get("status", "active") == "active"
        )
    payload = {
        "status": "error" if fatal else ("issues" if issues else "ok"),
        "sidecars": [path for path, _ in sidecars],
        "config": str(config.path) if config else None,
        "docs_dir": docs_dir,
        "theme": theme_name(theme),
        "roots": {
            "src": src_roots,
            "tests": test_roots,
            "iac": iac_roots,
        },
        "active": {"nodes": active_nodes, "relationships": active_rels},
        "issues": issues,
        "hints": hints,
    }
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        print("D4 doctor")
        print(f"  sidecars: {len(sidecars)}")
        print(f"  config: {payload['config'] or 'none'}")
        print(f"  docs_dir: {docs_dir}")
        print(f"  theme: {theme_name(theme)}")
        print(
            "  roots: "
            + ", ".join(
                f"{name}={len(roots)}"
                for name, roots in payload["roots"].items()
            )
        )
        print(
            f"  active: {active_nodes} node(s), {active_rels} relationship(s)"
        )
        for issue in issues:
            print(f"  ISSUE {issue}")
        for hint in hints:
            print(f"  HINT  {hint}")
        print(f"  status: {payload['status']}")
    if fatal:
        return 2
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
