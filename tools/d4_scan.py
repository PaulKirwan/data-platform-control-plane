"""Annotation-aware evidence scan for D4 v1.5.

Read-only discovery of architectural IDs in source, tests, and selected IaC.
Reports declared-vs-annotated coverage, missing/ghost IDs, code-ref gaps, and
basic IaC linkage. It reuses the linter's deterministic discovery functions.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import d4_linter  # noqa: E402
from d4_evidence import append_record  # noqa: E402
from d4_governed import (  # noqa: E402
    ArchitectureContext,
    Finding,
    GovernedError,
    collect_architecture,
    emit_json,
    findings_summary,
    print_findings,
    sha256_file,
)
from d4_model import GENERATOR, VERSION, sidecar_sha256  # noqa: E402

SCAN_VERSION = "1.0"

K8S_ARCH_ID_RE = re.compile(
    r"(?:d4\.io/arch-id|architecture\.d4\.io/id|d4\.arch-id)"
    r"\s*[:=]\s*[\"']?([A-Za-z0-9./-]+)"
)
K8S_ARCH_REL_RE = re.compile(
    r"(?:d4\.io/arch-rel|architecture\.d4\.io/rel|d4\.arch-rel)"
    r"\s*[:=]\s*[\"']?([A-Za-z0-9./-]+)"
)


@dataclass
class ScanResult:
    declared_nodes: Dict[str, Dict[str, Any]]
    declared_relationships: Dict[str, Dict[str, Any]]
    annotated_nodes: Dict[str, str]
    annotated_relationships: Dict[str, str]
    tested_relationships: Dict[str, str]
    iac_nodes: Dict[str, str]
    iac_linked: Set[str]
    code_refs: List[Dict[str, str]]
    findings: List[Finding]
    context: ArchitectureContext


def _validate_roots(roots: Sequence[str], label: str) -> None:
    for root in roots:
        if not os.path.exists(root):
            raise GovernedError(
                "D4-G051", f"{label} root not found: {root}", str(root))


def _scan_iac_labels(roots: Sequence[str]) -> Tuple[Dict[str, str],
                                                    Dict[str, str]]:
    nodes: Dict[str, str] = {}
    rels: Dict[str, str] = {}
    for path in d4_linter.walk_files(list(roots)):
        if d4_linter.is_documentation(path):
            continue
        text = d4_linter.read_text(path)
        if text is None:
            continue
        for entity_id in d4_linter.NODE_ANN_RE.findall(text):
            nodes.setdefault(entity_id, path)
        for entity_id in d4_linter.IAC_NODE_RE.findall(text):
            nodes.setdefault(entity_id, path)
        for entity_id in K8S_ARCH_ID_RE.findall(text):
            nodes.setdefault(entity_id, path)
        for rel_id in d4_linter.REL_ANN_RE.findall(text):
            rels.setdefault(rel_id, path)
        for rel_id in K8S_ARCH_REL_RE.findall(text):
            rels.setdefault(rel_id, path)
    return nodes, rels


def _code_ref_findings(context: ArchitectureContext) -> List[Dict[str, str]]:
    missing: List[Dict[str, str]] = []
    for entity_id, entity in sorted(context.entities.items()):
        if entity.get("kind") not in ("CNT", "CMP"):
            continue
        owner = context.owners.get(entity_id)
        if not owner:
            continue
        base = os.path.dirname(os.path.abspath(owner))
        for reference in entity.get("code_refs", []) or []:
            candidate = reference
            if not os.path.isabs(candidate):
                candidate = os.path.join(base, candidate)
            if not os.path.exists(candidate):
                missing.append({"id": entity_id, "path": reference})
    return missing


def scan(arch_paths: Sequence[str], src_roots: Sequence[str],
         test_roots: Sequence[str], iac_roots: Sequence[str],
         strict_iac: bool = False) -> ScanResult:
    _validate_roots(src_roots, "source")
    _validate_roots(test_roots, "test")
    _validate_roots(iac_roots, "IaC")
    if not arch_paths:
        raise GovernedError("D4-G051", "at least one --arch is required")

    context = collect_architecture(arch_paths)
    declared_nodes = {
        entity_id: entity
        for entity_id, entity in context.entities.items()
        if entity.get("kind") in ("CNT", "CMP")
    }
    declared_relationships = {
        entity_id: entity
        for entity_id, entity in context.entities.items()
        if entity.get("kind") == "REL"
    }
    annotated_nodes = d4_linter.scan_annotations(
        list(src_roots), list(iac_roots))
    iac_nodes, iac_rels = _scan_iac_labels(iac_roots)
    for entity_id, path in iac_nodes.items():
        annotated_nodes.setdefault(entity_id, path)

    declared_rels = set(declared_relationships)
    annotated_relationships = d4_linter.scan_rel_annotations(
        list(src_roots), list(test_roots), declared_rels)
    for rel_id, path in iac_rels.items():
        annotated_relationships.setdefault(rel_id, path)
    tested_relationships = d4_linter.scan_test_names(
        list(test_roots), declared_rels)

    findings: List[Finding] = []
    for entity_id, entity in sorted(declared_nodes.items()):
        if entity.get("status", "active") != "active":
            continue
        if entity_id not in annotated_nodes:
            findings.append(Finding(
                "D4-G050", "error",
                f"{entity_id}: active element has no annotation or IaC tag",
                context.owners.get(entity_id, ""), entity_id,
            ))
    for rel_id, relationship in sorted(declared_relationships.items()):
        if relationship.get("status", "active") != "active":
            continue
        if rel_id not in annotated_relationships:
            findings.append(Finding(
                "D4-G050", "error",
                f"{rel_id}: active relationship has no @arch-rel annotation "
                "or Test_REL_* test", context.owners.get(rel_id, ""), rel_id,
            ))
    for entity_id, path in sorted(annotated_nodes.items()):
        if entity_id not in declared_nodes:
            findings.append(Finding(
                "D4-G053", "error",
                f"{entity_id}: annotation refers to an undeclared element",
                path, entity_id,
            ))
    for rel_id, path in sorted(annotated_relationships.items()):
        if rel_id not in declared_relationships:
            findings.append(Finding(
                "D4-G053", "error",
                f"{rel_id}: relationship annotation refers to an undeclared "
                "relationship", path, rel_id,
            ))

    code_refs = _code_ref_findings(context)
    for missing in code_refs:
        findings.append(Finding(
            "D4-G052", "warning",
            f"{missing['id']}: code_ref not found: {missing['path']}",
            context.owners.get(missing["id"], ""), missing["id"],
        ))

    iac_linked: Set[str] = set()
    for entity_id, entity in sorted(declared_nodes.items()):
        if entity.get("status", "active") != "active":
            continue
        if entity_id in iac_nodes:
            iac_linked.add(entity_id)
        else:
            severity = "error" if strict_iac else "warning"
            findings.append(Finding(
                "D4-G054", severity,
                f"{entity_id}: no Terraform/Kubernetes/Compose linkage",
                context.owners.get(entity_id, ""), entity_id,
            ))

    return ScanResult(
        declared_nodes=declared_nodes,
        declared_relationships=declared_relationships,
        annotated_nodes=annotated_nodes,
        annotated_relationships=annotated_relationships,
        tested_relationships=tested_relationships,
        iac_nodes=iac_nodes,
        iac_linked=iac_linked,
        code_refs=code_refs,
        findings=findings,
        context=context,
    )


def active_ids(result: ScanResult) -> Tuple[List[str], List[str]]:
    nodes = [
        entity_id for entity_id, entity in sorted(result.declared_nodes.items())
        if entity.get("status", "active") == "active"
    ]
    rels = [
        entity_id for entity_id, relationship
        in sorted(result.declared_relationships.items())
        if relationship.get("status", "active") == "active"
    ]
    return nodes, rels


def report(result: ScanResult, strict: bool = False) -> Dict[str, Any]:
    active_nodes, active_rels = active_ids(result)
    missing_nodes = [
        entity_id for entity_id in active_nodes
        if entity_id not in result.annotated_nodes
    ]
    missing_rels = [
        rel_id for rel_id in active_rels
        if rel_id not in result.annotated_relationships
    ]
    ghost_nodes = [
        entity_id for entity_id in result.annotated_nodes
        if entity_id not in result.declared_nodes
    ]
    ghost_rels = [
        rel_id for rel_id in result.annotated_relationships
        if rel_id not in result.declared_relationships
    ]
    linked = sorted(result.iac_linked)
    summary = findings_summary(result.findings)
    failed = summary["errors"] > 0 or (
        strict and summary["warnings"] > 0)
    return {
        "scan_version": SCAN_VERSION,
        "status": "findings" if failed else "ok",
        "declared": {
            "nodes": len(result.declared_nodes),
            "active_nodes": len(active_nodes),
            "relationships": len(result.declared_relationships),
            "active_relationships": len(active_rels),
        },
        "annotated": {
            "nodes": len(result.annotated_nodes),
            "relationships": len(result.annotated_relationships),
            "tests": len(result.tested_relationships),
            "iac": len(result.iac_linked),
        },
        "missing": {"nodes": missing_nodes, "relationships": missing_rels},
        "ghost": {"nodes": ghost_nodes, "relationships": ghost_rels},
        "code_refs": {
            "checked": sum(
                len(entity.get("code_refs", []) or [])
                for entity in result.declared_nodes.values()
            ),
            "missing": result.code_refs,
        },
        "iac": {
            "linked": len(linked),
            "unlinked": [
                entity_id for entity_id in active_nodes
                if entity_id not in linked
            ],
        },
        "findings": [finding.to_dict() for finding in result.findings],
        "summary": summary,
    }


def _evidence_record(args: argparse.Namespace, payload: Dict[str, Any],
                     result: ScanResult) -> Dict[str, Any]:
    active_nodes, active_rels = active_ids(result)
    subject_ids = sorted(set(active_nodes) | set(active_rels))
    generated_at = dt.datetime.now(dt.timezone.utc).isoformat().replace(
        "+00:00", "Z")
    provenance: Dict[str, Any] = {
        "tool": "d4-scan",
        "tool_version": VERSION,
        "generated_at": generated_at,
    }
    if len(result.context.models) == 1:
        model = next(iter(result.context.models.values()))
        sidecar = args.arch[0]
        provenance["sidecar_sha256"] = sidecar_sha256(model)
        provenance["environment"] = {"sidecar": sidecar}
    record: Dict[str, Any] = {
        "id": args.evidence_id,
        "type": "scan",
        "status": "pass" if payload["status"] == "ok" else "fail",
        "subject": {"architecture": subject_ids} if subject_ids else {},
        "command": "python3 tools/d4.py evidence scan",
        "result": (
            f"{payload['declared']['active_nodes']} active nodes, "
            f"{payload['declared']['active_relationships']} active "
            f"relationships; {payload['summary']['errors']} errors, "
            f"{payload['summary']['warnings']} warnings"
        ),
        "provenance": provenance,
        "notes": "Annotation-aware scan; no source or sidecar modifications.",
    }
    if not record["subject"]:
        raise GovernedError(
            "D4-G055", "cannot emit evidence: no active declared subjects")
    if args.report_out:
        report_path = Path(args.report_out).resolve()
        record["artifacts"] = [{
            "path": os.path.relpath(
                report_path, Path(args.evidence_out).resolve().parent),
            "sha256": sha256_file(report_path),
            "description": "Scan report",
        }]
    return record


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="d4_scan.py",
        description="Annotation-aware D4 evidence scan (v1.5)",
    )
    parser.add_argument("--version", action="version",
                        version=f"d4-scan/{VERSION}")
    parser.add_argument("--arch", action="append", default=[],
                        help="architecture sidecar; repeat for each system")
    parser.add_argument("--src", action="append", default=[],
                        help="source root; repeat for each root")
    parser.add_argument("--tests", action="append", default=[],
                        help="test root; repeat for each root")
    parser.add_argument("--iac", action="append", default=[],
                        help="IaC root; repeat for each root")
    parser.add_argument("--strict", action="store_true",
                        help="fail on warnings")
    parser.add_argument("--strict-iac", action="store_true",
                        help="fail on unlinked active elements")
    parser.add_argument("--evidence-out", default=None,
                        help="append a scan evidence record to this file")
    parser.add_argument("--evidence-id", default=None,
                        help="evidence record ID (required with --evidence-out)")
    parser.add_argument("--report-out", default=None,
                        help="write the JSON report to this path")
    parser.add_argument("--json", action="store_true")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.evidence_out and not args.evidence_id:
        print("error: --evidence-out requires --evidence-id", file=sys.stderr)
        return 2
    try:
        result = scan(args.arch, args.src, args.tests, args.iac,
                      strict_iac=args.strict_iac)
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2

    payload = report(result, strict=args.strict)
    if args.report_out:
        emit_json(payload, args.report_out)
    if args.evidence_out:
        try:
            record = _evidence_record(args, payload, result)
            append_record(args.evidence_out, record)
        except GovernedError as exc:
            print(f"[{exc.code}] {exc.message}", file=sys.stderr)
            return 2
    if args.json:
        emit_json(payload)
    else:
        print("D4 annotation scan")
        print(f"declared: {payload['declared']['active_nodes']} active nodes, "
              f"{payload['declared']['active_relationships']} active "
              f"relationships")
        print(f"annotated: {payload['annotated']['nodes']} nodes, "
              f"{payload['annotated']['relationships']} relationships "
              f"({payload['annotated']['tests']} via tests)")
        print(f"missing nodes: {', '.join(payload['missing']['nodes']) or '-'}")
        print("missing relationships: "
              f"{', '.join(payload['missing']['relationships']) or '-'}")
        print(f"ghost nodes: {', '.join(payload['ghost']['nodes']) or '-'}")
        print(f"code refs: {payload['code_refs']['checked']} checked, "
              f"{len(payload['code_refs']['missing'])} missing")
        print(f"IaC: {payload['iac']['linked']} linked, "
              f"{len(payload['iac']['unlinked'])} unlinked")
        print(f"errors: {payload['summary']['errors']}  "
              f"warnings: {payload['summary']['warnings']}")
        print_findings(result.findings)
    failed = payload["status"] == "findings"
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
