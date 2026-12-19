#!/usr/bin/env python3
"""D4 umbrella CLI (v1.7).

A thin dispatcher over the first-class D4 tools. The individual tools remain
directly usable; this module adds no validation logic of its own.

Usage:
    python3 tools/d4.py render --arch system.arch.yaml ...
    python3 tools/d4.py lint --arch system.arch.yaml ...
    python3 tools/d4.py diff --before old.yaml --after new.yaml
    python3 tools/d4.py registry verify --registry d4.registry.yaml
    python3 tools/d4.py ewp validate --ewp payment.ewp.yaml --arch ...
    python3 tools/d4.py contracts validate --contracts d4.contracts.yaml
    python3 tools/d4.py evidence validate --evidence payment.evidence.yaml
    python3 tools/d4.py runtime validate --runtime runtime.yaml
    python3 tools/d4.py drift --runtime runtime.yaml --arch ...
    python3 tools/d4.py portfolio --registry d4.registry.yaml
"""

from __future__ import annotations

import os
import sys
from typing import List, Optional, Sequence

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import d4_agents  # noqa: E402
import d4_assure  # noqa: E402
import d4_compile  # noqa: E402
import d4_conformance  # noqa: E402
import d4_contracts  # noqa: E402
import d4_diff  # noqa: E402
import d4_drift  # noqa: E402
import d4_evidence  # noqa: E402
import d4_ewp  # noqa: E402
import d4_execute  # noqa: E402
import d4_exceptions  # noqa: E402
import d4_linter  # noqa: E402
import d4_policy  # noqa: E402
import d4_portfolio  # noqa: E402
import d4_registry_verify  # noqa: E402
import d4_runtime  # noqa: E402
import d4_scan  # noqa: E402
from d4_model import GENERATOR  # noqa: E402

HELP = """D4 — Decomposable Diagram-Driven Documentation

Usage:
  d4 render --arch <sidecar> --target <format> --level <1|2|3> --out <path>
  d4 tickets --arch <sidecar> --out <path>
  d4 system-map --registry <registry> --out <path>
  d4 lint --arch <sidecar> [--arch ...] [--json]
  d4 diff --before <sidecar> --after <sidecar> [--json]
  d4 registry verify --registry <registry> [--json]
  d4 ewp validate --ewp <ewp> --arch <sidecar> [--contracts <file>]
  d4 ewp list --ewp <ewp> [--json]
  d4 contracts validate --contracts <file> [--arch <sidecar>]
  d4 evidence validate --evidence <file> [--arch <sidecar>]
  d4 evidence record --evidence <file> --id <id> ... [--append]
  d4 evidence index --evidence <file> [--json]
  d4 evidence scan --arch <sidecar> --src <root> ...
  d4 scan --arch <sidecar> --src <root> ...
  d4 assure --arch <sidecar> [--src <root>] ... [--json]
  d4 contracts compat --before <file> --after <file> --kind <kind>
  d4 exceptions validate --exceptions <file>
  d4 agents validate --agents <file>
  d4 execute validate --execution <file> --agents <file> --ewp <file>
  d4 execute check --execution <file> --agents <file> --ewp <file>
  d4 runtime validate --runtime <file> [--arch <sidecar>] [--contracts <file>]
  d4 runtime list --runtime <file> [--json]
  d4 drift --runtime <file> --arch <sidecar> [--contracts <file>] [--json]
  d4 portfolio --registry <registry> [--assurance <file>] [--runtime <file>] [--policy <policy>] [--json]
  d4 policy validate --policy <file> [--json]
  d4 policy list --policy <file> [--json]
  d4 conformance --policy <file> --assurance <report> [--system <SYS-ID>] [--json]
  d4 --version

Run `d4 <command> --help` for command-specific options.
"""


def main(argv: Optional[Sequence[str]] = None) -> int:
    args: List[str] = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print(HELP, file=sys.stderr)
        return 2
    if args[0] in ("-h", "--help", "help"):
        print(HELP, end="")
        return 0
    if args[0] == "--version":
        print(GENERATOR)
        return 0

    command, rest = args[0], args[1:]
    if command == "render":
        return d4_compile.main(["render", *rest])
    if command == "tickets":
        return d4_compile.main(["tickets", *rest])
    if command == "system-map":
        return d4_compile.main(["system-map", *rest])
    if command == "lint":
        return d4_linter.main(rest)
    if command == "diff":
        return d4_diff.main(rest)
    if command == "registry":
        if not rest or rest[0] != "verify":
            print("error: expected `d4 registry verify`", file=sys.stderr)
            return 2
        return d4_registry_verify.main(rest[1:])
    if command == "ewp":
        return d4_ewp.main(rest)
    if command == "contracts":
        return d4_contracts.main(rest)
    if command == "evidence":
        if rest and rest[0] == "scan":
            return d4_scan.main(rest[1:])
        return d4_evidence.main(rest)
    if command == "scan":
        return d4_scan.main(rest)
    if command == "assure":
        return d4_assure.main(rest)
    if command == "exceptions":
        return d4_exceptions.main(rest)
    if command == "agents":
        return d4_agents.main(rest)
    if command == "execute":
        return d4_execute.main(rest)
    if command == "runtime":
        return d4_runtime.main(rest)
    if command == "drift":
        return d4_drift.main(rest)
    if command == "portfolio":
        return d4_portfolio.main(rest)
    if command == "policy":
        return d4_policy.main(rest)
    if command == "conformance":
        return d4_conformance.main(rest)

    print(f"error: unknown command {command!r}", file=sys.stderr)
    print(HELP, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
