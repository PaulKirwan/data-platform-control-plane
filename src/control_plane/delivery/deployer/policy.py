# @arch-rel: REL-DEPLOYER-DEPLOYER-01
"""Deployment policy, trust gate and separation-of-duties checks.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-POLICY
# @arch-rel: REL-API-API-02, REL-DEPLOYER-DEPLOYER-01

Plan/apply evaluation fails closed when any asset trust gate blocks, and
apply/rollback require an approved human task separated from the deployment
initiator. Rollback is not blocked by current trust freshness so operators can
restore a known-good revision during an incident.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping, Sequence

from ...governance.trust import evaluate_deploy_gate


class DeploymentPolicy:
    policy_version = "1.0"

    def evaluate(
        self,
        *,
        deployment: Mapping[str, Any],
        assets: Sequence[Mapping[str, Any]],
        snapshots: Mapping[str, Mapping[str, Any] | None],
        approvals: Sequence[Mapping[str, Any]],
        action: str,
        now: datetime,
        require_approval: bool = True,
        plan_hash: str | None = None,
    ) -> dict[str, Any]:
        reasons: list[str] = []
        warnings: list[str] = []
        trust_gates: dict[str, dict[str, Any]] = {}
        if action in ("plan", "apply"):
            for asset in sorted(assets, key=lambda item: str(item.get("id"))):
                asset_id = str(asset.get("id"))
                gate = evaluate_deploy_gate(
                    asset, snapshots.get(asset_id), now=now
                )
                trust_gates[asset_id] = gate
                if not gate["allowed"]:
                    for reason in gate["reasons"]:
                        reasons.append(f"{asset_id}: {reason}")
                for warning in gate.get("warnings", []):
                    warnings.append(f"{asset_id}: {warning}")
        if action in ("apply", "rollback") and require_approval:
            approved = [
                item
                for item in approvals
                if item.get("decision") == "approved"
            ]
            if plan_hash:
                mismatched = [
                    item
                    for item in approved
                    if item.get("planHash")
                    and item.get("planHash") != plan_hash
                ]
                if mismatched:
                    reasons.append(
                        "approval is not bound to the current planHash"
                    )
                    approved = [
                        item
                        for item in approved
                        if not item.get("planHash")
                        or item.get("planHash") == plan_hash
                    ]
            if not approved:
                if not reasons:
                    reasons.append("approval is required before apply/rollback")
            elif not any(
                item.get("approverSubject") != deployment.get("initiator")
                for item in approved
            ):
                reasons.append(
                    "separation of duties: approver must differ from "
                    "deployment initiator"
                )
        return {
            "policyVersion": self.policy_version,
            "allowed": not reasons,
            "reasons": reasons,
            "warnings": warnings,
            "trustGates": trust_gates,
        }
