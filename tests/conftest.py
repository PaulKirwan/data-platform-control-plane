from __future__ import annotations

import json
import time
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm


TEST_ISSUER = "https://idp.control-plane.test"
TEST_AUDIENCE = "control-plane"


@pytest.fixture(scope="session")
def signing_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="session")
def jwks(signing_key) -> dict[str, Any]:
    public_jwk = json.loads(RSAAlgorithm.to_jwk(signing_key.public_key()))
    public_jwk.update({"kid": "test-key", "use": "sig", "alg": "RS256"})
    return {"keys": [public_jwk]}


@pytest.fixture()
def token_factory(signing_key):
    def make_token(
        *,
        subject: str = "user-1",
        kind: str = "user",
        groups: Any = (),
        audience: str = TEST_AUDIENCE,
        issuer: str = TEST_ISSUER,
        expires_in: int = 300,
        extra: dict[str, Any] | None = None,
    ) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "sub": subject,
            "iss": issuer,
            "aud": audience,
            "iat": now,
            "exp": now + expires_in,
            "principal_type": kind,
            "groups": list(groups) if isinstance(groups, tuple) else groups,
            "name": f"Test {subject}",
        }
        if kind == "service_principal":
            claims["client_id"] = subject
        else:
            claims["preferred_username"] = subject
            claims["email"] = f"{subject}@example.test"
        if extra:
            claims.update(extra)
        return jwt.encode(
            claims,
            signing_key,
            algorithm="RS256",
            headers={"kid": "test-key"},
        )

    return make_token
