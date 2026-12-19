"""Portfolio assurance rollup (v1.7).

Loads a D4 registry, optional assurance reports, and optional runtime snapshots
and rolls them up into one attention-oriented portfolio report. Existing
assurance statuses and drift findings are aggregated; the portfolio does not
replace the individual validators.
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

from d4_conformance import build_conformance_report  # noqa: E402
from d4_drift import (  # noqa: E402
    DEFAULT_MAX_AGE_HOURS,
    compare as drift_compare,
)
from d4_governed import (  # noqa: E402
    GovernedError,
    collect_architecture,
    emit_json,
    findings_summary,
)
from d4_policy import load_policy  # noqa: E402
from d4_registry import RegistryError, load_registry  # noqa: E402
from d4_runtime import RuntimeFile, load_runtime, parse_timestamp  # noqa: E402

PORTFOLIO_VERSION = "1.0"


def _load_report(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        raise GovernedError(
            "D4-G114", f"assurance report not found: {path}", str(path))
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GovernedError(
            "D4-G114", f"cannot read assurance report {path}: {exc}",
            str(path)) from exc
    if not isinstance(data, dict):
        raise GovernedError(
            "D4-G114", f"{path}: assurance report must be a JSON object",
            str(path))
    if "status" not in data:
        raise GovernedError(
            "D4-G114", f"{path}: assurance report has no status", str(path))
    if data["status"] not in ("pass", "findings", "error"):
        raise GovernedError(
            "D4-G114",
            f"{path}: unsupported assurance status {data['status']!r}",
            str(path))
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


def _report_summary(data: Dict[str, Any]) -> Dict[str, int]:
    raw = data.get("summary")
    if not isinstance(raw, dict):
        raw = {}
    sections = data.get("sections")
    section_count = len(sections) if isinstance(sections, dict) else 0
    return {
        "errors": int(raw.get("errors", 0) or 0),
        "warnings": int(raw.get("warnings", 0) or 0),
        "checks": int(raw.get("checks", section_count) or 0),
    }


def _infer_system(runtime: RuntimeFile) -> str:
    prefixes = set()
    for component_id in runtime.components:
        if component_id.startswith("SYS-") and "." in component_id:
            prefixes.add(component_id.split(".", 1)[0])
    for dependency in runtime.dependencies:
        for endpoint in (dependency.source, dependency.target):
            if endpoint.startswith("SYS-") and "." in endpoint:
                prefixes.add(endpoint.split(".", 1)[0])
    if len(prefixes) == 1:
        return next(iter(prefixes))
    if prefixes:
        raise GovernedError(
            "D4-G114",
            f"{runtime.path}: cannot map runtime snapshot to one system "
            f"({', '.join(sorted(prefixes))}); set the top-level system field",
            str(runtime.path))
    raise GovernedError(
        "D4-G114",
        f"{runtime.path}: cannot determine the system for runtime snapshot; "
        "set the top-level system field", str(runtime.path))


def _attention(assurance: Optional[Dict[str, Any]],
               drift: Optional[Dict[str, Any]]) -> str:
    if assurance is None:
        return "unassured"
    assurance_summary = assurance["summary"]
    drift_summary = drift["summary"] if drift is not None else {
        "errors": 0, "warnings": 0}
    if (assurance["status"] == "error"
            or int(assurance_summary.get("errors", 0)) > 0
            or int(drift_summary.get("errors", 0)) > 0):
        return "critical"
    if (assurance["status"] == "findings"
            or int(assurance_summary.get("warnings", 0)) > 0
            or int(drift_summary.get("warnings", 0)) > 0):
        return "warning"
    return "ok"


def build_portfolio(registry_path: str | Path,
                    assurance_paths: Sequence[str],
                    runtime_paths: Sequence[str],
                    now: Optional[dt.datetime] = None,
                    max_age_hours: float = DEFAULT_MAX_AGE_HOURS,
                    policy_path: Optional[str | Path] = None
                    ) -> Dict[str, Any]:
    try:
        registry = load_registry(registry_path)
    except RegistryError as exc:
        raise GovernedError("D4-G114", str(exc), str(registry_path)) from exc
    policy = load_policy(policy_path) if policy_path is not None else None
    sidecar_to_system = {
        str(entry.sidecar.resolve()): system_id
        for system_id, entry in registry.systems.items()
    }

    assurance_by_system: Dict[str, Dict[str, Any]] = {}
    assurance_report_data: Dict[str, tuple[Dict[str, Any], Path]] = {}
    for raw in assurance_paths:
        report_path = Path(raw).expanduser().resolve()
        data = _load_report(report_path)
        sidecars = (data.get("provenance") or {}).get("sidecars")
        if not isinstance(sidecars, list) or not sidecars:
            raise GovernedError(
                "D4-G114",
                f"{report_path}: assurance report has no provenance.sidecars; "
                "cannot map it to a registered system", str(report_path))
        mapped: List[str] = []
        for item in sidecars:
            if isinstance(item, dict):
                reference = item.get("path")
            else:
                reference = item
            if not reference:
                raise GovernedError(
                    "D4-G114",
                    f"{report_path}: assurance provenance sidecar entry has "
                    "no path", str(report_path))
            resolved = _resolve_sidecar_reference(reference, report_path)
            system_id = sidecar_to_system.get(str(resolved))
            if system_id is None:
                raise GovernedError(
                    "D4-G114",
                    f"{report_path}: assurance report references sidecar "
                    f"{resolved}, which is not in registry {registry.path}",
                    str(report_path))
            if system_id not in mapped:
                mapped.append(system_id)
        if not mapped:
            raise GovernedError(
                "D4-G114",
                f"{report_path}: assurance report does not map to a "
                "registered system", str(report_path))
        record = {
            "report": str(report_path),
            "status": data["status"],
            "summary": _report_summary(data),
        }
        for system_id in mapped:
            if system_id in assurance_by_system:
                raise GovernedError(
                    "D4-G114",
                    f"multiple assurance reports for {system_id}: "
                    f"{assurance_by_system[system_id]['report']} and "
                    f"{report_path}", str(report_path))
            assurance_by_system[system_id] = record
            assurance_report_data[system_id] = (data, report_path)

    runtime_by_system: Dict[str, RuntimeFile] = {}
    for raw in runtime_paths:
        runtime_path = Path(raw).expanduser().resolve()
        runtime = load_runtime(runtime_path)
        system_id = runtime.system or _infer_system(runtime)
        if system_id not in registry.systems:
            raise GovernedError(
                "D4-G114",
                f"{runtime_path}: runtime snapshot targets unregistered "
                f"system {system_id} in {registry.path}", str(runtime_path))
        if system_id in runtime_by_system:
            raise GovernedError(
                "D4-G114",
                f"multiple runtime snapshots for {system_id}: "
                f"{runtime_by_system[system_id].path} and {runtime_path}",
                str(runtime_path))
        runtime_by_system[system_id] = runtime

    if now is None:
        now = dt.datetime.now(dt.timezone.utc)
    systems: List[Dict[str, Any]] = []
    for system_id, entry in sorted(registry.systems.items()):
        assurance = assurance_by_system.get(system_id)
        runtime = runtime_by_system.get(system_id)
        drift: Optional[Dict[str, Any]] = None
        if runtime is not None:
            architecture = collect_architecture([str(entry.sidecar)])
            findings = drift_compare(
                runtime, architecture, contracts=None, now=now,
                max_age_hours=max_age_hours)
            summary = findings_summary(findings)
            failed = summary["errors"] > 0 or summary["warnings"] > 0
            drift = {
                "snapshot": str(runtime.path),
                "environment": runtime.environment,
                "collected_at": runtime.collected_at,
                "status": "findings" if failed else "ok",
                "summary": summary,
                "findings": [finding.to_dict() for finding in findings],
            }
        attention = _attention(assurance, drift)
        risk: Optional[Dict[str, str]] = None
        conformance: Optional[Dict[str, Any]] = None
        if policy is not None:
            tier, tier_source = policy.tier_for(system_id)
            risk = {"tier": tier.name, "source": tier_source}
            if system_id in assurance_report_data:
                report_data, report_path = assurance_report_data[system_id]
                conformance_payload = build_conformance_report(
                    policy, report_data, report_path, system_id, now=now)
                conformance = {
                    "status": conformance_payload["status"],
                    "summary": conformance_payload["summary"],
                    "findings": conformance_payload["findings"],
                }
            else:
                conformance = {
                    "status": "unassured",
                    "summary": {"errors": 0, "warnings": 0},
                    "findings": [],
                }
            if (conformance["status"] == "non-conformant"
                    and attention != "unassured"):
                attention = "critical"
        system_entry: Dict[str, Any] = {
            "id": system_id,
            "sidecar": str(entry.sidecar),
            "version": entry.version or "",
            "assurance": assurance,
            "drift": drift,
            "attention": attention,
        }
        if risk is not None:
            system_entry["risk"] = risk
            system_entry["conformance"] = conformance
        systems.append(system_entry)

    counts = {"ok": 0, "warning": 0, "critical": 0, "unassured": 0}
    with_drift = 0
    drift_findings = 0
    conformant = 0
    non_conformant = 0
    for system in systems:
        counts[system["attention"]] += 1
        drift = system["drift"]
        if drift is not None:
            findings = drift["findings"]
            drift_findings += len(findings)
            if findings:
                with_drift += 1
        conformance = system.get("conformance")
        if conformance is not None:
            if conformance["status"] == "conformant":
                conformant += 1
            elif conformance["status"] == "non-conformant":
                non_conformant += 1
    attention = any(system["attention"] != "ok" for system in systems)
    summary_payload: Dict[str, Any] = {
        "systems": len(systems),
        "ok": counts["ok"],
        "warning": counts["warning"],
        "critical": counts["critical"],
        "unassured": counts["unassured"],
        "assurance_reports": len(assurance_paths),
        "runtime_snapshots": len(runtime_paths),
        "with_drift": with_drift,
        "drift_findings": drift_findings,
    }
    payload: Dict[str, Any] = {
        "portfolio_version": PORTFOLIO_VERSION,
        "status": "attention" if attention else "ok",
        "registry": str(registry.path),
        "max_age_hours": max_age_hours,
        "systems": systems,
        "summary": summary_payload,
    }
    if policy is not None:
        summary_payload["conformant"] = conformant
        summary_payload["non_conformant"] = non_conformant
        payload["policy"] = {
            "path": str(policy.path),
            "default_tier": policy.default_tier,
        }
    return payload


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="d4_portfolio.py",
        description="Roll up D4 registry, assurance reports, and runtime snapshots (v1.7)",
    )
    parser.add_argument("--version", action="version",
                        version="d4-portfolio/2.11.0")
    parser.add_argument("--registry", required=True)
    parser.add_argument("--assurance", action="append", default=[],
                        help="assurance JSON report; repeat per report")
    parser.add_argument("--runtime", action="append", default=[],
                        help="runtime snapshot; repeat per system")
    parser.add_argument("--max-age-hours", type=float,
                        default=DEFAULT_MAX_AGE_HOURS)
    parser.add_argument("--now", default=None,
                        help="ISO 8601 clock for deterministic staleness")
    parser.add_argument("--policy", default=None,
                        help="optional d4.policy.yaml for risk tier/conformance")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", default=None)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        now = (parse_timestamp(args.now, "--now", "d4-portfolio")
               if args.now is not None else None)
        payload = build_portfolio(
            args.registry, args.assurance, args.runtime, now=now,
            max_age_hours=args.max_age_hours, policy_path=args.policy)
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2
    if args.json:
        emit_json(payload, args.out)
    else:
        print(f"D4 portfolio: {payload['status']}")
        summary = payload["summary"]
        print(f"registry: {payload['registry']}  systems: {summary['systems']} "
              f"(ok: {summary['ok']}, warning: {summary['warning']}, "
              f"critical: {summary['critical']}, unassured: "
              f"{summary['unassured']})")
        for system in payload["systems"]:
            assurance = system["assurance"]
            drift = system["drift"]
            assurance_status = assurance["status"] if assurance else "-"
            drift_status = drift["status"] if drift else "-"
            risk = system.get("risk")
            conformance = system.get("conformance")
            extra = ""
            if risk is not None and conformance is not None:
                extra = (f"  tier={risk['tier']}  "
                         f"conformance={conformance['status']}")
            print(f"  {system['id']}  {system['attention']}  "
                  f"assurance={assurance_status}  drift={drift_status}{extra}")
            if drift:
                for finding in drift["findings"]:
                    print(f"    [{finding['code']}] {finding['message']}")
    return 1 if payload["status"] == "attention" else 0


if __name__ == "__main__":
    sys.exit(main())
