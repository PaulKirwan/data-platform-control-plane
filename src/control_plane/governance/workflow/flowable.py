"""Narrow Flowable Open Source 8.0.0 REST adapter.

# @arch-id: SYS-CONTROL-PLANE.CNT-WORKFLOW
# @arch-id: SYS-CONTROL-PLANE.CNT-WORKFLOW.CMP-ENGINE
# @arch-rel: REL-API-WORKFLOW-01
# @arch-rel: REL-WORKFLOW-DB-01

The control plane talks to Flowable through the process API
(``/process-api``) for deployments, process instances, human tasks and through
the external worker job API (``/external-job-api``) for deployer external
tasks. The browser never calls Flowable directly. Engine outages and client
errors fail closed with structured domain errors and never expose credentials.
"""
from __future__ import annotations

from typing import Any, Mapping

import httpx

from ...core.errors import DomainError, NotFoundError, ServiceUnavailableError


class WorkflowOperationError(DomainError):
    def __init__(self, detail: str) -> None:
        super().__init__(502, "workflow_error", detail)


class FlowableClient:
    def __init__(
        self,
        *,
        process_api_url: str,
        external_api_url: str,
        username: str = "",
        password: str = "",
        transport: httpx.BaseTransport | None = None,
        timeout: float = 5.0,
    ) -> None:
        if not process_api_url or not external_api_url:
            raise ValueError("Flowable process and external API URLs are required")
        auth = (username, password) if (username or password) else None
        self.timeout = timeout
        self._process = httpx.Client(
            base_url=process_api_url.rstrip("/"),
            auth=auth,
            timeout=timeout,
            transport=transport,
        )
        self._external = httpx.Client(
            base_url=external_api_url.rstrip("/"),
            auth=auth,
            timeout=timeout,
            transport=transport,
        )

    def close(self) -> None:
        self._process.close()
        self._external.close()

    # ------------------------------------------------------------------
    # Low-level helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _variables(values: Mapping[str, Any] | None) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for name, value in (values or {}).items():
            if value is None:
                continue
            if isinstance(value, bool):
                var_type = "boolean"
            elif isinstance(value, int):
                var_type = "integer"
            elif isinstance(value, float):
                var_type = "double"
            else:
                var_type = "string"
            result.append(
                {"name": str(name), "type": var_type, "value": value}
            )
        return result

    def _request(
        self,
        client: httpx.Client,
        method: str,
        path: str,
        **kwargs: Any,
    ) -> httpx.Response:
        try:
            response = client.request(
                method, path, timeout=self.timeout, **kwargs
            )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "workflow engine unavailable", code="workflow_unavailable"
            ) from exc
        if response.status_code >= 500:
            raise ServiceUnavailableError(
                "workflow engine unavailable", code="workflow_unavailable"
            )
        if response.status_code in (401, 403):
            raise ServiceUnavailableError(
                "workflow engine rejected control-plane credentials",
                code="workflow_unavailable",
            )
        if response.status_code == 404:
            raise NotFoundError("workflow resource not found")
        if response.status_code >= 400:
            raise WorkflowOperationError(
                f"workflow engine returned HTTP {response.status_code}"
            )
        return response

    @staticmethod
    def _payload(response: httpx.Response) -> Any:
        if response.status_code == 204 or not response.content:
            return {}
        try:
            return response.json()
        except ValueError as exc:
            raise WorkflowOperationError(
                "workflow engine returned invalid JSON"
            ) from exc

    @staticmethod
    def _parse_process_definition(
        *,
        key: str | None,
        process_definition_id: Any,
        explicit_version: Any = None,
        fallback_key: str | None = None,
    ) -> tuple[str, int]:
        definition_key = key or fallback_key
        version: int | None = None
        if isinstance(explicit_version, bool):
            explicit_version = None
        if isinstance(explicit_version, int):
            version = explicit_version
        elif isinstance(explicit_version, str) and explicit_version.isdigit():
            version = int(explicit_version)
        if isinstance(process_definition_id, str) and ":" in process_definition_id:
            parts = process_definition_id.split(":")
            if not definition_key and parts[0]:
                definition_key = parts[0]
            if version is None and len(parts) >= 2 and parts[1].isdigit():
                version = int(parts[1])
        if not definition_key or version is None:
            raise WorkflowOperationError(
                "workflow engine response is missing process definition key/version"
            )
        return str(definition_key), int(version)

    def ping(self) -> bool:
        try:
            response = self._process.get(
                "/management/engine", timeout=self.timeout
            )
        except httpx.HTTPError:
            return False
        return 200 <= response.status_code < 300

    # ------------------------------------------------------------------
    # Definitions and process instances
    # ------------------------------------------------------------------
    def deploy_definition(
        self, process_definition_key: str, resource_name: str, bpmn_xml: str
    ) -> dict[str, Any]:
        response = self._request(
            self._process,
            "POST",
            "/repository/deployments",
            data={"deploymentName": process_definition_key},
            files={
                "file": (
                    resource_name,
                    bpmn_xml.encode("utf-8"),
                    "application/xml",
                )
            },
        )
        deployed = self._payload(response)
        deployment_id = deployed.get("id") if isinstance(deployed, dict) else None
        if not deployment_id:
            raise WorkflowOperationError(
                "workflow engine response is missing deployment id"
            )
        definitions = self._request(
            self._process,
            "GET",
            "/repository/process-definitions",
            params={"key": process_definition_key, "latest": "true"},
        )
        payload = self._payload(definitions)
        entries = (
            payload.get("data")
            if isinstance(payload, dict)
            else payload
        )
        if not isinstance(entries, list) or not entries:
            raise WorkflowOperationError(
                "deployed process definition was not found in the engine"
            )
        matching = [
            item
            for item in entries
            if isinstance(item, dict)
            and item.get("key") in (None, process_definition_key)
        ]
        if not matching:
            matching = [item for item in entries if isinstance(item, dict)]
        if not matching:
            raise WorkflowOperationError("invalid process definition response")
        latest = max(
            matching,
            key=lambda item: int(item.get("version", 0) or 0),
        )
        version = latest.get("version")
        if not isinstance(version, int) or version < 1:
            raise WorkflowOperationError(
                "process definition response is missing version"
            )
        return {
            "deploymentId": str(deployment_id),
            "processDefinitionKey": process_definition_key,
            "processDefinitionVersion": version,
            "resourceName": resource_name,
        }

    def start_process(
        self,
        process_definition_key: str,
        *,
        business_key: str,
        variables: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        response = self._request(
            self._process,
            "POST",
            "/runtime/process-instances",
            json={
                "processDefinitionKey": process_definition_key,
                "businessKey": business_key,
                "returnVariables": True,
                "variables": self._variables(variables),
            },
        )
        payload = self._payload(response)
        if not isinstance(payload, dict) or not payload.get("id"):
            raise WorkflowOperationError(
                "workflow engine response is missing process instance id"
            )
        key, version = self._parse_process_definition(
            key=payload.get("processDefinitionKey") or process_definition_key,
            process_definition_id=payload.get("processDefinitionId"),
            explicit_version=payload.get("processDefinitionVersion"),
        )
        return {
            "processInstanceId": str(payload["id"]),
            "businessKey": payload.get("businessKey", business_key),
            "processDefinitionKey": key,
            "processDefinitionVersion": version,
            "status": "completed" if payload.get("ended") else "running",
        }

    def get_process_instance(self, process_instance_id: str) -> dict[str, Any]:
        response = self._request(
            self._process,
            "GET",
            f"/runtime/process-instances/{process_instance_id}",
        )
        payload = self._payload(response)
        if not isinstance(payload, dict) or not payload.get("id"):
            raise WorkflowOperationError(
                "workflow engine response is missing process instance id"
            )
        key, version = self._parse_process_definition(
            key=payload.get("processDefinitionKey"),
            process_definition_id=payload.get("processDefinitionId"),
            explicit_version=payload.get("processDefinitionVersion"),
        )
        ended = bool(payload.get("ended"))
        status = payload.get("status") or (
            "completed" if ended else "running"
        )
        return {
            "processInstanceId": str(payload["id"]),
            "businessKey": payload.get("businessKey"),
            "processDefinitionKey": key,
            "processDefinitionVersion": version,
            "status": status,
            "ended": ended,
        }

    # ------------------------------------------------------------------
    # Human tasks
    # ------------------------------------------------------------------
    def _identity_groups(self, task_id: str) -> list[str]:
        response = self._request(
            self._process,
            "GET",
            f"/runtime/tasks/{task_id}/identitylinks",
        )
        payload = self._payload(response)
        links = (
            payload.get("data") if isinstance(payload, dict) else payload
        )
        if not isinstance(links, list):
            return []
        groups: list[str] = []
        for link in links:
            if not isinstance(link, dict):
                continue
            if link.get("type") not in (None, "candidate"):
                continue
            group = link.get("groupId") or link.get("group")
            if isinstance(group, str) and group and group not in groups:
                groups.append(group)
        return groups

    def _normalize_task(self, item: Mapping[str, Any]) -> dict[str, Any]:
        task_id = item.get("id")
        if not task_id:
            raise WorkflowOperationError(
                "workflow engine task response is missing id"
            )
        key, version = self._parse_process_definition(
            key=item.get("processDefinitionKey"),
            process_definition_id=item.get("processDefinitionId"),
            explicit_version=item.get("processDefinitionVersion"),
        )
        raw_groups = item.get("candidateProfiles", item.get("candidateGroups"))
        if raw_groups is None:
            groups = self._identity_groups(str(task_id))
        elif isinstance(raw_groups, str):
            groups = [
                part.strip() for part in raw_groups.split(",") if part.strip()
            ]
        elif isinstance(raw_groups, list):
            groups = [str(part) for part in raw_groups if str(part)]
        else:
            groups = []
        status = item.get("status")
        if status not in ("open", "claimed", "completed"):
            status = "claimed" if item.get("assignee") else "open"
        if item.get("completed") is True:
            status = "completed"
        task: dict[str, Any] = {
            "taskId": str(task_id),
            "processInstanceId": str(item.get("processInstanceId", "")),
            "processDefinitionKey": key,
            "processDefinitionVersion": version,
            "taskDefinitionKey": str(item.get("taskDefinitionKey", "")),
            "name": str(item.get("name", "")),
            "status": status,
            "createdAt": str(item.get("createTime", "")),
            "candidateProfiles": groups,
            "rationaleRequired": bool(item.get("rationaleRequired", True)),
        }
        if item.get("assignee"):
            task["assignee"] = str(item["assignee"])
        return task

    def list_tasks(
        self,
        *,
        process_instance_id: str | None = None,
        assignee: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        if status == "completed":
            return []
        params: dict[str, Any] = {"size": 1000}
        if process_instance_id:
            params["processInstanceId"] = process_instance_id
        if assignee:
            params["assignee"] = assignee
        response = self._request(
            self._process, "GET", "/runtime/tasks", params=params
        )
        payload = self._payload(response)
        items = payload.get("data") if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            raise WorkflowOperationError("invalid workflow task list response")
        tasks = [
            self._normalize_task(item)
            for item in items
            if isinstance(item, Mapping)
        ]
        if status:
            tasks = [task for task in tasks if task["status"] == status]
        return tasks

    def complete_task(
        self,
        task_id: str,
        variables: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        response = self._request(
            self._process,
            "POST",
            f"/runtime/tasks/{task_id}",
            json={
                "action": "complete",
                "variables": self._variables(variables),
            },
        )
        payload = self._payload(response)
        task: dict[str, Any] = {
            "taskId": str(
                payload.get("id", task_id)
                if isinstance(payload, dict)
                else task_id
            ),
            "status": "completed",
        }
        if isinstance(payload, dict) and payload.get("assignee"):
            task["assignee"] = str(payload["assignee"])
        return task

    def claim_task(self, task_id: str, assignee: str) -> dict[str, Any]:
        self._request(
            self._process,
            "POST",
            f"/runtime/tasks/{task_id}",
            json={"action": "claim", "assignee": assignee},
        )
        return {"taskId": task_id, "status": "claimed", "assignee": assignee}

    def unclaim_task(self, task_id: str) -> dict[str, Any]:
        # Flowable 8.0.0 has no "unclaim" task action; clearing the assignee
        # through the task update endpoint releases the claim.
        self._request(
            self._process,
            "PUT",
            f"/runtime/tasks/{task_id}",
            json={"assignee": None},
        )
        return {"taskId": task_id, "status": "open"}

    # ------------------------------------------------------------------
    # External worker jobs
    # ------------------------------------------------------------------
    def _normalize_external_job(
        self, item: Mapping[str, Any], *, default_topic: str
    ) -> dict[str, Any]:
        job_id = item.get("id")
        if not job_id:
            raise WorkflowOperationError(
                "workflow engine external job response is missing id"
            )
        key, version = self._parse_process_definition(
            key=item.get("processDefinitionKey"),
            process_definition_id=item.get("processDefinitionId"),
            explicit_version=item.get("processDefinitionVersion"),
        )
        return {
            "externalTaskId": str(job_id),
            "processInstanceId": str(item.get("processInstanceId", "")),
            "processDefinitionKey": key,
            "processDefinitionVersion": version,
            "processDefinitionId": str(item.get("processDefinitionId", "")),
            "elementId": str(item.get("elementId", "")),
            "elementName": str(item.get("elementName", "")),
            "topic": str(item.get("topic") or default_topic),
        }

    def fetch_lock_external_tasks(
        self,
        topic: str,
        worker_id: str,
        *,
        max_tasks: int = 1,
        lock_duration: str = "PT5M",
    ) -> list[dict[str, Any]]:
        if not topic or not worker_id:
            raise ValueError("topic and worker_id are required")
        response = self._request(
            self._external,
            "POST",
            "/acquire/jobs",
            json={
                "topic": topic,
                "lockDuration": lock_duration,
                "numberOfTasks": max_tasks,
                "numberOfRetries": 5,
                "workerId": worker_id,
                "scopeType": "bpmn",
            },
        )
        payload = self._payload(response)
        items = payload.get("data") if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            raise WorkflowOperationError(
                "invalid external job acquisition response"
            )
        return [
            self._normalize_external_job(item, default_topic=topic)
            for item in items
            if isinstance(item, Mapping)
        ]

    def complete_external_task(
        self,
        external_task_id: str,
        worker_id: str,
        variables: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        self._request(
            self._external,
            "POST",
            f"/acquire/jobs/{external_task_id}/complete",
            json={
                "workerId": worker_id,
                "variables": self._variables(variables),
            },
        )
        return {"externalTaskId": external_task_id, "status": "completed"}

    def fail_external_task(
        self,
        external_task_id: str,
        worker_id: str,
        error_message: str,
        *,
        retries: int | None = None,
        retry_timeout: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "workerId": worker_id,
            "errorMessage": error_message,
        }
        if retries is not None:
            body["retries"] = retries
        if retry_timeout is not None:
            body["retryTimeout"] = retry_timeout
        self._request(
            self._external,
            "POST",
            f"/acquire/jobs/{external_task_id}/fail",
            json=body,
        )
        return {"externalTaskId": external_task_id, "status": "failed"}
