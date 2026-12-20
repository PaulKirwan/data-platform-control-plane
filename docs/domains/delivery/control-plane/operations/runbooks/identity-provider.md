# Runbook — Identity provider and JWKS

## Symptoms

- Alert `idp-auth-errors`; `/ready` reports `identity_provider` unhealthy;
  API returns 401/503 for otherwise valid tokens.

## Triage

1. Verify Dex/OIDC issuer and JWKS endpoint reachability from API/UI/deployer.
2. Check JWKS key rotation: unknown `kid` triggers a forced JWKS refresh; ensure
   old signing keys remain published through token lifetime during rotation.
3. Check token exchange endpoint and product service-principal client
   credentials via secret references; inspect `AuthError` codes without tokens.
4. Do not bypass authentication; use the audited [break-glass runbook](break-glass.md)
   only for documented incident actions.

## Recovery verification

- `/ready` identity dependency returns healthy; a fresh login and service
  token exchange succeed; auth error alert clears.
