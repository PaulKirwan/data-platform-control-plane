from __future__ import annotations

import pytest

from control_plane.identity.oidc import AuthError, OIDCVerifier, Principal, extract_bearer


@pytest.fixture()
def verifier(jwks) -> OIDCVerifier:
    return OIDCVerifier(
        issuer="https://idp.control-plane.test",
        audience="control-plane",
        jwks=jwks,
        groups_claim="groups",
        leeway_seconds=0,
    )


# Test_REL_API_IDP_01 — validate OIDC bearer tokens and resolve security groups.
def test_REL_API_IDP_01_AuthenticateUserAndResolveSecurityGroups(
    verifier, token_factory
):
    token = token_factory(
        subject="alice",
        kind="user",
        groups=["product-builders", "platform-viewers"],
    )
    principal = verifier.authenticate_header(f"Bearer {token}")
    assert principal == Principal(
        subject="alice",
        kind="user",
        display_name="Test alice",
        groups=frozenset({"product-builders", "platform-viewers"}),
        audiences=frozenset({"control-plane"}),
    )


def test_REL_API_IDP_01_AuthenticateServicePrincipalWithGroups(
    verifier, token_factory
):
    token = token_factory(
        subject="product-demo-runtime",
        kind="service_principal",
        groups="product-runtimes",
    )
    principal = verifier.verify_token(token)
    assert principal.kind == "service_principal"
    assert principal.display_name == "Test product-demo-runtime"
    assert principal.groups == frozenset({"product-runtimes"})


def test_missing_and_malformed_tokens_fail_closed(verifier):
    with pytest.raises(AuthError) as missing:
        verifier.authenticate_header(None)
    assert missing.value.status_code == 401
    assert missing.value.code == "unauthorized"
    with pytest.raises(AuthError) as invalid:
        verifier.verify_token("not-a-jwt")
    assert invalid.value.status_code == 401
    with pytest.raises(AuthError):
        extract_bearer("Basic abc")


def test_wrong_issuer_audience_and_expiry_rejected(verifier, token_factory):
    with pytest.raises(AuthError) as wrong_issuer:
        verifier.verify_token(
            token_factory(issuer="https://other-idp.test")
        )
    assert wrong_issuer.value.status_code == 401
    with pytest.raises(AuthError) as wrong_audience:
        verifier.verify_token(token_factory(audience="other-service"))
    assert wrong_audience.value.status_code == 401
    with pytest.raises(AuthError) as expired:
        verifier.verify_token(token_factory(expires_in=-60))
    assert expired.value.status_code == 401


def test_disallowed_algorithm_and_unknown_kid_rejected(verifier):
    import base64
    import json
    import time

    import jwt as pyjwt
    from cryptography.hazmat.primitives.asymmetric import rsa

    def b64(value: bytes) -> str:
        return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")

    header = b64(json.dumps({"alg": "none", "typ": "JWT"}).encode())
    payload = b64(
        json.dumps(
            {
                "sub": "attacker",
                "iss": "https://idp.control-plane.test",
                "aud": "control-plane",
                "exp": 9999999999,
            }
        ).encode()
    )
    with pytest.raises(AuthError):
        verifier.verify_token(f"{header}.{payload}.")

    # A token signed with a valid key but an unknown kid header must be rejected.
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = int(time.time())
    token = pyjwt.encode(
        {
            "sub": "user-with-unknown-key",
            "iss": "https://idp.control-plane.test",
            "aud": "control-plane",
            "exp": now + 300,
        },
        key,
        algorithm="RS256",
        headers={"kid": "unknown-kid"},
    )
    with pytest.raises(AuthError) as unknown_kid:
        verifier.verify_token(token)
    assert unknown_kid.value.status_code == 401
