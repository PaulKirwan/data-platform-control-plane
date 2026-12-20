"""D4 execution request validation and pre-flight checks (v1.6).

Execution requests bind an EWP, an agent profile, actions, paths, approvals,
and evidence. `check` validates the request against both boundaries; it never
executes the commands.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from d4_agents import AgentProfile, AgentsFile, load_agents  # noqa: E402
from d4_evidence import EvidenceFile, load_evidence  # noqa: E402
from d4_ewp import EWPFile, EWPackage, load_ewp  # noqa: E402
from d4_governed import (  # noqa: E402
    Finding,
    GovernedError,
    emit_json,
    findings_summary,
    load_yaml,
    print_findings,
    validate_artifact,
)

EXECUTION_VERSION = "1.0"
HIGH_IMPACT = {"deploy", "delete", "network"}
ALL_ACTIONS = {"read", "write", "run-tests", "run-lint", "deploy", "delete",
               "network"}


@dataclass(frozen=True)
class Approval:
    id: str
    approver: str
    status: str
    scope: tuple[str, ...]
    created: str
    expires: str
    note: str = ""


@dataclass(frozen=True)
class ExecutionAction:
    type: str
    paths: tuple[str, ...]
    command: str
    status: str
    result: str


@dataclass(frozen=True)
class ExecutionRequest:
    id: str
    ewp: str
    agent: str
    status: str
    actions: tuple[ExecutionAction, ...]
    approvals: tuple[Approval, ...]
    evidence: tuple[str, ...]
    started_at: str
    completed_at: str
    notes: str


@dataclass
class ExecutionFile:
    path: Path
    requests: Dict[str, ExecutionRequest]


def load_execution(path: str | Path) -> ExecutionFile:
    resolved = Path(path).expanduser().resolve()
    data = load_yaml(resolved, code="D4-G095")
    findings = validate_artifact(
        data, "d4-execution.schema.json", resolved, "D4-G095")
    errors = [finding for finding in findings if finding.severity == "error"]
    if errors:
        raise GovernedError(errors[0].code, errors[0].message, str(resolved))
    version = str(data.get("execution_version", ""))
    if version.split(".", 1)[0] != EXECUTION_VERSION.split(".", 1)[0]:
        raise GovernedError(
            "D4-G095",
            f"{resolved}: execution_version {version!r}; expected "
            f"{EXECUTION_VERSION}", str(resolved),
        )
    requests: Dict[str, ExecutionRequest] = {}
    for entry in data.get("requests", []):
        request_id = entry["id"]
        if request_id in requests:
            raise GovernedError(
                "D4-G095", f"{resolved}: duplicate execution id {request_id!r}",
                str(resolved))
        actions = tuple(
            ExecutionAction(
                type=action["type"],
                paths=tuple(action.get("paths", []) or []),
                command=action.get("command", ""),
                status=action.get("status", "pending"),
                result=action.get("result", ""),
            )
            for action in entry["actions"]
        )
        approvals = tuple(
            Approval(
                id=approval["id"],
                approver=approval["approver"],
                status=approval["status"],
                scope=tuple(approval["scope"]),
                created=approval["created"],
                expires=approval["expires"],
                note=approval.get("note", ""),
            )
            for approval in entry.get("approvals", []) or []
        )
        requests[request_id] = ExecutionRequest(
            id=request_id,
            ewp=entry["ewp"],
            agent=entry["agent"],
            status=entry["status"],
            actions=actions,
            approvals=approvals,
            evidence=tuple(entry.get("evidence", []) or []),
            started_at=entry.get("started_at", ""),
            completed_at=entry.get("completed_at", ""),
            notes=entry.get("notes", ""),
        )
    return ExecutionFile(resolved, requests)


def _strip_leading_dot_slash(value: str) -> str:
    while value.startswith("./"):
        value = value[2:]
    return value


def _match_path(pattern: str, path: str) -> bool:
    pattern = _strip_leading_dot_slash(pattern.replace("\\", "/"))
    path = _strip_leading_dot_slash(path.replace("\\", "/"))
    regex: List[str] = []
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char == "*":
            if index + 1 < len(pattern) and pattern[index + 1] == "*":
                index += 2
                if index < len(pattern) and pattern[index] == "/":
                    regex.append("(?:.*/)?")
                    index += 1
                else:
                    regex.append(".*")
            else:
                regex.append("[^/]*")
                index += 1
        elif char == "?":
            regex.append("[^/]")
            index += 1
        else:
            regex.append(re.escape(char))
            index += 1
    return re.fullmatch("".join(regex), path) is not None


def _path_allowed(allow: Sequence[str], deny: Sequence[str],
                  path: str) -> bool:
    if any(_match_path(pattern, path) for pattern in deny):
        return False
    if allow:
        return any(_match_path(pattern, path) for pattern in allow)
    return True


def _permissions(package: EWPackage) -> Dict[str, Any]:
    return package.permissions or {}


def _action_allowed(actions: Dict[str, Any], action: str) -> bool:
    allow = actions.get("allow")
    deny = actions.get("deny")
    if deny and action in deny:
        return False
    if allow is None:
        return True
    return action in allow


def validate_execution(execution: ExecutionFile,
                       ewp_ids: Optional[Set[str]] = None,
                       agent_ids: Optional[Set[str]] = None,
                       evidence_ids: Optional[Set[str]] = None,
                       today: Optional[dt.date] = None) -> List[Finding]:
    today = today or dt.date.today()
    findings: List[Finding] = []
    for request in execution.requests.values():
        path = str(execution.path)
        if ewp_ids is not None and request.ewp not in ewp_ids:
            findings.append(Finding(
                "D4-G095", "error",
                f"{request.id}: unknown EWP {request.ewp}", path, request.id))
        if agent_ids is not None and request.agent not in agent_ids:
            findings.append(Finding(
                "D4-G095", "error",
                f"{request.id}: unknown agent {request.agent}", path,
                request.id))
        if evidence_ids is not None:
            for evidence_id in request.evidence:
                if evidence_id not in evidence_ids:
                    findings.append(Finding(
                        "D4-G095", "error",
                        f"{request.id}: unknown evidence record {evidence_id}",
                        path, request.id))
        seen_approvals: Set[str] = set()
        for approval in request.approvals:
            if approval.id in seen_approvals:
                findings.append(Finding(
                    "D4-G095", "error",
                    f"{request.id}: duplicate approval id {approval.id}",
                    path, request.id))
            seen_approvals.add(approval.id)
            try:
                created = dt.date.fromisoformat(approval.created)
                expires = dt.date.fromisoformat(approval.expires)
            except ValueError:
                findings.append(Finding(
                    "D4-G095", "error",
                    f"{request.id}: approval {approval.id} has invalid dates",
                    path, request.id))
                continue
            if expires < created:
                findings.append(Finding(
                    "D4-G095", "error",
                    f"{request.id}: approval {approval.id} expires before it "
                    "was created", path, request.id))
            if expires < today:
                findings.append(Finding(
                    "D4-G095", "error",
                    f"{request.id}: approval {approval.id} expired on "
                    f"{approval.expires}", path, request.id))
        if request.started_at and request.completed_at:
            try:
                started = dt.datetime.fromisoformat(
                    request.started_at.replace("Z", "+00:00"))
                completed = dt.datetime.fromisoformat(
                    request.completed_at.replace("Z", "+00:00"))
                if completed < started:
                    findings.append(Finding(
                        "D4-G095", "error",
                        f"{request.id}: completed_at precedes started_at",
                        path, request.id))
            except ValueError:
                findings.append(Finding(
                    "D4-G095", "error",
                    f"{request.id}: started_at/completed_at must be ISO 8601",
                    path, request.id))
    return findings


def _valid_approval(approval: Approval, action: str,
                    today: dt.date) -> bool:
    if approval.status != "approved" or action not in approval.scope:
        return False
    try:
        return dt.date.fromisoformat(approval.expires) >= today
    except ValueError:
        return False


def check_execution(execution: ExecutionFile, ewp: EWPFile,
                    agents: AgentsFile,
                    evidence: Optional[EvidenceFile] = None,
                    today: Optional[dt.date] = None) -> List[Finding]:
    today = today or dt.date.today()
    findings: List[Finding] = []
    evidence_by_id = evidence.records if evidence else {}
    for request in execution.requests.values():
        path = str(execution.path)
        package = ewp.packages.get(request.ewp)
        agent = agents.agents.get(request.agent)
        if package is None:
            findings.append(Finding(
                "D4-G095", "error",
                f"{request.id}: EWP {request.ewp} is not in the EWP file",
                path, request.id))
        if agent is None:
            findings.append(Finding(
                "D4-G095", "error",
                f"{request.id}: agent {request.agent} is not in the agent "
                "file", path, request.id))
        if package is None or agent is None:
            continue
        allowed_states = {"approved", "in-progress"}
        if request.status == "completed":
            allowed_states = {"approved", "in-progress", "completed"}
        if package.status not in allowed_states:
            findings.append(Finding(
                "D4-G096", "error",
                f"{request.id}: EWP {package.id} is {package.status}; "
                f"expected one of {sorted(allowed_states)}", path, request.id))
        permissions = _permissions(package)
        ewp_actions = permissions.get("actions", {}) or {}
        ewp_paths = permissions.get("paths", {}) or {}
        ewp_approvals = permissions.get("approvals", {}) or {}
        ewp_allow = ewp_actions.get("allow")
        ewp_deny = ewp_actions.get("deny") or []
        for action in request.actions:
            agent_ok = _action_allowed(
                {"allow": list(agent.action_allow),
                 "deny": list(agent.action_deny)}, action.type)
            ewp_ok = _action_allowed(
                {"allow": ewp_allow, "deny": ewp_deny}, action.type)
            if not agent_ok:
                findings.append(Finding(
                    "D4-G097", "error",
                    f"{request.id}: action {action.type!r} is denied by the "
                    f"agent profile {agent.id}", path, request.id))
            if not ewp_ok:
                findings.append(Finding(
                    "D4-G097", "error",
                    f"{request.id}: action {action.type!r} is denied by EWP "
                    f"{package.id}", path, request.id))
            for action_path in action.paths:
                if not _path_allowed(agent.path_allow, agent.path_deny,
                                     action_path):
                    findings.append(Finding(
                        "D4-G097", "error",
                        f"{request.id}: path {action_path!r} is denied by the "
                        f"agent profile {agent.id}", path, request.id))
                if not _path_allowed(
                        ewp_paths.get("allow", []) or [],
                        ewp_paths.get("deny", []) or [], action_path):
                    findings.append(Finding(
                        "D4-G097", "error",
                        f"{request.id}: path {action_path!r} is denied by EWP "
                        f"{package.id}", path, request.id))
            required = (
                action.type in HIGH_IMPACT
                or action.type in agent.approvals_required
                or action.type in (ewp_approvals.get("required_for", []) or [])
            )
            if required:
                valid = [
                    approval for approval in request.approvals
                    if _valid_approval(approval, action.type, today)
                ]
                if not valid:
                    findings.append(Finding(
                        "D4-G098", "error",
                        f"{request.id}: action {action.type!r} requires an "
                        "approved, unexpired approval", path, request.id))
                else:
                    for approval in valid:
                        if agent.approvers and approval.approver not in agent.approvers:
                            findings.append(Finding(
                                "D4-G098", "error",
                                f"{request.id}: approval {approval.id} approver "
                                f"{approval.approver!r} is not allowed by the "
                                f"agent profile", path, request.id))
                        ewp_approvers = ewp_approvals.get("approvers", []) or []
                        if ewp_approvers and approval.approver not in ewp_approvers:
                            findings.append(Finding(
                                "D4-G098", "error",
                                f"{request.id}: approval {approval.id} approver "
                                f"{approval.approver!r} is not allowed by EWP "
                                f"{package.id}", path, request.id))
        if request.status == "completed":
            if evidence is None:
                findings.append(Finding(
                    "D4-G099", "warning",
                    f"{request.id}: completed without --evidence; supply a "
                    "passing record", path, request.id))
            elif not any(
                    record.ewp and request.ewp in record.ewp
                    and record.status == "pass"
                    for record in evidence_by_id.values()):
                findings.append(Finding(
                    "D4-G099", "error",
                    f"{request.id}: completed but no passing evidence record "
                    f"references {request.ewp}", path, request.id))
    return findings


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="d4_execute.py",
        description="Validate D4 execution requests (v1.6)",
    )
    parser.add_argument("--version", action="version",
                        version="d4-execute/2.14.0")
    sub = parser.add_subparsers(dest="command")
    validate = sub.add_parser("validate", help="validate an execution file")
    validate.add_argument("--execution", required=True)
    validate.add_argument("--agents", default=None)
    validate.add_argument("--ewp", default=None)
    validate.add_argument("--evidence", default=None)
    validate.add_argument("--today", default=None)
    validate.add_argument("--strict", action="store_true")
    validate.add_argument("--json", action="store_true")
    validate.add_argument("--out", default=None)
    check = sub.add_parser("check", help="pre-flight boundary check")
    check.add_argument("--execution", required=True)
    check.add_argument("--agents", required=True)
    check.add_argument("--ewp", required=True)
    check.add_argument("--evidence", default=None)
    check.add_argument("--today", default=None)
    check.add_argument("--strict", action="store_true")
    check.add_argument("--json", action="store_true")
    check.add_argument("--out", default=None)
    return parser


def _load_context(args: argparse.Namespace):
    execution = load_execution(args.execution)
    agents = load_agents(args.agents) if args.agents else None
    ewp = load_ewp(args.ewp) if args.ewp else None
    evidence = load_evidence(args.evidence) if args.evidence else None
    return execution, agents, ewp, evidence


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command not in ("validate", "check"):
        parser.print_help(sys.stderr)
        return 2
    try:
        execution, agents, ewp, evidence = _load_context(args)
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2
    today = (dt.date.fromisoformat(args.today)
             if getattr(args, "today", None) else None)
    if args.command == "validate":
        ewp_ids = set(ewp.packages) if ewp else None
        agent_ids = set(agents.agents) if agents else None
        evidence_ids = set(evidence.records) if evidence else None
        findings = validate_execution(
            execution, ewp_ids, agent_ids, evidence_ids, today)
    else:
        assert agents is not None and ewp is not None
        findings = check_execution(execution, ewp, agents, evidence, today)
    summary = findings_summary(findings)
    failed = summary["errors"] > 0 or (
        getattr(args, "strict", False) and summary["warnings"] > 0)
    payload = {
        "status": "findings" if failed else "ok",
        "requests": len(execution.requests),
        "findings": [finding.to_dict() for finding in findings],
        "summary": summary,
    }
    if args.json:
        emit_json(payload, args.out)
    else:
        print(f"execution requests: {len(execution.requests)}")
        print(f"errors: {summary['errors']}  warnings: {summary['warnings']}")
        print_findings(findings)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
