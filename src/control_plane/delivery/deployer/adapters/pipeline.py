# @arch-rel: REL-DEPLOYER-DATAPLATFORM-07
# @arch-rel: REL-DEPLOYER-DEPLOYER-08
"""Pipeline manifest adapter with Dagster GraphQL job validation.

# @arch-id: SYS-CONTROL-PLANE.CNT-DEPLOYER.CMP-PIPELINEADAPTER
# @arch-rel: REL-DEPLOYER-DATAPLATFORM-07, REL-DEPLOYER-DEPLOYER-08

Stores governed pipeline definitions (orchestrator, job, schedule, engine,
inputs/outputs, governance) in platform storage and validates that the target
Dagster job is registered before observe/converge succeeds. Failures fail closed
with redacted error details.
"""
from __future__ import annotations

from typing import Any, Mapping

import httpx

from ....core.errors import DomainError, ServiceUnavailableError, ValidationError
from ..planner import desired_pipeline_state
from .storage import SupabaseBucketAdapter

_JOBS_QUERY = """
query ControlPlanePipelineJobs {
  repositoriesOrError {
    ... on RepositoryConnection {
      nodes {
        jobs { name }
      }
    }
    ... on PythonError { message }
  }
}
"""


class PipelineAdapter(SupabaseBucketAdapter):
    adapter_name = "supabase_dagster_pipeline"

    def __init__(
        self,
        *,
        supabase_url: str,
        service_role_key: str,
        anon_key: str = "",
        dagster_graphql_url: str = "",
        supabase_transport: httpx.BaseTransport | None = None,
        dagster_transport: httpx.BaseTransport | None = None,
        timeout: float = 10.0,
    ) -> None:
        super().__init__(
            supabase_url=supabase_url,
            service_role_key=service_role_key,
            anon_key=anon_key,
            transport=supabase_transport,
            timeout=timeout,
        )
        if not dagster_graphql_url:
            raise ValueError("Dagster GraphQL URL is required")
        self.dagster_graphql_url = dagster_graphql_url
        self.dagster_transport = dagster_transport
        self.timeout = timeout

    def desired_state(self, asset: Mapping[str, Any]) -> dict[str, Any]:
        return desired_pipeline_state(asset)

    def _validate_dagster_job(self, job: str) -> None:
        try:
            with httpx.Client(
                transport=self.dagster_transport, timeout=self.timeout
            ) as client:
                response = client.post(
                    self.dagster_graphql_url,
                    json={"query": _JOBS_QUERY, "variables": {}},
                    headers={"Accept": "application/json"},
                )
        except httpx.HTTPError as exc:
            raise ServiceUnavailableError(
                "pipeline adapter unavailable", code="adapter_unavailable"
            ) from exc
        if response.status_code >= 500:
            raise ServiceUnavailableError(
                "pipeline adapter unavailable", code="adapter_unavailable"
            )
        if response.status_code >= 400:
            raise DomainError(
                502,
                "adapter_error",
                f"pipeline adapter Dagster returned HTTP {response.status_code}",
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise DomainError(
                502, "adapter_error", "pipeline adapter Dagster returned invalid JSON"
            ) from exc
        if isinstance(payload, Mapping) and payload.get("errors"):
            raise DomainError(
                502,
                "adapter_error",
                "pipeline adapter Dagster returned GraphQL errors",
            )
        repositories = (
            (payload.get("data") or {}).get("repositoriesOrError")
            if isinstance(payload, Mapping)
            else None
        )
        nodes = (
            repositories.get("nodes")
            if isinstance(repositories, Mapping)
            else None
        )
        jobs = {
            str(item.get("name"))
            for node in (nodes or [])
            if isinstance(node, Mapping)
            for item in (node.get("jobs") or [])
            if isinstance(item, Mapping) and item.get("name")
        }
        if job not in jobs:
            raise DomainError(
                422,
                "pipeline_job_not_found",
                f"pipeline adapter Dagster job {job!r} is not registered",
            )

    def observe(
        self,
        asset: Mapping[str, Any],
        *,
        token: str,
        principal_aliases: Mapping[str, str] | None = None,  # noqa: ARG002
    ) -> dict[str, Any] | None:
        if not token:
            raise ValidationError("storage adapter token is required")
        desired = self.desired_state(asset)
        job = str(desired["object"]["content"]["job"])
        self._validate_dagster_job(job)
        return self._observe_state(desired)

    def converge(
        self,
        desired_state: Mapping[str, Any] | None,
        observed_state: Mapping[str, Any] | None,
        *,
        token: str,
        principal_aliases: Mapping[str, str] | None = None,
    ) -> dict[str, Any] | None:
        if desired_state is not None:
            job = str(desired_state["object"]["content"]["job"])
            self._validate_dagster_job(job)
        return super().converge(
            desired_state,
            observed_state,
            token=token,
            principal_aliases=principal_aliases,
        )
