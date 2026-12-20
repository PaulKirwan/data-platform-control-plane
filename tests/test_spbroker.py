from __future__ import annotations

import httpx
import pytest

from control_plane.core.errors import DomainError
from control_plane.delivery.deployer.spbroker import HttpServicePrincipalBroker


def test_service_principal_broker_obtains_client_credentials_token(monkeypatch):
    monkeypatch.setenv("CONTROL_PLANE_SP_PRODUCT_ORDERS_DEPLOY_CLIENT_ID", "client-123")
    monkeypatch.setenv(
        "CONTROL_PLANE_SP_PRODUCT_ORDERS_DEPLOY_CLIENT_SECRET", "super-secret-value"
    )
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        assert request.url.path == "/token"
        body = request.content.decode()
        assert "grant_type=client_credentials" in body
        assert "client_id=client-123" in body
        assert "client_secret=super-secret-value" in body
        assert "scope=openid+groups" in body
        return httpx.Response(
            200,
            json={
                "access_token": "sp-access-token",
                "token_type": "Bearer",
                "expires_in": 300,
                "scope": "control-plane:deployer deploy",
            },
            request=request,
        )

    broker = HttpServicePrincipalBroker(
        token_url="http://idp.test/token",
        transport=httpx.MockTransport(handler),
        timeout=1.0,
    )
    token = broker.token_for(
        "product-orders-deploy", purpose="deploy", project_profile="deployer"
    )
    assert token.token == "sp-access-token"
    assert token.principal.subject == "product-orders-deploy"
    assert token.principal.kind == "service_principal"
    assert "sp-access-token" not in repr(token)
    assert "super-secret-value" not in repr(token)
    assert captured and len(captured) == 1


def test_service_principal_broker_fails_closed_without_credentials_or_token(
    monkeypatch,
):
    for key in (
        "CONTROL_PLANE_SP_MISSING_PRINCIPAL_CLIENT_ID",
        "CONTROL_PLANE_SP_MISSING_PRINCIPAL_CLIENT_SECRET",
    ):
        monkeypatch.delenv(key, raising=False)
    broker = HttpServicePrincipalBroker(
        token_url="http://idp.test/token",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"access_token": "x"}, request=request)
        ),
        timeout=1.0,
    )
    with pytest.raises(DomainError) as missing:
        broker.token_for("missing-principal", purpose="deploy", project_profile="deployer")
    assert missing.value.status_code == 503
    assert missing.value.code == "service_principal_unavailable"

    monkeypatch.setenv("CONTROL_PLANE_SP_BROKEN_CLIENT_ID", "id")
    monkeypatch.setenv("CONTROL_PLANE_SP_BROKEN_CLIENT_SECRET", "secret-value")
    failing = HttpServicePrincipalBroker(
        token_url="http://idp.test/token",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(503, json={"error": "down"}, request=request)
        ),
        timeout=1.0,
    )
    with pytest.raises(DomainError) as unavailable:
        failing.token_for("broken", purpose="deploy", project_profile="deployer")
    assert unavailable.value.status_code == 503
    assert "secret-value" not in unavailable.value.detail


def test_service_principal_broker_extracts_provider_subject_from_jwt(monkeypatch):
    import base64
    import json

    monkeypatch.setenv("CONTROL_PLANE_SP_PRODUCT_ORDERS_RUNTIME_CLIENT_ID", "product-orders-runtime")
    monkeypatch.setenv(
        "CONTROL_PLANE_SP_PRODUCT_ORDERS_RUNTIME_CLIENT_SECRET", "runtime-secret"
    )
    payload = base64.urlsafe_b64encode(
        json.dumps({"sub": "dex-opaque-product-subject"}).encode()
    ).rstrip(b"=").decode()
    token_value = f"header.{payload}.signature"
    broker = HttpServicePrincipalBroker(
        token_url="http://idp.test/token",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                json={
                    "access_token": token_value,
                    "token_type": "Bearer",
                    "expires_in": 300,
                },
                request=request,
            )
        ),
        timeout=1.0,
    )
    token = broker.token_for(
        "product-orders-runtime", purpose="runtime", project_profile="runtime"
    )
    assert token.principal.subject == "product-orders-runtime"
    assert token.provider_subject == "dex-opaque-product-subject"
    assert token_value not in repr(token)
