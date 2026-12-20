# @arch-rel: REL-DEPLOYER-DEPLOYER-02
# @arch-rel: REL-DEPLOYER-DEPLOYER-03
# @arch-rel: REL-DEPLOYER-DEPLOYER-04
# @arch-rel: REL-DEPLOYER-DEPLOYER-05
# @arch-rel: REL-DEPLOYER-DEPLOYER-06
# @arch-rel: REL-DEPLOYER-DEPLOYER-07
# @arch-rel: REL-DEPLOYER-DEPLOYER-08
# @arch-rel: REL-DEPLOYER-DEPLOYER-09
# @arch-rel: REL-DEPLOYER-DEPLOYER-10
# @arch-rel: REL-DEPLOYER-DATAPLATFORM-02
# @arch-rel: REL-API-API-03
"""Durable deployment engine: jobs, plans, trust gates, apply and rollback.

# @arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-APPLY
# @arch-rel: REL-DEPLOYER-DB-01, REL-DEPLOYER-DEPLOYER-02, REL-DEPLOYER-DEPLOYER-03

Claims durable PostgreSQL deployment jobs with leases and retries, evaluates
trust and separation-of-duties policy, builds deterministic plans, obtains
product service-principal tokens from the broker and converges database
resources through the adapter. Every step/action writes audit and telemetry
events; transient adapter outages are retried with lease release while policy
and trust blocks fail closed without writes.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Protocol

from ...core.errors import (
    DomainError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationError,
)
from ...identity.oidc import Principal
from ...observability.audit import AuditRecorder
from .planner import DeterministicPlanner, build_rollback_steps
from .policy import DeploymentPolicy
from .spbroker import ServicePrincipalToken


class DeploymentBlockedError(DomainError):
    def __init__(
        self,
        reasons: list[str],
        warnings: list[str] | None = None,
        trust_gates: Mapping[str, Any] | None = None,
    ) -> None:
        first = reasons[0] if reasons else "policy or trust gate failed"
        super().__init__(
            409,
            "deployment_gate_blocked",
            f"deployment blocked by trust/policy gate: {first}",
            details={
                "reasons": list(reasons),
                "warnings": list(warnings or []),
                "trustGates": dict(trust_gates or {}),
            },
        )
        self.reasons = list(reasons)
        self.warnings = list(warnings or [])
        self.trust_gates = dict(trust_gates or {})


class DatabaseAdapter(Protocol):
    def observe(
        self,
        asset: Mapping[str, Any],
        *,
        token: str,
        principal_aliases: Mapping[str, str] | None = None,
    ) -> dict[str, Any] | None: ...
    def converge(
        self,
        desired_state: Mapping[str, Any] | None,
        current_state: Mapping[str, Any] | None,
        *,
        token: str,
        principal_aliases: Mapping[str, str] | None = None,
    ) -> dict[str, Any] | None: ...


class ServicePrincipalBroker(Protocol):
    def token_for(
        self, principal_name: str, *, purpose: str, project_profile: str
    ) -> ServicePrincipalToken: ...


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_now_iso() -> str:
    return _utc_now().isoformat().replace("+00:00", "Z")


def _safe_error(exc: Exception) -> str:
    if isinstance(exc, DomainError):
        return exc.detail[:500]
    return f"{exc.__class__.__name__}: {str(exc)[:200]}"


class DeploymentEngine:
    def __init__(
        self,
        repository: Any,
        *,
        planner: DeterministicPlanner,
        policy: DeploymentPolicy,
        adapter: DatabaseAdapter,
        broker: ServicePrincipalBroker,
        audit: AuditRecorder,
        telemetry: Any | None = None,
        workflow_service: Any | None = None,
        adapters: Mapping[str, Any] | None = None,
        clock: Callable[[], datetime] | None = None,
        lease_seconds: int = 60,
        max_attempts: int = 3,
        arch_id: str = "SYS-CONTROL-PLANE.CNT-DEPLOYER",
    ) -> None:
        self.repository = repository
        self.planner = planner
        self.policy = policy
        self.adapter = adapter
        self.broker = broker
        self.audit = audit
        self.telemetry = telemetry
        self.workflow_service = workflow_service
        self.adapters = dict(adapters or {})
        self._clock = clock or _utc_now
        self.lease_seconds = lease_seconds
        self.max_attempts = max_attempts
        self.arch_id = arch_id

    # ------------------------------------------------------------------
    # Telemetry / audit helpers
    # ------------------------------------------------------------------
    def _emit_metric(
        self,
        name: str,
        value: float,
        *,
        unit: str = "ms",
        attributes: Mapping[str, Any] | None = None,
    ) -> None:
        if self.telemetry is None:
            return
        try:
            self.telemetry.emit_metric(
                name,
                float(value),
                unit=unit,
                attributes=dict(attributes or {}),
            )
        except Exception:  # noqa: BLE001 - telemetry is fail-open
            pass

    def _emit_trace(
        self,
        name: str,
        *,
        attributes: Mapping[str, Any] | None = None,
        status: str = "OK",
    ) -> None:
        if self.telemetry is None:
            return
        try:
            self.telemetry.emit_trace(
                name, attributes=dict(attributes or {}), status=status
            )
        except Exception:  # noqa: BLE001 - telemetry is fail-open
            pass

    def _audit_event(
        self,
        deployment: Mapping[str, Any],
        initiator: Principal,
        action: str,
        *,
        resource_type: str,
        resource_id: str,
        outcome: str,
        executed_as: Principal,
        metadata: Mapping[str, Any],
    ) -> None:
        self.audit.record(
            initiator,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            executed_as=executed_as,
            profiles=(),
            rationale=deployment.get("rationale"),
            metadata=dict(metadata),
        )

    # ------------------------------------------------------------------
    # Job entry points
    # ------------------------------------------------------------------
    def enqueue_job(
        self,
        deployment_id: str,
        workspace_id: str,
        action: str,
        *,
        status: str = "queued",
    ) -> dict[str, Any]:
        return self.repository.create_deployment_job(
            deployment_id,
            workspace_id,
            action,
            status=status,
            max_attempts=self.max_attempts,
        )

    def run_next_job(
        self,
        *,
        worker_principal: Principal,
        worker_id: str = "deployer-worker",
    ) -> dict[str, Any] | None:
        job = self.repository.claim_next_deployment_job(
            worker_id, lease_seconds=self.lease_seconds
        )
        if job is None:
            return None
        try:
            return self._process_job(job, worker_principal, worker_id)
        except Exception as exc:  # noqa: BLE001 - recorded with lease/retry state
            return self._record_job_failure(job, exc, worker_principal)

    def execute_deployment(
        self,
        deployment_id: str,
        *,
        worker_principal: Principal,
        worker_id: str,
    ) -> dict[str, Any]:
        job = self.repository.claim_deployment_job(
            deployment_id, worker_id, lease_seconds=self.lease_seconds
        )
        if job is None:
            raise DomainError(
                409,
                "deployment_job_not_ready",
                "no queued deployment job is available for this deployment",
            )
        try:
            return self._process_job(job, worker_principal, worker_id)
        except Exception as exc:
            self._record_job_failure(job, exc, worker_principal)
            raise

    def external_task_handler(
        self,
        *,
        worker_principal: Principal,
        worker_id: str,
    ) -> Callable[[Mapping[str, Any]], dict[str, Any]]:
        def handler(job: Mapping[str, Any]) -> dict[str, Any]:
            deployment_id = job.get("deploymentId")
            if not isinstance(deployment_id, str) or not deployment_id:
                raise ValidationError(
                    "external task is not correlated to a deployment"
                )
            deployment = self.repository.get_deployment(deployment_id)
            if deployment is not None and deployment.get("status") in (
                "applied",
                "rolled_back",
            ):
                return {
                    "applied": deployment["status"] == "applied",
                    "deploymentStatus": deployment["status"],
                }
            result = self.execute_deployment(
                deployment_id,
                worker_principal=worker_principal,
                worker_id=worker_id,
            )
            return {
                "applied": result["status"] == "applied",
                "deploymentStatus": result["status"],
            }

        return handler

    # ------------------------------------------------------------------
    # Processing
    # ------------------------------------------------------------------
    _DEFAULT_TARGET = {
        "id": "logical-local",
        "name": "Logical Local",
        "kind": "logical",
        "logical": True,
        "region": "local",
        "capabilities": [],
        "healthStatus": "healthy",
        "quotas": {},
        "networkPolicy": {},
    }

    def _resolve_target(self, workspace: Mapping[str, Any]) -> dict[str, Any]:
        target_id = workspace.get("deploymentTargetId")
        if not target_id:
            return dict(self._DEFAULT_TARGET)
        getter = getattr(self.repository, "get_deployment_target", None)
        target = getter(str(target_id)) if callable(getter) else None
        if target is None:
            raise DomainError(
                422,
                "deployment_target_not_found",
                f"deployment target {target_id!r} not found",
            )
        return target

    @staticmethod
    def _target_metadata(target: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "deploymentTargetId": target.get("id"),
            "deploymentTargetKind": target.get("kind"),
            "deploymentTargetRegion": target.get("region"),
        }

    @staticmethod
    def _target_reasons(
        target: Mapping[str, Any], assets: list[Mapping[str, Any]]
    ) -> list[str]:
        reasons: list[str] = []
        kind = str(target.get("kind") or "logical")
        health = str(target.get("healthStatus") or "unknown")
        if kind != "logical" and health != "healthy":
            reasons.append(
                f"deployment target {target.get('id')!r} is not healthy "
                f"(status {health})"
            )
        capabilities = [str(item) for item in (target.get("capabilities") or [])]
        if capabilities:
            missing = sorted(
                {
                    str(asset.get("kind"))
                    for asset in assets
                    if str(asset.get("kind")) not in capabilities
                }
            )
            if missing:
                reasons.append(
                    f"deployment target {target.get('id')!r} lacks capabilities "
                    f"for asset kind(s): {', '.join(missing)}"
                )
        quotas = target.get("quotas") or {}
        if isinstance(quotas, Mapping) and quotas.get("maxAssets") is not None:
            max_assets = int(quotas["maxAssets"])
            if len(assets) > max_assets:
                reasons.append(
                    f"deployment target {target.get('id')!r} quota maxAssets "
                    f"({max_assets}) exceeded by {len(assets)} asset(s)"
                )
        return reasons

    def _binding_reasons(
        self, assets: list[Mapping[str, Any]], project_id: str
    ) -> list[str]:
        reasons: list[str] = []
        for asset in sorted(assets, key=lambda item: str(item.get("id"))):
            principal_name = asset.get("servicePrincipal")
            if not isinstance(principal_name, str) or not principal_name:
                reasons.append(
                    f"{asset.get('id')}: asset has no service principal binding"
                )
                continue
            principal = self.repository.get_service_principal(principal_name)
            if principal is None or principal.get("projectId") != project_id:
                reasons.append(
                    f"{asset.get('id')}: service principal {principal_name!r} "
                    "is not bound to this project"
                )
        return reasons

    @staticmethod
    def _principal_aliases(
        asset: Mapping[str, Any], token: ServicePrincipalToken
    ) -> dict[str, str]:
        principal_name = str(asset.get("servicePrincipal") or "")
        provider_subject = token.provider_subject or token.principal.subject
        if not principal_name or not provider_subject:
            return {}
        return {principal_name: provider_subject}

    def _token_for_asset(
        self,
        asset: Mapping[str, Any],
        *,
        project_id: str,
        tokens: dict[str, ServicePrincipalToken],
    ) -> ServicePrincipalToken:
        principal_name = asset.get("servicePrincipal")
        if not isinstance(principal_name, str) or not principal_name:
            raise DeploymentBlockedError(
                [f"{asset.get('id')}: asset has no service principal binding"]
            )
        cached = tokens.get(principal_name)
        if cached is not None:
            return cached
        principal = self.repository.get_service_principal(principal_name)
        if principal is None or principal.get("projectId") != project_id:
            raise DeploymentBlockedError(
                [
                    f"{asset.get('id')}: service principal {principal_name!r} "
                    "is not bound to this project"
                ]
            )
        token = self.broker.token_for(
            principal_name,
            purpose=str(principal.get("purpose", "deploy")),
            project_profile=str(principal.get("projectProfile", "deployer")),
        )
        tokens[principal_name] = token
        return token

    @staticmethod
    def _deployment_principal(
        deployment: Mapping[str, Any],
        subject_field: str,
        kind_field: str,
    ) -> Principal:
        subject = str(deployment.get(subject_field) or "")
        kind = str(deployment.get(kind_field) or "user")
        if kind not in ("user", "service_principal"):
            kind = "user"
        return Principal(
            subject=subject,
            kind=kind,
            display_name=subject,
            groups=frozenset(),
            audiences=frozenset({"control-plane"}),
        )

    def _evaluate_policy(
        self,
        *,
        deployment: Mapping[str, Any],
        project_id: str,
        assets: list[Mapping[str, Any]],
        snapshots: Mapping[str, Mapping[str, Any] | None],
        approvals: Sequence[Mapping[str, Any]],
        action: str,
        now: datetime,
        require_approval: bool,
        plan_hash: str | None = None,
        target: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        policy_result = self.policy.evaluate(
            deployment=deployment,
            assets=assets,
            snapshots=snapshots,
            approvals=approvals,
            action=action,
            now=now,
            require_approval=require_approval,
            plan_hash=plan_hash,
        )
        binding_reasons = self._binding_reasons(assets, project_id)
        target_reasons = (
            self._target_reasons(target, assets) if target is not None else []
        )
        extra_reasons = [*binding_reasons, *target_reasons]
        if extra_reasons:
            policy_result = {
                **policy_result,
                "allowed": False,
                "reasons": [*policy_result.get("reasons", []), *extra_reasons],
            }
        return policy_result

    def _block(
        self,
        *,
        deployment: Mapping[str, Any],
        worker_principal: Principal,
        deployment_id: str,
        workspace_id: str,
        action: str,
        policy_result: Mapping[str, Any],
        target: Mapping[str, Any] | None = None,
    ) -> None:
        self._audit_event(
            deployment,
            worker_principal,
            "deployment.gate.blocked",
            resource_type="deployment",
            resource_id=deployment_id,
            outcome="denied",
            executed_as=worker_principal,
            metadata={
                "workspaceId": workspace_id,
                "action": action,
                "reasons": policy_result.get("reasons", []),
                "warnings": policy_result.get("warnings", []),
                "trustGates": policy_result.get("trustGates", {}),
                **(self._target_metadata(target) if target else {}),
            },
        )
        raise DeploymentBlockedError(
            list(policy_result.get("reasons", [])),
            list(policy_result.get("warnings", [])),
            policy_result.get("trustGates", {}),
        )

    def _adapter_for(self, asset: Mapping[str, Any]) -> Any:
        kind = str(asset.get("kind") or "")
        adapter = self.adapters.get(kind)
        if adapter is None and kind == "database":
            adapter = self.adapter
        if adapter is None:
            raise ValidationError(
                f"deployment adapter does not support asset kind {kind!r}",
                details=[
                    {
                        "path": f"assets.{asset.get('id')}.kind",
                        "message": "supported asset kinds are database, stream, logging, report, web_interface, pipeline, component and agent_tool",
                    }
                ],
            )
        return adapter

    def _build_plan(
        self,
        *,
        deployment_id: str,
        workspace_id: str,
        project_id: str,
        assets: list[Mapping[str, Any]],
        action: str,
        tokens: dict[str, ServicePrincipalToken],
        target: Mapping[str, Any] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any] | None]:
        previous_deployment: dict[str, Any] | None = None
        if action == "rollback":
            latest = self.repository.latest_applied_deployment(
                workspace_id, exclude_deployment_id=deployment_id
            )
            if latest is None:
                raise DomainError(
                    422,
                    "no_applied_deployment",
                    "no applied deployment is available to roll back",
                )
            previous_deployment = latest
            actions = self.repository.list_deployment_actions(latest["id"])
            rollback_steps = build_rollback_steps(actions)
            if not rollback_steps:
                raise DomainError(
                    422,
                    "no_applied_deployment",
                    "no reversible actions are available to roll back",
                )
            plan = self.planner.build_plan(
                workspace_id=workspace_id,
                assets=assets,
                observations={},
                action="rollback",
                rollback_steps=rollback_steps,
                gate_result={},
                target_id=str(target["id"]) if target else None,
            )
            return plan, previous_deployment
        observations: dict[str, dict[str, Any] | None] = {}
        for asset in sorted(assets, key=lambda item: str(item.get("id"))):
            token = self._token_for_asset(
                asset, project_id=project_id, tokens=tokens
            )
            observations[str(asset["id"])] = self._adapter_for(asset).observe(
                asset,
                token=token.token,
                principal_aliases=self._principal_aliases(asset, token),
            )
        plan = self.planner.build_plan(
            workspace_id=workspace_id,
            assets=assets,
            observations=observations,
            action=action,
            gate_result={},
            target_id=str(target["id"]) if target else None,
        )
        return plan, None

    def _process_job(
        self,
        job: Mapping[str, Any],
        worker_principal: Principal,
        worker_id: str,
    ) -> dict[str, Any]:
        deployment_id = str(job["deploymentId"])
        workspace_id = str(job["workspaceId"])
        action = str(job["action"])
        deployment = self.repository.get_deployment(deployment_id)
        if deployment is None:
            raise NotFoundError(f"deployment {deployment_id!r} not found")
        workspace = self.repository.get_workspace(workspace_id)
        project = (
            self.repository.get_project(workspace["projectId"])
            if workspace is not None
            else None
        )
        if workspace is None or project is None:
            raise NotFoundError("workspace or project not found")
        target = self._resolve_target(workspace)
        self.repository.update_deployment_job(job["id"], status="running")
        self.repository.update_deployment(
            deployment_id,
            status="planning",
        )
        assets = self.repository.list_assets(workspace_id)
        for asset in assets:
            self._adapter_for(asset)
        now = self._clock()
        snapshots = {
            str(asset.get("id")): self.repository.latest_trust_snapshot(
                str(asset.get("id"))
            )
            for asset in assets
        }
        approvals = self.repository.get_deployment_approvals(deployment_id)
        tokens: dict[str, ServicePrincipalToken] = {}
        start = time.monotonic()

        # Phase 1 for apply/rollback: produce the deterministic plan and gate
        # result first, then start the human approval task bound to planHash.
        if action in ("apply", "rollback") and not approvals:
            if deployment.get("planHash") and deployment.get("processInstanceId"):
                existing_job = self.repository.update_deployment_job(
                    job["id"],
                    status="awaiting_approval",
                    leaseOwner=None,
                    leaseExpiresAt=None,
                    result={
                        "planHash": deployment["planHash"],
                        "summary": deployment.get("summary"),
                    },
                )
                return {
                    "jobId": existing_job["id"],
                    "deploymentId": deployment_id,
                    "status": "awaiting_approval",
                    "planHash": deployment["planHash"],
                    "summary": deployment.get("summary"),
                    "processInstanceId": deployment["processInstanceId"],
                }
            policy_result = self._evaluate_policy(
                deployment=deployment,
                project_id=project["id"],
                assets=assets,
                snapshots=snapshots,
                approvals=approvals,
                action=action,
                now=now,
                require_approval=False,
                target=target,
            )
            if not policy_result["allowed"]:
                self._block(
                    deployment=deployment,
                    worker_principal=worker_principal,
                    deployment_id=deployment_id,
                    workspace_id=workspace_id,
                    action=action,
                    policy_result=policy_result,
                    target=target,
                )
            plan, _previous = self._build_plan(
                deployment_id=deployment_id,
                workspace_id=workspace_id,
                project_id=project["id"],
                assets=assets,
                action=action,
                tokens=tokens,
                target=target,
            )
            plan["gateResult"] = {**policy_result, "approvalPending": True}
            self.repository.save_deployment_plan(deployment_id, workspace_id, plan)
            self.repository.update_deployment(
                deployment_id,
                planHash=plan["planHash"],
                summary=plan["summary"],
                status="planning",
            )
            if self.workflow_service is None:
                raise ServiceUnavailableError(
                    "workflow service is not configured",
                    code="workflow_unavailable",
                )
            initiator = self._deployment_principal(
                deployment, "initiator", "initiatorKind"
            )
            executed = self._deployment_principal(
                deployment, "executedAs", "executedAsKind"
            )
            started = self.workflow_service.start_approval_workflow(
                initiator,
                deployment_id=deployment_id,
                workspace_id=workspace_id,
                requested_action=action,
                rationale=deployment.get("rationale"),
                executed_as=executed,
                correlation_id=f"deployment-{deployment_id}",
                plan_hash=plan["planHash"],
                plan_summary=plan["summary"],
                gate_result=plan["gateResult"],
            )
            updated_job = self.repository.update_deployment_job(
                job["id"],
                status="awaiting_approval",
                leaseOwner=None,
                leaseExpiresAt=None,
                result={
                    "planHash": plan["planHash"],
                    "summary": plan["summary"],
                    "stepCount": len(plan["steps"]),
                    "processInstanceId": started.get("processInstanceId"),
                },
            )
            duration_ms = (time.monotonic() - start) * 1000
            self._audit_event(
                deployment,
                worker_principal,
                "deployment.plan.awaiting_approval",
                resource_type="deployment",
                resource_id=deployment_id,
                outcome="success",
                executed_as=worker_principal,
                metadata={
                    "workspaceId": workspace_id,
                    "action": action,
                    "planHash": plan["planHash"],
                    "summary": plan["summary"],
                    "stepCount": len(plan["steps"]),
                    "gateAllowed": policy_result.get("allowed", False),
                    "warnings": policy_result.get("warnings", []),
                    "processInstanceId": started.get("processInstanceId"),
                    **self._target_metadata(target),
                },
            )
            self._emit_metric(
                "deployment.plan.duration",
                duration_ms,
                attributes={
                    "action": action,
                    "workspace_id": workspace_id,
                    "status": "awaiting_approval",
                },
            )
            self._emit_trace(
                "deployment.plan.awaiting_approval",
                attributes={
                    "deployment.id": deployment_id,
                    "workspace.id": workspace_id,
                    "plan.hash": plan["planHash"],
                },
            )
            return {
                "jobId": updated_job["id"],
                "deploymentId": deployment_id,
                "status": "awaiting_approval",
                "planHash": plan["planHash"],
                "summary": plan["summary"],
                "stepCount": len(plan["steps"]),
                "processInstanceId": started.get("processInstanceId"),
            }

        # Plan/execution phase (including post-approval apply and rollback).
        plan, previous_deployment = self._build_plan(
            deployment_id=deployment_id,
            workspace_id=workspace_id,
            project_id=project["id"],
            assets=assets,
            action=action,
            tokens=tokens,
            target=target,
        )
        stored_plan = self.repository.get_deployment_plan(deployment_id)
        if (
            action in ("apply", "rollback")
            and stored_plan is not None
            and stored_plan.get("planHash")
            and stored_plan["planHash"] != plan["planHash"]
        ):
            self._audit_event(
                deployment,
                worker_principal,
                "deployment.plan.changed",
                resource_type="deployment",
                resource_id=deployment_id,
                outcome="denied",
                executed_as=worker_principal,
                metadata={
                    "workspaceId": workspace_id,
                    "action": action,
                    "approvedPlanHash": stored_plan["planHash"],
                    "currentPlanHash": plan["planHash"],
                    "summary": plan["summary"],
                },
            )
            raise DomainError(
                409,
                "plan_changed",
                "approved plan no longer matches current desired/observed state; request a new approval",
                details={
                    "approvedPlanHash": stored_plan["planHash"],
                    "currentPlanHash": plan["planHash"],
                },
            )
        policy_result = self._evaluate_policy(
            deployment=deployment,
            project_id=project["id"],
            assets=assets,
            snapshots=snapshots,
            approvals=approvals,
            action=action,
            now=now,
            require_approval=action in ("apply", "rollback"),
            plan_hash=plan["planHash"] if action in ("apply", "rollback") else None,
            target=target,
        )
        if not policy_result["allowed"]:
            self._block(
                deployment=deployment,
                worker_principal=worker_principal,
                deployment_id=deployment_id,
                workspace_id=workspace_id,
                action=action,
                policy_result=policy_result,
                target=target,
            )
        plan["gateResult"] = policy_result
        self.repository.save_deployment_plan(deployment_id, workspace_id, plan)
        self.repository.update_deployment(
            deployment_id,
            planHash=plan["planHash"],
            summary=plan["summary"],
            status="planned" if action == "plan" else "applying",
        )

        if action == "plan":
            duration_ms = (time.monotonic() - start) * 1000
            updated_job = self.repository.update_deployment_job(
                job["id"],
                status="succeeded",
                result={
                    "planHash": plan["planHash"],
                    "summary": plan["summary"],
                    "stepCount": len(plan["steps"]),
                },
                finishedAt=_utc_now_iso(),
            )
            self._audit_event(
                deployment,
                worker_principal,
                "deployment.planned",
                resource_type="deployment",
                resource_id=deployment_id,
                outcome="success",
                executed_as=worker_principal,
                metadata={
                    "workspaceId": workspace_id,
                    "action": action,
                    "planHash": plan["planHash"],
                    "summary": plan["summary"],
                    "stepCount": len(plan["steps"]),
                    "gateAllowed": policy_result.get("allowed", False),
                    "warnings": policy_result.get("warnings", []),
                    **self._target_metadata(target),
                },
            )
            self._emit_metric(
                "deployment.plan.duration",
                duration_ms,
                attributes={
                    "action": action,
                    "workspace_id": workspace_id,
                    "status": "planned",
                },
            )
            self._emit_trace(
                "deployment.plan",
                attributes={
                    "deployment.id": deployment_id,
                    "workspace.id": workspace_id,
                    "plan.hash": plan["planHash"],
                },
            )
            return {
                "jobId": updated_job["id"],
                "deploymentId": deployment_id,
                "status": "planned",
                "planHash": plan["planHash"],
                "summary": plan["summary"],
                "stepCount": len(plan["steps"]),
            }

        assets_by_id = {str(asset["id"]): asset for asset in assets}
        last_product_principal: Principal | None = None
        for step in plan["steps"]:
            step_id = str(step["stepId"])
            asset_id = str(step["assetId"])
            operation = str(step["operation"])
            asset = assets_by_id.get(asset_id)
            if asset is None:
                raise NotFoundError(f"asset {asset_id!r} not found in workspace")
            token = self._token_for_asset(
                asset, project_id=project["id"], tokens=tokens
            )
            last_product_principal = token.principal
            if action == "apply" and operation == "noop":
                self.repository.record_deployment_action(
                    {
                        "deploymentId": deployment_id,
                        "stepId": step_id,
                        "assetId": asset_id,
                        "operation": operation,
                        "status": "noop",
                        "beforeState": step.get("beforeState"),
                        "afterState": step.get("afterState"),
                        "executedAs": str(asset.get("servicePrincipal")),
                    }
                )
                self._audit_event(
                    deployment,
                    worker_principal,
                    "deployment.step.applied",
                    resource_type="deployment_step",
                    resource_id=step_id,
                    outcome="success",
                    executed_as=token.principal,
                    metadata={
                        "deploymentId": deployment_id,
                        "workspaceId": workspace_id,
                        "assetId": asset_id,
                        "servicePrincipal": asset.get("servicePrincipal"),
                        "operation": operation,
                        "status": "noop",
                        "planHash": plan["planHash"],
                    },
                )
                continue
            step_start = time.monotonic()
            try:
                asset_adapter = self._adapter_for(asset)
                result_state = asset_adapter.converge(
                    step.get("afterState"),
                    step.get("beforeState"),
                    token=token.token,
                    principal_aliases=self._principal_aliases(asset, token),
                )
            except Exception as step_exc:
                safe = _safe_error(step_exc)
                self.repository.record_deployment_action(
                    {
                        "deploymentId": deployment_id,
                        "stepId": step_id,
                        "assetId": asset_id,
                        "operation": operation,
                        "status": "failed",
                        "beforeState": step.get("beforeState"),
                        "afterState": None,
                        "executedAs": str(asset.get("servicePrincipal")),
                        "error": safe,
                    }
                )
                self._audit_event(
                    deployment,
                    worker_principal,
                    "deployment.step.failed",
                    resource_type="deployment_step",
                    resource_id=step_id,
                    outcome="failed",
                    executed_as=token.principal,
                    metadata={
                        "deploymentId": deployment_id,
                        "workspaceId": workspace_id,
                        "assetId": asset_id,
                        "servicePrincipal": asset.get("servicePrincipal"),
                        "operation": operation,
                        "status": "failed",
                        "planHash": plan["planHash"],
                        "error": safe,
                    },
                )
                raise
            duration_ms = (time.monotonic() - step_start) * 1000
            action_status = "succeeded" if action == "apply" else "rolled_back"
            audit_action = (
                "deployment.step.applied"
                if action == "apply"
                else "deployment.step.rolled_back"
            )
            self.repository.record_deployment_action(
                {
                    "deploymentId": deployment_id,
                    "stepId": step_id,
                    "assetId": asset_id,
                    "operation": operation,
                    "status": action_status,
                    "beforeState": step.get("beforeState"),
                    "afterState": result_state,
                    "executedAs": str(asset.get("servicePrincipal")),
                }
            )
            self._audit_event(
                deployment,
                worker_principal,
                audit_action,
                resource_type="deployment_step",
                resource_id=step_id,
                outcome="success",
                executed_as=token.principal,
                metadata={
                    "deploymentId": deployment_id,
                    "workspaceId": workspace_id,
                    "assetId": asset_id,
                    "servicePrincipal": asset.get("servicePrincipal"),
                    "operation": operation,
                    "status": action_status,
                    "planHash": plan["planHash"],
                },
            )
            adapter_name = getattr(
                self._adapter_for(asset),
                "adapter_name",
                "unity_catalog" if asset.get("kind") == "database" else str(asset.get("kind")),
            )
            self._emit_metric(
                "adapter.call.duration",
                duration_ms,
                attributes={
                    "adapter": adapter_name,
                    "operation": operation,
                    "status": action_status,
                    "asset_id": asset_id,
                },
            )
            self._emit_trace(
                "deployment.step",
                attributes={
                    "deployment.id": deployment_id,
                    "asset.id": asset_id,
                    "operation": operation,
                    "status": action_status,
                },
            )

        deployment_status = "applied" if action == "apply" else "rolled_back"
        product_subjects = sorted(
            {token.principal.subject for token in tokens.values()}
        )
        executed_as_value = ",".join(product_subjects)
        self.repository.update_deployment(
            deployment_id,
            status=deployment_status,
            executedAs=executed_as_value or deployment.get("executedAs", ""),
            executedAsKind=(
                "service_principal"
                if product_subjects
                else deployment.get("executedAsKind", "user")
            ),
        )
        if action == "rollback" and previous_deployment is not None:
            self.repository.update_deployment(
                previous_deployment["id"],
                status="rolled_back",
                summary=f"rolled back by {deployment_id}",
            )
        duration_ms = (time.monotonic() - start) * 1000
        updated_job = self.repository.update_deployment_job(
            job["id"],
            status="succeeded",
            result={
                "planHash": plan["planHash"],
                "summary": plan["summary"],
                "stepCount": len(plan["steps"]),
                "status": deployment_status,
            },
            finishedAt=_utc_now_iso(),
        )
        executed_principal = last_product_principal or worker_principal
        event_action = (
            "deployment.applied" if action == "apply" else "deployment.rolled_back"
        )
        self._audit_event(
            deployment,
            worker_principal,
            event_action,
            resource_type="deployment",
            resource_id=deployment_id,
            outcome="success",
            executed_as=executed_principal,
            metadata={
                "workspaceId": workspace_id,
                "action": action,
                "planHash": plan["planHash"],
                "summary": plan["summary"],
                "stepCount": len(plan["steps"]),
                "executedAs": product_subjects,
                **self._target_metadata(target),
            },
        )
        self._emit_metric(
            "deployment.apply.duration",
            duration_ms,
            attributes={
                "action": action,
                "status": deployment_status,
                "workspace_id": workspace_id,
            },
        )
        self._emit_trace(
            "deployment.apply" if action == "apply" else "deployment.rollback",
            attributes={
                "deployment.id": deployment_id,
                "workspace.id": workspace_id,
                "plan.hash": plan["planHash"],
                "status": deployment_status,
            },
        )
        return {
            "jobId": updated_job["id"],
            "deploymentId": deployment_id,
            "status": deployment_status,
            "planHash": plan["planHash"],
            "summary": plan["summary"],
            "stepCount": len(plan["steps"]),
        }

    def _record_job_failure(
        self,
        job: Mapping[str, Any],
        exc: Exception,
        worker_principal: Principal,
    ) -> dict[str, Any]:
        error = _safe_error(exc)
        error_code = (
            exc.code if isinstance(exc, DomainError) else "deployment_failed"
        )
        retryable = (
            isinstance(exc, ServiceUnavailableError)
            and int(job.get("attempts", 1)) < int(job.get("maxAttempts", 1))
        )
        if retryable:
            job_status = "retrying"
            self.repository.update_deployment_job(
                job["id"],
                status="retrying",
                error=error,
                leaseOwner=None,
                leaseExpiresAt=None,
            )
        else:
            job_status = "failed"
            self.repository.update_deployment_job(
                job["id"],
                status="failed",
                error=error,
                leaseOwner=None,
                leaseExpiresAt=None,
                finishedAt=_utc_now_iso(),
            )
        deployment_id = str(job["deploymentId"])
        deployment = self.repository.get_deployment(deployment_id)
        summary = (
            f"retry scheduled: {error}" if retryable else error
        )
        try:
            self.repository.update_deployment(
                deployment_id, status="failed", summary=summary
            )
        except Exception:  # noqa: BLE001 - preserve original failure
            pass
        event_deployment = deployment or {
            "id": deployment_id,
            "rationale": None,
        }
        self._audit_event(
            event_deployment,
            worker_principal,
            "deployment.job.failed",
            resource_type="deployment_job",
            resource_id=str(job["id"]),
            outcome="failed",
            executed_as=worker_principal,
            metadata={
                "deploymentId": deployment_id,
                "workspaceId": job.get("workspaceId"),
                "action": job.get("action"),
                "error": error,
                "errorCode": error_code,
                "attempts": job.get("attempts"),
                "maxAttempts": job.get("maxAttempts"),
                "retryScheduled": retryable,
            },
        )
        return {
            "jobId": job["id"],
            "deploymentId": deployment_id,
            "status": job_status,
            "errorCode": error_code,
            "error": error,
            "attempts": job.get("attempts"),
        }
