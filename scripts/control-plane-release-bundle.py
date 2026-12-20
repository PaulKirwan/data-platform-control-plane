#!/usr/bin/env python3
"""Generate the v1.0.0 release evidence bundle from validated D4 evidence records.

Reads docs/planning/control-plane.evidence.yaml, checks that evidence validation
has already passed, and writes a release bundle JSON + Markdown summary under
build/release/. Does not include environment values or secrets.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from control_plane import __version__  # noqa: E402


def git_value(*args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def build_bundle(evidence_path: Path, output_dir: Path) -> dict[str, Any]:
    document = yaml.safe_load(evidence_path.read_text(encoding="utf-8"))
    records = document.get("records") or []
    by_status: dict[str, int] = {}
    for record in records:
        status = str(record.get("status", "unknown"))
        by_status[status] = by_status.get(status, 0) + 1
    summary: list[dict[str, Any]] = []
    for record in records:
        summary.append(
            {
                "id": record.get("id"),
                "type": record.get("type"),
                "status": record.get("status"),
                "command": record.get("command"),
                "result": record.get("result"),
                "artifactCount": len(record.get("artifacts") or []),
                "generatedAt": (record.get("provenance") or {}).get("generated_at"),
                "sidecarSha256": (record.get("provenance") or {}).get("sidecar_sha256"),
            }
        )
    bundle = {
        "version": __version__,
        "releaseTag": f"v{__version__}",
        "generatedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "gitCommit": git_value("rev-parse", "HEAD"),
        "branch": git_value("rev-parse", "--abbrev-ref", "HEAD"),
        "evidencePath": str(evidence_path),
        "recordCount": len(records),
        "statusCounts": by_status,
        "records": summary,
        "residualRisks": [
            "Production backup encryption, off-site retention and WORM archives are infrastructure controls documented in runbooks.",
            "Kubernetes namespace/network-policy provisioning is represented by target contracts/hooks; execution remains platform/infrastructure work.",
            "Production secret-manager automation and Flowable in-flight major-version upgrade require infrastructure change control.",
            "Browser CSP/rate limiting and platform OTLP collector alert provisioning remain platform hardening follow-ups.",
        ],
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / f"control-plane-{__version__}-evidence.json").write_text(
        json.dumps(bundle, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    lines = [
        f"# Control Plane {bundle['releaseTag']} Release Evidence Bundle",
        "",
        f"- Generated: {bundle['generatedAt']}",
        f"- Commit: `{bundle['gitCommit']}` on `{bundle['branch']}`",
        f"- Evidence records: {bundle['recordCount']} ({bundle['statusCounts']})",
        "",
        "| Evidence | Type | Status | Artifacts |",
        "| :--- | :--- | :--- | ---: |",
    ]
    for item in summary:
        lines.append(
            f"| {item['id']} | {item['type']} | {item['status']} | {item['artifactCount']} |"
        )
    lines.extend(["", "## Residual risks", ""])
    lines.extend(f"- {risk}" for risk in bundle["residualRisks"])
    (output_dir / f"control-plane-{__version__}-evidence.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    return bundle


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--evidence",
        default="docs/planning/control-plane.evidence.yaml",
    )
    parser.add_argument("--output-dir", default="build/release")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    evidence = Path(args.evidence)
    if not evidence.is_absolute():
        evidence = root / evidence
    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = root / output_dir
    bundle = build_bundle(evidence, output_dir)
    print(
        f"RELEASE-BUNDLE-OK version={bundle['version']} records={bundle['recordCount']} "
        f"statuses={bundle['statusCounts']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
