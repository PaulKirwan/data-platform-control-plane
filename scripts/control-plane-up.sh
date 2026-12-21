#!/usr/bin/env bash
# Start the control-plane reference compose stack and wait for API/UI health.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -f iac/.env ]; then
  set -a
  # shellcheck disable=SC1091
  . iac/.env
  set +a
fi
if ! docker network inspect data-platform_default >/dev/null 2>&1; then
  echo "error: data-platform_default network not found." >&2
  echo "Start the data-platform stack first, for example:" >&2
  echo "  (cd ../data-platform/compose && docker compose up -d)" >&2
  echo "On a fresh checkout of this repository only, create the network with:" >&2
  echo "  docker network create data-platform_default" >&2
  exit 1
fi

seed_git_provider_secret() {
  if [ -z "${GIT_FORGEJO_TOKEN:-}" ]; then
    echo "control-plane up: GIT_FORGEJO_TOKEN not set; Forgejo proposal credentials must be seeded via KeyVault broker" >&2
    return 0
  fi
  if ! docker inspect data-platform-openbao-1 >/dev/null 2>&1; then
    echo "control-plane up: data-platform-openbao-1 not running; seed control-plane/git/forgejo/token before proposals" >&2
    return 0
  fi
  if docker exec \
    -e BAO_TOKEN="${OPENBAO_DEV_ROOT_TOKEN:-change-me-openbao-dev-root-token}" \
    -e GIT_PROVIDER_TOKEN="$GIT_FORGEJO_TOKEN" \
    data-platform-openbao-1 sh -c 'bao kv put secret/control-plane/git/forgejo/token value="$GIT_PROVIDER_TOKEN" >/dev/null 2>&1'; then
    echo "control-plane up: seeded control-plane/git/forgejo/token in OpenBao"
  else
    echo "control-plane up: failed to seed control-plane/git/forgejo/token in OpenBao" >&2
  fi
}

seed_git_provider_secret
docker compose -f iac/compose.yaml up -d --build
for _ in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:8100/health >/dev/null 2>&1 && curl -fsS http://127.0.0.1:8101/ >/dev/null 2>&1; then
    echo "control-plane up: API http://127.0.0.1:8100 UI http://127.0.0.1:8101"
    exit 0
  fi
  sleep 1
done
echo "control-plane did not become healthy in time" >&2
docker compose -f iac/compose.yaml ps -a
exit 1
