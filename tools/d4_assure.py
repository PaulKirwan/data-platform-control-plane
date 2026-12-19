"""D4 assurance orchestrator (v1.7).

Runs the requested validators and produces one deterministic report with
provenance. It is a thin orchestrator: each section calls the shared loader or
validator rather than duplicating its logic.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from d4_contracts import load_contracts, validate_contracts  # noqa: E402
from d4_diff import diff_models, summarize  # noqa: E402
from d4_agents import load_agents  # noqa: E402
from d4_drift import compare as drift_compare  # noqa: E402
from d4_drift import DEFAULT_MAX_AGE_HOURS  # noqa: E402
from d4_evidence import load_evidence, validate_evidence  # noqa: E402
from d4_ewp import load_ewp, validate_ewp  # noqa: E402
from d4_execute import check_execution, load_execution  # noqa: E402
from d4_runtime import load_runtime, parse_timestamp  # noqa: E402
from d4_exceptions import (  # noqa: E402
    apply_exceptions,
    load_exceptions,
    validate_exceptions,
)
from d4_governed import (  # noqa: E402
    Finding,
    GovernedError,
    collect_architecture,
    emit_json,
    findings_summary,
    print_findings,
)
from d4_registry_verify import verify_registry  # noqa: E402
from d4_scan import active_ids, report as scan_report, scan  # noqa: E402
from d4_model import VERSION, sidecar_sha256  # noqa: E402

ASSURANCE_VERSION = "1.0"


def _section(findings: Sequence[Finding], **extra: Any) -> Dict[str, Any]:
    summary = findings_summary(findings)
    return {
        "status": "findings" if summary["errors"] or summary["warnings"] else "ok",
        "summary": summary,
        "findings": [finding.to_dict() for finding in findings],
        **extra,
    }


def _ensure_arch(args: argparse.Namespace) -> None:
    if not args.arch:
        raise GovernedError("D4-G060",
                            "assure requires at least one --arch sidecar")


def _scan_section(args: argparse.Namespace) -> Optional[Dict[str, Any]]:
    if not (args.src or args.tests or args.iac):
        return None
    result = scan(args.arch, args.src, args.tests, args.iac)
    payload = scan_report(result)
    return {
        "status": payload["status"],
        "summary": payload["summary"],
        "declared": payload["declared"],
        "annotated": payload["annotated"],
        "missing": payload["missing"],
        "ghost": payload["ghost"],
        "iac": payload["iac"],
        "findings": payload["findings"],
    }


def _contracts_section(args: argparse.Namespace,
                       context) -> Optional[Dict[str, Any]]:
    if not args.contracts:
        return None
    contracts = load_contracts(args.contracts)
    findings = validate_contracts(contracts, context, check_content=True)
    return _section(findings, contracts=len(contracts.contracts))


def _ewp_section(args: argparse.Namespace,
                 context) -> Optional[Dict[str, Any]]:
    if not args.ewp:
        return None
    ewp = load_ewp(args.ewp)
    contract_ids = None
    if args.contracts:
        contract_ids = set(load_contracts(args.contracts).contracts)
    evidence = load_evidence(args.evidence) if args.evidence else None
    findings = validate_ewp(ewp, context, contract_ids, evidence)
    return _section(findings, packages=len(ewp.packages))


def _evidence_section(args: argparse.Namespace) -> Optional[Dict[str, Any]]:
    if not args.evidence:
        return None
    evidence = load_evidence(args.evidence)
    ewp_ids = set(load_ewp(args.ewp).packages) if args.ewp else None
    contract_ids = (
        set(load_contracts(args.contracts).contracts)
        if args.contracts else None
    )
    findings = validate_evidence(
        evidence,
        collect_architecture(args.arch) if args.arch else None,
        ewp_ids,
        contract_ids,
    )
    return _section(findings, records=len(evidence.records))


def _drift_section(args: argparse.Namespace,
                   context) -> Optional[Dict[str, Any]]:
    if not args.snapshot:
        return None
    runtime = load_runtime(args.snapshot)
    contracts = load_contracts(args.contracts) if args.contracts else None
    now = (parse_timestamp(args.snapshot_now, "--snapshot-now", "d4-assure")
           if args.snapshot_now else dt.datetime.now(dt.timezone.utc))
    findings = drift_compare(
        runtime, context, contracts, now=now,
        max_age_hours=args.max_age_hours)
    return _section(
        findings,
        snapshot=str(runtime.path),
        environment=runtime.environment,
        collected_at=runtime.collected_at,
        components=len(runtime.components),
        dependencies=len(runtime.dependencies),
        contracts=len(runtime.contracts),
    )


def _diff_section(args: argparse.Namespace) -> Optional[Dict[str, Any]]:
    if not args.before or not args.arch:
        return None
    before = collect_architecture([args.before])
    after = collect_architecture([args.arch[0]])
    changes = diff_models(next(iter(before.models.values())),
                          next(iter(after.models.values())))
    summary = summarize(changes)
    return {
        "status": "diff" if changes else "clean",
        "summary": summary,
        "changes": changes,
    }


def _execution_section(args: argparse.Namespace) -> Optional[Dict[str, Any]]:
    if not args.execution:
        return None
    execution = load_execution(args.execution)
    if not args.agents or not args.ewp:
        finding = Finding(
            "D4-G060", "error",
            "execution requires --agents and --ewp", args.execution)
        return _section([finding], requests=len(execution.requests))
    agents = load_agents(args.agents)
    ewp = load_ewp(args.ewp)
    evidence = load_evidence(args.evidence) if args.evidence else None
    findings = check_execution(execution, ewp, agents, evidence)
    return _section(
        findings,
        requests=len(execution.requests),
        ewp=args.ewp,
        agent=args.agents,
    )


def _registry_section(args: argparse.Namespace) -> Optional[Dict[str, Any]]:
    if not args.registry:
        return None
    result = verify_registry(args.registry)
    summary = findings_summary(result.findings)
    return {
        "status": "findings" if summary["errors"] else "ok",
        "summary": summary,
        "systems": result.systems,
        "registry_sha256": result.registry_sha256,
        "findings": [finding.to_dict() for finding in result.findings],
    }


def _provenance(args: argparse.Namespace,
                generated_at: str) -> Dict[str, Any]:
    sidecars = []
    for path in args.arch:
        model = collect_architecture([path]).models
        resolved = next(iter(model))
        sidecars.append({
            "path": resolved,
            "sha256": sidecar_sha256(model[resolved]),
        })
    return {
        "tool": "d4-assure",
        "tool_version": VERSION,
        "generated_at": generated_at,
        "sidecars": sidecars,
    }


def _filter_exceptions(sections: Dict[str, Any], exceptions,
                       today: Optional[dt.date] = None
                       ) -> tuple[List[Dict[str, str]], List[Finding]]:
    active = exceptions.active(today)
    accepted: List[Dict[str, str]] = []
    for section in sections.values():
        if "findings" not in section:
            continue
        kept = []
        for item in section["findings"]:
            key = (item.get("code", ""), item.get("subject", ""))
            if key in active:
                record = active[key]
                accepted.append({
                    "exception": record.id,
                    "finding": key[0],
                    "subject": key[1],
                    "owner": record.owner,
                    "expires": record.expires,
                })
            else:
                kept.append(item)
        section["findings"] = kept
        summary = findings_summary([
            Finding(item.get("code", ""), item.get("severity", "warning"),
                    item.get("message", ""), item.get("path", ""),
                    item.get("subject", ""))
            for item in kept
        ])
        section["summary"] = summary
        section["status"] = (
            "findings" if summary["errors"] or summary["warnings"]
            else "ok"
        )
    exception_findings = validate_exceptions(exceptions, today)
    return accepted, exception_findings


def assure(args: argparse.Namespace) -> Dict[str, Any]:
    _ensure_arch(args)
    context = collect_architecture(args.arch)
    generated_at = args.generated_at or dt.datetime.now(
        dt.timezone.utc).isoformat().replace("+00:00", "Z")
    sections: Dict[str, Any] = {}
    load_errors: List[Finding] = []
    for name, builder in (
        ("scan", lambda: _scan_section(args)),
        ("contracts", lambda: _contracts_section(args, context)),
        ("ewp", lambda: _ewp_section(args, context)),
        ("evidence", lambda: _evidence_section(args)),
        ("execution", lambda: _execution_section(args)),
        ("drift", lambda: _drift_section(args, context)),
        ("diff", lambda: _diff_section(args)),
        ("registry", lambda: _registry_section(args)),
    ):
        try:
            section = builder()
        except GovernedError as exc:
            load_errors.append(Finding(exc.code, "error", exc.message,
                                       exc.path))
            sections[name] = {
                "status": "error",
                "summary": {"errors": 1, "warnings": 0},
                "findings": [{
                    "code": exc.code, "severity": "error",
                    "message": exc.message, "path": exc.path,
                }],
            }
            continue
        if section is not None:
            sections[name] = section

    accepted: List[Dict[str, str]] = []
    exception_findings: List[Finding] = []
    if args.exceptions:
        exceptions = load_exceptions(args.exceptions)
        today = (dt.date.fromisoformat(args.today) if args.today else None)
        accepted, exception_findings = _filter_exceptions(
            sections, exceptions, today)
    all_findings: List[Finding] = list(load_errors) + exception_findings
    for section in sections.values():
        for item in section.get("findings", []):
            all_findings.append(Finding(
                item.get("code", ""), item.get("severity", "warning"),
                item.get("message", ""), item.get("path", ""),
                item.get("subject", ""),
            ))
    summary = findings_summary(all_findings)
    if load_errors:
        status = "error"
    elif summary["errors"] or (args.strict and summary["warnings"]):
        status = "findings"
    else:
        status = "pass"
    payload = {
        "assurance_version": ASSURANCE_VERSION,
        "status": status,
        "tool": "d4-assure",
        "tool_version": VERSION,
        "generated_at": generated_at,
        "sections": sections,
        "summary": {
            "errors": summary["errors"],
            "warnings": summary["warnings"],
            "checks": len(sections),
        },
        "provenance": _provenance(args, generated_at),
    }
    if args.exceptions:
        payload["exceptions"] = {
            "file": str(args.exceptions),
            "accepted": accepted,
            "findings": [finding.to_dict() for finding in exception_findings],
        }
    return payload


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="d4_assure.py",
        description="Run the D4 assurance checks and emit one report (v1.7)",
    )
    parser.add_argument("--version", action="version",
                        version=f"d4-assure/{VERSION}")
    parser.add_argument("--arch", action="append", default=[],
                        help="architecture sidecar; repeat for each system")
    parser.add_argument("--src", action="append", default=[])
    parser.add_argument("--tests", action="append", default=[])
    parser.add_argument("--iac", action="append", default=[])
    parser.add_argument("--contracts", default=None)
    parser.add_argument("--ewp", default=None)
    parser.add_argument("--evidence", default=None)
    parser.add_argument("--agents", default=None)
    parser.add_argument("--execution", default=None)
    parser.add_argument("--snapshot", default=None,
                        help="runtime snapshot for drift comparison")
    parser.add_argument("--snapshot-now", default=None,
                        help="ISO 8601 clock for deterministic snapshot staleness")
    parser.add_argument("--max-age-hours", type=float,
                        default=DEFAULT_MAX_AGE_HOURS,
                        help="stale snapshot threshold (default 24)")
    parser.add_argument("--before", default=None,
                        help="base sidecar for semantic diff")
    parser.add_argument("--registry", default=None)
    parser.add_argument("--exceptions", default=None)
    parser.add_argument("--today", default=None,
                        help="YYYY-MM-DD for deterministic exception expiry")
    parser.add_argument("--strict", action="store_true",
                        help="fail on warnings")
    parser.add_argument("--generated-at", default=None)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", default=None)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        payload = assure(args)
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2
    if args.json:
        emit_json(payload, args.out)
    else:
        print(f"D4 assurance: {payload['status']}")
        print(f"checks: {payload['summary']['checks']}  "
              f"errors: {payload['summary']['errors']}  "
              f"warnings: {payload['summary']['warnings']}")
        for name, section in sorted(payload["sections"].items()):
            print(f"  {name}: {section['status']}")
        for name, section in sorted(payload["sections"].items()):
            for item in section.get("findings", []):
                print(f"[{item['code']}] {item['message']}")
    return 2 if payload["status"] == "error" else (
        1 if payload["status"] == "findings" else 0)


if __name__ == "__main__":
    sys.exit(main())
