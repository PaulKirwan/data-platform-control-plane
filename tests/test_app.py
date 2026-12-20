from __future__ import annotations

from fastapi.testclient import TestClient

from control_plane.interfaces.api.app import create_app
from control_plane.observability.audit import MemoryAuditStore
from control_plane.core.config import DEFAULT_PROFILES_PATH, Settings
from control_plane.identity.oidc import OIDCVerifier
from control_plane.observability.telemetry import OTLPEmitter


def make_client(jwks) -> tuple[TestClient, MemoryAuditStore, list[tuple[str, dict]]]:
    settings = Settings(
        service_name="control-plane-api",
        environment="test",
        project_profiles_path=str(DEFAULT_PROFILES_PATH),
        audit_log_path="",
        otel_endpoint="",
    )
    verifier = OIDCVerifier(
        issuer="https://idp.control-plane.test",
        audience="control-plane",
        jwks=jwks,
        groups_claim="groups",
        leeway_seconds=0,
    )
    store = MemoryAuditStore()
    captured: list[tuple[str, dict]] = []
    emitter = OTLPEmitter(
        service="control-plane-api",
        arch_id="SYS-CONTROL-PLANE.CNT-API",
        transport=lambda path, payload: captured.append((path, payload)),
    )
    app = create_app(
        settings,
        verifier=verifier,
        audit_store=store,
        telemetry=emitter,
    )
    return TestClient(app), store, captured


def test_health_is_public_and_emits_request_telemetry(jwks):
    client, _store, captured = make_client(jwks)
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["service"] == "control-plane-api"
    # Middleware emits logs/metrics/traces fail-open; tests flush via app state.
    client.app.state.telemetry.flush(timeout=2)
    paths = {path for path, _ in captured}
    assert {"/v1/logs", "/v1/metrics", "/v1/traces"} <= paths


def test_missing_and_invalid_tokens_return_401(jwks, token_factory):
    client, _store, _captured = make_client(jwks)
    missing = client.get("/api/v1/me/permissions")
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "unauthorized"
    assert missing.headers.get("www-authenticate") == "Bearer"
    invalid = client.get(
        "/api/v1/me/permissions",
        headers={"Authorization": "Bearer not-a-token"},
    )
    assert invalid.status_code == 401


def test_user_permissions_from_security_groups(jwks, token_factory):
    client, _store, _captured = make_client(jwks)
    token = token_factory(
        subject="alice",
        kind="user",
        groups=["product-builders", "platform-viewers"],
    )
    response = client.get(
        "/api/v1/me/permissions",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["principal"]["kind"] == "user"
    assert body["principal"]["subject"] == "alice"
    assert body["profile_registry_version"] == "1.0"
    assert [p["name"] for p in body["profiles"]] == ["builder", "viewer"]
    assert body["permissions"] == [
        "asset.publish",
        "asset.read",
        "asset.write",
        "catalog.read",
        "trust.read",
    ]


def test_service_principal_permissions_use_same_group_profile_model(
    jwks, token_factory
):
    client, _store, _captured = make_client(jwks)
    token = token_factory(
        subject="product-demo-runtime",
        kind="service_principal",
        groups=["product-runtimes"],
    )
    response = client.get(
        "/api/v1/me/permissions",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["principal"]["kind"] == "service_principal"
    assert [p["name"] for p in body["profiles"]] == ["runtime"]
    assert "database.write" in body["permissions"]


def test_access_check_and_audit_denial_is_recorded(jwks, token_factory):
    client, store, _captured = make_client(jwks)
    viewer_token = token_factory(
        subject="viewer", kind="user", groups=["platform-viewers"]
    )
    headers = {"Authorization": f"Bearer {viewer_token}"}
    allowed = client.get(
        "/api/v1/access/check?permission=asset.read", headers=headers
    )
    assert allowed.status_code == 200
    assert allowed.json()["allowed"] is True
    denied_access = client.get(
        "/api/v1/access/check?permission=asset.write", headers=headers
    )
    assert denied_access.status_code == 200
    assert denied_access.json()["allowed"] is False
    assert denied_access.json()["profile_versions"] == {"viewer": "1.0"}

    denied_audit = client.get("/api/v1/audit/events", headers=headers)
    assert denied_audit.status_code == 403
    assert denied_audit.json()["error"]["code"] == "forbidden"
    events = store.list_recent()
    assert len(events) == 1
    denial = events[0]
    assert denial["action"] == "authorization.denied"
    assert denial["outcome"] == "denied"
    assert denial["resource"] == {"type": "permission", "id": "audit.read"}
    assert denial["initiator"] == {"subject": "viewer", "kind": "user"}
    assert denial["executed_as"] == {"subject": "viewer", "kind": "user"}
    assert denial["project_profiles"] == [{"name": "viewer", "version": "1.0"}]

    approver_token = token_factory(
        subject="approver", kind="user", groups=["platform-approvers"]
    )
    audit_view = client.get(
        "/api/v1/audit/events",
        headers={"Authorization": f"Bearer {approver_token}"},
    )
    assert audit_view.status_code == 200
    assert audit_view.json()["events"] == events
