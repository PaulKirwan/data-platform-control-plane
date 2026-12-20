"""Declared-vs-observed drift detection (v1.7).

Compares an ingested runtime snapshot with the declared architecture and
optional contract index. D4 does not collect live runtime data or remediate
drift; it reports findings deterministically.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from d4_contracts import ContractsFile, load_contracts  # noqa: E402
from d4_governed import (  # noqa: E402
    ArchitectureContext,
    Finding,
    GovernedError,
    collect_architecture,
    emit_json,
    entity_kind,
    findings_summary,
    print_findings,
)
from d4_runtime import (  # noqa: E402
    RuntimeFile,
    load_runtime,
    parse_timestamp,
    validate_runtime,
)

DRIFT_VERSION = "1.0"
DEFAULT_MAX_AGE_HOURS = 24.0


def _active_components(
        architecture: ArchitectureContext) -> Dict[str, Dict[str, Any]]:
    return {
        entity_id: entity
        for entity_id, entity in sorted(architecture.entities.items())
        if entity.get("kind") in ("CNT", "CMP")
        and entity.get("status", "active") == "active"
    }


def _node_kind(architecture: ArchitectureContext, entity_id: str) -> str:
    kind = architecture.kind(entity_id)
    if kind:
        return kind
    return entity_kind(entity_id)


def _active_relationships(
        architecture: ArchitectureContext) -> Dict[str, Dict[str, Any]]:
    relationships: Dict[str, Dict[str, Any]] = {}
    for rel_id, relation in sorted(architecture.entities.items()):
        if relation.get("kind") != "REL":
            continue
        if relation.get("status", "active") != "active":
            continue
        source = str(relation.get("source", ""))
        target = str(relation.get("target", ""))
        # People are not runtime-deployed dependencies; don't require observed
        # runtime edges for human interaction relationships.
        if "PER" in (_node_kind(architecture, source),
                     _node_kind(architecture, target)):
            continue
        relationships[rel_id] = relation
    return relationships


def compare(runtime: RuntimeFile,
            architecture: ArchitectureContext,
            contracts: Optional[ContractsFile] = None,
            now: Optional[dt.datetime] = None,
            max_age_hours: float = DEFAULT_MAX_AGE_HOURS) -> List[Finding]:
    findings: List[Finding] = list(validate_runtime(
        runtime, architecture=None, contract_ids=None, now=now,
        max_age_hours=max_age_hours))
    path = str(runtime.path)
    declared_components = _active_components(architecture)

    # Declared active components missing from the runtime snapshot.
    for component_id in declared_components:
        if component_id not in runtime.components:
            findings.append(Finding(
                "D4-G105", "error",
                f"{component_id}: active declared component is not observed in "
                "the runtime snapshot", path, component_id))
    # Observed components not declared in the architecture.
    for component_id in sorted(runtime.components):
        if component_id in architecture.entities:
            continue
        findings.append(Finding(
            "D4-G106", "error",
            f"{component_id}: runtime component is not declared in the "
            "architecture", path, component_id))
    # Status drift: observed running while declared planned/deprecated.
    for component_id in sorted(runtime.components):
        entity = architecture.entities.get(component_id)
        if entity is None or entity.get("kind") not in ("CNT", "CMP"):
            continue
        declared_status = entity.get("status", "active")
        observed = runtime.components[component_id]
        if declared_status != "active" and observed.status == "running":
            findings.append(Finding(
                "D4-G107", "error",
                f"{component_id}: declared status is {declared_status} but the "
                "runtime status is running", path, component_id))
    # Technology drift: observed technology must be one of the declared stack.
    for component_id, observed in sorted(runtime.components.items()):
        entity = architecture.entities.get(component_id)
        if entity is None or entity.get("kind") not in ("CNT", "CMP"):
            continue
        observed_tech = observed.technology.strip()
        declared_stack = [
            str(item).strip()
            for item in (entity.get("tech_stack", []) or [])
            if str(item).strip()
        ]
        if not observed_tech or not declared_stack:
            continue
        normalized = {item.casefold() for item in declared_stack}
        if observed_tech.casefold() not in normalized:
            findings.append(Finding(
                "D4-G108", "error",
                f"{component_id}: observed technology {observed_tech!r} is not "
                f"in declared tech_stack {declared_stack!r}",
                path, component_id))
    # Dependencies: compare active relationships with observed edges.
    declared_relationships = _active_relationships(architecture)
    declared_pairs = {
        (str(relation.get("source", "")), str(relation.get("target", "")))
        for relation in declared_relationships.values()
    }
    observed_pairs: Dict[Tuple[str, str], str] = {}
    for dependency in runtime.dependencies:
        observed_pairs.setdefault(
            (dependency.source, dependency.target), path)
    for rel_id, relation in sorted(declared_relationships.items()):
        pair = (str(relation.get("source", "")), str(relation.get("target", "")))
        if pair not in observed_pairs:
            findings.append(Finding(
                "D4-G109", "error",
                f"{rel_id}: declared active dependency "
                f"{pair[0]} -> {pair[1]} is not observed in the runtime "
                "snapshot", path, rel_id))
    for source, target in sorted(observed_pairs):
        if (source, target) not in declared_pairs:
            findings.append(Finding(
                "D4-G110", "error",
                f"runtime dependency {source} -> {target} is not declared in "
                "the architecture", path))
    # Contract versions: observed versions must match the contract index.
    if contracts is not None:
        for contract_id, contract in sorted(runtime.contracts.items()):
            declared = contracts.contracts.get(contract_id)
            if declared is None:
                findings.append(Finding(
                    "D4-G112", "error",
                    f"{contract_id}: runtime contract is not in the contract "
                    f"index {contracts.path}", path, contract_id))
            elif contract.version != declared.version:
                findings.append(Finding(
                    "D4-G111", "error",
                    f"{contract_id}: observed version {contract.version!r} "
                    f"differs from declared version {declared.version!r}",
                    path, contract_id))
    return findings


def report(runtime: RuntimeFile,
           architecture: ArchitectureContext,
           contracts: Optional[ContractsFile],
           findings: Sequence[Finding],
           now: Optional[dt.datetime],
           max_age_hours: float) -> Dict[str, Any]:
    summary = findings_summary(findings)
    failed = summary["errors"] > 0 or summary["warnings"] > 0
    payload: Dict[str, Any] = {
        "drift_version": DRIFT_VERSION,
        "status": "drift" if failed else "ok",
        "runtime": str(runtime.path),
        "environment": runtime.environment,
        "collected_at": runtime.collected_at,
        "max_age_hours": max_age_hours,
        "declared": {
            "components": len(_active_components(architecture)),
            "relationships": len(_active_relationships(architecture)),
            "contracts": len(contracts.contracts) if contracts else 0,
        },
        "observed": {
            "components": len(runtime.components),
            "dependencies": len(runtime.dependencies),
            "contracts": len(runtime.contracts),
        },
        "findings": [finding.to_dict() for finding in findings],
        "summary": summary,
    }
    if runtime.system:
        payload["system"] = runtime.system
    if now is not None:
        payload["checked_at"] = now.isoformat().replace("+00:00", "Z")
    return payload


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="d4_drift.py",
        description="Compare a runtime snapshot with declared architecture (v1.7)",
    )
    parser.add_argument("--version", action="version",
                        version="d4-drift/2.14.0")
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--arch", action="append", default=[],
                        help="architecture sidecar; repeat for each system")
    parser.add_argument("--contracts", default=None)
    parser.add_argument("--max-age-hours", type=float,
                        default=DEFAULT_MAX_AGE_HOURS,
                        help="stale snapshot threshold (default 24)")
    parser.add_argument("--now", default=None,
                        help="ISO 8601 clock for deterministic staleness")
    parser.add_argument("--strict", action="store_true",
                        help="retained for CLI symmetry; drift always fails on findings")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", default=None)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if not args.arch:
        print("[D4-G113] drift requires at least one --arch sidecar",
              file=sys.stderr)
        return 2
    try:
        runtime = load_runtime(args.runtime)
        architecture = collect_architecture(args.arch)
        contracts = load_contracts(args.contracts) if args.contracts else None
        if args.now is not None:
            now = parse_timestamp(args.now, "--now", "d4-drift")
        else:
            now = dt.datetime.now(dt.timezone.utc)
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2
    findings = compare(
        runtime, architecture, contracts, now=now,
        max_age_hours=args.max_age_hours)
    payload = report(
        runtime, architecture, contracts, findings, now, args.max_age_hours)
    if args.json:
        emit_json(payload, args.out)
    else:
        print(f"D4 drift: {payload['status']}")
        print(f"runtime: {payload['runtime']}  "
              f"environment: {payload['environment']}  "
              f"declared components: {payload['declared']['components']}  "
              f"observed components: {payload['observed']['components']}")
        print(f"errors: {payload['summary']['errors']}  "
              f"warnings: {payload['summary']['warnings']}")
        print_findings(findings)
    return 1 if payload["status"] == "drift" else 0


if __name__ == "__main__":
    sys.exit(main())
