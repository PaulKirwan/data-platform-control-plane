"""D4 agent profile validation (v1.6).

Agent profiles are a separate `d4.agents.yaml` artifact. They declare
capabilities, repositories, paths, actions, and approval requirements. They do
not grant runtime access.
"""

from __future__ import annotations

import argparse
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

AGENTS_VERSION = "1.0"
ACTIONS = {"read", "write", "run-tests", "run-lint", "deploy", "delete",
           "network"}


@dataclass(frozen=True)
class AgentProfile:
    id: str
    name: str
    owner: str
    capabilities: tuple[str, ...]
    repositories: tuple[str, ...]
    path_allow: tuple[str, ...]
    path_deny: tuple[str, ...]
    action_allow: tuple[str, ...]
    action_deny: tuple[str, ...]
    approvals_required: tuple[str, ...]
    approvers: tuple[str, ...]
    model: str
    notes: str


@dataclass
class AgentsFile:
    path: Path
    agents: Dict[str, AgentProfile]


def load_agents(path: str | Path) -> AgentsFile:
    resolved = Path(path).expanduser().resolve()
    data = load_yaml(resolved, code="D4-G090")
    findings = validate_artifact(
        data, "d4-agents.schema.json", resolved, "D4-G090")
    errors = [finding for finding in findings if finding.severity == "error"]
    if errors:
        raise GovernedError(errors[0].code, errors[0].message, str(resolved))
    version = str(data.get("agents_version", ""))
    if version.split(".", 1)[0] != AGENTS_VERSION.split(".", 1)[0]:
        raise GovernedError(
            "D4-G090",
            f"{resolved}: agents_version {version!r}; expected {AGENTS_VERSION}",
            str(resolved),
        )
    agents: Dict[str, AgentProfile] = {}
    for entry in data.get("agents", []):
        agent_id = entry["id"]
        if agent_id in agents:
            raise GovernedError(
                "D4-G090", f"{resolved}: duplicate agent id {agent_id!r}",
                str(resolved))
        agents[agent_id] = AgentProfile(
            id=agent_id,
            name=entry["name"],
            owner=entry["owner"],
            capabilities=tuple(entry["capabilities"]),
            repositories=tuple(entry["repositories"]),
            path_allow=tuple((entry.get("paths") or {}).get("allow", []) or []),
            path_deny=tuple((entry.get("paths") or {}).get("deny", []) or []),
            action_allow=tuple(
                (entry.get("actions") or {}).get("allow")
                if (entry.get("actions") or {}).get("allow") is not None
                else entry["capabilities"]),
            action_deny=tuple(
                (entry.get("actions") or {}).get("deny", []) or []),
            approvals_required=tuple(
                (entry.get("approvals") or {}).get("required_for", []) or []),
            approvers=tuple(
                (entry.get("approvals") or {}).get("approvers", []) or []),
            model=entry.get("model", ""),
            notes=entry.get("notes", ""),
        )
    return AgentsFile(resolved, agents)


def validate_agents(agents: AgentsFile) -> List[Finding]:
    findings: List[Finding] = []
    path = str(agents.path)
    for agent in agents.agents.values():
        allowed = set(agent.action_allow)
        denied = set(agent.action_deny)
        capabilities = set(agent.capabilities)
        for action in sorted(allowed - capabilities):
            findings.append(Finding(
                "D4-G091", "error",
                f"{agent.id}: action {action!r} is allowed but not in "
                "capabilities", path, agent.id,
            ))
        for action in sorted(allowed & denied):
            findings.append(Finding(
                "D4-G091", "error",
                f"{agent.id}: action {action!r} is both allowed and denied",
                path, agent.id,
            ))
        for action in sorted(set(agent.approvals_required) - allowed):
            findings.append(Finding(
                "D4-G092", "warning",
                f"{agent.id}: approval is required for {action!r}, but the "
                "action is not allowed", path, agent.id,
            ))
        if agent.approvals_required and not agent.approvers:
            findings.append(Finding(
                "D4-G092", "error",
                f"{agent.id}: approvals.required_for is set but approvers is "
                "empty", path, agent.id,
            ))
    return findings


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="d4_agents.py",
        description="Validate D4 agent profiles (v1.6)",
    )
    parser.add_argument("--version", action="version",
                        version="d4-agents/2.11.0")
    sub = parser.add_subparsers(dest="command")
    validate = sub.add_parser("validate", help="validate a d4.agents.yaml")
    validate.add_argument("--agents", required=True)
    validate.add_argument("--strict", action="store_true")
    validate.add_argument("--json", action="store_true")
    validate.add_argument("--out", default=None)
    listing = sub.add_parser("list", help="list agent profiles")
    listing.add_argument("--agents", required=True)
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
        agents = load_agents(args.agents)
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2
    if args.command == "list":
        items = [
            {
                "id": agent.id,
                "name": agent.name,
                "owner": agent.owner,
                "capabilities": list(agent.capabilities),
                "actions": len(agent.action_allow),
                "repositories": list(agent.repositories),
            }
            for agent in agents.agents.values()
        ]
        if args.json:
            emit_json({"status": "ok", "agents": items}, args.out)
        else:
            for item in items:
                print(f"{item['id']}  {item['owner']}  "
                      f"caps={','.join(item['capabilities'])}  "
                      f"actions={item['actions']}")
        return 0
    findings = validate_agents(agents)
    summary = findings_summary(findings)
    failed = summary["errors"] > 0 or (args.strict and summary["warnings"] > 0)
    payload = {
        "status": "findings" if failed else "ok",
        "agents": len(agents.agents),
        "findings": [finding.to_dict() for finding in findings],
        "summary": summary,
    }
    if args.json:
        emit_json(payload, args.out)
    else:
        print(f"agents: {len(agents.agents)}")
        print(f"errors: {summary['errors']}  warnings: {summary['warnings']}")
        print_findings(findings)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
