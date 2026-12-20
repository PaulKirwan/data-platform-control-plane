from __future__ import annotations

from control_plane.core.bootstrap import ensure_bundled_workflows
from control_plane.core.errors import ServiceUnavailableError
from control_plane.identity.oidc import Principal


def bootstrap_principal() -> Principal:
    return Principal(
        subject="control-plane-bootstrap",
        kind="service_principal",
        display_name="control-plane-bootstrap",
        groups=frozenset({"platform-approvers"}),
        audiences=frozenset({"control-plane"}),
    )


class ExistingDefinitionRepo:
    def __init__(self, keys: set[str]) -> None:
        self.rows = [{"processKey": key} for key in sorted(keys)]

    def list_workflow_definitions(self):
        return list(self.rows)


class FakeWorkflowService:
    def __init__(self, *, failures: dict[str, int] | None = None) -> None:
        self.calls: list[dict] = []
        self.failures = dict(failures or {})

    def deploy_definition(self, principal, *, process_key, resource_name, bpmn_xml, correlation_id=None):
        self.calls.append(
            {
                "principal": principal,
                "processKey": process_key,
                "resourceName": resource_name,
                "correlationId": correlation_id,
                "xmlLength": len(bpmn_xml),
            }
        )
        remaining = self.failures.get(process_key, 0)
        if remaining > 0:
            self.failures[process_key] = remaining - 1
            raise ServiceUnavailableError("workflow engine unavailable", code="workflow_unavailable")
        return {"processKey": process_key, "version": 1}


def test_ensure_bundled_workflows_skips_existing_retries_transient_and_deploys_missing():
    repo = ExistingDefinitionRepo({"asset-lifecycle"})
    service = FakeWorkflowService(failures={"deployment-approval": 1})
    sleeps: list[float] = []
    results = ensure_bundled_workflows(
        repo,
        service,
        bootstrap_principal(),
        retries=2,
        sleeper=sleeps.append,
        retry_delay=0.25,
    )
    assert [item["processKey"] for item in results] == ["deployment-approval"]
    assert [call["processKey"] for call in service.calls] == [
        "deployment-approval",
        "deployment-approval",
    ]
    assert sleeps == [0.25]
    assert all(call["principal"].kind == "service_principal" for call in service.calls)
    assert all(call["resourceName"].endswith(".bpmn20.xml") for call in service.calls)


def test_ensure_bundled_workflows_fails_after_retry_budget():
    repo = ExistingDefinitionRepo(set())
    service = FakeWorkflowService(failures={"asset-lifecycle": 3})
    sleeps: list[float] = []
    try:
        ensure_bundled_workflows(
            repo,
            service,
            bootstrap_principal(),
            retries=1,
            sleeper=sleeps.append,
            retry_delay=0.1,
        )
    except ServiceUnavailableError as exc:
        assert exc.code == "workflow_unavailable"
    else:  # pragma: no cover - test must fail if outage is not raised
        raise AssertionError("expected workflow unavailable error")
    assert len(sleeps) == 1


def test_ensure_bundled_workflows_noop_when_all_elsewhere_defined():
    repo = ExistingDefinitionRepo({"deployment-approval", "asset-lifecycle"})
    service = FakeWorkflowService()
    assert ensure_bundled_workflows(repo, service, bootstrap_principal()) == []
    assert service.calls == []
