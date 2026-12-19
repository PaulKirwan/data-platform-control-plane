"""Operational conformance evaluation (v2.0).

Evaluates an existing assurance JSON report against a declared governance
policy and system risk tier. Conformance consumes existing evidence; it does
not re-run the individual assurance validators.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from d4_governed import (  # noqa: E402
    Finding,
    GovernedError,
    emit_json,
    findings_summary,
    load_yaml,
)
from d4_model import ID_PATTERNS  # noqa: E402
from d4_policy import PolicyFile, RiskTier, load_policy  # noqa: E402
from d4_runtime import parse_timestamp  # noqa: E402

CONFORMANCE_VERSION = "1.0"


def load_assurance_report(path: str | Path) -> Dict[str, Any]:
    resolved = Path(path).expanduser().resolve()
    if not resolved.is_file():
        raise GovernedError(
            "D4-G125", f"assurance report not found: {resolved}", str(resolved))
    try:
        data = json.loads(resolved.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GovernedError(
            "D4-G125", f"cannot read assurance report {resolved}: {exc}",
            str(resolved)) from exc
    if not isinstance(data, dict):
        raise GovernedError(
            "D4-G125", f"{resolved}: assurance report must be a JSON object",
            str(resolved))
    status = data.get("status")
    if status not in ("pass", "findings", "error"):
        raise GovernedError(
            "D4-G125",
            f"{resolved}: unsupported assurance status {status!r}",
            str(resolved))
    summary = data.get("summary")
    if not isinstance(summary, dict):
        raise GovernedError(
            "D4-G125", f"{resolved}: assurance report has no summary mapping",
            str(resolved))
    for key in ("errors", "warnings"):
        value = summary.get(key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise GovernedError(
                "D4-G125",
                f"{resolved}: assurance summary.{key} must be a non-negative "
                "integer", str(resolved))
    sections = data.get("sections", {})
    if not isinstance(sections, dict):
        raise GovernedError(
            "D4-G125", f"{resolved}: assurance sections must be a mapping",
            str(resolved))
    checks = summary.get("checks", len(sections))
    if not isinstance(checks, int) or isinstance(checks, bool) or checks < 0:
        raise GovernedError(
            "D4-G125",
            f"{resolved}: assurance summary.checks must be a non-negative "
            "integer", str(resolved))
    return data


def _resolve_sidecar_reference(raw: Any, report_path: Path) -> Path:
    value = str(raw)
    candidate = Path(value).expanduser()
    if candidate.is_absolute():
        return candidate.resolve()
    local = (report_path.parent / candidate).resolve()
    if local.exists():
        return local
    return candidate.resolve()


def infer_system_from_report(report: Dict[str, Any],
                             report_path: Path) -> str:
    sidecars = (report.get("provenance") or {}).get("sidecars")
    if not isinstance(sidecars, list) or not sidecars:
        raise GovernedError(
            "D4-G125",
            f"{report_path}: assurance report has no provenance.sidecars; "
            "pass --system", str(report_path))
    system_ids = set()
    for item in sidecars:
        if isinstance(item, dict):
            reference = item.get("path")
        else:
            reference = item
        if not reference:
            continue
        sidecar_path = _resolve_sidecar_reference(reference, report_path)
        if not sidecar_path.is_file():
            continue
        try:
            data = load_yaml(sidecar_path, code="D4-G125")
        except GovernedError:
            continue
        system = data.get("system")
        if isinstance(system, dict):
            system_id = system.get("id")
            if isinstance(system_id, str) and system_id:
                system_ids.add(system_id)
    if len(system_ids) == 1:
        return next(iter(system_ids))
    if len(system_ids) > 1:
        raise GovernedError(
            "D4-G125",
            f"{report_path}: assurance report covers multiple systems "
            f"({', '.join(sorted(system_ids))}); pass --system",
            str(report_path))
    raise GovernedError(
        "D4-G125",
        f"{report_path}: cannot determine system from report provenance; "
        "pass --system", str(report_path))


def _parse_now(value: Optional[str]) -> Optional[dt.datetime]:
    if value is None:
        return None
    try:
        return parse_timestamp(value, "--now", "d4-conformance")
    except GovernedError as exc:
        raise GovernedError("D4-G125", exc.message, "d4-conformance") from exc


def _count_warnings(report: Dict[str, Any]
                    ) -> Tuple[Dict[str, int], Dict[str, int]]:
    """Count warning findings by diagnostic code and by assurance section."""
    by_code: Dict[str, int] = {}
    by_section: Dict[str, int] = {}
    for section_name, section in (report.get("sections", {}) or {}).items():
        if not isinstance(section, dict):
            continue
        for finding in section.get("findings", []) or []:
            if not isinstance(finding, dict):
                continue
            if finding.get("severity") != "warning":
                continue
            code = str(finding.get("code", ""))
            if code:
                by_code[code] = by_code.get(code, 0) + 1
            by_section[section_name] = by_section.get(section_name, 0) + 1
    return by_code, by_section


def evaluate_findings(policy: PolicyFile, report: Dict[str, Any],
                      report_path: str | Path, system_id: str,
                      now: Optional[dt.datetime] = None
                      ) -> Tuple[RiskTier, str, List[Finding]]:
    tier, tier_source = policy.tier_for(system_id)
    path = str(report_path)
    sections = report.get("sections", {}) or {}
    findings: List[Finding] = []
    for section_name in tier.required_sections:
        section = sections.get(section_name)
        if not isinstance(section, dict):
            findings.append(Finding(
                "D4-G121", "error",
                f"required assurance section {section_name!r} is missing",
                path, system_id))
        elif section.get("status") == "error":
            findings.append(Finding(
                "D4-G121", "error",
                f"required assurance section {section_name!r} has status "
                "'error'", path, system_id))
    summary = report.get("summary", {}) or {}
    errors = int(summary.get("errors", 0) or 0)
    warnings = int(summary.get("warnings", 0) or 0)
    warnings_by_code, warnings_by_section = _count_warnings(report)
    if errors > tier.max_errors:
        findings.append(Finding(
            "D4-G122", "error",
            f"{errors} assurance error(s) exceed max_errors {tier.max_errors} "
            f"for tier {tier.name}", path, system_id))
    elif report.get("status") == "error":
        findings.append(Finding(
            "D4-G122", "error",
            "assurance report status is 'error'", path, system_id))
    if tier.max_warnings is not None and warnings > tier.max_warnings:
        findings.append(Finding(
            "D4-G123", "error",
            f"{warnings} assurance warning(s) exceed max_warnings "
            f"{tier.max_warnings} for tier {tier.name}", path, system_id))
    for code, budget in tier.max_warnings_by_code:
        observed = warnings_by_code.get(code, 0)
        if observed > budget:
            findings.append(Finding(
                "D4-G126", "error",
                f"{observed} warning(s) with code {code} exceed "
                f"max_warnings_by_code budget {budget} for tier {tier.name}",
                path, system_id))
    for section_name, budget in tier.max_section_warnings:
        observed = warnings_by_section.get(section_name, 0)
        if observed > budget:
            findings.append(Finding(
                "D4-G127", "error",
                f"{observed} warning(s) in section {section_name!r} exceed "
                f"max_section_warnings budget {budget} for tier {tier.name}",
                path, system_id))
    if tier.max_snapshot_age_hours is not None:
        drift = sections.get("drift")
        if not isinstance(drift, dict):
            findings.append(Finding(
                "D4-G124", "error",
                f"tier {tier.name} requires snapshots no older than "
                f"{tier.max_snapshot_age_hours}h, but the assurance report has "
                "no drift section", path, system_id))
        else:
            collected_at = drift.get("collected_at")
            if not isinstance(collected_at, str) or not collected_at:
                findings.append(Finding(
                    "D4-G124", "error",
                    "drift section has no collected_at timestamp for snapshot "
                    "freshness evaluation", path, system_id))
            else:
                try:
                    collected = parse_timestamp(
                        collected_at, "drift.collected_at", path)
                except GovernedError as exc:
                    findings.append(Finding(
                        "D4-G124", "error",
                        f"cannot evaluate snapshot freshness: {exc.message}",
                        path, system_id))
                else:
                    reference = now or dt.datetime.now(dt.timezone.utc)
                    age = reference - collected
                    if age > dt.timedelta(
                            hours=tier.max_snapshot_age_hours):
                        hours = age.total_seconds() / 3600
                        findings.append(Finding(
                            "D4-G124", "error",
                            f"snapshot is {hours:.1f}h old; tier {tier.name} "
                            f"requires <= {tier.max_snapshot_age_hours}h",
                            path, system_id))
    return tier, tier_source, findings


def build_conformance_report(policy: PolicyFile, report: Dict[str, Any],
                             report_path: str | Path, system_id: str,
                             now: Optional[dt.datetime] = None
                             ) -> Dict[str, Any]:
    tier, tier_source, findings = evaluate_findings(
        policy, report, report_path, system_id, now)
    summary = findings_summary(findings)
    report_summary = report.get("summary", {}) or {}
    sections = report.get("sections", {}) or {}
    errors = int(report_summary.get("errors", 0) or 0)
    warnings = int(report_summary.get("warnings", 0) or 0)
    checks = int(report_summary.get("checks", len(sections)) or 0)
    warnings_by_code, warnings_by_section = _count_warnings(report)
    status = (
        "conformant" if summary["errors"] == 0 and summary["warnings"] == 0
        else "non-conformant"
    )
    return {
        "conformance_version": CONFORMANCE_VERSION,
        "status": status,
        "policy": str(policy.path),
        "system": {
            "id": system_id,
            "tier": tier.name,
            "tier_source": tier_source,
        },
        "assurance": {
            "report": str(report_path),
            "status": report.get("status", ""),
            "summary": {
                "errors": errors,
                "warnings": warnings,
                "checks": checks,
                "warnings_by_code": _sorted_counts(warnings_by_code),
                "warnings_by_section": _sorted_counts(warnings_by_section),
            },
        },
        "requirements": {
            "required_sections": list(tier.required_sections),
            "max_errors": tier.max_errors,
            "max_warnings": tier.max_warnings,
            "max_warnings_by_code": {
                code: budget for code, budget in tier.max_warnings_by_code
            },
            "max_section_warnings": {
                section: budget
                for section, budget in tier.max_section_warnings
            },
            "max_snapshot_age_hours": tier.max_snapshot_age_hours,
        },
        "findings": [finding.to_dict() for finding in findings],
        "summary": summary,
    }


def _sorted_counts(counts: Dict[str, int]) -> Dict[str, int]:
    return {key: counts[key] for key in sorted(counts)}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="d4_conformance.py",
        description="Evaluate an assurance report against a governance policy (v2.0)",
    )
    parser.add_argument("--version", action="version",
                        version="d4-conformance/2.11.0")
    parser.add_argument("--policy", required=True)
    parser.add_argument("--assurance", required=True,
                        help="assurance JSON report")
    parser.add_argument("--system", default=None,
                        help="SYS-* system ID; inferred when omitted")
    parser.add_argument("--now", default=None,
                        help="ISO 8601 clock for deterministic freshness")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", default=None)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        policy = load_policy(args.policy)
        report_path = Path(args.assurance).expanduser().resolve()
        report = load_assurance_report(report_path)
        now = _parse_now(args.now)
        if args.system is not None:
            system_id = args.system.strip()
            if not ID_PATTERNS["SYS"].match(system_id):
                raise GovernedError(
                    "D4-G125", f"invalid system ID {args.system!r}",
                    str(report_path))
        else:
            system_id = infer_system_from_report(report, report_path)
        payload = build_conformance_report(
            policy, report, report_path, system_id, now)
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2
    if args.json:
        emit_json(payload, args.out)
    else:
        system = payload["system"]
        assurance = payload["assurance"]
        requirements = payload["requirements"]
        print(f"D4 conformance: {payload['status']}")
        print(f"policy: {payload['policy']}")
        print(f"system: {system['id']}  tier: {system['tier']}  "
              f"source: {system['tier_source']}")
        print(f"assurance: {assurance['report']}  status: "
              f"{assurance['status']}  errors: {assurance['summary']['errors']}"
              f"  warnings: {assurance['summary']['warnings']}")
        sections = ",".join(requirements["required_sections"]) or "-"
        warnings = ("unlimited" if requirements["max_warnings"] is None
                    else str(requirements["max_warnings"]))
        age = ("unbounded"
               if requirements["max_snapshot_age_hours"] is None
               else f"{requirements['max_snapshot_age_hours']}h")
        by_code = requirements["max_warnings_by_code"]
        by_section = requirements["max_section_warnings"]
        by_code_text = (",".join(f"{code}<={budget}"
                                 for code, budget in sorted(by_code.items()))
                        or "-")
        by_section_text = (",".join(f"{section}<={budget}"
                                    for section, budget in
                                    sorted(by_section.items()))
                           or "-")
        print(f"requirements: sections={sections}  "
              f"max_errors={requirements['max_errors']}  "
              f"max_warnings={warnings}  "
              f"max_warnings_by_code={by_code_text}  "
              f"max_section_warnings={by_section_text}  "
              f"max_snapshot_age_hours={age}")
        observed_by_code = assurance["summary"]["warnings_by_code"]
        observed_by_section = assurance["summary"]["warnings_by_section"]
        if by_code or by_section:
            observed_code_text = (",".join(f"{code}:{count}" for code, count
                                           in observed_by_code.items())
                                  or "-")
            observed_section_text = (",".join(
                f"{section}:{count}"
                for section, count in observed_by_section.items()) or "-")
            print(f"observed warnings: by_code={observed_code_text}  "
                  f"by_section={observed_section_text}")
        print(f"errors: {payload['summary']['errors']}  "
              f"warnings: {payload['summary']['warnings']}")
        for finding in payload["findings"]:
            print(f"[{finding['code']}] {finding['message']}", file=sys.stderr)
    return 0 if payload["status"] == "conformant" else 1


if __name__ == "__main__":
    sys.exit(main())
