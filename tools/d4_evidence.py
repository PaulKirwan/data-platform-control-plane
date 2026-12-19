"""D4 evidence record validation (v1.4).

Validates `*.evidence.yaml`: record identity, type, status, subject references,
provenance, local artifact existence, and SHA-256 hashes. The `record` helper
builds a record with a timestamp, sidecar hash, relative artifact paths, and
artifact hashes. v1.4 does not scan source or generate evidence.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from d4_governed import (  # noqa: E402
    ArchitectureContext,
    Finding,
    GovernedError,
    collect_architecture,
    emit_json,
    findings_summary,
    load_architecture,
    load_yaml,
    print_findings,
    sha256_file,
    validate_artifact,
)
from d4_model import sidecar_sha256  # noqa: E402

EVIDENCE_VERSION = "1.0"
EVIDENCE_SUFFIX = ".evidence.yaml"


@dataclass(frozen=True)
class Artifact:
    path: Optional[Path]
    uri: Optional[str]
    sha256: Optional[str]
    description: str


@dataclass(frozen=True)
class EvidenceRecord:
    id: str
    type: str
    status: str
    architecture: tuple[str, ...]
    ewp: tuple[str, ...]
    contracts: tuple[str, ...]
    command: str
    result: str
    provenance: Dict[str, Any]
    artifacts: tuple[Artifact, ...]
    notes: str


@dataclass
class EvidenceFile:
    path: Path
    records: Dict[str, EvidenceRecord]


def load_evidence(path: str | Path) -> EvidenceFile:
    resolved = Path(path).expanduser().resolve()
    data = load_yaml(resolved, code="D4-G020")
    findings = validate_artifact(
        data, "d4-evidence.schema.json", resolved, "D4-G020")
    errors = [finding for finding in findings if finding.severity == "error"]
    if errors:
        raise GovernedError(errors[0].code, errors[0].message, str(resolved))

    version = str(data.get("evidence_version", ""))
    if version.split(".", 1)[0] != EVIDENCE_VERSION.split(".", 1)[0]:
        raise GovernedError(
            "D4-G020",
            f"{resolved}: evidence_version {version!r}; expected "
            f"{EVIDENCE_VERSION}",
            str(resolved),
        )

    base = resolved.parent
    records: Dict[str, EvidenceRecord] = {}
    for entry in data.get("records", []):
        record_id = entry["id"]
        if record_id in records:
            raise GovernedError(
                "D4-G020",
                f"{resolved}: duplicate evidence id {record_id!r}",
                str(resolved),
            )
        subject = entry.get("subject", {})
        artifacts: List[Artifact] = []
        for raw in entry.get("artifacts", []) or []:
            raw_path = raw.get("path")
            artifact_path: Optional[Path] = None
            if raw_path is not None:
                candidate = Path(raw_path).expanduser()
                if not candidate.is_absolute():
                    candidate = base / candidate
                artifact_path = candidate.resolve()
            artifacts.append(Artifact(
                path=artifact_path,
                uri=raw.get("uri"),
                sha256=raw.get("sha256"),
                description=raw.get("description", ""),
            ))
        records[record_id] = EvidenceRecord(
            id=record_id,
            type=entry["type"],
            status=entry["status"],
            architecture=tuple(subject.get("architecture", []) or []),
            ewp=tuple(subject.get("ewp", []) or []),
            contracts=tuple(subject.get("contracts", []) or []),
            command=entry.get("command", ""),
            result=entry["result"],
            provenance=entry["provenance"],
            artifacts=tuple(artifacts),
            notes=entry.get("notes", ""),
        )
    return EvidenceFile(resolved, records)


def _check_generated_at(value: str, path: str, subject: str) -> List[Finding]:
    try:
        dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return [Finding(
            "D4-G023",
            "error",
            f"{subject}: provenance.generated_at is not ISO 8601: {value!r}",
            path,
            subject,
        )]
    return []


def validate_evidence(
    evidence: EvidenceFile,
    architecture: Optional[ArchitectureContext] = None,
    ewp_ids: Optional[set[str]] = None,
    contract_ids: Optional[set[str]] = None,
) -> List[Finding]:
    findings: List[Finding] = []
    for record in evidence.records.values():
        path = str(evidence.path)
        if record.architecture:
            if architecture is None:
                findings.append(Finding(
                    "D4-G021", "error",
                    f"{record.id}: architecture subjects require --arch",
                    path, record.id,
                ))
            else:
                for reference in record.architecture:
                    if not architecture.has(reference):
                        findings.append(Finding(
                            "D4-G021", "error",
                            f"{record.id}: unknown architecture subject "
                            f"{reference}", path, record.id,
                        ))
        if record.ewp:
            if ewp_ids is None:
                findings.append(Finding(
                    "D4-G021", "error",
                    f"{record.id}: EWP subjects require --ewp",
                    path, record.id,
                ))
            else:
                for reference in record.ewp:
                    if reference not in ewp_ids:
                        findings.append(Finding(
                            "D4-G021", "error",
                            f"{record.id}: unknown EWP subject {reference}",
                            path, record.id,
                        ))
        if record.contracts:
            if contract_ids is None:
                findings.append(Finding(
                    "D4-G021", "error",
                    f"{record.id}: contract subjects require --contracts",
                    path, record.id,
                ))
            else:
                for reference in record.contracts:
                    if reference not in contract_ids:
                        findings.append(Finding(
                            "D4-G021", "error",
                            f"{record.id}: unknown contract subject {reference}",
                            path, record.id,
                        ))
        generated_at = record.provenance.get("generated_at")
        if isinstance(generated_at, str):
            findings.extend(_check_generated_at(
                generated_at, path, record.id))
        for artifact in record.artifacts:
            if artifact.path is not None:
                if not artifact.path.is_file():
                    findings.append(Finding(
                        "D4-G022", "error",
                        f"{record.id}: artifact not found: {artifact.path}",
                        path, record.id,
                    ))
                elif artifact.sha256 is not None:
                    actual = sha256_file(artifact.path)
                    if actual != artifact.sha256:
                        findings.append(Finding(
                            "D4-G022", "error",
                            f"{record.id}: artifact hash mismatch for "
                            f"{artifact.path} (expected {artifact.sha256}, "
                            f"got {actual})", path, record.id,
                        ))
            elif artifact.uri is not None and not artifact.uri.startswith(
                    ("http://", "https://")):
                findings.append(Finding(
                    "D4-G024", "warning",
                    f"{record.id}: external artifact uses a non-HTTP scheme: "
                    f"{artifact.uri}", path, record.id,
                ))
    return findings


def _load_ids(path: str, collection: str, key: str) -> set[str]:
    data = load_yaml(path, code="D4-G020")
    values = data.get(collection)
    if not isinstance(values, list):
        raise GovernedError(
            "D4-G020", f"{path}: {collection} must be a list", path)
    result = set()
    for entry in values:
        if isinstance(entry, dict) and isinstance(entry.get(key), str):
            result.add(entry[key])
    return result


def _build_record(args: argparse.Namespace) -> Dict[str, Any]:
    subject: Dict[str, Any] = {}
    if args.subject_arch:
        subject["architecture"] = list(args.subject_arch)
    if args.subject_ewp:
        subject["ewp"] = list(args.subject_ewp)
    if args.subject_contract:
        subject["contracts"] = list(args.subject_contract)
    if not subject:
        raise GovernedError(
            "D4-G021",
            "record requires at least one --subject-arch/--subject-ewp/"
            "--subject-contract",
        )
    generated_at = args.generated_at
    if not generated_at:
        generated_at = dt.datetime.now(dt.timezone.utc).isoformat().replace(
            "+00:00", "Z")
    provenance: Dict[str, Any] = {
        "tool": args.tool,
        "tool_version": args.tool_version,
        "generated_at": generated_at,
    }
    if args.arch:
        provenance["sidecar_sha256"] = sidecar_sha256(
            load_architecture(args.arch))
    base = Path(args.evidence).expanduser().resolve().parent
    artifacts: List[Dict[str, str]] = []
    for raw in args.artifact:
        artifact_path = Path(raw).expanduser()
        if not artifact_path.is_absolute():
            artifact_path = Path.cwd() / artifact_path
        artifact_path = artifact_path.resolve()
        if not artifact_path.is_file():
            raise GovernedError(
                "D4-G022", f"artifact not found: {artifact_path}",
                str(artifact_path))
        display = os.path.relpath(artifact_path, base)
        artifacts.append({
            "path": display,
            "sha256": sha256_file(artifact_path),
        })
    record: Dict[str, Any] = {
        "id": args.id,
        "type": args.type,
        "status": args.status,
        "subject": subject,
        "result": args.result,
        "provenance": provenance,
    }
    if args.result_command:
        record["command"] = args.result_command
    if artifacts:
        record["artifacts"] = artifacts
    if args.notes:
        record["notes"] = args.notes
    return record


def append_record(path: str | Path, record: Dict[str, Any]) -> Path:
    """Public helper used by the scan and assurance tools."""
    return _append_record(path, record)


def _append_record(path: str | Path, record: Dict[str, Any]) -> Path:
    resolved = Path(path).expanduser().resolve()
    if resolved.is_file():
        load_evidence(resolved)
        data = load_yaml(resolved, code="D4-G020")
    else:
        data = {"evidence_version": "1.0", "records": []}
    data.setdefault("records", []).append(record)
    findings = validate_artifact(
        data, "d4-evidence.schema.json", resolved, "D4-G020")
    errors = [finding for finding in findings if finding.severity == "error"]
    if errors:
        raise GovernedError(errors[0].code, errors[0].message, str(resolved))
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(yaml.safe_dump(data, sort_keys=False),
                        encoding="utf-8")
    load_evidence(resolved)
    return resolved


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="d4_evidence.py",
        description="Validate D4 evidence records (v1.4)",
    )
    parser.add_argument("--version", action="version",
                        version="d4-evidence/2.11.0")
    sub = parser.add_subparsers(dest="command")
    validate = sub.add_parser("validate", help="validate an evidence file")
    validate.add_argument("--evidence", required=True)
    validate.add_argument("--arch", action="append", default=[])
    validate.add_argument("--ewp", action="append", default=[])
    validate.add_argument("--contracts", action="append", default=[])
    validate.add_argument("--strict", action="store_true")
    validate.add_argument("--json", action="store_true")
    validate.add_argument("--out", default=None)

    record = sub.add_parser(
        "record", help="build or append an evidence record with hashes")
    record.add_argument("--evidence", required=True,
                        help="evidence file; artifact paths are relative to it")
    record.add_argument("--id", required=True)
    record.add_argument("--type", required=True,
                        choices=["test", "lint", "contract", "scan",
                                 "manual", "ci"])
    record.add_argument("--status", required=True,
                        choices=["pass", "fail", "partial",
                                 "not-applicable"])
    record.add_argument("--result", required=True)
    record.add_argument("--command", dest="result_command", metavar="COMMAND", default=None)
    record.add_argument("--tool", required=True)
    record.add_argument("--tool-version", required=True)
    record.add_argument("--generated-at", default=None)
    record.add_argument("--arch", default=None,
                        help="sidecar for sidecar_sha256")
    record.add_argument("--subject-arch", action="append", default=[])
    record.add_argument("--subject-ewp", action="append", default=[])
    record.add_argument("--subject-contract", action="append", default=[])
    record.add_argument("--artifact", action="append", default=[],
                        help="artifact path; repeat for each file")
    record.add_argument("--notes", default=None)
    record.add_argument("--append", action="store_true",
                        help="append to the evidence file instead of printing")

    index = sub.add_parser("index", help="summarize evidence records")
    index.add_argument("--evidence", action="append", required=True)
    index.add_argument("--json", action="store_true")
    index.add_argument("--out", default=None)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "index":
        try:
            files = [load_evidence(path) for path in args.evidence]
        except GovernedError as exc:
            print(f"[{exc.code}] {exc.message}", file=sys.stderr)
            return 2
        by_status: Dict[str, int] = {}
        by_type: Dict[str, int] = {}
        subjects = {"architecture": 0, "ewp": 0, "contracts": 0}
        for evidence in files:
            for record in evidence.records.values():
                by_status[record.status] = by_status.get(record.status, 0) + 1
                by_type[record.type] = by_type.get(record.type, 0) + 1
                subjects["architecture"] += len(record.architecture)
                subjects["ewp"] += len(record.ewp)
                subjects["contracts"] += len(record.contracts)
        payload = {
            "index_version": "1.0",
            "status": "ok",
            "files": [str(evidence.path) for evidence in files],
            "records": sum(len(evidence.records) for evidence in files),
            "by_status": dict(sorted(by_status.items())),
            "by_type": dict(sorted(by_type.items())),
            "subjects": subjects,
        }
        if args.json:
            emit_json(payload, args.out)
        else:
            print(f"evidence records: {payload['records']}")
            print("by status: " + ", ".join(
                f"{key}={value}" for key, value in payload["by_status"].items()))
            print("by type: " + ", ".join(
                f"{key}={value}" for key, value in payload["by_type"].items()))
            print("subjects: " + ", ".join(
                f"{key}={value}" for key, value in subjects.items()))
        return 0
    if args.command == "record":
        try:
            record = _build_record(args)
            if args.append:
                path = _append_record(args.evidence, record)
                print(f"recorded {record['id']} in {path}")
            else:
                print(yaml.safe_dump([record], sort_keys=False), end="")
        except GovernedError as exc:
            print(f"[{exc.code}] {exc.message}", file=sys.stderr)
            return 2
        return 0
    if args.command != "validate":
        parser.print_help(sys.stderr)
        return 2
    try:
        evidence = load_evidence(args.evidence)
        architecture = collect_architecture(args.arch) if args.arch else None
        ewp_ids = None
        if args.ewp:
            ewp_ids = set()
            for path in args.ewp:
                ewp_ids |= _load_ids(path, "packages", "id")
        contract_ids = None
        if args.contracts:
            contract_ids = set()
            for path in args.contracts:
                contract_ids |= _load_ids(path, "contracts", "id")
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2

    findings = validate_evidence(evidence, architecture, ewp_ids, contract_ids)
    summary = findings_summary(findings)
    failed = summary["errors"] > 0 or (args.strict and summary["warnings"] > 0)
    payload = {
        "status": "findings" if failed else "ok",
        "records": len(evidence.records),
        "findings": [finding.to_dict() for finding in findings],
        "summary": summary,
    }
    if args.json:
        emit_json(payload, args.out)
    else:
        print(f"evidence records: {len(evidence.records)}")
        print(f"errors: {summary['errors']}  warnings: {summary['warnings']}")
        print_findings(findings)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
