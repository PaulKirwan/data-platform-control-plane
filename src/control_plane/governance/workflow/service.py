"""Workflow service orchestrating approvals, human tasks and external tasks.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-DEPLOYAPI
# @arch-rel: REL-API-WORKFLOW-01
# @arch-rel: REL-WORKFLOW-DB-01

Flowable runs BPMN definitions versioned in Git. This service is the only
boundary the API/deployer uses: it starts correlated approval processes,
exposes human tasks visible to the caller's project profiles, completes tasks
with rationale/decision variables and executes deployer external tasks under
the product service principal. Every transition is audited; engine outages
fail closed and never auto-approve a deployment.
"""
from __future__ import annotations

import hashlib
from typing import Any, Callable, Mapping, Protocol

from ...observability.audit import AuditRecorder
from .bpmn import bundled_workflow_definitions, validate_bpmn_xml
from ...core.errors import ConflictError, DomainError, NotFoundError, ValidationError
from .flowable import FlowableClient
from ...identity.oidc import Principal
from ...identity.rbac import Authorizer
from ...persistence.repository import new_id, utc_now


class WorkflowRepository(Protocol):
    def save_workflow_definition(self, record: Mapping[str, Any]) -> dict[str, Any]: ...
    def list_workflow_definitions(self) -> list[dict[str, Any]]: ...
    def save_workflow_instance(self, record: Mapping[str, Any]) -> dict[str, Any]: ...
    def get_workflow_instance(self, process_instance_id: str) -> dict[str, Any] | None: ...
    def update_deployment(self, deployment_id: str, **fields: Any) -> dict[str, Any]: ...


class WorkflowService:
    def __init__(
        self,
        repository: WorkflowRepository,
        client: FlowableClient,
        audit: AuditRecorder,
        *,
        authorizer: Authorizer,
        service: str = "control-plane-api",
        environment: str = "development",
        clock: Callable[[], str] | None = None,
        id_factory: Callable[[str], str] | None = None,
    ) -> None:
        self.repository = repository
        self.client = client
        self.audit = audit
        self.authorizer = authorizer
        self.service = service
        self.environment = environment
        self._clock = clock or utc_now
        self._id = id_factory or new_id

    def _profiles(self, principal: Principal):
        return self.authorizer.profiles_for(principal)

    def _profile_names(self, principal: Principal) -> set[str]:
        return {profile.name for profile in self._profiles(principal)}

    def _task_visible(self, task: Mapping[str, Any], principal: Principal) -> bool:
        profiles = self._profile_names(principal)
        if "platform-admin" in profiles:
            return True
        assignee = task.get("assignee")
        candidates = set(task.get("candidateProfiles") or [])
        if assignee != principal.subject:
            if not candidates:
                return False
            if not candidates & profiles:
                return False
        workspace_id = task.get("workspaceId")
        if workspace_id:
            get_workspace = getattr(self.repository, "get_workspace", None)
            get_project = getattr(self.repository, "get_project", None)
            if callable(get_workspace) and callable(get_project):
                workspace = get_workspace(str(workspace_id))
                project = (
                    get_project(workspace["projectId"])
                    if isinstance(workspace, Mapping)
                    else None
                )
                required = (
                    project.get("projectProfile")
                    if isinstance(project, Mapping)
                    else None
                )
                required_profile = self.authorizer.registry.profiles.get(
                    str(required)
                )
                if required_profile is None:
                    return False
                if not required_profile.permissions <= self.authorizer.permissions_for(
                    principal
                ):
                    return False
        return True

    def _enrich_task(self, task: Mapping[str, Any]) -> dict[str, Any]:
        enriched = dict(task)
        instance = self.repository.get_workflow_instance(
            str(task.get("processInstanceId", ""))
        )
        if instance:
            if instance.get("deploymentId"):
                enriched["deploymentId"] = instance["deploymentId"]
            if instance.get("workspaceId"):
                enriched["workspaceId"] = instance["workspaceId"]
            metadata = instance.get("metadata") or {}
            if metadata.get("planHash"):
                enriched["planHash"] = metadata["planHash"]
            if metadata.get("planSummary"):
                enriched["planSummary"] = metadata["planSummary"]
            if "gateAllowed" in metadata:
                enriched["gateAllowed"] = metadata["gateAllowed"]
            if metadata.get("gateReasons") is not None:
                enriched["gateReasons"] = list(metadata.get("gateReasons") or [])
            if metadata.get("gateWarnings") is not None:
                enriched["gateWarnings"] = list(metadata.get("gateWarnings") or [])
        return enriched

    # ------------------------------------------------------------------
    # Definitions
    # ------------------------------------------------------------------
    def deploy_definition(
        self,
        principal: Principal,
        *,
        process_key: str,
        resource_name: str,
        bpmn_xml: str,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        validated = validate_bpmn_xml(bpmn_xml, expected_process_key=process_key)
        key = validated["key"]
        checksum = hashlib.sha256(bpmn_xml.encode("utf-8")).hexdigest()
        profiles = self._profiles(principal)
        try:
            response = self.client.deploy_definition(key, resource_name, bpmn_xml)
        except Exception as exc:
            self.audit.record(
                principal,
                action="workflow.definition.deploy_failed",
                resource_type="workflow_definition",
                resource_id=key,
                outcome="failed",
                profiles=profiles,
                rationale=f"deploy BPMN process definition {key}",
                correlation_id=correlation_id,
                metadata={"error": str(exc)},
            )
            raise
        record = self.repository.save_workflow_definition(
            {
                "processKey": response["processDefinitionKey"],
                "version": response["processDefinitionVersion"],
                "resourceName": resource_name,
                "deploymentId": response["deploymentId"],
                "checksum": checksum,
                "deployedBy": principal.subject,
            }
        )
        self.audit.record(
            principal,
            action="workflow.definition.deployed",
            resource_type="workflow_definition",
            resource_id=record["processKey"],
            outcome="success",
            profiles=profiles,
            rationale=f"deploy BPMN process definition {key}",
            correlation_id=correlation_id,
            metadata={
                "processDefinitionKey": record["processKey"],
                "processDefinitionVersion": record["version"],
                "deploymentId": record["deploymentId"],
                "checksum": record["checksum"],
                "resourceName": record["resourceName"],
            },
        )
        return record

    def deploy_bundled_definitions(
        self,
        principal: Principal,
        *,
        correlation_id: str | None = None,
    ) -> list[dict[str, Any]]:
        return [
            self.deploy_definition(
                principal,
                process_key=key,
                resource_name=definition["resourceName"],
                bpmn_xml=definition["xml"],
                correlation_id=correlation_id,
            )
            for key, definition in bundled_workflow_definitions().items()
        ]

    # ------------------------------------------------------------------
    # Approval process
    # ------------------------------------------------------------------
    def start_approval_workflow(
        self,
        principal: Principal,
        *,
        deployment_id: str,
        workspace_id: str,
        requested_action: str,
        rationale: str | None,
        executed_as: Principal | None = None,
        correlation_id: str | None = None,
        plan_hash: str | None = None,
        plan_summary: str | None = None,
        gate_result: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        executor = executed_as or principal
        profiles = self._profiles(principal)
        gate = dict(gate_result or {})
        variables = {
            "deploymentId": deployment_id,
            "workspaceId": workspace_id,
            "requestedAction": requested_action,
            "rationale": rationale or "",
            "initiatorSubject": principal.subject,
            "initiatorKind": principal.kind,
            "executedAsSubject": executor.subject,
            "executedAsKind": executor.kind,
            "planHash": plan_hash or "",
            "planSummary": plan_summary or "",
        }
        if "allowed" in gate:
            variables["gateAllowed"] = bool(gate.get("allowed"))
        try:
            process = self.client.start_process(
                "deployment-approval",
                business_key=deployment_id,
                variables=variables,
            )
        except Exception as exc:
            self.audit.record(
                principal,
                action="workflow.process.failed",
                resource_type="deployment",
                resource_id=deployment_id,
                outcome="failed",
                executed_as=executor,
                profiles=profiles,
                rationale=rationale,
                correlation_id=correlation_id,
                metadata={
                    "workspaceId": workspace_id,
                    "requestedAction": requested_action,
                    "error": str(exc),
                },
            )
            try:
                self.repository.update_deployment(
                    deployment_id,
                    status="failed",
                    summary="workflow engine unavailable",
                )
            except Exception:  # noqa: BLE001 - preserve original failure
                pass
            fail_jobs = getattr(self.repository, "fail_deployment_jobs", None)
            if callable(fail_jobs):
                try:
                    fail_jobs(deployment_id, "workflow engine unavailable")
                except Exception:  # noqa: BLE001 - preserve original failure
                    pass
            raise
        instance = self.repository.save_workflow_instance(
            {
                "processInstanceId": process["processInstanceId"],
                "processDefinitionKey": process["processDefinitionKey"],
                "processDefinitionVersion": process["processDefinitionVersion"],
                "deploymentId": deployment_id,
                "workspaceId": workspace_id,
                "businessKey": process.get("businessKey", deployment_id),
                "status": process.get("status", "running"),
                "metadata": {
                    "requestedAction": requested_action,
                    "initiator": principal.subject,
                    "executedAs": executor.subject,
                    "planHash": plan_hash,
                    "planSummary": plan_summary,
                    "gateAllowed": (
                        bool(gate.get("allowed"))
                        if "allowed" in gate
                        else None
                    ),
                    "gateReasons": list(gate.get("reasons") or []),
                    "gateWarnings": list(gate.get("warnings") or []),
                },
            }
        )
        deployment = self.repository.update_deployment(
            deployment_id,
            status="awaiting_approval",
            processInstanceId=process["processInstanceId"],
        )
        self.audit.record(
            principal,
            action="workflow.process.started",
            resource_type="workflow_instance",
            resource_id=process["processInstanceId"],
            outcome="success",
            executed_as=executor,
            profiles=profiles,
            rationale=rationale,
            correlation_id=correlation_id,
            metadata={
                "processDefinitionKey": process["processDefinitionKey"],
                "processDefinitionVersion": process["processDefinitionVersion"],
                "deploymentId": deployment_id,
                "workspaceId": workspace_id,
                "businessKey": process.get("businessKey", deployment_id),
                "requestedAction": requested_action,
            },
        )
        return {
            "deployment": deployment,
            "workflowInstance": instance,
            "processInstanceId": process["processInstanceId"],
            "processDefinitionKey": process["processDefinitionKey"],
            "processDefinitionVersion": process["processDefinitionVersion"],
        }

    # ------------------------------------------------------------------
    # Human task inbox
    # ------------------------------------------------------------------
    def list_tasks(
        self,
        principal: Principal,
        *,
        status: str | None = None,
        correlation_id: str | None = None,
    ) -> list[dict[str, Any]]:
        tasks = [
            self._enrich_task(task)
            for task in self.client.list_tasks(status=status)
        ]
        return [task for task in tasks if self._task_visible(task, principal)]

    def complete_task(
        self,
        principal: Principal,
        task_id: str,
        *,
        decision: str,
        rationale: str | None,
        variables: Mapping[str, Any] | None = None,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        if decision not in ("approve", "reject"):
            raise ValidationError("decision must be 'approve' or 'reject'")
        if not (rationale and rationale.strip()):
            raise ValidationError(
                "rationale is required for workflow task decisions"
            )
        profiles = self._profiles(principal)
        raw_tasks = self.client.list_tasks()
        task = next((item for item in raw_tasks if item["taskId"] == task_id), None)
        if task is None:
            raise NotFoundError(f"workflow task {task_id!r} not found")
        enriched = self._enrich_task(task)
        if not self._task_visible(enriched, principal):
            raise NotFoundError(f"workflow task {task_id!r} not found")
        deployment_id = enriched.get("deploymentId")
        deployment = None
        if deployment_id:
            get_deployment = getattr(self.repository, "get_deployment", None)
            if callable(get_deployment):
                deployment = get_deployment(str(deployment_id))
            if deployment is not None:
                if deployment.get("status") != "awaiting_approval":
                    raise ConflictError(
                        "deployment is not awaiting approval"
                    )
                if (
                    decision == "approve"
                    and deployment.get("initiator") == principal.subject
                ):
                    self.audit.record(
                        principal,
                        action="workflow.task.failed",
                        resource_type="workflow_task",
                        resource_id=task_id,
                        outcome="denied",
                        profiles=profiles,
                        rationale=rationale,
                        correlation_id=correlation_id,
                        metadata={
                            "taskId": task_id,
                            "deploymentId": deployment_id,
                            "decision": decision,
                            "error": "separation of duties: approver must differ from deployment initiator",
                        },
                    )
                    raise DomainError(
                        409,
                        "separation_of_duties_violation",
                        "approver must differ from the deployment initiator",
                    )
        variables_out = dict(variables or {})
        variables_out.update(
            {
                "approved": decision == "approve",
                "decision": decision,
                "rationale": rationale or "",
                "completedBy": principal.subject,
            }
        )
        try:
            self.client.complete_task(task_id, variables_out)
        except Exception as exc:
            self.audit.record(
                principal,
                action="workflow.task.failed",
                resource_type="workflow_task",
                resource_id=task_id,
                outcome="failed",
                profiles=profiles,
                rationale=rationale,
                correlation_id=correlation_id,
                metadata={
                    "taskId": task_id,
                    "processInstanceId": task.get("processInstanceId"),
                    "processDefinitionKey": task.get("processDefinitionKey"),
                    "processDefinitionVersion": task.get("processDefinitionVersion"),
                    "deploymentId": enriched.get("deploymentId"),
                    "decision": decision,
                    "error": str(exc),
                },
            )
            raise
        if deployment_id:
            save_approval = getattr(
                self.repository, "save_deployment_approval", None
            )
            if callable(save_approval):
                save_approval(
                    {
                        "deploymentId": deployment_id,
                        "taskId": task_id,
                        "approverSubject": principal.subject,
                        "decision": (
                            "approved" if decision == "approve" else "rejected"
                        ),
                        "rationale": rationale,
                        "processInstanceId": task.get("processInstanceId"),
                        "processDefinitionKey": task.get("processDefinitionKey"),
                        "processDefinitionVersion": task.get(
                            "processDefinitionVersion"
                        ),
                        "planHash": enriched.get("planHash"),
                    }
                )
            if decision == "approve":
                release_job = getattr(
                    self.repository, "release_deployment_job", None
                )
                if callable(release_job):
                    release_job(deployment_id)
            else:
                self.repository.update_deployment(
                    deployment_id,
                    status="failed",
                    summary="approval rejected",
                )
                fail_jobs = getattr(
                    self.repository, "fail_deployment_jobs", None
                )
                if callable(fail_jobs):
                    fail_jobs(deployment_id, "approval rejected")
            update_instance = getattr(
                self.repository, "update_workflow_instance", None
            )
            if callable(update_instance):
                instance_status = "approved" if decision == "approve" else "rejected"
                try:
                    update_instance(
                        str(task.get("processInstanceId", "")),
                        status=instance_status,
                    )
                except NotFoundError:
                    pass
        enriched["status"] = "completed"
        self.audit.record(
            principal,
            action="workflow.task.completed",
            resource_type="workflow_task",
            resource_id=task_id,
            outcome="success" if decision == "approve" else "rejected",
            profiles=profiles,
            rationale=rationale,
            correlation_id=correlation_id,
            metadata={
                "taskId": task_id,
                "processInstanceId": task.get("processInstanceId"),
                "processDefinitionKey": task.get("processDefinitionKey"),
                "processDefinitionVersion": task.get("processDefinitionVersion"),
                "taskDefinitionKey": task.get("taskDefinitionKey"),
                "deploymentId": enriched.get("deploymentId"),
                "workspaceId": enriched.get("workspaceId"),
                "planHash": enriched.get("planHash"),
                "decision": decision,
            },
        )
        return enriched

    # ------------------------------------------------------------------
    # Task claim controls
    # ------------------------------------------------------------------
    def claim_task(
        self,
        principal: Principal,
        task_id: str,
        *,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        profiles = self._profiles(principal)
        raw = next(
            (item for item in self.client.list_tasks() if item["taskId"] == task_id),
            None,
        )
        if raw is None:
            raise NotFoundError(f"workflow task {task_id!r} not found")
        enriched = self._enrich_task(raw)
        if not self._task_visible(enriched, principal):
            raise NotFoundError(f"workflow task {task_id!r} not found")
        if enriched.get("status") == "completed":
            raise ConflictError("completed task cannot be claimed")
        assignee = enriched.get("assignee")
        if assignee and assignee != principal.subject:
            raise ConflictError("task is already claimed by another principal")
        self.client.claim_task(task_id, principal.subject)
        enriched["status"] = "claimed"
        enriched["assignee"] = principal.subject
        self.audit.record(
            principal,
            action="workflow.task.claimed",
            resource_type="workflow_task",
            resource_id=task_id,
            outcome="success",
            profiles=profiles,
            rationale="claim workflow task",
            correlation_id=correlation_id,
            metadata={
                "taskId": task_id,
                "processInstanceId": enriched.get("processInstanceId"),
                "deploymentId": enriched.get("deploymentId"),
                "assignee": principal.subject,
            },
        )
        return enriched

    def unclaim_task(
        self,
        principal: Principal,
        task_id: str,
        *,
        correlation_id: str | None = None,
    ) -> dict[str, Any]:
        profiles = self._profiles(principal)
        raw = next(
            (item for item in self.client.list_tasks() if item["taskId"] == task_id),
            None,
        )
        if raw is None:
            raise NotFoundError(f"workflow task {task_id!r} not found")
        enriched = self._enrich_task(raw)
        if not self._task_visible(enriched, principal):
            raise NotFoundError(f"workflow task {task_id!r} not found")
        assignee = enriched.get("assignee")
        if assignee and assignee != principal.subject and "platform-admin" not in self._profile_names(principal):
            raise DomainError(
                403,
                "task_claim_forbidden",
                "only the assignee or a platform admin can unclaim a task",
            )
        self.client.unclaim_task(task_id)
        enriched["status"] = "open"
        enriched.pop("assignee", None)
        self.audit.record(
            principal,
            action="workflow.task.unclaimed",
            resource_type="workflow_task",
            resource_id=task_id,
            outcome="success",
            profiles=profiles,
            rationale="release workflow task claim",
            correlation_id=correlation_id,
            metadata={
                "taskId": task_id,
                "processInstanceId": enriched.get("processInstanceId"),
                "deploymentId": enriched.get("deploymentId"),
            },
        )
        return enriched

    # ------------------------------------------------------------------
    # External tasks (deployer worker)
    # ------------------------------------------------------------------
    def process_external_tasks(
        self,
        *,
        worker_principal: Principal,
        executed_as: Principal,
        topic: str,
        worker_id: str,
        handler: Callable[[dict[str, Any]], Mapping[str, Any] | None],
        max_tasks: int = 1,
        correlation_id: str | None = None,
    ) -> list[dict[str, Any]]:
        jobs = self.client.fetch_lock_external_tasks(
            topic, worker_id, max_tasks=max_tasks
        )
        profiles = self._profiles(worker_principal)
        results: list[dict[str, Any]] = []
        for job in jobs:
            instance = self.repository.get_workflow_instance(
                job["processInstanceId"]
            )
            deployment_id = instance.get("deploymentId") if instance else None
            workspace_id = instance.get("workspaceId") if instance else None
            context = {
                **job,
                "deploymentId": deployment_id,
                "workspaceId": workspace_id,
            }
            try:
                outcome = handler(context) or {}
                variables = (
                    dict(outcome)
                    if isinstance(outcome, Mapping)
                    else {"result": outcome}
                )
                self.client.complete_external_task(
                    job["externalTaskId"], worker_id, variables
                )
            except Exception as exc:
                try:
                    self.client.fail_external_task(
                        job["externalTaskId"],
                        worker_id,
                        str(exc),
                        retries=2,
                        retry_timeout="PT1M",
                    )
                except Exception:  # noqa: BLE001 - preserve handler failure
                    pass
                self.audit.record(
                    worker_principal,
                    action="workflow.external_task.failed",
                    resource_type="external_task",
                    resource_id=job["externalTaskId"],
                    outcome="failed",
                    executed_as=executed_as,
                    profiles=profiles,
                    rationale=f"external task topic {topic}",
                    correlation_id=correlation_id,
                    metadata={
                        "topic": topic,
                        "elementId": job.get("elementId"),
                        "processInstanceId": job.get("processInstanceId"),
                        "processDefinitionKey": job.get("processDefinitionKey"),
                        "processDefinitionVersion": job.get(
                            "processDefinitionVersion"
                        ),
                        "deploymentId": deployment_id,
                        "workspaceId": workspace_id,
                        "error": str(exc),
                    },
                )
                results.append(
                    {
                        "externalTaskId": job["externalTaskId"],
                        "status": "failed",
                        "error": str(exc),
                        "processInstanceId": job.get("processInstanceId"),
                        "deploymentId": deployment_id,
                    }
                )
                continue
            deployment_status: str | None = None
            if deployment_id:
                if isinstance(outcome, Mapping) and outcome.get(
                    "deploymentStatus"
                ) in ("applied", "rolled_back", "failed"):
                    deployment_status = str(outcome["deploymentStatus"])
                elif isinstance(outcome, Mapping) and outcome.get("applied") is False:
                    deployment_status = "failed"
                else:
                    deployment_status = "applied"
                self.repository.update_deployment(
                    deployment_id,
                    status=deployment_status,
                    summary=f"external task {topic} completed",
                )
            self.audit.record(
                worker_principal,
                action="workflow.external_task.completed",
                resource_type="external_task",
                resource_id=job["externalTaskId"],
                outcome="success",
                executed_as=executed_as,
                profiles=profiles,
                rationale=f"external task topic {topic}",
                correlation_id=correlation_id,
                metadata={
                    "topic": topic,
                    "elementId": job.get("elementId"),
                    "processInstanceId": job.get("processInstanceId"),
                    "processDefinitionKey": job.get("processDefinitionKey"),
                    "processDefinitionVersion": job.get(
                        "processDefinitionVersion"
                    ),
                    "deploymentId": deployment_id,
                    "workspaceId": workspace_id,
                    "deploymentStatus": deployment_status,
                },
            )
            update_instance = getattr(
                self.repository, "update_workflow_instance", None
            )
            if callable(update_instance):
                try:
                    update_instance(
                        str(job.get("processInstanceId", "")),
                        status="completed",
                    )
                except NotFoundError:
                    pass
            results.append(
                {
                    "externalTaskId": job["externalTaskId"],
                    "status": "completed",
                    "processInstanceId": job.get("processInstanceId"),
                    "deploymentId": deployment_id,
                    "deploymentStatus": deployment_status,
                }
            )
        return results
