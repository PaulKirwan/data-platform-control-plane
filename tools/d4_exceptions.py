"""D4 exception validation and application (v1.5).

Exceptions are time-bounded accepted deviations. They are a separate artifact;
they never modify the architecture model or evidence records.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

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

EXCEPTIONS_VERSION = "1.0"


@dataclass(frozen=True)
class ExceptionRecord:
    id: str
    finding: str
    subject: str
    owner: str
    reason: str
    created: str
    expires: str
    approved_by: str
    notes: str = ""


@dataclass
class ExceptionsFile:
    path: Path
    exceptions: Dict[str, ExceptionRecord]

    def active(self, today: Optional[dt.date] = None
               ) -> Dict[tuple[str, str], ExceptionRecord]:
        today = today or dt.date.today()
        active: Dict[tuple[str, str], ExceptionRecord] = {}
        for record in self.exceptions.values():
            try:
                expires = dt.date.fromisoformat(record.expires)
            except ValueError:
                continue
            if expires >= today:
                active[(record.finding, record.subject)] = record
        return active


def load_exceptions(path: str | Path) -> ExceptionsFile:
    resolved = Path(path).expanduser().resolve()
    data = load_yaml(resolved, code="D4-G080")
    findings = validate_artifact(
        data, "d4-exceptions.schema.json", resolved, "D4-G080")
    errors = [finding for finding in findings if finding.severity == "error"]
    if errors:
        raise GovernedError(errors[0].code, errors[0].message, str(resolved))
    version = str(data.get("exceptions_version", ""))
    if version.split(".", 1)[0] != EXCEPTIONS_VERSION.split(".", 1)[0]:
        raise GovernedError(
            "D4-G080",
            f"{resolved}: exceptions_version {version!r}; expected "
            f"{EXCEPTIONS_VERSION}", str(resolved),
        )
    records: Dict[str, ExceptionRecord] = {}
    for entry in data.get("exceptions", []):
        exception_id = entry["id"]
        if exception_id in records:
            raise GovernedError(
                "D4-G080", f"{resolved}: duplicate exception id "
                f"{exception_id!r}", str(resolved))
        records[exception_id] = ExceptionRecord(
            id=exception_id,
            finding=entry["finding"],
            subject=entry["subject"],
            owner=entry["owner"],
            reason=entry["reason"],
            created=entry["created"],
            expires=entry["expires"],
            approved_by=entry["approved_by"],
            notes=entry.get("notes", ""),
        )
    return ExceptionsFile(resolved, records)


def validate_exceptions(exceptions: ExceptionsFile,
                        today: Optional[dt.date] = None) -> List[Finding]:
    today = today or dt.date.today()
    findings: List[Finding] = []
    seen_pairs: Dict[tuple[str, str], str] = {}
    for record in exceptions.exceptions.values():
        path = str(exceptions.path)
        try:
            created = dt.date.fromisoformat(record.created)
            expires = dt.date.fromisoformat(record.expires)
        except ValueError:
            findings.append(Finding(
                "D4-G081", "error",
                f"{record.id}: created/expires must be ISO dates", path,
                record.id,
            ))
            continue
        if expires < created:
            findings.append(Finding(
                "D4-G081", "error",
                f"{record.id}: expires precedes created", path, record.id,
            ))
        if expires < today:
            findings.append(Finding(
                "D4-G081", "error",
                f"{record.id}: exception expired on {record.expires}", path,
                record.id,
            ))
        pair = (record.finding, record.subject)
        if pair in seen_pairs:
            findings.append(Finding(
                "D4-G080", "error",
                f"{record.id}: duplicate exception for {record.finding} "
                f"{record.subject} (also {seen_pairs[pair]})", path, record.id,
            ))
        else:
            seen_pairs[pair] = record.id
    return findings


def apply_exceptions(findings: Sequence[Finding],
                     exceptions: ExceptionsFile,
                     today: Optional[dt.date] = None
                     ) -> tuple[List[Finding], List[Dict[str, str]],
                                List[Dict[str, str]]]:
    """Return (remaining findings, accepted, expired)."""
    today = today or dt.date.today()
    active = exceptions.active(today)
    accepted: List[Dict[str, str]] = []
    expired: List[Dict[str, str]] = []
    remaining: List[Finding] = []
    for finding in findings:
        key = (finding.code, finding.subject)
        if key in active:
            record = active[key]
            accepted.append({
                "exception": record.id,
                "finding": finding.code,
                "subject": finding.subject,
                "owner": record.owner,
                "expires": record.expires,
            })
            continue
        remaining.append(finding)
    for record in exceptions.exceptions.values():
        try:
            expires = dt.date.fromisoformat(record.expires)
        except ValueError:
            continue
        if expires < today and (record.finding, record.subject) in {
                (finding.code, finding.subject) for finding in findings}:
            expired.append({
                "exception": record.id,
                "finding": record.finding,
                "subject": record.subject,
                "expires": record.expires,
            })
    return remaining, accepted, expired


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="d4_exceptions.py",
        description="Validate D4 exception records (v1.5)",
    )
    parser.add_argument("--version", action="version",
                        version="d4-exceptions/2.11.0")
    sub = parser.add_subparsers(dest="command")
    validate = sub.add_parser("validate", help="validate an exceptions file")
    validate.add_argument("--exceptions", required=True)
    validate.add_argument("--strict", action="store_true")
    validate.add_argument("--json", action="store_true")
    validate.add_argument("--out", default=None)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command != "validate":
        parser.print_help(sys.stderr)
        return 2
    try:
        exceptions = load_exceptions(args.exceptions)
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2
    findings = validate_exceptions(exceptions)
    summary = findings_summary(findings)
    failed = summary["errors"] > 0 or (args.strict and summary["warnings"] > 0)
    payload = {
        "status": "findings" if failed else "ok",
        "exceptions": len(exceptions.exceptions),
        "findings": [finding.to_dict() for finding in findings],
        "summary": summary,
    }
    if args.json:
        emit_json(payload, args.out)
    else:
        print(f"exceptions: {len(exceptions.exceptions)}")
        print(f"errors: {summary['errors']}  warnings: {summary['warnings']}")
        print_findings(findings)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
