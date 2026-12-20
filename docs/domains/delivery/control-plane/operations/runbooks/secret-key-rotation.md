# Runbook — Secret and key rotation

## Principles

- Secrets come from environment/secret-broker references only; never store
  values in git, manifests, API payloads, audit or logs.
- Rotate in overlapping windows where supported; record completion via
  `POST /api/v1/operations/rotations` using `secret://...` references only.

## Control-plane internal rotation procedure

1. **Git webhook secret (zero-downtime):** set `GIT_WEBHOOK_SECRET` to the new
   value and `GIT_WEBHOOK_SECRET_PREVIOUS` to the old value, restart/recreate
   API, send a provider test webhook proving the new secret, then remove
   `GIT_WEBHOOK_SECRET_PREVIOUS` (old signatures are rejected after removal).
2. **OIDC signing keys:** publish new JWKS key, allow propagation, switch
   signing, keep old public key until all old tokens expire.
3. **Database/Flowable/product principal credentials:** create new credential
   in secret manager/IdP, update secret reference/container env via controlled
   deployment, verify `/ready` and a test deployment, revoke old credential.
4. **External adapters (Grafana/Metabase/Supabase/Portainer/Dex clients):**
   rotate in platform IdP/secret store, update references, verify target smoke
   and adapter call, revoke old value.

## Break-glass credential rotation

After any break-glass use, rotate the affected secrets, close the activation
record, review audit events and record rotation completion with rationale.
