"""D4 Engineering Work Package validation (v1.4).

EWPs are a separate `*.ewp.yaml` artifact. They reference stable architecture
and contract identities, carry acceptance criteria and evidence requirements,
and declare permissions without enforcing them.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys

import yaml
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from d4_contracts import (  # noqa: E402
    CONTRACTS_FILENAME,
    load_contracts,
)
from d4_evidence import EvidenceFile, load_evidence  # noqa: E402
from d4_governed import (  # noqa: E402
    ArchitectureContext,
    Finding,
    GovernedError,
    collect_architecture,
    discover_file,
    emit_json,
    entity_kind,
    findings_summary,
    load_yaml,
    print_findings,
    validate_artifact,
)

EWP_VERSION = "1.0"
EWP_SUFFIX = ".ewp.yaml"


@dataclass(frozen=True)
class EWPackage:
    id: str
    title: str
    status: str
    owner: str
    created: str
    updated: str
    intent: str
    architecture: Dict[str, tuple[str, ...]]
    constraints: tuple[str, ...]
    contracts: tuple[str, ...]
    tasks: tuple[Dict[str, Any], ...]
    acceptance_criteria: tuple[Dict[str, Any], ...]
    evidence_requirements: tuple[Dict[str, Any], ...]
    permissions: Dict[str, Any]
    plan_refs: tuple[str, ...]
    rejection_reason: str
    transitions: tuple[Dict[str, Any], ...] = ()


@dataclass
class EWPFile:
    path: Path
    packages: Dict[str, EWPackage]


def load_ewp(path: str | Path) -> EWPFile:
    resolved = Path(path).expanduser().resolve()
    data = load_yaml(resolved, code="D4-G001")
    findings = validate_artifact(
        data, "d4-ewp.schema.json", resolved, "D4-G001")
    errors = [finding for finding in findings if finding.severity == "error"]
    if errors:
        raise GovernedError(errors[0].code, errors[0].message, str(resolved))

    version = str(data.get("ewp_version", ""))
    if version.split(".", 1)[0] != EWP_VERSION.split(".", 1)[0]:
        raise GovernedError(
            "D4-G001",
            f"{resolved}: ewp_version {version!r}; expected {EWP_VERSION}",
            str(resolved),
        )

    packages: Dict[str, EWPackage] = {}
    for entry in data.get("packages", []):
        package_id = entry["id"]
        if package_id in packages:
            raise GovernedError(
                "D4-G001",
                f"{resolved}: duplicate EWP id {package_id!r}",
                str(resolved),
            )
        architecture = {
            key: tuple(entry.get("architecture", {}).get(key, []) or [])
            for key in ("systems", "containers", "components", "relationships")
        }
        packages[package_id] = EWPackage(
            id=package_id,
            title=entry["title"],
            status=entry["status"],
            owner=entry["owner"],
            created=entry["created"],
            updated=entry["updated"],
            intent=entry["intent"],
            architecture=architecture,
            constraints=tuple(entry.get("constraints", []) or []),
            contracts=tuple(entry.get("contracts", []) or []),
            tasks=tuple(entry.get("tasks", []) or []),
            acceptance_criteria=tuple(entry.get("acceptance_criteria", []) or []),
            evidence_requirements=tuple(
                entry.get("evidence_requirements", []) or []),
            permissions=entry.get("permissions", {}) or {},
            plan_refs=tuple(entry.get("plan_refs", []) or []),
            rejection_reason=entry.get("rejection_reason", ""),
            transitions=tuple(entry.get("transitions", []) or []),
        )
    return EWPFile(resolved, packages)


def _architecture_refs(package: EWPackage) -> List[tuple[str, str]]:
    refs: List[tuple[str, str]] = []
    for key in ("systems", "containers", "components", "relationships"):
        for reference in package.architecture.get(key, ()):
            refs.append((key, reference))
    return refs


def _duplicate_ids(items: Sequence[Dict[str, Any]]) -> List[str]:
    seen = set()
    duplicates = []
    for item in items:
        identifier = item.get("id")
        if identifier in seen:
            duplicates.append(identifier)
        seen.add(identifier)
    return sorted(set(duplicates))


TRANSITIONS = {
    "draft": {"approved", "rejected"},
    "approved": {"in-progress", "rejected"},
    "in-progress": {"completed", "rejected"},
    "completed": set(),
    "rejected": set(),
}


def _transition_findings(package: EWPackage, path: str) -> List[Finding]:
    findings: List[Finding] = []
    current: Optional[str] = None
    for index, transition in enumerate(package.transitions):
        source = transition.get("from")
        target = transition.get("to")
        if current is not None and source != current:
            findings.append(Finding(
                "D4-G004", "error",
                f"{package.id}: transition {index + 1} starts at {source!r}, "
                f"expected {current!r}", path, package.id,
            ))
        if target not in TRANSITIONS.get(source, set()):
            findings.append(Finding(
                "D4-G004", "error",
                f"{package.id}: transition {source!r} -> {target!r} is not "
                "allowed", path, package.id,
            ))
        at = transition.get("at", "")
        try:
            dt.datetime.fromisoformat(at.replace("Z", "+00:00"))
        except ValueError:
            findings.append(Finding(
                "D4-G004", "error",
                f"{package.id}: transition at {at!r} is not ISO 8601",
                path, package.id,
            ))
        current = target
    if package.transitions and current != package.status:
        findings.append(Finding(
            "D4-G004", "error",
            f"{package.id}: latest transition is {current!r}, but status is "
            f"{package.status!r}", path, package.id,
        ))
    return findings


def validate_ewp(
    ewp: EWPFile,
    architecture: Optional[ArchitectureContext] = None,
    contract_ids: Optional[set[str]] = None,
    evidence: Optional[EvidenceFile] = None,
) -> List[Finding]:
    findings: List[Finding] = []
    passing_ewps = {
        package_id
        for record in (evidence.records.values() if evidence else [])
        if record.status == "pass"
        for package_id in record.ewp
    }
    for package in ewp.packages.values():
        path = str(ewp.path)
        findings.extend(_transition_findings(package, path))
        refs = _architecture_refs(package)
        if refs and architecture is None:
            findings.append(Finding(
                "D4-G004", "error",
                f"{package.id}: architecture references require --arch",
                path, package.id,
            ))
        elif architecture is not None:
            for key, reference in refs:
                expected = {
                    "systems": "SYS",
                    "containers": "CNT",
                    "components": "CMP",
                    "relationships": "REL",
                }[key]
                actual = entity_kind(reference)
                if actual != expected:
                    findings.append(Finding(
                        "D4-G004", "error",
                        f"{package.id}: {reference} is a {actual}, not a "
                        f"{expected}", path, package.id,
                    ))
                elif not architecture.has(reference):
                    findings.append(Finding(
                        "D4-G004", "error",
                        f"{package.id}: architecture reference not found: "
                        f"{reference}", path, package.id,
                    ))
        if package.contracts:
            if contract_ids is None:
                findings.append(Finding(
                    "D4-G004", "error",
                    f"{package.id}: contract references require --contracts",
                    path, package.id,
                ))
            else:
                for reference in package.contracts:
                    if reference not in contract_ids:
                        findings.append(Finding(
                            "D4-G005", "error",
                            f"{package.id}: contract reference not found: "
                            f"{reference}", path, package.id,
                        ))
        if package.status in ("approved", "in-progress", "completed"):
            if not package.acceptance_criteria:
                findings.append(Finding(
                    "D4-G003", "error",
                    f"{package.id}: {package.status} requires at least one "
                    "acceptance criterion", path, package.id,
                ))
            if not package.evidence_requirements:
                findings.append(Finding(
                    "D4-G003", "error",
                    f"{package.id}: {package.status} requires at least one "
                    "evidence requirement", path, package.id,
                ))
            if not refs:
                findings.append(Finding(
                    "D4-G003", "error",
                    f"{package.id}: {package.status} requires at least one "
                    "architecture reference", path, package.id,
                ))
        if package.status == "completed":
            if evidence is None:
                findings.append(Finding(
                    "D4-G006", "warning",
                    f"{package.id}: completed without --evidence; supply a "
                    "passing evidence record to close the loop",
                    path, package.id,
                ))
            elif package.id not in passing_ewps:
                findings.append(Finding(
                    "D4-G006", "error",
                    f"{package.id}: completed but no passing evidence record "
                    "references it", path, package.id,
                ))
        for label, items in (
            ("task", package.tasks),
            ("acceptance criterion", package.acceptance_criteria),
            ("evidence requirement", package.evidence_requirements),
        ):
            for duplicate in _duplicate_ids(items):
                findings.append(Finding(
                    "D4-G002", "error",
                    f"{package.id}: duplicate {label} id {duplicate!r}",
                    path, package.id,
                ))
        for criterion in package.acceptance_criteria:
            if criterion.get("verification") == "contract" and not package.contracts:
                findings.append(Finding(
                    "D4-G007", "warning",
                    f"{package.id}: criterion {criterion.get('id')} verifies a "
                    "contract but the package declares none", path, package.id,
                ))
        for requirement in package.evidence_requirements:
            if requirement.get("type") == "contract" and not package.contracts:
                findings.append(Finding(
                    "D4-G007", "warning",
                    f"{package.id}: evidence requirement "
                    f"{requirement.get('id')} is a contract check but the "
                    "package declares no contracts", path, package.id,
                ))
        permissions = package.permissions or {}
        actions = permissions.get("actions", {}) or {}
        overlap = set(actions.get("allow", []) or []) & set(
            actions.get("deny", []) or [])
        for action in sorted(overlap):
            findings.append(Finding(
                "D4-G008", "error",
                f"{package.id}: action {action!r} is both allowed and denied",
                path, package.id,
            ))
        for label, value in (("created", package.created),
                             ("updated", package.updated)):
            try:
                dt.date.fromisoformat(value)
            except ValueError:
                findings.append(Finding(
                    "D4-G009", "error",
                    f"{package.id}: {label} is not an ISO date: {value!r}",
                    path, package.id,
                ))
        try:
            created = dt.date.fromisoformat(package.created)
            updated = dt.date.fromisoformat(package.updated)
            if updated < created:
                findings.append(Finding(
                    "D4-G009", "warning",
                    f"{package.id}: updated precedes created",
                    path, package.id,
                ))
        except ValueError:
            pass
    return findings


def _contract_ids(path: str) -> set[str]:
    contracts = load_contracts(path)
    return set(contracts.contracts)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="d4_ewp.py",
        description="Validate and list D4 Engineering Work Packages (v1.4)",
    )
    parser.add_argument("--version", action="version",
                        version="d4-ewp/2.11.0")
    sub = parser.add_subparsers(dest="command")
    validate = sub.add_parser("validate", help="validate an EWP file")
    validate.add_argument("--ewp", required=True)
    validate.add_argument("--arch", action="append", default=[])
    validate.add_argument("--contracts", default=None)
    validate.add_argument("--evidence", default=None)
    validate.add_argument("--strict", action="store_true")
    validate.add_argument("--json", action="store_true")
    validate.add_argument("--out", default=None)

    listing = sub.add_parser("list", help="list packages in an EWP file")
    listing.add_argument("--ewp", required=True)
    listing.add_argument("--json", action="store_true")
    listing.add_argument("--out", default=None)

    transition = sub.add_parser(
        "transition", help="transition an EWP lifecycle state")
    transition.add_argument("--ewp", required=True)
    transition.add_argument("--id", required=True)
    transition.add_argument("--to", required=True,
                            choices=["approved", "in-progress", "completed",
                                     "rejected"])
    transition.add_argument("--actor", required=True)
    transition.add_argument("--reason", default=None)
    transition.add_argument("--approval", default=None)
    transition.add_argument("--evidence", default=None)
    transition.add_argument("--at", default=None,
                            help="ISO 8601 timestamp; defaults to now (UTC)")
    transition.add_argument("--json", action="store_true")
    return parser


def _items(ewp: EWPFile) -> List[Dict[str, Any]]:
    return [
        {
            "id": package.id,
            "title": package.title,
            "status": package.status,
            "owner": package.owner,
            "architecture": sum(len(v) for v in package.architecture.values()),
            "contracts": len(package.contracts),
            "acceptance_criteria": len(package.acceptance_criteria),
            "evidence_requirements": len(package.evidence_requirements),
        }
        for package in ewp.packages.values()
    ]


def run_transition(args: argparse.Namespace) -> int:
    try:
        ewp = load_ewp(args.ewp)
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2
    package = ewp.packages.get(args.id)
    if package is None:
        print(f"error: EWP {args.id!r} not found", file=sys.stderr)
        return 2
    current = package.status
    if args.to not in TRANSITIONS.get(current, set()):
        print(f"error: transition {current!r} -> {args.to!r} is not allowed",
              file=sys.stderr)
        return 2
    if args.to == "rejected" and not args.reason:
        print("error: rejected requires --reason", file=sys.stderr)
        return 2
    if args.to == "completed":
        if not args.evidence:
            print("error: completed requires --evidence with a passing record",
                  file=sys.stderr)
            return 2
        try:
            evidence = load_evidence(args.evidence)
        except GovernedError as exc:
            print(f"[{exc.code}] {exc.message}", file=sys.stderr)
            return 2
        if not any(
                record.ewp and args.id in record.ewp
                and record.status == "pass"
                for record in evidence.records.values()):
            print(f"error: no passing evidence record references {args.id}",
                  file=sys.stderr)
            return 2
    at = args.at or dt.datetime.now(dt.timezone.utc).isoformat().replace(
        "+00:00", "Z")
    try:
        dt.datetime.fromisoformat(at.replace("Z", "+00:00"))
    except ValueError:
        print(f"error: --at is not ISO 8601: {at!r}", file=sys.stderr)
        return 2
    try:
        data = load_yaml(args.ewp, code="D4-G001")
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2
    entry = next(
        (item for item in data.get("packages", []) if item.get("id") == args.id),
        None)
    if entry is None:
        print(f"error: EWP {args.id!r} not found in the file", file=sys.stderr)
        return 2
    transition = {
        "from": current,
        "to": args.to,
        "actor": args.actor,
        "at": at,
    }
    if args.reason:
        transition["reason"] = args.reason
    if args.approval:
        transition["approval"] = args.approval
    entry.setdefault("transitions", []).append(transition)
    entry["status"] = args.to
    entry["updated"] = at[:10]
    if args.to == "rejected":
        entry["rejection_reason"] = args.reason
    findings = validate_artifact(
        data, "d4-ewp.schema.json", args.ewp, "D4-G001")
    errors = [finding for finding in findings if finding.severity == "error"]
    if errors:
        print(f"[{errors[0].code}] {errors[0].message}", file=sys.stderr)
        return 2
    Path(args.ewp).expanduser().resolve().write_text(
        yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    try:
        load_ewp(args.ewp)
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2
    payload = {
        "status": "ok",
        "ewp": args.id,
        "from": current,
        "to": args.to,
        "actor": args.actor,
        "at": at,
        "note": "YAML comments are not preserved by the transition command.",
    }
    if args.json:
        emit_json(payload)
    else:
        print(f"{args.id}: {current} -> {args.to}")
        print("note: YAML comments are not preserved by this command.")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "transition":
        return run_transition(args)
    if args.command not in ("validate", "list"):
        parser.print_help(sys.stderr)
        return 2
    try:
        ewp = load_ewp(args.ewp)
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2

    if args.command == "list":
        items = _items(ewp)
        if args.json:
            emit_json({"status": "ok", "packages": items}, args.out)
        else:
            for item in items:
                print(f"{item['id']}  {item['status']}  {item['title']}  "
                      f"arch={item['architecture']} "
                      f"contracts={item['contracts']}")
        return 0

    try:
        architecture = collect_architecture(args.arch) if args.arch else None
        contracts_path = args.contracts
        if contracts_path is None:
            discovered = discover_file(
                [args.ewp, *args.arch], CONTRACTS_FILENAME)
            contracts_path = str(discovered) if discovered else None
        contract_ids = _contract_ids(contracts_path) if contracts_path else None
        evidence = load_evidence(args.evidence) if args.evidence else None
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2

    findings = validate_ewp(ewp, architecture, contract_ids, evidence)
    summary = findings_summary(findings)
    failed = summary["errors"] > 0 or (args.strict and summary["warnings"] > 0)
    payload = {
        "status": "findings" if failed else "ok",
        "packages": len(ewp.packages),
        "items": _items(ewp),
        "findings": [finding.to_dict() for finding in findings],
        "summary": summary,
    }
    if args.json:
        emit_json(payload, args.out)
    else:
        print(f"packages: {len(ewp.packages)}")
        print(f"errors: {summary['errors']}  warnings: {summary['warnings']}")
        print_findings(findings)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
