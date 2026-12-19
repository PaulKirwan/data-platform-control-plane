#!/usr/bin/env bash
# Start the control-plane reference compose stack and wait for API/UI health.
set -euo pipefail
cd "$(dirname "$0")/.."

if ! docker network inspect data-platform_default >/dev/null 2>&1; then
  echo "error: data-platform_default network not found." >&2
  echo "Start the data-platform stack first, for example:" >&2
  echo "  (cd ../data-platform/compose && docker compose up -d)" >&2
  echo "On a fresh checkout of this repository only, create the network with:" >&2
  echo "  docker network create data-platform_default" >&2
  exit 1
fi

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
