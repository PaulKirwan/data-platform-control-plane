from __future__ import annotations

import httpx
import pytest

from control_plane.core.errors import DomainError, ServiceUnavailableError, ValidationError
from control_plane.delivery.deployer.spbroker import HttpServicePrincipalBroker
from control_plane.delivery.git.provider import HttpGitProviderClient
from control_plane.secrets.broker import (
    HttpSecretBrokerClient,
    validate_secret_reference,
)


def test_http_secret_broker_resolves_reference_and_fails_closed(monkeypatch):
    monkeypatch.setenv("SECRET_BROKER_TOKEN", "broker-bootstrap-token")
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        assert request.url.path == "/v1/secrets/resolve"
        assert request.headers["authorization"] == "Bearer broker-bootstrap-token"
        return httpx.Response(200, json={"value": "resolved-secret"}, request=request)

    client = HttpSecretBrokerClient(
        base_url="http://broker.test",
        transport=httpx.MockTransport(handler),
        timeout=1.0,
    )
    assert client.resolve("secret://control-plane/git/github/token") == "resolved-secret"
    assert len(captured) == 1
    for bad in ("plain", "secret://", "secret://../x", "/etc/passwd"):
        with pytest.raises(ValidationError):
            validate_secret_reference(bad)

    failing = HttpSecretBrokerClient(
        base_url="http://broker.test",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(500, json={"error": "down"}, request=request)
        ),
        timeout=1.0,
    )
    with pytest.raises(ServiceUnavailableError) as exc:
        failing.resolve("secret://control-plane/git/github/token")
    assert exc.value.code == "secret_unavailable"
    assert "broker-bootstrap-token" not in exc.value.detail


def test_service_principal_and_git_providers_resolve_credentials_via_broker():
    class FakeBroker:
        def __init__(self) -> None:
            self.references: list[str] = []

        def resolve(self, reference: str) -> str:
            self.references.append(reference)
            if reference.endswith("/client-id"):
                return "client-id-from-broker"
            if reference.endswith("/client-secret"):
                return "client-secret-from-broker"
            if reference.endswith("/token"):
                return "git-token-from-broker"
            raise AssertionError(reference)

    broker = FakeBroker()

    def token_handler(request: httpx.Request) -> httpx.Response:
        body = request.content.decode()
        assert "client_id=client-id-from-broker" in body
        assert "client_secret=client-secret-from-broker" in body
        return httpx.Response(
            200,
            json={"access_token": "sp-token", "expires_in": 300},
            request=request,
        )

    sp_broker = HttpServicePrincipalBroker(
        token_url="http://idp.test/token",
        transport=httpx.MockTransport(token_handler),
        timeout=1.0,
        secret_broker=broker,
    )
    token = sp_broker.token_for(
        "product-orders-deploy", purpose="deploy", project_profile="deployer"
    )
    assert token.token == "sp-token"
    assert broker.references == [
        "secret://control-plane/service-principals/product-orders-deploy/client-id",
        "secret://control-plane/service-principals/product-orders-deploy/client-secret",
    ]

    git_calls: list[httpx.Request] = []

    def git_handler(request: httpx.Request) -> httpx.Response:
        git_calls.append(request)
        assert request.headers["authorization"] == "Bearer git-token-from-broker"
        return httpx.Response(200, json={"sha": "a" * 40}, request=request)

    git_client = HttpGitProviderClient(
        github_api_url="https://git.test",
        transport=httpx.MockTransport(git_handler),
        timeout=1.0,
        secret_broker=broker,
    )
    assert git_client.resolve_ref("github", "org/orders", "main") == "a" * 40
    assert "secret://control-plane/git/github/token" in broker.references
    assert "git-token-from-broker" not in repr(broker.references)

def test_secret_broker_client_can_use_oidc_client_credentials_token():
    from control_plane.secrets.broker import OidcClientCredentialsTokenSource

    calls: list[httpx.Request] = []

    def token_handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        body = request.content.decode()
        assert request.url.path == "/token"
        assert "grant_type=client_credentials" in body
        assert "client_id=svc-control-plane" in body
        assert "client_secret=super-secret-value" in body
        return httpx.Response(
            200,
            json={
                "access_token": "broker-sp-token",
                "token_type": "Bearer",
                "expires_in": 300,
            },
            request=request,
        )

    provider = OidcClientCredentialsTokenSource(
        token_url="http://idp.test/token",
        client_id="svc-control-plane",
        client_secret="super-secret-value",
        transport=httpx.MockTransport(token_handler),
        timeout=1.0,
    )

    def broker_handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert request.headers["authorization"] == "Bearer broker-sp-token"
        assert request.url.path == "/v1/secrets/resolve"
        return httpx.Response(
            200,
            json={"value": "source-password-from-broker"},
            request=request,
        )

    client = HttpSecretBrokerClient(
        base_url="http://broker.test",
        transport=httpx.MockTransport(broker_handler),
        timeout=1.0,
        auth_token=provider.token,
    )
    assert client.resolve("secret://control-plane/zava/postgres") == "source-password-from-broker"
    # Token is cached across resolves.
    assert client.resolve("secret://control-plane/zava/postgres") == "source-password-from-broker"
    token_calls = [call for call in calls if call.url.path == "/token"]
    assert len(token_calls) == 1
    assert "broker-sp-token" not in repr(provider)
    assert "super-secret-value" not in repr(provider)


def test_oidc_client_credentials_token_source_fails_closed_without_secret():
    from control_plane.secrets.broker import OidcClientCredentialsTokenSource

    provider = OidcClientCredentialsTokenSource(
        token_url="http://idp.test/token",
        client_id="svc-control-plane",
        client_secret="",
    )
    with pytest.raises(ServiceUnavailableError) as exc:
        provider.token()
    assert exc.value.code == "secret_broker_auth_unavailable"
    assert "secret" not in exc.value.detail.lower() or "authentication" in exc.value.detail.lower()


def test_git_provider_uses_configured_credentials_ref_and_fails_closed():
    from control_plane.delivery.git.provider import HttpGitProviderClient
    from control_plane.core.errors import ServiceUnavailableError, ValidationError

    class Broker:
        def __init__(self) -> None:
            self.references: list[str] = []

        def resolve(self, reference: str) -> str:
            self.references.append(reference)
            if reference == "secret://control-plane/git/forgejo/custom-token":
                return "custom-provider-token"
            raise AssertionError(f"unexpected reference {reference}")

    broker = Broker()
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("authorization", ""))
        return httpx.Response(200, json={"sha": "a" * 40}, request=request)

    client = HttpGitProviderClient(
        forgejo_api_url="http://forgejo.test/api/v1",
        transport=httpx.MockTransport(handler),
        secret_broker=broker,
    )
    assert (
        client.resolve_ref(
            "forgejo",
            "owner/repo",
            "main",
            credentials_ref="secret://control-plane/git/forgejo/custom-token",
        )
        == "a" * 40
    )
    assert broker.references == ["secret://control-plane/git/forgejo/custom-token"]
    assert seen == ["Bearer custom-provider-token"]
    assert "custom-provider-token" not in repr(broker.references)

    with pytest.raises(ValidationError):
        client.resolve_ref(
            "forgejo", "owner/repo", "main", credentials_ref="secret://../escape"
        )
    no_broker = HttpGitProviderClient(
        forgejo_api_url="http://forgejo.test/api/v1",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ServiceUnavailableError) as exc:
        no_broker.resolve_ref(
            "forgejo",
            "owner/repo",
            "main",
            credentials_ref="secret://control-plane/git/forgejo/token",
        )
    assert exc.value.code == "secret_unavailable"
    assert "secret://" not in exc.value.detail
