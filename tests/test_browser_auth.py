from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from control_plane.interfaces.api.app import create_app
from control_plane.core.config import DEFAULT_PROFILES_PATH, Settings
from control_plane.identity.oidc import OIDCVerifier
from control_plane.observability.audit import MemoryAuditStore
from control_plane.observability.telemetry import OTLPEmitter


def make_browser_client(jwks, *, token_transport=None):
    settings = Settings(
        service_name="control-plane-api",
        environment="test",
        project_profiles_path=str(DEFAULT_PROFILES_PATH),
        audit_log_path="",
        otel_endpoint="",
        oidc_issuer="https://idp.control-plane.test",
        oidc_audience="control-plane",
        oidc_jwks_url="https://idp.control-plane.test/keys",
        oidc_client_id="control-plane",
    )
    verifier = OIDCVerifier(
        issuer="https://idp.control-plane.test",
        audience="control-plane",
        jwks=jwks,
        groups_claim="groups",
        leeway_seconds=0,
    )
    store = MemoryAuditStore()
    emitter = OTLPEmitter(
        service="control-plane-api",
        arch_id="SYS-CONTROL-PLANE.CNT-API",
        transport=lambda path, payload: None,
    )
    app = create_app(
        settings,
        verifier=verifier,
        audit_store=store,
        telemetry=emitter,
        oidc_token_transport=token_transport,
    )
    return TestClient(app), store


def test_cors_allowlists_ui_origin_for_preflight_and_api_response(jwks):
    client, _store = make_browser_client(jwks)
    origin = "http://127.0.0.1:8101"
    preflight = client.options(
        "/api/v1/projects",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization,if-match,x-correlation-id",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == origin
    allowed_headers = preflight.headers["access-control-allow-headers"].lower()
    for header in ("authorization", "if-match", "x-correlation-id"):
        assert header in allowed_headers
    assert "GET" in preflight.headers["access-control-allow-methods"]
    assert preflight.headers.get("access-control-allow-credentials") is None

    response = client.get("/health", headers={"Origin": origin})
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin

    token_preflight = client.options(
        "/api/v1/auth/oidc/token",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert token_preflight.status_code == 200
    assert token_preflight.headers["access-control-allow-origin"] == origin

    denied = client.get("/health", headers={"Origin": "http://evil.example"})
    assert denied.status_code == 200
    assert "access-control-allow-origin" not in denied.headers
    denied_preflight = client.options(
        "/api/v1/projects",
        headers={
            "Origin": "http://evil.example",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "authorization",
        },
    )
    assert denied_preflight.headers.get("access-control-allow-origin") != "http://evil.example"


def test_oidc_token_backchannel_exchanges_public_pkce_code_without_leaking(jwks):
    captured: list[httpx.Request] = []
    verifier_value = "v" * 50

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        assert request.url == httpx.URL("https://idp.control-plane.test/token")
        form = dict(httpx.QueryParams(request.content.decode()))
        assert form["grant_type"] == "authorization_code"
        assert form["code"] == "auth-code-123"
        assert form["code_verifier"] == verifier_value
        assert form["redirect_uri"] == "http://127.0.0.1:8101/callback"
        assert form["client_id"] == "control-plane"
        assert "client_secret" not in form
        return httpx.Response(
            200,
            json={
                "access_token": "user-access-token",
                "token_type": "Bearer",
                "expires_in": 300,
                "scope": "openid profile email groups",
                "id_token": "must-not-be-returned",
                "refresh_token": "must-not-be-returned",
            },
            request=request,
        )

    client, store = make_browser_client(
        jwks, token_transport=httpx.MockTransport(handler)
    )
    response = client.post(
        "/api/v1/auth/oidc/token",
        headers={"Origin": "http://127.0.0.1:8101"},
        json={
            "code": "auth-code-123",
            "codeVerifier": verifier_value,
            "redirectUri": "http://127.0.0.1:8101/callback",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:8101"
    body = response.json()
    assert body == {
        "access_token": "user-access-token",
        "token_type": "Bearer",
        "expires_in": 300,
        "scope": "openid profile email groups",
    }
    assert "id_token" not in body and "refresh_token" not in body
    audit_json = str(store.list_recent())
    assert "auth-code-123" not in audit_json
    assert verifier_value not in audit_json
    assert "user-access-token" not in audit_json
    assert len(captured) == 1


@pytest.mark.parametrize(
    "payload",
    [
        {"code": "", "codeVerifier": "v" * 50, "redirectUri": "http://127.0.0.1:8101/callback"},
        {"code": "c", "codeVerifier": "short", "redirectUri": "http://127.0.0.1:8101/callback"},
        {"code": "c", "codeVerifier": "v" * 50, "redirectUri": "javascript:alert(1)"},
        {
            "code": "c",
            "codeVerifier": "v" * 50,
            "redirectUri": "http://127.0.0.1:8101/callback",
            "clientSecret": "must-be-rejected",
        },
    ],
)
def test_oidc_token_backchannel_rejects_invalid_or_extra_fields(jwks, payload):
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(500, request=request)

    client, _store = make_browser_client(
        jwks, token_transport=httpx.MockTransport(handler)
    )
    response = client.post("/api/v1/auth/oidc/token", json=payload)
    assert response.status_code == 422
    assert called is False


def test_oidc_token_backchannel_fails_closed_on_idp_errors_without_leaking(jwks):
    verifier_value = "secret-verifier-" + "x" * 40
    for status, expected in ((400, 401), (503, 503)):
        client, _store = make_browser_client(
            jwks,
            token_transport=httpx.MockTransport(
                lambda request, status=status: httpx.Response(
                    status,
                    json={
                        "error": "invalid_grant",
                        "error_description": f"bad code {verifier_value}",
                    },
                    request=request,
                )
            ),
        )
        response = client.post(
            "/api/v1/auth/oidc/token",
            json={
                "code": "bad-code",
                "codeVerifier": verifier_value,
                "redirectUri": "http://127.0.0.1:8101/callback",
            },
        )
        assert response.status_code == expected
        assert response.json()["error"]["code"] in {
            "oidc_token_exchange_failed",
            "auth_unavailable",
        }
        text = response.text
        assert verifier_value not in text
        assert "bad-code" not in text
        assert "error_description" not in text
