from __future__ import annotations

from control_plane.deployer.worker import run_once
from control_plane.identity.oidc import Principal


class FakeEngine:
    def __init__(self) -> None:
        self.runs = 0
        self.handler_called = False

    def run_next_job(self, *, worker_principal, worker_id):
        self.runs += 1
        return None if self.runs > 1 else {"status": "planned"}

    def external_task_handler(self, *, worker_principal, worker_id):
        engine = self

        def handler(job):
            engine.handler_called = True
            return {"applied": True}

        return handler


class FakeWorkflow:
    def __init__(self) -> None:
        self.calls = 0

    def process_external_tasks(self, **kwargs):
        self.calls += 1
        kwargs["handler"]({"deploymentId": "dep-1"})
        return [{"status": "completed"}] if self.calls == 1 else []


def test_worker_run_once_drains_jobs_and_external_tasks():
    engine = FakeEngine()
    workflow = FakeWorkflow()
    principal = Principal(
        subject="deployer-worker",
        kind="service_principal",
        display_name="deployer-worker",
        groups=frozenset({"product-deployers"}),
        audiences=frozenset({"control-plane"}),
    )
    result = run_once(engine, workflow, principal, "worker-1")
    assert result == {"jobs": 1, "externalTasks": 1}
    assert engine.handler_called is True
