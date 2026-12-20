from __future__ import annotations

import psycopg

from tests.flowable_fake import FlowableFake
from tests.test_api_stage2 import auth, make_client


def _tokens(token_factory):
    return {
        "admin": token_factory(subject="admin", kind="user", groups=["platform-admins"]),
        "builder": token_factory(subject="alice", kind="user", groups=["product-builders"]),
        "approver": token_factory(subject="carol", kind="user", groups=["platform-approvers"]),
        "viewer": token_factory(subject="vic", kind="user", groups=["platform-viewers"]),
        "deployer": token_factory(subject="bob", kind="user", groups=["product-deployers"]),
    }


def test_readiness_probe_reports_dependencies_and_fails_closed(
    jwks, repo, token_factory
):
    flowable = FlowableFake()
    client, _store = make_client(jwks, repo, flowable_fake=flowable)
    ready = client.get("/ready")
    assert ready.status_code == 200, ready.text
    body = ready.json()
    assert body["status"] == "ok"
    assert body["version"] == "1.2.8"
    deps = {item["name"]: item for item in body["dependencies"]}
    assert deps["database"]["status"] == "healthy"
    assert deps["workflow_engine"]["status"] == "healthy"
    assert deps["identity_provider"]["status"] == "healthy"
    assert "password" not in ready.text.lower()
    assert "postgresql://" not in ready.text

    flowable.down = True
    degraded = client.get("/ready")
    assert degraded.status_code == 503
    body = degraded.json()
    assert body["status"] == "degraded"
    deps = {item["name"]: item for item in body["dependencies"]}
    assert deps["workflow_engine"]["status"] == "unhealthy"
    assert deps["database"]["status"] == "healthy"

    # Liveness remains available during a dependency outage.
    assert client.get("/health").status_code == 200


def test_readiness_probe_database_failure_with_injected_probe(jwks, repo):
    class FailingProbe:
        def check(self):
            return {
                "ready": False,
                "status": "degraded",
                "service": "control-plane-api",
                "version": "1.0.0",
                "environment": "test",
                "checkedAt": "2026-12-20T10:00:00Z",
                "dependencies": [
                    {
                        "name": "database",
                        "critical": True,
                        "status": "unhealthy",
                        "latencyMs": 1.2,
                        "detail": "unavailable",
                    }
                ],
            }

    client, _store = make_client(jwks, repo, readiness_probe=FailingProbe())
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["dependencies"][0]["status"] == "unhealthy"


def test_operations_status_break_glass_rotation_drills_rbac_and_audit(
    jwks, repo, token_factory
):
    flowable = FlowableFake()
    client, store = make_client(jwks, repo, flowable_fake=flowable)
    tokens = _tokens(token_factory)
    repo.record_worker_heartbeat(
        "worker-1",
        service="control-plane-deployer",
        environment="test",
        metadata={"version": "1.0.0"},
    )

    assert client.get("/api/v1/operations/status").status_code == 401
    assert (
        client.get(
            "/api/v1/operations/status", headers=auth(tokens["viewer"])
        ).status_code
        == 403
    )
    status = client.get(
        "/api/v1/operations/status", headers=auth(tokens["approver"])
    )
    assert status.status_code == 200, status.text
    body = status.json()
    assert body["ready"] is True
    assert body["owner"]["primaryOnCall"] == "platform-oncall"
    services = {item["service"] for item in body["slos"]}
    assert {"control-plane-api", "control-plane-deployer", "flowable", "postgresql"} <= services
    assert all(item["route"] == "platform-alerts" for item in body["alerts"])
    assert body["workers"][0]["workerId"] == "worker-1"
    assert body["workers"][0]["stale"] is False
    with psycopg.connect(repo.dsn) as conn:
        conn.execute(
            "UPDATE worker_heartbeats SET last_seen_at = now() - interval '1 hour' "
            "WHERE worker_id = 'worker-1'"
        )
        conn.commit()
    stale = client.get(
        "/api/v1/operations/status", headers=auth(tokens["approver"])
    ).json()
    assert stale["workers"][0]["stale"] is True

    # Break-glass activation/closure: admin-only, time-bounded, rationale required, audited.
    denied = client.post(
        "/api/v1/operations/break-glass",
        headers=auth(tokens["builder"]),
        json={"rationale": "should fail"},
    )
    assert denied.status_code == 403
    invalid = client.post(
        "/api/v1/operations/break-glass",
        headers=auth(tokens["admin"]),
        json={"rationale": "x", "durationMinutes": 999},
    )
    assert invalid.status_code == 422
    activated = client.post(
        "/api/v1/operations/break-glass",
        headers=auth(tokens["admin"]),
        json={
            "rationale": "incident-42 emergency diagnostics",
            "scope": "read_only_diagnostics",
            "durationMinutes": 30,
        },
    )
    assert activated.status_code == 201, activated.text
    action = activated.json()
    assert action["kind"] == "break_glass"
    assert action["status"] == "active"
    assert action["expiresAt"] is not None
    assert action["metadata"]["scope"] == "read_only_diagnostics"
    assert store.list_recent()[-1]["action"] == "operations.break_glass.activated"
    closed = client.post(
        f"/api/v1/operations/break-glass/{action['id']}/close",
        headers=auth(tokens["admin"]),
        json={"rationale": "service recovered"},
    )
    assert closed.status_code == 200
    assert closed.json()["status"] == "closed"
    assert closed.json()["closedBy"] == "admin"
    assert store.list_recent()[-1]["action"] == "operations.break_glass.closed"
    again = client.post(
        f"/api/v1/operations/break-glass/{action['id']}/close",
        headers=auth(tokens["admin"]),
        json={"rationale": "duplicate close"},
    )
    assert again.status_code == 409

    # Secret/key rotation records require secret:// references and reject secret-like metadata.
    inline = client.post(
        "/api/v1/operations/rotations",
        headers=auth(tokens["admin"]),
        json={
            "secretRef": "plain-text-token",
            "rotationType": "secret",
            "rationale": "bad",
        },
    )
    assert inline.status_code == 422
    secret_meta = client.post(
        "/api/v1/operations/rotations",
        headers=auth(tokens["admin"]),
        json={
            "secretRef": "secret://control-plane/git-webhook",
            "rotationType": "secret",
            "rationale": "bad metadata",
            "metadata": {"password": "do-not-store"},
        },
    )
    assert secret_meta.status_code == 422
    rotated = client.post(
        "/api/v1/operations/rotations",
        headers=auth(tokens["admin"]),
        json={
            "secretRef": "secret://control-plane/git-webhook",
            "rotationType": "secret",
            "rationale": "quarterly rotation",
            "metadata": {"previousVersion": 1, "newVersion": 2},
        },
    )
    assert rotated.status_code == 201, rotated.text
    assert rotated.json()["kind"] == "secret_rotation"
    assert rotated.json()["status"] == "completed"
    event = [
        e for e in store.list_recent() if e["action"] == "operations.secret_rotation.recorded"
    ][-1]
    assert "do-not-store" not in str(event)
    assert event["metadata"]["reference"] == "secret://control-plane/git-webhook"
    assert rotated.json()["metadata"]["secretRef"] == "secret://control-plane/git-webhook"

    # Recovery/chaos drills are recorded and audited.
    drill_invalid = client.post(
        "/api/v1/operations/drills",
        headers=auth(tokens["admin"]),
        json={
            "kind": "unknown",
            "status": "completed",
            "rationale": "bad",
        },
    )
    assert drill_invalid.status_code == 422
    drill = client.post(
        "/api/v1/operations/drills",
        headers=auth(tokens["admin"]),
        json={
            "kind": "restore_drill",
            "status": "completed",
            "rationale": "scratch restore verified",
            "metadata": {"digest": "a" * 64, "verified": True},
        },
    )
    assert drill.status_code == 201, drill.text
    assert drill.json()["kind"] == "restore_drill"
    assert drill.json()["status"] == "completed"
    assert store.list_recent()[-1]["action"] == "operations.drill.recorded"

    final_status = client.get(
        "/api/v1/operations/status", headers=auth(tokens["admin"])
    ).json()
    kinds = {item["kind"] for item in final_status["recentActions"]}
    assert {"break_glass", "secret_rotation", "restore_drill"} <= kinds
