from __future__ import annotations

import httpx
import pytest

from control_plane.governance.workflow.bpmn import (
    BpmnValidationError,
    bundled_workflow_definitions,
    validate_bpmn_xml,
)
from control_plane.core.errors import DomainError, NotFoundError
from control_plane.governance.workflow.flowable import FlowableClient
from tests.flowable_fake import FlowableFake


def make_client(fake: FlowableFake) -> FlowableClient:
    return FlowableClient(
        process_api_url="http://flowable.test/process-api",
        external_api_url="http://flowable.test/external-job-api",
        username="admin",
        password="test-secret-password",
        transport=httpx.MockTransport(fake),
        timeout=1.0,
    )


def test_bundled_bpmn_definitions_cover_approval_and_lifecycle_workflows():
    definitions = bundled_workflow_definitions()
    assert set(definitions) == {"deployment-approval", "asset-lifecycle"}
    for key, definition in definitions.items():
        validate_bpmn_xml(definition["xml"], expected_process_key=key)
        assert definition["checksum"]
        assert "<userTask" in definition["xml"]
        assert 'flowable:type="external"' in definition["xml"]
        assert 'flowable:candidateGroups="approver"' in definition["xml"]
        assert "flowable:class" not in definition["xml"]
    assert definitions["deployment-approval"]["resourceName"].endswith(
        ".bpmn20.xml"
    )


@pytest.mark.parametrize(
    "xml",
    [
        '<!DOCTYPE x [<!ENTITY y "z">]><definitions/>',
        """<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL">
        <process id="p" isExecutable="true"><scriptTask id="s"/></process></definitions>""",
        """<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL"
        xmlns:flowable="http://flowable.org/bpmn">
        <process id="p" isExecutable="true">
        <serviceTask id="s" flowable:type="external"
          flowable:class="com.example.Evil" flowable:topic="t"/>
        </process></definitions>""",
        """<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL">
        <process id="p" isExecutable="false"><startEvent id="s"/></process></definitions>""",
        """<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL">
        <process id="p" isExecutable="true"><callActivity id="c"/></process></definitions>""",
    ],
)
def test_bpmn_validation_rejects_unsafe_or_unsupported_definitions(xml):
    with pytest.raises(BpmnValidationError):
        validate_bpmn_xml(xml, expected_process_key="p")


def test_flowable_client_rest_contract_deploy_start_tasks_and_external_jobs():
    fake = FlowableFake()
    client = make_client(fake)
    definition = bundled_workflow_definitions()["deployment-approval"]
    deployed = client.deploy_definition(
        "deployment-approval", definition["resourceName"], definition["xml"]
    )
    assert deployed["processDefinitionKey"] == "deployment-approval"
    assert deployed["processDefinitionVersion"] == 1
    assert deployed["deploymentId"] == "flow-deploy-1"

    started = client.start_process(
        "deployment-approval",
        business_key="dep-1",
        variables={"deploymentId": "dep-1", "requestedAction": "apply"},
    )
    assert started["processInstanceId"].startswith("proc-")
    assert started["processDefinitionKey"] == "deployment-approval"
    assert started["processDefinitionVersion"] == 1
    assert started["businessKey"] == "dep-1"

    tasks = client.list_tasks(process_instance_id=started["processInstanceId"])
    assert len(tasks) == 1
    task = tasks[0]
    assert task["taskId"].startswith("task-")
    assert task["taskDefinitionKey"] == "approveDeployment"
    assert task["status"] == "open"
    assert task["candidateProfiles"] == ["approver"]
    assert task["processDefinitionVersion"] == 1

    closed = client.complete_task(
        task["taskId"],
        {"approved": True, "decision": "approve", "rationale": "verified"},
    )
    assert closed["status"] == "completed"
    assert client.list_tasks(process_instance_id=started["processInstanceId"]) == []

    jobs = client.fetch_lock_external_tasks(
        "deployment-apply", "worker-1", max_tasks=1
    )
    assert len(jobs) == 1
    job = jobs[0]
    assert job["externalTaskId"].startswith("job-")
    assert job["topic"] == "deployment-apply"
    assert job["processInstanceId"] == started["processInstanceId"]
    assert job["elementId"] == "applyDeployment"
    client.complete_external_task(
        job["externalTaskId"], "worker-1", {"applied": True}
    )
    process = client.get_process_instance(started["processInstanceId"])
    assert process["status"] == "completed"

    paths = [entry["path"] for entry in fake.requests]
    assert "/process-api/repository/deployments" in paths
    assert "/process-api/runtime/process-instances" in paths
    assert "/process-api/runtime/tasks" in paths
    assert "/external-job-api/acquire/jobs" in paths
    complete_request = fake.requests[
        paths.index("/external-job-api/acquire/jobs") + 1
    ]
    assert complete_request["path"].endswith(
        f"/{job['externalTaskId']}/complete"
    )
    assert complete_request["body"]["workerId"] == "worker-1"


def test_flowable_client_fails_closed_on_outage_timeout_and_missing_task():
    fake = FlowableFake()
    fake.down = True
    client = make_client(fake)
    with pytest.raises(DomainError) as unavailable:
        client.start_process("deployment-approval", business_key="dep-1", variables={})
    assert unavailable.value.status_code == 503
    assert unavailable.value.code == "workflow_unavailable"
    assert "test-secret-password" not in unavailable.value.detail

    fake.down = False
    fake.timeout = True
    with pytest.raises(DomainError) as timed_out:
        client.deploy_definition(
            "deployment-approval",
            "deployment_approval.bpmn20.xml",
            bundled_workflow_definitions()["deployment-approval"]["xml"],
        )
    assert timed_out.value.status_code == 503

    fake.timeout = False
    with pytest.raises(NotFoundError):
        client.complete_task("missing-task", {"approved": True})


def test_flowable_client_unclaims_task_by_clearing_assignee():
    fake = FlowableFake()
    client = make_client(fake)
    definition = bundled_workflow_definitions()["deployment-approval"]
    client.deploy_definition(
        "deployment-approval", definition["resourceName"], definition["xml"]
    )
    started = client.start_process(
        "deployment-approval", business_key="dep-unclaim", variables={}
    )
    task = client.list_tasks(process_instance_id=started["processInstanceId"])[0]
    client.claim_task(task["taskId"], "approver-subject")
    claimed = client.list_tasks(process_instance_id=started["processInstanceId"])[0]
    assert claimed["status"] == "claimed"
    assert claimed["assignee"] == "approver-subject"

    unclaimed = client.unclaim_task(task["taskId"])
    assert unclaimed["status"] == "open"
    refreshed = client.list_tasks(process_instance_id=started["processInstanceId"])[0]
    assert refreshed["status"] == "open"
    assert not refreshed.get("assignee")
    puts = [entry for entry in fake.requests if entry["method"] == "PUT"]
    assert len(puts) == 1
    assert puts[0]["path"].endswith(f"/runtime/tasks/{task['taskId']}")
    assert puts[0]["body"] == {"assignee": None}
