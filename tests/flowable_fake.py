"""Stateful Flowable REST stub for adapter and workflow-service tests."""
from __future__ import annotations

import json
import re
from typing import Any

import httpx

FLOWABLE_NS_SUFFIXES = (
    "}candidateGroups",
    "}topic",
)


def _local(tag: str) -> str:
    return tag.split("}")[-1]


def _parse_bpmn(xml_text: str) -> dict[str, Any]:
    import xml.etree.ElementTree as ET

    root = ET.fromstring(xml_text)
    process = None
    for element in root.iter():
        if _local(element.tag) == "process":
            process = element
            break
    if process is None:
        raise ValueError("no process in BPMN")
    key = process.attrib.get("id", "")
    tasks = []
    service_tasks = []
    for element in process.iter():
        tag = _local(element.tag)
        if tag == "userTask":
            groups = ""
            for attr_name, attr_value in element.attrib.items():
                if attr_name.endswith("candidateGroups") or attr_name == "candidateGroups":
                    groups = attr_value
            tasks.append(
                {
                    "id": element.attrib.get("id", ""),
                    "name": element.attrib.get("name", ""),
                    "candidateGroups": [
                        item.strip() for item in groups.split(",") if item.strip()
                    ],
                }
            )
        elif tag == "serviceTask":
            topic = ""
            for attr_name, attr_value in element.attrib.items():
                if attr_name.endswith("topic") or attr_name == "topic":
                    topic = attr_value
            service_tasks.append(
                {
                    "id": element.attrib.get("id", ""),
                    "name": element.attrib.get("name", ""),
                    "topic": topic,
                }
            )
    return {
        "key": key,
        "name": process.attrib.get("name", key),
        "tasks": tasks,
        "serviceTasks": service_tasks,
    }


class FlowableFake:
    def __init__(self) -> None:
        self.definitions: dict[str, list[dict[str, Any]]] = {}
        self.processes: dict[str, dict[str, Any]] = {}
        self.tasks: dict[str, dict[str, Any]] = {}
        self.jobs: dict[str, dict[str, Any]] = {}
        self.requests: list[dict[str, Any]] = []
        self.down = False
        self.timeout = False
        self._process_seq = 0
        self._task_seq = 0
        self._job_seq = 0
        self._deployment_seq = 0

    # ------------------------------------------------------------------
    def _record(self, request: httpx.Request, body: Any = None) -> None:
        self.requests.append(
            {
                "method": request.method,
                "path": request.url.path,
                "query": dict(request.url.params),
                "body": body,
            }
        )

    def _response(
        self, request: httpx.Request, status: int, payload: Any = None
    ) -> httpx.Response:
        if status == 204:
            return httpx.Response(204, request=request)
        return httpx.Response(status, json=payload, request=request)

    def _json_body(self, request: httpx.Request) -> Any:
        if not request.content:
            return {}
        try:
            return json.loads(request.content.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}

    @staticmethod
    def _task_json(task: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": task["id"],
            "name": task["name"],
            "assignee": task.get("assignee"),
            "taskDefinitionKey": task["taskDefinitionKey"],
            "processInstanceId": task["processInstanceId"],
            "processDefinitionId": task["processDefinitionId"],
            "createTime": "2026-12-19T12:00:00Z",
            "status": task["status"],
        }

    def _process_json(self, process: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": process["id"],
            "businessKey": process["businessKey"],
            "processDefinitionId": process["processDefinitionId"],
            "processDefinitionKey": process["key"],
            "processDefinitionVersion": process["version"],
            "suspended": False,
            "ended": process["ended"],
            "status": process["status"],
        }

    # ------------------------------------------------------------------
    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method
        body_any: Any = None
        if request.content and "application/json" in request.headers.get(
            "content-type", ""
        ):
            body_any = self._json_body(request)
        self._record(request, body_any)
        if self.timeout:
            raise httpx.ReadTimeout("flowable timeout", request=request)
        if self.down:
            return self._response(
                request, 503, {"message": "flowable engine unavailable"}
            )

        # Management ----------------------------------------------------
        if method == "GET" and path.endswith("/management/engine"):
            return self._response(
                request,
                200,
                {"id": "engine", "name": "flowable", "version": "8.0.0"},
            )

        # Process API ---------------------------------------------------
        if method == "POST" and path.endswith("/repository/deployments"):
            return self._deploy(request)

        if method == "GET" and path.endswith("/repository/process-definitions"):
            key = request.url.params.get("key", "")
            entries = self.definitions.get(key, [])
            data = [
                {
                    "id": f"{item['key']}:{item['version']}:1",
                    "key": item["key"],
                    "name": item["name"],
                    "version": item["version"],
                    "deploymentId": item["deploymentId"],
                    "resourceName": item["resourceName"],
                }
                for item in sorted(entries, key=lambda x: x["version"], reverse=True)
            ]
            return self._response(
                request, 200, {"data": data, "total": len(data)}
            )

        if method == "POST" and path.endswith("/runtime/process-instances"):
            return self._start(request, body_any or {})

        match = re.search(r"/runtime/process-instances/([^/]+)$", path)
        if method == "GET" and match:
            process = self.processes.get(match.group(1))
            if process is None:
                return self._response(request, 404, {"message": "not found"})
            return self._response(request, 200, self._process_json(process))

        if method == "GET" and path.endswith("/runtime/tasks"):
            process_id = request.url.params.get("processInstanceId")
            assignee = request.url.params.get("assignee")
            tasks = []
            for task in self.tasks.values():
                if task["status"] == "completed":
                    continue
                if process_id and task["processInstanceId"] != process_id:
                    continue
                if assignee and task.get("assignee") != assignee:
                    continue
                tasks.append(self._task_json(task))
            return self._response(
                request, 200, {"data": tasks, "total": len(tasks)}
            )

        match = re.search(r"/runtime/tasks/([^/]+)/identitylinks$", path)
        if method == "GET" and match:
            task = self.tasks.get(match.group(1))
            if task is None:
                return self._response(request, 404, {"message": "not found"})
            return self._response(
                request,
                200,
                [
                    {"type": "candidate", "group": group, "user": None}
                    for group in task.get("candidateGroups", [])
                ],
            )

        match = re.search(r"/runtime/tasks/([^/]+)$", path)
        if method == "POST" and match:
            return self._task_action(request, match.group(1), body_any or {})
        if method == "PUT" and match:
            task = self.tasks.get(match.group(1))
            if task is None:
                return self._response(request, 404, {"message": "not found"})
            payload = body_any or {}
            if "assignee" in payload:
                task["assignee"] = payload.get("assignee")
                task["status"] = "claimed" if task["assignee"] else "open"
            return self._response(request, 200, self._task_json(task))

        # External worker API ------------------------------------------
        if method == "POST" and path.endswith("/acquire/jobs"):
            return self._acquire(request, body_any or {})

        match = re.search(r"/acquire/jobs/([^/]+)/complete$", path)
        if method == "POST" and match:
            return self._complete_job(request, match.group(1), body_any or {})

        match = re.search(r"/acquire/jobs/([^/]+)/fail$", path)
        if method == "POST" and match:
            job = self.jobs.get(match.group(1))
            if job is None:
                return self._response(request, 404, {"message": "not found"})
            job["failed"] = True
            job["lockedBy"] = None
            return self._response(request, 204)

        return self._response(
            request, 404, {"message": f"unhandled fake route {method} {path}"}
        )

    def _deploy(self, request: httpx.Request) -> httpx.Response:
        text = request.content.decode("utf-8", errors="replace")
        xml_match = re.search(r"<definitions.*</definitions>", text, re.S)
        xml_text = xml_match.group(0) if xml_match else text
        parsed = _parse_bpmn(xml_text)
        key = parsed["key"]
        version = len(self.definitions.get(key, [])) + 1
        self._deployment_seq += 1
        deployment_id = f"flow-deploy-{self._deployment_seq}"
        parsed["version"] = version
        parsed["deploymentId"] = deployment_id
        parsed["resourceName"] = f"{key}.bpmn20.xml"
        self.definitions.setdefault(key, []).append(parsed)
        return self._response(
            request,
            201,
            {"id": deployment_id, "name": parsed["name"]},
        )

    def _start(
        self, request: httpx.Request, body: dict[str, Any]
    ) -> httpx.Response:
        key = body.get("processDefinitionKey", "")
        entries = self.definitions.get(key, [])
        if not entries:
            return self._response(
                request, 400, {"message": "no process definition"}
            )
        definition = sorted(entries, key=lambda item: item["version"])[-1]
        self._process_seq += 1
        process_id = f"proc-{self._process_seq}"
        variables = {
            item.get("name"): item.get("value")
            for item in body.get("variables") or []
            if isinstance(item, dict)
        }
        process = {
            "id": process_id,
            "key": key,
            "version": definition["version"],
            "businessKey": body.get("businessKey", ""),
            "processDefinitionId": f"{key}:{definition['version']}:1",
            "variables": variables,
            "status": "running",
            "ended": False,
            "taskIds": [],
            "jobIds": [],
        }
        self.processes[process_id] = process
        for task_def in definition.get("tasks", []):
            self._task_seq += 1
            task_id = f"task-{self._task_seq}"
            task = {
                "id": task_id,
                "name": task_def["name"],
                "taskDefinitionKey": task_def["id"],
                "processInstanceId": process_id,
                "processDefinitionId": process["processDefinitionId"],
                "candidateGroups": list(task_def.get("candidateGroups") or []),
                "assignee": None,
                "status": "open",
            }
            self.tasks[task_id] = task
            process["taskIds"].append(task_id)
        return self._response(
            request, 201, self._process_json(process)
        )

    def _task_action(
        self, request: httpx.Request, task_id: str, body: dict[str, Any]
    ) -> httpx.Response:
        task = self.tasks.get(task_id)
        if task is None:
            return self._response(request, 404, {"message": "not found"})
        action = body.get("action")
        if action == "claim":
            task["assignee"] = body.get("assignee")
            task["status"] = "claimed"
            return self._response(request, 200, self._task_json(task))
        if action == "unclaim":
            task["assignee"] = None
            task["status"] = "open"
            return self._response(request, 200, self._task_json(task))
        if action == "complete":
            if task["status"] == "completed":
                return self._response(
                    request, 409, {"message": "task already completed"}
                )
            variables = {
                item.get("name"): item.get("value")
                for item in body.get("variables") or []
                if isinstance(item, dict)
            }
            task["status"] = "completed"
            process = self.processes[task["processInstanceId"]]
            process["variables"].update(variables)
            definition = next(
                item
                for item in self.definitions[process["key"]]
                if item["version"] == process["version"]
            )
            if process["variables"].get("approved") is False:
                process["status"] = "rejected"
                process["ended"] = True
            elif process["variables"].get("approved") is True:
                service_tasks = definition.get("serviceTasks") or []
                if service_tasks:
                    service_task = service_tasks[0]
                    self._job_seq += 1
                    job_id = f"job-{self._job_seq}"
                    job = {
                        "id": job_id,
                        "processInstanceId": process["id"],
                        "processDefinitionId": process["processDefinitionId"],
                        "processDefinitionKey": process["key"],
                        "processDefinitionVersion": process["version"],
                        "elementId": service_task["id"],
                        "elementName": service_task["name"],
                        "topic": service_task["topic"],
                        "completed": False,
                        "failed": False,
                        "lockedBy": None,
                        "variables": dict(process["variables"]),
                    }
                    self.jobs[job_id] = job
                    process["jobIds"].append(job_id)
                else:
                    process["status"] = "completed"
                    process["ended"] = True
            return self._response(
                request,
                200,
                {**self._task_json(task), "status": "completed"},
            )
        return self._response(request, 400, {"message": "unsupported action"})

    def _acquire(
        self, request: httpx.Request, body: dict[str, Any]
    ) -> httpx.Response:
        topic = body.get("topic")
        worker_id = body.get("workerId")
        limit = int(body.get("numberOfTasks") or 1)
        acquired = []
        for job in self.jobs.values():
            if len(acquired) >= limit:
                break
            if job["completed"] or job["failed"]:
                continue
            if topic and job["topic"] != topic:
                continue
            if job.get("lockedBy") not in (None, worker_id):
                continue
            job["lockedBy"] = worker_id
            acquired.append(
                {
                    "id": job["id"],
                    "url": f"http://flowable.test/external-job-api/jobs/{job['id']}",
                    "correlationId": "1",
                    "processInstanceId": job["processInstanceId"],
                    "processDefinitionId": job["processDefinitionId"],
                    "processDefinitionKey": job["processDefinitionKey"],
                    "processDefinitionVersion": job["processDefinitionVersion"],
                    "elementId": job["elementId"],
                    "elementName": job["elementName"],
                    "topic": job["topic"],
                }
            )
        return self._response(request, 200, acquired)

    def _complete_job(
        self, request: httpx.Request, job_id: str, body: dict[str, Any]
    ) -> httpx.Response:
        job = self.jobs.get(job_id)
        if job is None:
            return self._response(request, 404, {"message": "not found"})
        job["completed"] = True
        job["lockedBy"] = None
        process = self.processes[job["processInstanceId"]]
        process["status"] = "completed"
        process["ended"] = True
        return self._response(request, 204)
