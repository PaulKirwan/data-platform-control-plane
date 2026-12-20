"""OIDC bearer-token verification for user and service-principal identities.

# @arch-rel: REL-API-IDP-01

The verifier validates JWT signature via JWKS, issuer, audience, expiry and
extracts the security-group claim used by project-profile authorization. It
also distinguishes a human user identity from a product service-principal
identity while applying the same security-group/profile access model to both.
No raw token is retained on the Principal, preventing accidental logging.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Mapping

import jwt


class AuthError(Exception):
    """Authentication/authorization failure with an HTTP-style status."""

    def __init__(self, status_code: int, detail: str, code: str = "auth_error"):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
        self.code = code


@dataclass(frozen=True)
class Principal:
    subject: str
    kind: str  # "user" | "service_principal"
    display_name: str
    groups: frozenset[str]
    audiences: frozenset[str]

    def as_audit_actor(self) -> dict[str, str]:
        return {"subject": self.subject, "kind": self.kind}


def extract_bearer(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise AuthError(401, "missing bearer token", "unauthorized")
    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise AuthError(401, "missing bearer token", "unauthorized")
    return token


class OIDCVerifier:
    """Verify JWTs against an OIDC provider's JWKS and claims contract."""

    def __init__(
        self,
        *,
        issuer: str,
        audience: str | None = None,
        jwks_url: str | None = None,
        algorithms: tuple[str, ...] = ("RS256",),
        groups_claim: str = "groups",
        leeway_seconds: int = 30,
        jwks: Mapping[str, Any] | None = None,
        cache_seconds: int = 300,
        timeout: float = 5.0,
    ) -> None:
        if not issuer:
            raise ValueError("issuer is required")
        self.issuer = issuer
        self.audience = audience
        self.jwks_url = jwks_url
        self.algorithms = tuple(algorithms)
        self.groups_claim = groups_claim
        self.leeway_seconds = leeway_seconds
        self.cache_seconds = cache_seconds
        self.timeout = timeout
        self._jwks: dict[str, Any] | None = dict(jwks) if jwks is not None else None
        self._jwks_loaded_at = time.monotonic() if jwks is not None else 0.0
        self._keys: dict[str, Any] = {}

    def _load_jwks(self, *, force: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        fresh = self._jwks is not None and (
            not self.jwks_url or now - self._jwks_loaded_at < self.cache_seconds
        )
        if fresh and not force:
            assert self._jwks is not None
            return self._jwks
        if not self.jwks_url:
            if self._jwks is not None:
                return self._jwks
            raise AuthError(
                503, "OIDC verifier has no JWKS source", "auth_unavailable"
            )
        request = urllib.request.Request(
            self.jwks_url,
            headers={"Accept": "application/json"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise AuthError(
                503, f"identity provider returned HTTP {exc.code}", "auth_unavailable"
            ) from exc
        except (urllib.error.URLError, OSError, ValueError, json.JSONDecodeError) as exc:
            raise AuthError(
                503, "identity provider unavailable", "auth_unavailable"
            ) from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("keys"), list):
            raise AuthError(
                503, "identity provider returned an invalid JWKS", "auth_unavailable"
            )
        self._jwks = payload
        self._jwks_loaded_at = time.monotonic()
        self._keys.clear()
        return payload

    def check_jwks(self) -> bool:
        if self.jwks_url:
            self._load_jwks(force=True)
        else:
            self._load_jwks()
        return True

    def _key_for_kid(self, kid: str | None) -> Any:
        jwks = self._load_jwks()
        keys = [item for item in jwks.get("keys", []) if isinstance(item, dict)]
        if kid is None:
            if len(keys) != 1:
                raise AuthError(401, "token has no key id", "invalid_token")
            jwk = keys[0]
            cache_id = str(jwk.get("kid", ""))
        else:
            cache_id = kid
            matches = [item for item in keys if item.get("kid") == kid]
            if not matches and self.jwks_url:
                jwks = self._load_jwks(force=True)
                keys = [item for item in jwks.get("keys", []) if isinstance(item, dict)]
                matches = [item for item in keys if item.get("kid") == kid]
            if not matches:
                raise AuthError(401, "unknown signing key", "invalid_token")
            jwk = matches[0]
        cached = self._keys.get(cache_id)
        if cached is not None:
            return cached
        try:
            key = jwt.PyJWK.from_dict(jwk).key
        except Exception as exc:  # noqa: BLE001 - malformed provider key
            raise AuthError(401, "invalid signing key", "invalid_token") from exc
        self._keys[cache_id] = key
        return key

    def _groups(self, claims: Mapping[str, Any]) -> frozenset[str]:
        raw = claims.get(self.groups_claim)
        if raw is None:
            return frozenset()
        if isinstance(raw, str):
            return frozenset(
                item.strip() for item in raw.split(",") if item.strip()
            )
        if isinstance(raw, (list, tuple, set)):
            return frozenset(
                str(item).strip() for item in raw if str(item).strip()
            )
        raise AuthError(401, "invalid groups claim", "invalid_token")

    @staticmethod
    def _audiences(claims: Mapping[str, Any]) -> frozenset[str]:
        aud = claims.get("aud", [])
        values = aud if isinstance(aud, (list, tuple, set)) else [aud]
        return frozenset(str(item) for item in values if str(item))

    @staticmethod
    def _kind(claims: Mapping[str, Any]) -> str:
        explicit = claims.get("principal_type")
        if explicit in ("user", "service_principal"):
            return str(explicit)
        has_user_hint = bool(
            claims.get("email") or claims.get("preferred_username")
        )
        if claims.get("client_id") and not has_user_hint:
            return "service_principal"
        return "user"

    @staticmethod
    def _display_name(claims: Mapping[str, Any], subject: str) -> str:
        for key in ("name", "preferred_username", "email", "client_id"):
            value = claims.get(key)
            if isinstance(value, str) and value:
                return value
        return subject

    def verify_token(self, token: str) -> Principal:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.InvalidTokenError as exc:
            raise AuthError(401, "malformed bearer token", "invalid_token") from exc
        algorithm = header.get("alg")
        if not isinstance(algorithm, str) or algorithm not in self.algorithms:
            raise AuthError(
                401, "token algorithm is not allowed", "invalid_token"
            )
        key = self._key_for_kid(header.get("kid"))
        options = {
            "require": ["exp", "iss", "sub"],
            "verify_aud": bool(self.audience),
        }
        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=[algorithm],
                issuer=self.issuer,
                audience=self.audience,
                leeway=self.leeway_seconds,
                options=options,
            )
        except jwt.ExpiredSignatureError as exc:
            raise AuthError(401, "token is expired", "invalid_token") from exc
        except jwt.InvalidAudienceError as exc:
            raise AuthError(401, "token audience is invalid", "invalid_token") from exc
        except jwt.InvalidIssuerError as exc:
            raise AuthError(401, "token issuer is invalid", "invalid_token") from exc
        except jwt.InvalidTokenError as exc:
            raise AuthError(401, "invalid bearer token", "invalid_token") from exc
        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject:
            raise AuthError(401, "token subject is missing", "invalid_token")
        return Principal(
            subject=subject,
            kind=self._kind(claims),
            display_name=self._display_name(claims, subject),
            groups=self._groups(claims),
            audiences=self._audiences(claims),
        )

    def authenticate_header(self, authorization: str | None) -> Principal:
        return self.verify_token(extract_bearer(authorization))
