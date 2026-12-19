"""D4 registry verification (v1.4).

Loads `d4.registry.yaml` and every registered sidecar, checks system identity,
global node identity, and cross-system references. Exit codes: 0 pass, 1
findings, 2 usage/configuration error.
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from d4_governed import (  # noqa: E402
    Finding,
    GovernedError,
    emit_json,
    findings_summary,
    load_architecture,
    print_findings,
)
from d4_model import ID_PATTERNS, collect_entities  # noqa: E402
from d4_registry import RegistryError, load_registry  # noqa: E402
from d4_system_map import registry_sha256  # noqa: E402


@dataclass
class RegistryResult:
    registry: str
    registry_sha256: str
    systems: List[Dict[str, str]]
    findings: List[Finding]


def _node_kind(entity_id: str) -> str:
    for kind, pattern in ID_PATTERNS.items():
        if kind == "REL":
            continue
        if pattern.match(entity_id):
            return kind
    return "?"


def verify_registry(path: str | Path) -> RegistryResult:
    registry_path = Path(path).expanduser().resolve()
    registry = load_registry(registry_path)
    findings: List[Finding] = []
    systems: List[Dict[str, str]] = []
    models: Dict[str, Dict[str, Any]] = {}
    entities_by_system: Dict[str, Dict[str, Any]] = {}
    node_owners: Dict[str, str] = {}

    for system_id, entry in sorted(registry.systems.items()):
        try:
            model = load_architecture(entry.sidecar)
        except GovernedError as exc:
            findings.append(Finding(
                "D4-G040", "error",
                f"{system_id}: cannot load sidecar {entry.sidecar}: "
                f"{exc.message}", str(entry.sidecar), system_id,
            ))
            continue
        actual = model.get("system", {}).get("id")
        if actual != system_id:
            findings.append(Finding(
                "D4-G040", "error",
                f"{system_id}: sidecar {entry.sidecar} declares {actual!r}",
                str(entry.sidecar), system_id,
            ))
            continue
        models[system_id] = model
        entities_by_system[system_id] = collect_entities(model)
        systems.append({
            "id": system_id,
            "sidecar": str(entry.sidecar),
            "version": entry.version or "",
        })
        for entity_id, entity in entities_by_system[system_id].items():
            if entity.get("kind") == "REL":
                continue
            previous = node_owners.get(entity_id)
            if previous is not None and previous != system_id:
                findings.append(Finding(
                    "D4-G041", "error",
                    f"node id {entity_id} appears in {previous} and {system_id}",
                    str(entry.sidecar), entity_id,
                ))
            else:
                node_owners[entity_id] = system_id

    for system_id, model in sorted(models.items()):
        for relationship in model.get("system", {}).get("relationships", []) or []:
            for endpoint in (relationship.get("source"), relationship.get("target")):
                if not isinstance(endpoint, str):
                    continue
                if "." in endpoint:
                    target_system = endpoint.split(".", 1)[0]
                elif endpoint.startswith("SYS-"):
                    target_system = endpoint
                else:
                    continue
                if target_system == system_id:
                    continue
                if target_system not in models:
                    findings.append(Finding(
                        "D4-G042", "error",
                        f"{relationship.get('id')}: cross-system endpoint "
                        f"{endpoint} targets unregistered system "
                        f"{target_system}", str(registry_path),
                        relationship.get("id", ""),
                    ))
                    continue
                if "." in endpoint:
                    target_entities = entities_by_system.get(target_system, {})
                    if endpoint not in target_entities:
                        findings.append(Finding(
                            "D4-G042", "error",
                            f"{relationship.get('id')}: cross-system endpoint "
                            f"{endpoint} is not declared in {target_system}",
                            str(registry_path), relationship.get("id", ""),
                        ))

    return RegistryResult(
        registry=str(registry_path),
        registry_sha256=registry_sha256(registry),
        systems=systems,
        findings=findings,
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="d4_registry_verify.py",
        description="Verify a D4 cross-system registry (v1.4)",
    )
    parser.add_argument("--version", action="version",
                        version="d4-registry/2.11.0")
    parser.add_argument("--registry", required=True)
    parser.add_argument("--strict", action="store_true",
                        help="fail on warnings")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", default=None)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        result = verify_registry(args.registry)
    except (RegistryError, GovernedError) as exc:
        code = getattr(exc, "code", "D4-G040")
        print(f"[{code}] {exc}", file=sys.stderr)
        return 2

    summary = findings_summary(result.findings)
    failed = summary["errors"] > 0 or (args.strict and summary["warnings"] > 0)
    payload = {
        "status": "findings" if failed else "ok",
        "registry": result.registry,
        "registry_sha256": result.registry_sha256,
        "systems": result.systems,
        "findings": [finding.to_dict() for finding in result.findings],
        "summary": summary,
    }
    if args.json:
        emit_json(payload, args.out)
    else:
        print(f"registry: {result.registry}")
        print(f"systems: {len(result.systems)}")
        for system in result.systems:
            print(f"  {system['id']}  {system['version'] or '-'}  "
                  f"{system['sidecar']}")
        print(f"errors: {summary['errors']}  warnings: {summary['warnings']}")
        print_findings(result.findings)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
