"""Governed pipeline ingestion run triggers through Dagster.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-DEPLOYAPI
# @arch-rel: REL-API-DATAPLATFORM-02

Pipeline assets declare a Dagster job. This client discovers the registered
job in Dagster's GraphQL repository surface and launches it; failures are
redacted and never include configuration values or credentials. The API stores
a durable ingestion-run record with initiator and rationale for audit.
"""
from __future__ import annotations

from typing import Any, Mapping, Protocol

import httpx

from ...core.errors import DomainError, ServiceUnavailableError

_REPOSITORIES_QUERY = """
query ControlPlaneIngestionJobs {
  repositoriesOrError {
    __typename
    ... on RepositoryConnection {
      nodes {
        name
        location { name }
        jobs { name }
      }
    }
    ... on PythonError { message }
  }
}
"""

_RUN_STATUS_QUERY = """
query ControlPlaneRunStatus($runId: ID!) {
  runOrError(runId: $runId) {
    __typename
    ... on Run { runId status }
    ... on RunNotFoundError { message }
  }
}
"""

_RUN_STATUS_MAP = {
    "SUCCESS": "success",
    "FAILURE": "failed",
    "CANCELED": "failed",
    "CANCELING": "running",
    "STARTED": "running",
    "STARTING": "running",
    "QUEUED": "triggered",
    "NOT_STARTED": "triggered",
}

_LAUNCH_QUERY = """
mutation ControlPlaneLaunchRun($executionParams: ExecutionParams!) {
  launchRun(executionParams: $executionParams) {
    __typename
    ... on LaunchRunSuccess { run { runId } }
    ... on PythonError { message }
    ... on PipelineNotFoundError { message }
    ... on InvalidSubsetError { message }
    ... on RunConfigValidationInvalid { errors { message } }
  }
}
"""


class IngestionRunner(Protocol):
    def trigger(self, job: str) -> str: ...
    def run_status(self, run_id: str) -> str | None: ...


class HttpDagsterIngestionRunner:
    def __init__(
        self,
        *,
        base_url: str,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        if not base_url:
            raise ValueError("Dagster GraphQL URL is required")
        self.base_url = base_url.rstrip("/")
        self.transport = transport
        self.timeout = timeout

    def _graphql(self, query: str, variables: Mapping[str, Any] | None = None) -> Mapping[str, Any]:
        try:
            with httpx.Client(transport=self.transport, timeout=self.timeout) as client:
                response = client.post(
                    self.base_url,
                    json={"query": query, "variables": dict(variables or {})},
                    headers={"Accept": "application/json"},
                )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "pipeline orchestration unavailable", code="ingestion_unavailable"
            ) from exc
        if response.status_code >= 500:
            raise ServiceUnavailableError(
                "pipeline orchestration unavailable", code="ingestion_unavailable"
            )
        if response.status_code >= 400:
            raise DomainError(
                502,
                "ingestion_trigger_failed",
                "pipeline orchestration returned an error",
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise DomainError(
                502,
                "ingestion_trigger_failed",
                "pipeline orchestration returned invalid JSON",
            ) from exc
        if not isinstance(payload, Mapping):
            raise DomainError(
                502,
                "ingestion_trigger_failed",
                "pipeline orchestration returned invalid response",
            )
        if payload.get("errors"):
            raise DomainError(
                502,
                "ingestion_trigger_failed",
                "pipeline orchestration returned GraphQL errors",
            )
        data = payload.get("data")
        if not isinstance(data, Mapping):
            raise DomainError(
                502,
                "ingestion_trigger_failed",
                "pipeline orchestration returned no data",
            )
        return data

    def _find_job(self, job: str) -> tuple[str, str]:
        data = self._graphql(_REPOSITORIES_QUERY)
        repositories = data.get("repositoriesOrError")
        if not isinstance(repositories, Mapping):
            raise DomainError(
                502,
                "ingestion_trigger_failed",
                "pipeline orchestration returned no repositories",
            )
        nodes = repositories.get("nodes")
        if not isinstance(nodes, list):
            raise DomainError(
                502,
                "ingestion_trigger_failed",
                "pipeline orchestration returned no repository nodes",
            )
        for node in nodes:
            if not isinstance(node, Mapping):
                continue
            jobs = node.get("jobs")
            if not isinstance(jobs, list):
                continue
            if any(isinstance(item, Mapping) and item.get("name") == job for item in jobs):
                location = node.get("location")
                location_name = (
                    location.get("name") if isinstance(location, Mapping) else None
                )
                repository_name = node.get("name")
                if (
                    isinstance(location_name, str)
                    and location_name
                    and isinstance(repository_name, str)
                    and repository_name
                ):
                    return location_name, repository_name
        raise DomainError(
            422,
            "pipeline_job_not_found",
            f"Dagster job {job!r} is not registered",
        )

    def trigger(self, job: str) -> str:
        if not isinstance(job, str) or not job.strip():
            raise DomainError(422, "pipeline_job_not_found", "pipeline job is not configured")
        location_name, repository_name = self._find_job(job.strip())
        data = self._graphql(
            _LAUNCH_QUERY,
            {
                "executionParams": {
                    "selector": {
                        "repositoryLocationName": location_name,
                        "repositoryName": repository_name,
                        "pipelineName": job.strip(),
                    }
                }
            },
        )
        result = data.get("launchRun")
        if not isinstance(result, Mapping):
            raise DomainError(
                502,
                "ingestion_trigger_failed",
                "pipeline orchestration returned no launch result",
            )
        if result.get("__typename") != "LaunchRunSuccess":
            raise DomainError(
                502,
                "ingestion_trigger_failed",
                "pipeline orchestration rejected the run request",
            )
        run = result.get("run")
        run_id = run.get("runId") if isinstance(run, Mapping) else None
        if not isinstance(run_id, str) or not run_id:
            raise DomainError(
                502,
                "ingestion_trigger_failed",
                "pipeline orchestration returned no run id",
            )
        return run_id

    def run_status(self, run_id: str) -> str | None:
        """Look up and normalize a Dagster run status (fail-open for history reads)."""
        if not isinstance(run_id, str) or not run_id.strip():
            return None
        try:
            data = self._graphql(_RUN_STATUS_QUERY, {"runId": run_id.strip()})
        except Exception:  # noqa: BLE001 - history reads stay available when Dagster is down
            return None
        result = data.get("runOrError")
        if not isinstance(result, Mapping) or result.get("__typename") != "Run":
            return None
        raw = result.get("status")
        if not isinstance(raw, str):
            return None
        return _RUN_STATUS_MAP.get(raw.upper())
