from __future__ import annotations


def test_operation_actions_and_worker_heartbeats_schema_and_repository(repo):
    created = repo.record_operational_action(
        kind="break_glass",
        status="active",
        actor_subject="admin",
        rationale="incident-42 diagnostics",
        metadata={"scope": "read_only_diagnostics"},
        expires_at="2026-12-20T11:00:00Z",
    )
    assert created["id"].startswith("op-")
    assert created["kind"] == "break_glass"
    assert created["status"] == "active"
    assert created["actorSubject"] == "admin"
    assert created["metadata"] == {"scope": "read_only_diagnostics"}
    assert created["expiresAt"] == "2026-12-20T11:00:00.000000Z" or created["expiresAt"].startswith(
        "2026-12-20T11:00:00"
    )
    assert repo.get_operational_action(created["id"])["id"] == created["id"]

    closed = repo.close_operational_action(
        created["id"], closed_by="admin", metadata={"resolution": "recovered"}
    )
    assert closed["status"] == "closed"
    assert closed["closedBy"] == "admin"
    assert closed["closedAt"] is not None
    assert closed["metadata"]["resolution"] == "recovered"
    assert [item["id"] for item in repo.list_operational_actions(kind="break_glass")] == [
        created["id"]
    ]

    heartbeat = repo.record_worker_heartbeat(
        "worker-1",
        service="control-plane-deployer",
        environment="test",
        metadata={"version": "1.0.0"},
    )
    assert heartbeat["workerId"] == "worker-1"
    assert heartbeat["metadata"] == {"version": "1.0.0"}
    second = repo.record_worker_heartbeat(
        "worker-1",
        service="control-plane-deployer",
        environment="test",
        metadata={"version": "1.0.0", "poll": 2},
    )
    assert second["workerId"] == "worker-1"
    assert len(repo.list_worker_heartbeats()) == 1
    assert repo.list_worker_heartbeats()[0]["metadata"]["poll"] == 2
