"""Runtime snapshot validation (v1.7).

Snapshots are produced by external tools and ingested by D4. D4 validates the
schema, timestamps, and architecture/contract references; it never collects
live runtime data.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from d4_contracts import load_contracts  # noqa: E402
from d4_governed import (  # noqa: E402
    ArchitectureContext,
    Finding,
    GovernedError,
    collect_architecture,
    emit_json,
    findings_summary,
    load_yaml,
    print_findings,
    validate_artifact,
)

RUNTIME_VERSION = "1.0"


@dataclass(frozen=True)
class RuntimeComponent:
    id: str
    name: str
    version: str
    instances: int
    status: str
    observed_at: str
    technology: str
    attributes: Dict[str, str]


@dataclass(frozen=True)
class RuntimeDependency:
    source: str
    target: str
    protocol: str
    observed_at: str


@dataclass(frozen=True)
class RuntimeContract:
    id: str
    version: str
    observed_at: str


@dataclass
class RuntimeFile:
    path: Path
    system: str
    environment: str
    collected_at: str
    source: Dict[str, str]
    components: Dict[str, RuntimeComponent]
    dependencies: tuple[RuntimeDependency, ...]
    contracts: Dict[str, RuntimeContract]


def load_runtime(path: str | Path) -> RuntimeFile:
    resolved = Path(path).expanduser().resolve()
    data = load_yaml(resolved, code="D4-G100")
    findings = validate_artifact(
        data, "d4-runtime.schema.json", resolved, "D4-G100")
    errors = [finding for finding in findings if finding.severity == "error"]
    if errors:
        raise GovernedError(errors[0].code, errors[0].message, str(resolved))
    version = str(data.get("runtime_version", ""))
    if version.split(".", 1)[0] != RUNTIME_VERSION.split(".", 1)[0]:
        raise GovernedError(
            "D4-G100",
            f"{resolved}: runtime_version {version!r}; expected "
            f"{RUNTIME_VERSION}", str(resolved),
        )
    components: Dict[str, RuntimeComponent] = {}
    for entry in data.get("components", []) or []:
        component_id = entry["id"]
        if component_id in components:
            raise GovernedError(
                "D4-G100",
                f"{resolved}: duplicate runtime component {component_id!r}",
                str(resolved))
        components[component_id] = RuntimeComponent(
            id=component_id,
            name=entry.get("name", ""),
            version=entry.get("version", ""),
            instances=int(entry.get("instances", 0)),
            status=entry["status"],
            observed_at=entry.get("observed_at", ""),
            technology=entry.get("technology", ""),
            attributes=dict(entry.get("attributes", {}) or {}),
        )
    contracts: Dict[str, RuntimeContract] = {}
    for entry in data.get("contracts", []) or []:
        contract_id = entry["id"]
        if contract_id in contracts:
            raise GovernedError(
                "D4-G100",
                f"{resolved}: duplicate runtime contract {contract_id!r}",
                str(resolved))
        contracts[contract_id] = RuntimeContract(
            id=contract_id,
            version=entry["version"],
            observed_at=entry.get("observed_at", ""),
        )
    dependencies = tuple(
        RuntimeDependency(
            source=entry["source"],
            target=entry["target"],
            protocol=entry.get("protocol", ""),
            observed_at=entry.get("observed_at", ""),
        )
        for entry in data.get("dependencies", []) or []
    )
    return RuntimeFile(
        path=resolved,
        system=str(data.get("system", "") or ""),
        environment=data["environment"],
        collected_at=data["collected_at"],
        source=dict(data["source"]),
        components=components,
        dependencies=dependencies,
        contracts=contracts,
    )


def parse_timestamp(value: str, label: str, path: str) -> dt.datetime:
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise GovernedError(
            "D4-G103", f"{path}: {label} is not ISO 8601: {value!r}",
            path) from exc
    if parsed.tzinfo is None:
        raise GovernedError(
            "D4-G103",
            f"{path}: {label} must include a timezone offset: {value!r}",
            path)
    return parsed


def _check_observed_timestamp(value: str, label: str, path: str,
                             collected: Optional[dt.datetime],
                             findings: List[Finding],
                             subject: str = "") -> None:
    if not value:
        return
    try:
        observed = parse_timestamp(value, label, path)
    except GovernedError as exc:
        findings.append(Finding(exc.code, "error", exc.message, path, subject))
        return
    if collected is not None and observed > collected + dt.timedelta(minutes=5):
        findings.append(Finding(
            "D4-G103", "warning",
            f"{label}: observed_at is after collected_at",
            path, subject))


def validate_runtime(runtime: RuntimeFile,
                     architecture: Optional[ArchitectureContext] = None,
                     contract_ids: Optional[Set[str]] = None,
                     now: Optional[dt.datetime] = None,
                     max_age_hours: Optional[float] = None) -> List[Finding]:
    findings: List[Finding] = []
    path = str(runtime.path)
    collected: Optional[dt.datetime] = None
    try:
        collected = parse_timestamp(runtime.collected_at, "collected_at", path)
    except GovernedError as exc:
        findings.append(Finding(exc.code, "error", exc.message, path))
    if collected is not None and now is not None:
        if collected > now + dt.timedelta(minutes=5):
            findings.append(Finding(
                "D4-G103", "warning",
                f"{path}: collected_at is in the future", path))
        if max_age_hours is not None:
            age = now - collected
            if age > dt.timedelta(hours=max_age_hours):
                findings.append(Finding(
                    "D4-G104", "warning",
                    f"{path}: snapshot is stale ({age.total_seconds() / 3600:.1f}h "
                    f"old; limit {max_age_hours}h)", path))
    if architecture is not None and runtime.system:
        system_ids = sorted({
            str(model.get("system", {}).get("id", ""))
            for model in architecture.models.values()
        } - {""})
        if system_ids and runtime.system not in system_ids:
            findings.append(Finding(
                "D4-G101", "error",
                f"{path}: runtime system {runtime.system} is not declared in "
                f"the architecture ({', '.join(system_ids)})", path))
    for component in runtime.components.values():
        _check_observed_timestamp(
            component.observed_at, component.id, path, collected, findings,
            component.id)
        if component.instances == 0 and component.status == "running":
            findings.append(Finding(
                "D4-G101", "warning",
                f"{component.id}: status is running but instances is 0",
                path, component.id))
        if architecture is not None and not architecture.has(component.id):
            findings.append(Finding(
                "D4-G101", "error",
                f"{component.id}: runtime component is not declared in the "
                "architecture", path, component.id))
    for dependency in runtime.dependencies:
        if architecture is not None:
            for endpoint in (dependency.source, dependency.target):
                if not architecture.has(endpoint):
                    findings.append(Finding(
                        "D4-G101", "error",
                        f"dependency {dependency.source} -> {dependency.target}: "
                        f"{endpoint} is not declared", path))
        _check_observed_timestamp(
            dependency.observed_at,
            f"dependency {dependency.source} -> {dependency.target}",
            path, collected, findings)
    for contract in runtime.contracts.values():
        if contract_ids is not None and contract.id not in contract_ids:
            findings.append(Finding(
                "D4-G102", "error",
                f"{contract.id}: runtime contract is not in the contract "
                "index", path, contract.id))
        _check_observed_timestamp(
            contract.observed_at, contract.id, path, collected, findings,
            contract.id)
    return findings


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="d4_runtime.py",
        description="Validate D4 runtime snapshots (v1.7)",
    )
    parser.add_argument("--version", action="version",
                        version="d4-runtime/2.11.0")
    sub = parser.add_subparsers(dest="command")
    validate = sub.add_parser("validate", help="validate a runtime snapshot")
    validate.add_argument("--runtime", required=True)
    validate.add_argument("--arch", action="append", default=[],
                          help="architecture sidecar; repeat for each system")
    validate.add_argument("--contracts", default=None)
    validate.add_argument("--max-age-hours", type=float, default=None)
    validate.add_argument("--now", default=None,
                          help="ISO 8601 clock for deterministic staleness")
    validate.add_argument("--strict", action="store_true")
    validate.add_argument("--json", action="store_true")
    validate.add_argument("--out", default=None)
    listing = sub.add_parser("list", help="list observed components")
    listing.add_argument("--runtime", required=True)
    listing.add_argument("--json", action="store_true")
    listing.add_argument("--out", default=None)
    return parser


def _now(value: Optional[str], max_age_hours: Optional[float]
         ) -> Optional[dt.datetime]:
    if value is not None:
        try:
            return parse_timestamp(value, "--now", "d4-runtime")
        except GovernedError as exc:
            raise GovernedError(exc.code, exc.message) from exc
    if max_age_hours is not None:
        return dt.datetime.now(dt.timezone.utc)
    return None


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command not in ("validate", "list"):
        parser.print_help(sys.stderr)
        return 2
    try:
        runtime = load_runtime(args.runtime)
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2
    if args.command == "list":
        items = [
            {
                "id": component.id,
                "name": component.name,
                "version": component.version,
                "status": component.status,
                "instances": component.instances,
            }
            for component in runtime.components.values()
        ]
        if args.json:
            emit_json({
                "status": "ok",
                "runtime": str(runtime.path),
                "environment": runtime.environment,
                "components": items,
            }, args.out)
        else:
            for item in items:
                print(f"{item['id']}  {item['status']}  "
                      f"{item['name'] or '-'}  {item['version'] or '-'}")
        return 0
    try:
        architecture = collect_architecture(args.arch) if args.arch else None
        contract_ids = (
            set(load_contracts(args.contracts).contracts)
            if args.contracts else None)
        now = _now(args.now, args.max_age_hours)
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2
    findings = validate_runtime(
        runtime, architecture, contract_ids, now, args.max_age_hours)
    summary = findings_summary(findings)
    failed = summary["errors"] > 0 or (args.strict and summary["warnings"] > 0)
    payload = {
        "runtime_version": RUNTIME_VERSION,
        "status": "findings" if failed else "ok",
        "runtime": str(runtime.path),
        "environment": runtime.environment,
        "components": len(runtime.components),
        "dependencies": len(runtime.dependencies),
        "contracts": len(runtime.contracts),
        "findings": [finding.to_dict() for finding in findings],
        "summary": summary,
    }
    if args.json:
        emit_json(payload, args.out)
    else:
        print(f"runtime: {runtime.path}")
        print(f"environment: {runtime.environment}  "
              f"components: {len(runtime.components)}  "
              f"dependencies: {len(runtime.dependencies)}")
        print(f"errors: {summary['errors']}  warnings: {summary['warnings']}")
        print_findings(findings)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
