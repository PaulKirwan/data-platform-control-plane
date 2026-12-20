"""Governance policy validation and listing (v2.0).

A `d4.policy.yaml` declares risk tiers, tier conformance requirements, and
system tier assignments. Policy is a separate versioned artifact; it never
changes the sidecar model or assurance reports.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from d4_governed import (  # noqa: E402
    Finding,
    GovernedError,
    emit_json,
    findings_summary,
    load_yaml,
    print_findings,
    validate_artifact,
)

POLICY_VERSION = "1.0"
TIER_NAMES = ("low", "medium", "high", "critical")
CODE_RE = re.compile(r"D4-G[0-9]{3}")
SECTION_NAMES = (
    "scan",
    "contracts",
    "ewp",
    "evidence",
    "execution",
    "drift",
    "diff",
    "registry",
)


@dataclass(frozen=True)
class RiskTier:
    name: str
    required_sections: tuple[str, ...]
    max_errors: int
    max_warnings: Optional[int]
    max_snapshot_age_hours: Optional[float]
    max_warnings_by_code: Tuple[Tuple[str, int], ...] = ()
    max_section_warnings: Tuple[Tuple[str, int], ...] = ()


@dataclass(frozen=True)
class SystemRisk:
    id: str
    tier: str
    owner: str
    rationale: str
    notes: str


@dataclass
class PolicyFile:
    path: Path
    default_tier: str
    tiers: Dict[str, RiskTier]
    systems: Dict[str, SystemRisk]

    def tier_for(self, system_id: str) -> Tuple[RiskTier, str]:
        assignment = self.systems.get(system_id)
        if assignment is not None:
            return self.tiers[assignment.tier], "explicit"
        return self.tiers[self.default_tier], "default"


def load_policy(path: str | Path) -> PolicyFile:
    resolved = Path(path).expanduser().resolve()
    data = load_yaml(resolved, code="D4-G120")
    findings = validate_artifact(
        data, "d4-policy.schema.json", resolved, "D4-G120")
    errors = [finding for finding in findings if finding.severity == "error"]
    if errors:
        raise GovernedError(errors[0].code, errors[0].message, str(resolved))
    version = str(data.get("policy_version", ""))
    if version.split(".", 1)[0] != POLICY_VERSION.split(".", 1)[0]:
        raise GovernedError(
            "D4-G120",
            f"{resolved}: policy_version {version!r}; expected "
            f"{POLICY_VERSION}", str(resolved))
    raw_tiers = data.get("tiers", {}) or {}
    tiers: Dict[str, RiskTier] = {}
    for name in TIER_NAMES:
        if name not in raw_tiers:
            raise GovernedError(
                "D4-G120",
                f"{resolved}: missing tier definition {name!r}",
                str(resolved))
        entry = raw_tiers[name] or {}
        sections = tuple(sorted(set(entry.get("required_sections", []) or [])))
        unknown_sections = [
            section for section in sections if section not in SECTION_NAMES
        ]
        if unknown_sections:
            raise GovernedError(
                "D4-G120",
                f"{resolved}: tier {name!r} has unknown required section(s): "
                f"{', '.join(unknown_sections)}", str(resolved))
        max_warnings_raw = entry.get("max_warnings")
        max_age_raw = entry.get("max_snapshot_age_hours")
        by_code_raw = entry.get("max_warnings_by_code") or {}
        by_section_raw = entry.get("max_section_warnings") or {}
        if not isinstance(by_code_raw, dict):
            raise GovernedError(
                "D4-G120",
                f"{resolved}: tier {name!r} max_warnings_by_code must be a "
                "mapping of diagnostic code to budget", str(resolved))
        if not isinstance(by_section_raw, dict):
            raise GovernedError(
                "D4-G120",
                f"{resolved}: tier {name!r} max_section_warnings must be a "
                "mapping of assurance section to budget", str(resolved))
        by_code: List[Tuple[str, int]] = []
        for code, budget in sorted(by_code_raw.items()):
            if not CODE_RE.fullmatch(str(code)):
                raise GovernedError(
                    "D4-G120",
                    f"{resolved}: tier {name!r} max_warnings_by_code key "
                    f"{code!r} is not a governed diagnostic code (D4-Gxxx)",
                    str(resolved))
            if not isinstance(budget, int) or isinstance(budget, bool) \
                    or budget < 0:
                raise GovernedError(
                    "D4-G120",
                    f"{resolved}: tier {name!r} max_warnings_by_code "
                    f"{code!r} budget must be a non-negative integer",
                    str(resolved))
            by_code.append((str(code), int(budget)))
        by_section: List[Tuple[str, int]] = []
        for section, budget in sorted(by_section_raw.items()):
            if section not in SECTION_NAMES:
                raise GovernedError(
                    "D4-G120",
                    f"{resolved}: tier {name!r} max_section_warnings key "
                    f"{section!r} is not an assurance section name",
                    str(resolved))
            if not isinstance(budget, int) or isinstance(budget, bool) \
                    or budget < 0:
                raise GovernedError(
                    "D4-G120",
                    f"{resolved}: tier {name!r} max_section_warnings "
                    f"{section!r} budget must be a non-negative integer",
                    str(resolved))
            by_section.append((str(section), int(budget)))
        tiers[name] = RiskTier(
            name=name,
            required_sections=sections,
            max_errors=int(entry.get("max_errors", 0)),
            max_warnings=(
                int(max_warnings_raw) if max_warnings_raw is not None else None
            ),
            max_snapshot_age_hours=(
                float(max_age_raw) if max_age_raw is not None else None
            ),
            max_warnings_by_code=tuple(by_code),
            max_section_warnings=tuple(by_section),
        )
    default_tier = str(data["default_tier"])
    if default_tier not in tiers:
        raise GovernedError(
            "D4-G120",
            f"{resolved}: default_tier {default_tier!r} is not defined",
            str(resolved))
    systems: Dict[str, SystemRisk] = {}
    for entry in data.get("systems", []) or []:
        system_id = entry["id"]
        if system_id in systems:
            raise GovernedError(
                "D4-G120",
                f"{resolved}: duplicate system assignment {system_id!r}",
                str(resolved))
        tier_name = entry["tier"]
        if tier_name not in tiers:
            raise GovernedError(
                "D4-G120",
                f"{resolved}: system {system_id} references unknown tier "
                f"{tier_name!r}", str(resolved))
        systems[system_id] = SystemRisk(
            id=system_id,
            tier=tier_name,
            owner=entry.get("owner", ""),
            rationale=entry.get("rationale", ""),
            notes=entry.get("notes", ""),
        )
    return PolicyFile(
        path=resolved,
        default_tier=default_tier,
        tiers=tiers,
        systems=systems,
    )


def validate_policy(policy: PolicyFile) -> List[Finding]:
    """Policy loading already enforces structure; return no semantic findings."""
    return []


def policy_payload(policy: PolicyFile) -> Dict[str, Any]:
    return {
        "policy_version": POLICY_VERSION,
        "status": "ok",
        "policy": str(policy.path),
        "default_tier": policy.default_tier,
        "tiers": [
            {
                "name": name,
                "required_sections": list(policy.tiers[name].required_sections),
                "max_errors": policy.tiers[name].max_errors,
                "max_warnings": policy.tiers[name].max_warnings,
                "max_warnings_by_code": {
                    code: budget
                    for code, budget in
                    policy.tiers[name].max_warnings_by_code
                },
                "max_section_warnings": {
                    section: budget
                    for section, budget in
                    policy.tiers[name].max_section_warnings
                },
                "max_snapshot_age_hours":
                    policy.tiers[name].max_snapshot_age_hours,
            }
            for name in TIER_NAMES
        ],
        "systems": len(policy.systems),
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="d4_policy.py",
        description="Validate or list D4 governance policies (v2.0)",
    )
    parser.add_argument("--version", action="version",
                        version="d4-policy/2.14.0")
    sub = parser.add_subparsers(dest="command")
    validate = sub.add_parser("validate", help="validate a d4.policy.yaml")
    validate.add_argument("--policy", required=True)
    validate.add_argument("--strict", action="store_true")
    validate.add_argument("--json", action="store_true")
    validate.add_argument("--out", default=None)
    listing = sub.add_parser("list", help="list tiers and assignments")
    listing.add_argument("--policy", required=True)
    listing.add_argument("--json", action="store_true")
    listing.add_argument("--out", default=None)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command not in ("validate", "list"):
        parser.print_help(sys.stderr)
        return 2
    try:
        policy = load_policy(args.policy)
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2
    if args.command == "validate":
        findings = validate_policy(policy)
        summary = findings_summary(findings)
        failed = summary["errors"] > 0 or (
            args.strict and summary["warnings"] > 0)
        payload = policy_payload(policy)
        payload["status"] = "findings" if failed else "ok"
        payload["findings"] = [finding.to_dict() for finding in findings]
        payload["summary"] = summary
        if args.json:
            emit_json(payload, args.out)
        else:
            print(f"policy: {policy.path}")
            print(f"policy_version: {POLICY_VERSION}  "
                  f"default_tier: {policy.default_tier}  "
                  f"systems: {len(policy.systems)}")
            print(f"errors: {summary['errors']}  warnings: {summary['warnings']}")
            print_findings(findings)
        return 1 if failed else 0
    if args.json:
        listing_payload = policy_payload(policy)
        listing_payload["assignments"] = [
            {
                "id": system_id,
                "tier": policy.systems[system_id].tier,
                "owner": policy.systems[system_id].owner,
                "rationale": policy.systems[system_id].rationale,
                "notes": policy.systems[system_id].notes,
            }
            for system_id in sorted(policy.systems)
        ]
        emit_json(listing_payload, args.out)
    else:
        print(f"policy: {policy.path}")
        print(f"default_tier: {policy.default_tier}")
        for name in TIER_NAMES:
            tier = policy.tiers[name]
            warnings = ("unlimited" if tier.max_warnings is None
                        else str(tier.max_warnings))
            age = ("unbounded" if tier.max_snapshot_age_hours is None
                   else f"{tier.max_snapshot_age_hours}h")
            by_code = ",".join(
                f"{code}<={budget}"
                for code, budget in tier.max_warnings_by_code) or "-"
            by_section = ",".join(
                f"{section}<={budget}"
                for section, budget in tier.max_section_warnings) or "-"
            print(f"  {name}: sections={','.join(tier.required_sections) or '-'} "
                  f"max_errors={tier.max_errors} max_warnings={warnings} "
                  f"max_warnings_by_code={by_code} "
                  f"max_section_warnings={by_section} "
                  f"max_snapshot_age_hours={age}")
        if policy.systems:
            for system_id in sorted(policy.systems):
                assignment = policy.systems[system_id]
                print(f"  system {system_id}: tier={assignment.tier} "
                      f"owner={assignment.owner or '-'}")
        else:
            print("  systems: none (default_tier applies)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
